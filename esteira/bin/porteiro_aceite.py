"""Porteiro do aceite (decisão 0007): confere os cards que o humano moveu para "Pronta" (Todo).

Bot determinístico, sem modelo. Para cada card em Todo: aceite completo na descrição →
registra a confirmação e a versão do contrato num comentário único; aceite incompleto, ou
alterado depois de confirmado → registra o que falta e devolve o card para Backlog.
Usa só a chave do publicador. Log e eventos levam códigos, nunca o texto do card.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import aceite as ac
import analise as an
import linear
from analista_card import REPO, agora, execucao, gravar, url_execucao

MAX_ACOES = 20  # cards com ação (confirmar, barrar, devolver, finalizar) por execução


def evento(ident: str, card: dict[str, Any], tipo: str, nome: str, acao: str, resultado: str, inicio: str, fim: str,
           **extra: Any) -> dict[str, Any]:
    """Evento do observatório na fase do aceite."""
    return {**an.evento(ident, card, tipo, nome, acao, resultado, inicio, fim, **extra), "fase": "aceite"}


def pedido_de_pronta(card: dict[str, Any], estado_pronta: str, momento: str) -> dict[str, Any]:
    """Como o card chegou a Todo: a transição do histórico, atribuída a quem a fez, ou só a observação do porteiro."""
    espera = {"tipo": "bot", "nome": "porteiro do aceite"}
    transicoes = [h for h in ((card.get("history") or {}).get("nodes") or []) if h.get("toStateId") == estado_pronta]
    if not transicoes:
        return evento(f"aceite-observado-{card['id']}-{an.revisao(card)[:12]}", card, "bot", "porteiro do aceite",
                      "Observa o card em Todo (transição fora do histórico)", "info", momento, momento)
    ultima = max(transicoes, key=lambda h: h.get("createdAt") or "")
    if ultima.get("actorId") and not ultima.get("botActor"):
        quem, nome = "humano", "quem moveu o card"
    else:
        quem, nome = "bot", "automação do Linear"
    return evento(f"aceite-pedido-{ultima['id']}", card, quem, nome, "Move o card para Todo (pede Pronta)", "info",
                  ultima["createdAt"], ultima["createdAt"], aguarda=espera)


class Conferencia:
    """Uma passagem do porteiro por um card recém-lido: guarda o contexto e os eventos."""

    def __init__(self, chave: str, card: dict[str, Any], autor: str, estados: dict[str, str], decisao: dict[str, Any]):
        self.chave, self.card, self.autor, self.estados = chave, card, autor, estados
        self.revisao = an.revisao(card)
        e = execucao()
        self.e = e
        self.ref = {"execucao": e["execucao"], "tentativa": e["tentativa"], "sha": e["sha"]}
        self.evidencias = [{"rotulo": f"execução {e['execucao']}, tentativa {e['tentativa']}", "url": url_execucao()}]
        self.inicio = agora()
        self.eventos: list[dict[str, Any]] = []
        self.ctx = {"repo": REPO, "sha": e["sha"], "card_uuid": card["id"], "revisao": self.revisao, "execucao": e["execucao"],
                    "tentativa": e["tentativa"], "contrato": decisao["contrato"], "versao": decisao["versao"]}

    def registrar(self, resultado: str, motivo: str | None, acao: str, sufixo: str, aguarda: dict | None = None) -> None:
        e, card = self.e, self.card
        self.eventos.append(evento(f"aceite-{sufixo}-{e['execucao']}-{e['tentativa']}-{card['identifier']}", card, "bot",
                                   "porteiro do aceite", acao, resultado, self.inicio, agora(), motivo=motivo,
                                   evidencias=self.evidencias, ref=self.ref, aguarda=aguarda))

    def comentar(self, corpo: str, situacao: str) -> dict[str, Any] | None:
        """Grava o comentário único e só o dá como gravado se o Linear devolver o rodapé esperado."""
        card, e = self.card, self.e
        existente, _ = ac.comentario_do_porteiro(card, self.autor)
        try:
            resposta, comentario = linear.gravar_comentario(self.chave, card["id"], existente, corpo)
        except linear.ErroLinear as erro:
            print(f"{card['identifier']}: {erro}")
            return None
        esperado = {"situacao": situacao, "contrato": self.ctx["contrato"], "versao": str(self.ctx["versao"]),
                    "revisao": self.revisao, "execucao": e["execucao"], "tentativa": e["tentativa"]}
        if not comentario:
            print(f"{card['identifier']}: Linear ao gravar o comentário: {resposta.detalhe(self.chave)}")
            return None
        if ac.rodape_do_comentario(comentario.get("body") or "", card["id"]) != esperado:
            return None
        card["comments"] = {"nodes": [{**comentario, "user": {"id": self.autor}}]}  # o comentário único passa a ser este
        url = comentario.get("url")
        if isinstance(url, str) and url.startswith("https://") and not any(ev["url"] == url for ev in self.evidencias):
            self.evidencias.append({"rotulo": "comentário no card", "url": url})
        return comentario

    def finalizar(self, corpo: str) -> bool:
        """Registra no rodapé que a devolução foi confirmada: é o que prova, na próxima vez em Todo, um novo gesto humano."""
        if not self.comentar(ac.trocar_rodape(corpo, self.ctx, "devolvido"), "devolvido"):
            self.registrar("falha", "devolucao-nao-registrada", "Registra a devolução no card", "registro")
            return False
        self.registrar("ok", None, "Registra a devolução no card", "registro", aguarda={"tipo": "humano", "nome": "autor do card"})
        return True

    def devolver(self, corpo: str) -> bool:
        """Move o card para Backlog (conferindo antes e depois) e registra a devolução."""
        card, chave = self.card, self.chave
        acao = "Devolve o card para Backlog"
        try:  # imediatamente antes de mover: o card tem de continuar em Todo e com a mesma revisão
            atual = linear.ler_card(chave, card["identifier"], marca=ac.MARCA)
        except linear.ErroLinear as erro:
            print(f"{card['identifier']}: {erro}")
            self.registrar("inconclusivo", "sem-resposta", acao, "devolucao")
            return False
        if atual["id"] != card["id"] or an.revisao(atual) != self.revisao or (atual.get("state") or {}).get("id") != self.estados["pronta"]:
            self.registrar("inconclusivo", "card-mudou", acao, "devolucao")
            print(f"{card['identifier']}: o card mudou antes da devolução; fica para a próxima execução.")
            return True
        try:
            resposta, chegou = linear.mover(chave, card["id"], self.estados["volta"])
            detalhe = f"devolucao-nao-confirmada ({resposta.tipos})"
            if not chegou:
                print(f"{card['identifier']}: Linear ao devolver o card: {resposta.detalhe(chave)}")
        except linear.ErroLinear as erro:  # resposta perdida: relê para saber se o card foi movido
            print(f"{card['identifier']}: {erro}")
            chegou, detalhe = False, "sem-resposta"
            try:
                depois = linear.ler_card(chave, card["identifier"], marca=ac.MARCA)
                chegou = depois["id"] == card["id"] and (depois.get("state") or {}).get("id") == self.estados["volta"]
            except linear.ErroLinear:
                pass
        if not chegou:
            self.registrar("inconclusivo" if detalhe == "sem-resposta" else "falha", detalhe, acao, "devolucao")
            return False
        self.registrar("ok", None, acao, "devolucao")
        print(f"{card['identifier']}: devolvido para Backlog.")
        return self.finalizar(corpo)


def conferir_card(chave: str, card: dict[str, Any], autor: str, estados: dict[str, str]) -> tuple[list[dict[str, Any]], bool]:
    """Aplica a decisão a um card em Todo, recém-lido. Devolve os eventos e se deu tudo certo."""
    decisao = ac.decidir(card, autor, estados)
    if decisao["acao"] == "nada":
        return [], True
    c = Conferencia(chave, card, autor, estados, decisao)
    c.eventos.append(pedido_de_pronta(card, estados["pronta"], c.inicio))
    if decisao["acao"] == "confirmar":
        if not c.comentar(ac.renderizar_confirmado(decisao["aceite"], c.ctx), "confirmado"):
            c.registrar("falha", "comentario-nao-confirmado", "Confirma o aceite", "conferencia")
            return c.eventos, False
        c.registrar("ok", None, f"Confirma o aceite (contrato versão {c.ctx['versao']})", "conferencia",
                    aguarda={"tipo": "humano", "nome": "dev"})
        print(f"{card['identifier']}: aceite confirmado, versão {c.ctx['versao']}.")
        return c.eventos, True
    if decisao["acao"] == "barrar":
        codigos = ", ".join(sorted({codigo for codigo, _ in decisao["pendencias"]}))
        gravado = c.comentar(ac.renderizar_barrado(decisao["pendencias"], c.ctx), "barrado")
        if not gravado:
            c.registrar("falha", "comentario-nao-confirmado", "Barra a Pronta", "conferencia")
            return c.eventos, False
        c.registrar("bloqueado", codigos, "Barra a Pronta: aceite incompleto ou alterado", "conferencia",
                    aguarda={"tipo": "humano", "nome": "autor do card"})
        return c.eventos, c.devolver(gravado["body"])
    # devolver: a recusa já estava registrada; falta tirar o card de Todo
    existente, _ = ac.comentario_do_porteiro(card, autor)
    return c.eventos, c.devolver(existente["body"])


def finalizar_pendente(chave: str, card: dict[str, Any], autor: str, estados: dict[str, str]) -> tuple[list[dict[str, Any]], bool]:
    """Card já em Backlog cujo registro ficou como `barrado` (a devolução aconteceu, o rodapé não): só acerta o rodapé."""
    existente, rodape = ac.comentario_do_porteiro(card, autor)
    if not rodape or rodape["situacao"] != "barrado":
        return [], True
    decisao = {"contrato": rodape["contrato"], "versao": int(rodape["versao"])}
    c = Conferencia(chave, card, autor, estados, decisao)
    return c.eventos, c.finalizar(existente["body"])


def conferir(args: argparse.Namespace) -> int:
    linear.exigir_destino()
    chave = linear.chave_do_ambiente("LINEAR_API_KEY_PUBLICADOR")
    cfg = linear.config()
    quem = linear.identidade(chave)
    autor = cfg["publicador_usuario_uuid"]
    if autor != quem["usuario"]:
        raise linear.ErroLinear("a chave do publicador não é do usuário fixado")
    estados = {"pronta": linear.estado_do_time(chave, cfg["estado_pronta"], "unstarted"),
               "volta": linear.estado_do_time(chave, cfg["estado_volta"], "backlog")}
    descartavel = cfg.get("card_descartavel_uuid")
    em_todo = [c for c in linear.candidatos(chave, ["unstarted"]) if (c.get("state") or {}).get("id") == estados["pronta"]]
    # Cards em Backlog com registro `barrado`: a devolução aconteceu e o registro, não. Uma falha
    # nesta busca não impede a conferência de Todo; só fica sinalizada.
    falhas = 0
    try:
        pendentes = linear.com_comentario(chave, estados["volta"], ac.MARCA, ac.TRECHO_BARRADO)
    except linear.ErroLinear as erro:
        print(f"Busca de devoluções sem registro: {erro}")
        pendentes, falhas = [], 1
    fila = [(c, estados["pronta"], conferir_card) for c in em_todo] + [(c, estados["volta"], finalizar_pendente) for c in pendentes]
    eventos: list[dict[str, Any]] = []
    tratados = 0
    for resumo, estado_esperado, tratar in fila:
        if resumo["id"] == descartavel:
            continue
        if tratados >= MAX_ACOES:
            print(f"Limite de {MAX_ACOES} ações por execução atingido; o resto fica para a próxima.")
            break
        try:
            card = linear.ler_card(chave, resumo["identifier"], marca=ac.MARCA)
            if card["id"] != resumo["id"] or (card.get("state") or {}).get("id") != estado_esperado:
                continue  # mudou de coluna entre a listagem e a leitura
            novos, certo = tratar(chave, card, autor, estados)
        except linear.ErroLinear as erro:
            print(f"{resumo['identifier']}: {erro}")
            novos, certo = [], False
        eventos.extend(novos)
        tratados += bool(novos)
        falhas += not certo
    if eventos:
        gravar(Path(args.saida) / "eventos.json", eventos)
    print(f"Cards em Todo: {len(em_todo)} | em Backlog com registro do porteiro: {len(pendentes)} | "
          f"com ação agora: {tratados} | falhas: {falhas}")
    return 1 if falhas else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--saida", required=True)
    args = parser.parse_args()
    try:
        return conferir(args)
    except linear.ErroLinear as erro:
        print(f"Linear: {erro}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
