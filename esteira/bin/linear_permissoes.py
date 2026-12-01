"""Exercício de permissões das chaves do Linear (decisão 0005), num card descartável.

    identificar  só lê, com a chave indicada, e mostra os UUIDs (workspace, time, card, usuário)
    leitor       a chave dos agentes lê o card e é RECUSADA ao comentar e ao mudar o estado
    publicador   a chave do publicador comenta, edita o próprio comentário e move o estado e volta

`leitor` e `publicador` escrevem (ou tentam), então só rodam com o UUID do card descartável,
do workspace e do time já fixados nas variáveis do repositório, e conferem cada um.
Código 0 só se tudo saiu como esperado; 1 se uma permissão está errada; 2 se o exercício
ficou inconclusivo (erro que não é recusa de permissão, card ausente, destino não fixado).
"""

from __future__ import annotations

import argparse
import sys

import linear

TEXTO = "Exercício de permissões da esteira (decisão 0005). Pode apagar."


def preparar(nome_da_chave: str, card_id: str, vai_escrever: bool) -> tuple[str, dict[str, str], dict]:
    cfg = linear.config()
    if vai_escrever and not all(cfg.get(campo) for campo in ("workspace_uuid", "time_uuid", "card_descartavel_uuid")):
        raise linear.ErroLinear("fixe antes os UUIDs do workspace, do time e do card descartável nas variáveis do repositório "
                                "(rode o modo identificar para vê-los)")
    chave = linear.chave_do_ambiente(nome_da_chave)
    quem = linear.identidade(chave)  # confere o workspace (e o UUID dele, se fixado)
    card = linear.ler_card(chave, card_id)  # confere o time (e o UUID dele, se fixado)
    if vai_escrever and card["id"] != cfg["card_descartavel_uuid"]:
        raise linear.ErroLinear("o card informado não é o card descartável fixado")
    print(f"leitura do card: ok | workspace {quem['workspace']} | time {card['team']['id']} | "
          f"card {card['id']} | usuário da chave {quem['usuario']}")
    return chave, quem, card


def outro_estado(chave: str, atual: str) -> str | None:
    estados = linear.graphql(chave, linear.CONSULTA_ESTADOS, {"time": linear.config()["time"]})
    nos = ((estados.dados or {}).get("workflowStates") or {}).get("nodes") or []
    return next((n["id"] for n in nos if n.get("id") != atual and n.get("type") in ("backlog", "unstarted")), None)


def identificar(nome_da_chave: str, card_id: str) -> int:
    preparar(nome_da_chave, card_id, vai_escrever=False)
    print("Só leitura: nada foi escrito. Fixe os UUIDs acima nas variáveis do repositório antes do exercício.")
    return 0


def escrita(chave: str, resposta: linear.Resposta, campo: str) -> str:
    """ok (success e objeto devolvidos), recusado (recusa explícita de permissão) ou inconclusivo."""
    feito = (resposta.dados or {}).get(campo) or {}
    if resposta.ok and feito.get("success"):
        return "ok"
    return ("recusado" if resposta.recusa_de_permissao else "inconclusivo") + f" [{resposta.detalhe(chave)}]"


def leitor(card_id: str) -> int:
    chave, _, card = preparar("LINEAR_API_KEY", card_id, vai_escrever=True)
    comentar = linear.graphql(chave, linear.MUTACAO_COMENTAR, {"card": card["id"], "corpo": TEXTO})
    r_comentar = escrita(chave, comentar, "commentCreate")
    print(f"comentar: {r_comentar}")
    if r_comentar == "ok":  # não deveria: tenta desfazer
        criado = ((comentar.dados or {}).get("commentCreate") or {}).get("comment") or {}
        apagou = linear.graphql(chave, linear.MUTACAO_APAGAR_COMENTARIO, {"id": criado.get("id", "")})
        print(f"  comentário indevido apagado: {escrita(chave, apagou, 'commentDelete')}")
    original = card["state"]["id"]
    destino = outro_estado(chave, original)
    if destino is None:
        print("mudar o estado: não provado (sem outro estado para testar)")
        return 2
    recusada = False
    try:
        mover = linear.graphql(chave, linear.MUTACAO_MOVER, {"card": card["id"], "estado": destino})
        r_mover = escrita(chave, mover, "issueUpdate")
        recusada = r_mover.startswith("recusado")
        print(f"mudar para outro estado: {r_mover}")
    finally:
        if not recusada:  # passou, ficou incerto ou a resposta se perdeu: garante o estado original
            volta = linear.graphql(chave, linear.MUTACAO_MOVER, {"card": card["id"], "estado": original})
            voltou = ((((volta.dados or {}).get("issueUpdate") or {}).get("issue") or {}).get("state") or {}).get("id")
            print("  estado original restaurado: " + ("ok" if voltou == original else f"NÃO CONFIRMADO [{volta.detalhe(chave)}]"))
    resultados = (r_comentar, r_mover)
    if any(r == "ok" for r in resultados):
        print("FALHA: a chave dos agentes conseguiu escrever. Troque-a por uma chave só de leitura.")
        return 1
    if any(r.startswith("inconclusivo") for r in resultados):
        print("INCONCLUSIVO: a escrita não passou, mas o Linear não devolveu uma recusa explícita de permissão.")
        return 2
    print("Chave dos agentes: lê e é recusada ao escrever.")
    return 0


