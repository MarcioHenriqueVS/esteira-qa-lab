"""Passos do workflow do analista do card (decisão 0006).

    descobrir  escolhe o card (chave de leitura do Linear) e guarda os dados dele só no runner
    analisar   monta o pacote, chama o modelo uma vez, confere a saída e grava análise + manifesto
    publicar   relê o card, confere que nada mudou e cria ou atualiza o comentário único

Cada passo recebe só a chave de que precisa, por variável de ambiente, e grava os eventos
do observatório. Nada de card, prompt ou resposta bruta vai para log ou artefato; eventos e
artefatos levam só códigos de erro, e mensagens de terceiros só vão ao log depois de conferidas.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import analise as an
import linear

RAIZ = Path(__file__).resolve().parents[2]
AGENTE = RAIZ / "esteira" / "agentes" / "analista-card"
REPO = "MarcioHenriqueVS/esteira-qa-lab"


def agora() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def config() -> dict[str, Any]:
    return json.loads((AGENTE / "config.json").read_text(encoding="utf-8"))


def execucao() -> dict[str, str]:
    return {"execucao": os.environ.get("RUN_ID", "0"), "tentativa": os.environ.get("RUN_ATTEMPT", "1"),
            "sha": os.environ.get("GITHUB_SHA", "0" * 40)}


def url_execucao() -> str:
    e = execucao()
    return f"https://github.com/{REPO}/actions/runs/{e['execucao']}/attempts/{e['tentativa']}"


def saida_do_passo(**valores: str) -> None:
    destino = os.environ.get("GITHUB_OUTPUT")
    if destino:
        with open(destino, "a", encoding="utf-8") as arquivo:
            for nome, valor in valores.items():
                arquivo.write(f"{nome}={valor}\n")


def gravar(caminho: Path, dados: Any) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")


def ler(caminho: Path) -> Any:
    return json.loads(caminho.read_text(encoding="utf-8"))


def arquivos_do_repo() -> list[str]:
    saida = subprocess.run(["git", "-C", str(RAIZ), "ls-files"], capture_output=True, text=True, check=True)
    return sorted(linha for linha in saida.stdout.splitlines() if linha)


def autor_do_comentario() -> str:
    """Usuário que escreve o comentário único: o fixado nas variáveis do repositório."""
    return linear.config()["publicador_usuario_uuid"]


# --- descobrir -----------------------------------------------------------------------

def descobrir(args: argparse.Namespace) -> int:
    linear.exigir_destino()
    chave = linear.chave_do_ambiente("LINEAR_API_KEY")
    cfg = config()
    linear.identidade(chave)
    pedido = (args.card or "").strip()
    if pedido:  # disparo manual: reabre o card mesmo que a revisão já tenha sido tentada
        card = linear.ler_card(chave, pedido)
        if an.estado_do_card(card) not in cfg["estados_manuais"]:
            print(f"{pedido}: estado fora dos permitidos para análise manual; nada a fazer.")
            saida_do_passo(ha_card="false")
            return 0
    else:
        descartavel = linear.config().get("card_descartavel_uuid")  # o card do exercício de permissões fica fora da agenda
        card = None
        # Do mais antigo ao mais novo, a lista inteira (a listagem falha acima do teto do laboratório).
        for resumo in linear.candidatos(chave, cfg["estados_elegiveis"]):
            if resumo["id"] == descartavel:
                continue
            detalhe = linear.ler_card(chave, resumo["identifier"])
            if an.escolher([detalhe], cfg["estados_elegiveis"], autor_do_comentario()):
                card = detalhe
                break
        if card is None:
            print("Nenhum card esperando análise.")
            saida_do_passo(ha_card="false")
            return 0
    outros = linear.outros_cards(chave, card["identifier"])
    gravar(Path(args.privado) / "card.json", {"card": card, "outros": outros, "manual": bool(pedido)})
    print(f"Card escolhido: {card['identifier']} (revisão {an.revisao(card)[:12]})")
    saida_do_passo(ha_card="true", card=card["identifier"])
    return 0


# --- analisar ------------------------------------------------------------------------

def chamar_modelo(cfg: dict[str, Any], instrucoes: str, mensagem: str, schema: dict[str, Any]) -> dict[str, Any]:
    """Uma chamada ao modelo, sem novas tentativas. `erro` é um código público; `detalhe` é só para o log."""
    import anthropic  # só este passo precisa do SDK

    chave = os.environ.get("ANTHROPIC_API_KEY", "")
    cliente = anthropic.Anthropic(timeout=float(cfg["limite_segundos"]), max_retries=0)
    try:
        resposta = cliente.beta.messages.create(
            model=cfg["modelo"],
            max_tokens=cfg["max_tokens"],
            system=instrucoes,
            messages=[{"role": "user", "content": mensagem}],
            output_config={"effort": cfg["esforco"], "format": {"type": "json_schema", "schema": schema}},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.APIStatusError as erro:
        return {"erro": f"api-{erro.status_code}",
                "detalhe": f"pedido {getattr(erro, 'request_id', None)}: {linear.publico(str(erro.message), chave)}"}
    except anthropic.APIConnectionError:
        return {"erro": "sem-conexao", "detalhe": "sem conexão ou sem resposta no prazo"}
    uso = {"entrada": resposta.usage.input_tokens, "saida": resposta.usage.output_tokens}
    iteracoes = getattr(resposta.usage, "iterations", None) or []
    base = {"modelo": resposta.model, "uso": uso, "pedido": resposta._request_id,
            "fallback": any(getattr(i, "type", "") == "fallback_message" for i in iteracoes)}
    if resposta.stop_reason != "end_turn":
        return {**base, "erro": f"parou-{resposta.stop_reason}", "detalhe": f"pedido {resposta._request_id}"}
    texto = next((b.text for b in resposta.content if b.type == "text"), "")
    try:
        return {**base, "analise": json.loads(texto)}
    except ValueError:
        return {**base, "erro": "resposta-nao-json", "detalhe": f"pedido {resposta._request_id}"}


def custo_estimado(cfg: dict[str, Any], resultado: dict[str, Any]) -> float | None:
    """Estimativa em dólares da chamada: a mesma do evento do observatório (ver `custo_da_chamada`)."""
    return (custo_da_chamada(cfg, resultado) or {}).get("usd")


def custo_da_chamada(cfg: dict[str, Any], resultado: dict[str, Any]) -> dict[str, Any] | None:
    """Custo de IA de uma chamada ao modelo, para o evento do observatório: modelo, tokens e a estimativa em dólares.

    `usd` só sai quando o preço é conhecido; senão fica nulo e `sem_preco` diz por quê:
    - `sem-resposta`: erro ou tempo esgotado sem resposta (o pedido pode ter sido processado; tokens desconhecidos);
    - `fallback`: outro modelo respondeu; tentativas anteriores podem ser cobradas à parte e os tokens são só os da resposta final;
    - `recusa`: a cobrança de uma recusa depende da categoria;
    - `modelo-sem-preco`: o modelo que respondeu não tem preço na configuração.
    Devolve None só quando não houve chamada.
    """
    modelo = str(resultado.get("modelo", cfg.get("modelo", "")))[:80]
    uso = resultado.get("uso")
    if not isinstance(uso, dict):
        if "erro" not in resultado:
            return None
        return {"modelo": modelo, "tokens_entrada": None, "tokens_saida": None, "usd": None, "sem_preco": "sem-resposta"}
    precos = cfg["preco_usd_por_mtok"].get(resultado.get("modelo", ""))
    if resultado.get("fallback"):
        sem_preco = "fallback"
    elif resultado.get("erro") == "parou-refusal":
        sem_preco = "recusa"
    elif not precos:
        sem_preco = "modelo-sem-preco"
    else:
        sem_preco = None
    usd = None if sem_preco else round((uso["entrada"] * precos["entrada"] + uso["saida"] * precos["saida"]) / 1_000_000, 6)
    return {"modelo": modelo, "tokens_entrada": int(uso["entrada"]), "tokens_saida": int(uso["saida"]), "usd": usd,
            "sem_preco": sem_preco}


def analisar(args: argparse.Namespace) -> int:
    cfg = config()
    dados = ler(Path(args.privado) / "card.json")
    card, outros = dados["card"], dados["outros"]
    arquivos = arquivos_do_repo()
    instrucoes = (AGENTE / "instrucoes.md").read_text(encoding="utf-8")
    schema = ler(AGENTE / "saida.schema.json")
    mensagem, fontes, avisos = an.montar_pacote(RAIZ, arquivos, cfg, card, outros)
    e = execucao()
    ref = {"execucao": e["execucao"], "tentativa": e["tentativa"], "sha": e["sha"]}
    evidencia = [{"rotulo": f"execução {e['execucao']}, tentativa {e['tentativa']}", "url": url_execucao()}]
    eventos = [an.evento(f"card-{card['id']}-criado", card, "humano", "autor do card", "Cria o card", "info",
                         card["createdAt"], card["createdAt"], aguarda={"tipo": "agente", "nome": "analista do card"})]

    inicio = agora()
    resultado = chamar_modelo(cfg, instrucoes, mensagem, schema)
    fim = agora()
    falha: str | None = None
    erros: list[str] = []
    if "erro" in resultado:
        falha = "modelo"
    else:
        # A própria chave primeiro: se aparecer, nenhuma outra mensagem é montada a partir da saída.
        if an.tem_segredo(json.dumps(resultado["analise"], ensure_ascii=False), os.environ.get("ANTHROPIC_API_KEY")):
            erros = ["a análise contém texto com formato de segredo"]
        else:
            erros = an.validar(resultado["analise"], set(arquivos), fontes, {o["card"] for o in outros})
        falha = "conferencia" if erros else None

    custo = custo_estimado(cfg, resultado)
    uso = resultado.get("uso") or {"entrada": 0, "saida": 0}
    eventos.append(an.evento(
        f"analise-{e['execucao']}-{e['tentativa']}", card, "agente", "analista do card",
        "Analisa o card e rascunha o aceite", "inconclusivo" if falha == "modelo" else "ok", inicio, fim,
        motivo=resultado.get("erro"), modo="nuvem", evidencias=evidencia, ref=ref,
        aguarda={"tipo": "bot", "nome": "publicador"}, custo=custo_da_chamada(cfg, resultado)))
    if falha != "modelo":
        eventos.append(an.evento(
            f"conferencia-{e['execucao']}-{e['tentativa']}", card, "bot", "conferência da análise",
            "Confere formato, fontes citadas, caminhos e segredos", "falha" if erros else "ok", fim, agora(),
            motivo="; ".join(erros)[:400] if erros else None, evidencias=evidencia, ref=ref))
    gravar(Path(args.saida) / "eventos.json", eventos)

    print(f"modelo: {resultado.get('modelo', cfg['modelo'])} | tokens: {uso['entrada']} de entrada, {uso['saida']} de saída | "
          f"custo estimado: {'US$ ' + str(custo) if custo is not None else 'sem estimativa'}")
    for aviso in avisos:
        print(f"aviso: {aviso}")
    manifesto = {
        "card": card["identifier"], "card_uuid": card["id"], "revisao": an.revisao(card), "manual": bool(dados.get("manual")),
        "sha": e["sha"], "execucao": e["execucao"], "tentativa": e["tentativa"], "config_versao": cfg["versao"],
        "modelo_pedido": cfg["modelo"], "modelo": resultado.get("modelo", cfg["modelo"]), "fallback": bool(resultado.get("fallback")),
        "uso": uso, "custo_estimado_usd": custo, "fontes": fontes, "avisos": avisos, "falha": falha,
    }
    # Mesmo na falha o publicador recebe o manifesto: ele registra a tentativa no card,
    # para a mesma revisão não ser analisada de novo sozinha.
    gravar(Path(args.saida) / "analise.json", {"manifesto": manifesto, "analise": None if falha else resultado["analise"]})
    saida_do_passo(publicar="true")
    if falha:
        print(f"Análise sem sucesso ({falha}); o publicador vai registrar a tentativa no card.")
        if "detalhe" in resultado:
            print(f"  modelo: {resultado['erro']} ({resultado['detalhe']})")
        for erro in erros[:20]:
            print(f"  - {erro}")
        return 1
    print(f"Análise de {card['identifier']} aceita para publicação.")
    return 0


# --- publicar ------------------------------------------------------------------------

def publicar(args: argparse.Namespace) -> int:
    linear.exigir_destino()
    chave = linear.chave_do_ambiente("LINEAR_API_KEY_PUBLICADOR")
    cfg = config()
    pacote = ler(Path(args.entrada) / "analise.json")
    manifesto, analise = pacote["manifesto"], pacote["analise"]
    falha = manifesto.get("falha")
    e = execucao()
    ref = {"execucao": e["execucao"], "tentativa": e["tentativa"], "sha": e["sha"]}
    evidencias = [{"rotulo": f"execução {e['execucao']}, tentativa {e['tentativa']}", "url": url_execucao()}]
    inicio = agora()
    acao = "Registra no card que a análise não foi possível" if falha else "Publica a análise técnica no card"

    def encerrar(card: dict[str, Any] | None, resultado: str, motivo: str | None, codigo: int) -> int:
        if card is not None:
            gravar(Path(args.saida) / "eventos.json", [an.evento(
                f"publicacao-{e['execucao']}-{e['tentativa']}", card, "bot", "publicador", acao, resultado, inicio, agora(),
                motivo=motivo, evidencias=evidencias, ref=ref,
                aguarda={"tipo": "humano", "nome": "autor do card"} if resultado == "ok" else None)])
        print(f"publicação: {resultado}" + (f" ({motivo})" if motivo else ""))
        return codigo

    # O artefato tem de ser desta execução e desta versão do código.
    if (manifesto.get("execucao"), manifesto.get("tentativa"), manifesto.get("sha")) != (e["execucao"], e["tentativa"], e["sha"]):
        return encerrar(None, "falha", "análise de outra execução, tentativa ou versão", 1)
    quem = linear.identidade(chave)
    if autor_do_comentario() != quem["usuario"]:
        raise linear.ErroLinear("a chave do publicador não é do usuário fixado na configuração")
    card = linear.ler_card(chave, manifesto["card"])
    estados = cfg["estados_manuais"] if manifesto.get("manual") else cfg["estados_elegiveis"]
    if card["id"] != manifesto["card_uuid"]:
        return encerrar(card, "falha", "o identificador aponta para outro card", 1)
    if an.revisao(card) != manifesto["revisao"] or an.estado_do_card(card) not in estados:
        return encerrar(card, "inconclusivo", "o card mudou durante a análise; a próxima execução analisa a versão nova", 0)

    ctx = {"repo": REPO, "sha": e["sha"], "card_uuid": card["id"], "revisao": manifesto["revisao"], "execucao": e["execucao"],
           "tentativa": e["tentativa"], "config_versao": manifesto["config_versao"], "modelo": manifesto["modelo"],
           "prioridade": card.get("priority") or 0}
    if falha:
        corpo = an.renderizar_falha(falha, ctx)
    else:
        outros = {o["card"] for o in linear.outros_cards(chave, card["identifier"])}
        if an.validar(analise, set(arquivos_do_repo()), manifesto["fontes"], outros):
            return encerrar(card, "falha", "análise recusada na revalidação", 1)
        corpo = an.renderizar(analise, manifesto["fontes"], ctx)
    if an.tem_segredo(corpo, chave):
        return encerrar(card, "falha", "o comentário contém texto com formato de segredo", 1)

    existente, _ = an.comentario_da_esteira(card, quem["usuario"])
    verbo = "atualizar" if existente else "criar"
    resposta, comentario = linear.gravar_comentario(chave, card["id"], existente, corpo)
    if not comentario:
        print(f"Linear ao {verbo} o comentário: {resposta.detalhe(chave)}")
        return encerrar(card, "falha", f"o Linear recusou {verbo} o comentário ({resposta.tipos})", 1)
    # Só vale como publicado se o Linear devolver o comentário já com o rodapé desta revisão e tentativa.
    lido = an.rodape_do_comentario(comentario.get("body") or "", card["id"])
    if lido != (manifesto["revisao"][:12], e["execucao"], e["tentativa"]):
        return encerrar(card, "falha", f"o Linear não confirmou o comentário ao {verbo}", 1)
    url = comentario.get("url")
    if isinstance(url, str) and url.startswith("https://"):
        evidencias.append({"rotulo": "comentário no card", "url": url})
    return encerrar(card, "ok", None, 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="passo", required=True)
    p = sub.add_parser("descobrir")
    p.add_argument("--card", default="")
    p.add_argument("--privado", required=True, help="pasta só do runner; nunca vira artefato")
    p.set_defaults(func=descobrir)
    p = sub.add_parser("analisar")
    p.add_argument("--privado", required=True)
    p.add_argument("--saida", required=True)
    p.set_defaults(func=analisar)
    p = sub.add_parser("publicar")
    p.add_argument("--entrada", required=True)
    p.add_argument("--saida", required=True)
    p.set_defaults(func=publicar)
    args = parser.parse_args()
    try:
        return args.func(args)
    except linear.ErroLinear as erro:
        print(f"Linear: {erro}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