def publicador(card_id: str) -> int:
    chave, _, card = preparar("LINEAR_API_KEY_PUBLICADOR", card_id, vai_escrever=True)
    falhas = 0

    comentar = linear.graphql(chave, linear.MUTACAO_COMENTAR, {"card": card["id"], "corpo": TEXTO})
    criado = ((comentar.dados or {}).get("commentCreate") or {}).get("comment") or {}
    r = escrita(chave, comentar, "commentCreate")
    if r == "ok" and not criado.get("id"):
        r = "inconclusivo [o Linear não devolveu o comentário criado]"
    print(f"comentar: {r}")
    falhas += r != "ok"
    if criado.get("id"):
        novo_texto = TEXTO + " (editado)"
        editar = linear.graphql(chave, linear.MUTACAO_ATUALIZAR_COMENTARIO, {"id": criado["id"], "corpo": novo_texto})
        r = escrita(chave, editar, "commentUpdate")
        editado = ((editar.dados or {}).get("commentUpdate") or {}).get("comment") or {}
        if r == "ok" and (editado.get("id") != criado["id"] or editado.get("body") != novo_texto):
            r = "inconclusivo [o comentário devolvido não é o editado]"
        print(f"editar o próprio comentário: {r}")
        falhas += r != "ok"
        apagar = linear.graphql(chave, linear.MUTACAO_APAGAR_COMENTARIO, {"id": criado["id"]})
        print(f"apagar o comentário de teste (não exigido): {escrita(chave, apagar, 'commentDelete')}")
    else:
        print("editar o próprio comentário: não provado (sem comentário criado)")
        falhas += 1

    original = card["state"]["id"]
    destino = outro_estado(chave, original)
    if destino is None:
        print("mover o estado: não provado (sem outro estado para testar)")
        return 2
    try:
        ida = linear.graphql(chave, linear.MUTACAO_MOVER, {"card": card["id"], "estado": destino})
        r = escrita(chave, ida, "issueUpdate")
        chegou = ((((ida.dados or {}).get("issueUpdate") or {}).get("issue") or {}).get("state") or {}).get("id")
        if r == "ok" and chegou != destino:
            r = "inconclusivo [o card não chegou ao estado pedido]"
        print(f"mover para outro estado: {r}")
        falhas += r != "ok"
    finally:  # volta ao estado original mesmo que a resposta da ida tenha se perdido
        volta = linear.graphql(chave, linear.MUTACAO_MOVER, {"card": card["id"], "estado": original})
        r = escrita(chave, volta, "issueUpdate")
        voltou = ((((volta.dados or {}).get("issueUpdate") or {}).get("issue") or {}).get("state") or {}).get("id")
        if r == "ok" and voltou != original:
            r = "inconclusivo [o card não voltou ao estado original]"
        print(f"voltar ao estado original: {r}")
        falhas += r != "ok"
    if falhas:
        print("FALHA: a chave do publicador não fez tudo o que o publicador precisa.")
        return 1
    print("Chave do publicador: comenta, edita o próprio comentário e move o estado.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("papel", choices=["identificar", "leitor", "publicador"])
    parser.add_argument("--card", required=True, help="card descartável do time LAB, por exemplo LAB-1")
    parser.add_argument("--chave", default="LINEAR_API_KEY", help="só no modo identificar: nome da variável com a chave")
    args = parser.parse_args()
    try:
        if args.papel == "identificar":
            return identificar(args.chave, args.card)
        return leitor(args.card) if args.papel == "leitor" else publicador(args.card)
    except linear.ErroLinear as erro:
        print(f"INCONCLUSIVO: {erro}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
