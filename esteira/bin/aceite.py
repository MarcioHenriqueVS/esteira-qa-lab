"""Peças determinísticas do porteiro do aceite (decisão 0007): leitura do aceite na descrição
do card, conferência de completude, hash do contrato e o comentário único do porteiro.

Nada aqui chama rede. As mensagens citam só campos, linhas e IDs de critério já validados,
nunca o texto do card.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from typing import Any

MARCA = "esteira:aceite"
TITULO = "## Aceite (esteira)"
TITULOS_ACEITE = ("aceite", "criterios de aceite", "criterios")
SUB_FORA = ("fora do escopo",)
SUB_REPRODUCAO = ("passos de reproducao", "reproducao", "passos para reproduzir")
ROTULOS_DEFEITO = ("bug", "defeito")
VAZIOS = ("", "...", "…", "-", "—", "–", "?", "todo", "tbd", "a definir", "n/a", "na")
MAX_CRITERIOS = 30
_CABECALHO = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_NEGRITO = re.compile(r"^\s*(\*\*|__)(.+?)(\*\*|__)\s*:?\s*$")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*\S)\s*$")
_SEPARADOR = re.compile(r"^:?-+:?$")
_ID = re.compile(r"^C[0-9]{1,3}$")
_RODAPE = re.compile(
    r" · (confirmado|barrado|devolvido) · contrato ([0-9a-f]{64}) · versão ([0-9]{1,4}) · revisão ([0-9a-f]{64})"
    r" · execução ([0-9]+)/([0-9]+) · .+")
_CERCA = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
COLUNAS = ["id", "dado", "acao", "esperado"]
_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|~<>])")
SEM_CONTRATO = "0" * 64
TRECHO_BARRADO = " · barrado · contrato "  # trecho do rodapé que identifica um registro de recusa sem devolução registrada


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento, sem ênfase de markdown e sem pontuação nas pontas: para comparar títulos e vazios."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", sem_acento.replace("*", "").replace("_", "").replace("`", "")).strip(" :.").lower()


def _celulas(linha: str) -> list[str]:
    miolo = linha.strip()
    miolo = miolo[1:] if miolo.startswith("|") else miolo
    miolo = miolo[:-1] if miolo.endswith("|") and not miolo.endswith("\\|") else miolo
    return [_texto(c) for c in re.split(r"(?<!\\)\|", miolo)]


def _texto(bruto: str) -> str:
    """Texto de célula ou item como foi escrito: sem os escapes de markdown e com os espaços normalizados."""
    return " ".join(_ESCAPE.sub(r"\1", bruto).split())


def extrair(descricao: str | None) -> dict[str, Any]:
    """Lê a seção Aceite da descrição: quantas seções achou, critérios, problemas da tabela e as duas listas.

    A tabela é um bloco contíguo: cabeçalho do modelo, separador e critérios, sem nada no meio.
    """
    aberta = ""  # cerca que abriu o bloco de código atual; só fecha com o mesmo caractere e comprimento igual ou maior
    linhas = []
    for linha in (descricao or "").splitlines():  # o que está dentro de bloco de código não é título, tabela nem lista
        expandida = linha.expandtabs(4)  # o recuo se mede como o markdown mede: tab vale até a próxima coluna múltipla de 4
        cerca = _CERCA.match(expandida)
        if aberta:
            if cerca and cerca.group(1)[0] == aberta[0] and len(cerca.group(1)) >= len(aberta) and not cerca.group(2).strip():
                aberta = ""
            linhas.append("")
        elif len(expandida) - len(expandida.lstrip(" ")) >= 4:
            linhas.append("")  # bloco de código indentado
        elif cerca:
            aberta = cerca.group(1)
            linhas.append("")
        else:
            linhas.append(linha)
    inicios = []
    for i, linha in enumerate(linhas):
        achado = _CABECALHO.match(linha)
        if achado and normalizar(achado.group(2)) in TITULOS_ACEITE:
            inicios.append((i, len(achado.group(1))))
    saida: dict[str, Any] = {"secoes": len(inicios), "criterios": [], "linhas_invalidas": [], "fora_do_escopo": [], "reproducao": [],
                             "cabecalho": False, "fora_da_tabela": 0}
    if len(inicios) != 1:
        return saida
    inicio, nivel = inicios[0]
    destino = "criterios"
    tabela = "antes"  # antes → separador → linhas → fim
    for linha in linhas[inicio + 1:]:
        cabecalho = _CABECALHO.match(linha)
        if cabecalho and len(cabecalho.group(1)) <= nivel:
            break  # outra seção do mesmo nível ou acima: fim do aceite
        subtitulo = cabecalho.group(2) if cabecalho else (_NEGRITO.match(linha).group(2) if _NEGRITO.match(linha) else None)
        if subtitulo is not None:
            nome = normalizar(subtitulo)
            destino = "fora_do_escopo" if nome in SUB_FORA else "reproducao" if nome in SUB_REPRODUCAO else "outro"
            continue
        if destino in ("fora_do_escopo", "reproducao"):
            item = _ITEM.match(linha)
            if item:
                saida[destino].append(_texto(item.group(1)))
            continue
        if destino != "criterios":
            continue
        eh_tabela = linha.strip().startswith("|")
        celulas = _celulas(linha) if eh_tabela else []
        if tabela == "antes":
            if eh_tabela:
                saida["cabecalho"] = [normalizar(c) for c in celulas] == COLUNAS
                tabela = "separador" if saida["cabecalho"] else "fim"
                saida["fora_da_tabela"] += not saida["cabecalho"]
        elif tabela == "separador":
            if eh_tabela and len(celulas) == 4 and all(_SEPARADOR.match(c) for c in celulas):
                tabela = "linhas"
            else:
                saida["cabecalho"], tabela = False, "fim"
                saida["fora_da_tabela"] += eh_tabela
        elif tabela == "linhas":
            if not eh_tabela:
                tabela = "fim"  # qualquer linha que não é da tabela, inclusive em branco, encerra o bloco
            elif len(celulas) != 4:
                saida["linhas_invalidas"].append(len(saida["criterios"]) + len(saida["linhas_invalidas"]) + 1)
            else:
                saida["criterios"].append(dict(zip(COLUNAS, celulas)))
        elif eh_tabela:
            saida["fora_da_tabela"] += 1
    return saida


def conferir(aceite: dict[str, Any], card: dict[str, Any]) -> list[tuple[str, str]]:
    """Pendências que impedem "Pronta": (código, mensagem para o humano). Vazio = aceite completo."""
    pendencias: list[tuple[str, str]] = []
    if not card.get("priority"):
        pendencias.append(("sem-prioridade", "O card está sem prioridade."))
    if aceite["secoes"] == 0:
        pendencias.append(("sem-secao", "A descrição do card não tem a seção Aceite."))
        return pendencias
    if aceite["secoes"] > 1:
        pendencias.append(("secao-repetida", "A descrição tem mais de uma seção Aceite; deixe só uma."))
        return pendencias
    for numero in aceite["linhas_invalidas"]:
        pendencias.append(("tabela-invalida", f"A linha {numero} da tabela do aceite não tem as 4 colunas (ID, Dado, Ação, Esperado)."))
    criterios = aceite["criterios"]
    if not aceite["cabecalho"] and aceite["fora_da_tabela"]:
        pendencias.append(("cabecalho-invalido", "A tabela do aceite precisa começar pelo cabeçalho ID, Dado, Ação, Esperado, "
                           "nessa ordem, seguido da linha separadora."))
        return pendencias
    if aceite["fora_da_tabela"]:
        pendencias.append(("tabela-quebrada", "Há linhas de tabela separadas da tabela do aceite. Cabeçalho, separador e critérios "
                           "ficam juntos, sem linhas no meio."))
    if not criterios and not aceite["linhas_invalidas"]:
        pendencias.append(("sem-criterios", "A seção Aceite não tem nenhum critério na tabela."))
    if len(criterios) > MAX_CRITERIOS:
        pendencias.append(("criterios-demais", f"O aceite tem mais de {MAX_CRITERIOS} critérios; divida o card."))
    vistos: set[str] = set()
    for posicao, criterio in enumerate(criterios[:MAX_CRITERIOS], start=1):
        ident = criterio["id"]
        if not _ID.match(ident):
            pendencias.append(("id-invalido", f"O critério da linha {posicao} não tem um ID no formato C1, C2, …"))
            continue
        if ident in vistos:
            pendencias.append(("id-repetido", f"O ID {ident} aparece mais de uma vez."))
        vistos.add(ident)
        for campo, rotulo in (("dado", "Dado"), ("acao", "Ação"), ("esperado", "Esperado")):
            if normalizar(criterio[campo]) in VAZIOS:
                pendencias.append(("campo-vazio", f"O critério {ident} está sem {rotulo}."))
    rotulos = {normalizar(n.get("name", "")) for n in ((card.get("labels") or {}).get("nodes") or []) if isinstance(n, dict)}
    if rotulos & set(ROTULOS_DEFEITO) and not [p for p in aceite["reproducao"] if normalizar(p) not in VAZIOS]:
        pendencias.append(("sem-reproducao", "O card é um defeito e o aceite não tem os Passos de reprodução."))
    return pendencias


def contrato(aceite: dict[str, Any]) -> str:
    """Hash do que foi acordado: critérios, passos de reprodução e fora do escopo. Espaços não contam."""
    base = {"criterios": aceite["criterios"], "reproducao": aceite["reproducao"], "fora_do_escopo": aceite["fora_do_escopo"]}
    return hashlib.sha256(json.dumps(base, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def marcador(card_uuid: str) -> str:
    return f"{MARCA} · card {card_uuid}"


def rodape(ctx: dict[str, Any], situacao: str) -> str:
    """Última linha do comentário do porteiro: situação, contrato (último confirmado), versão e revisão do card conferida."""
    return (f"`{marcador(ctx['card_uuid'])} · {situacao} · contrato {ctx['contrato']} · versão {ctx['versao']} · "
            f"revisão {ctx['revisao']} · execução {ctx['execucao']}/{ctx['tentativa']} · código {ctx['sha'][:7]}`")


def rodape_do_comentario(corpo: str, card_uuid: str) -> dict[str, str] | None:
    """Campos da ÚLTIMA linha do comentário, que tem de estar no formato completo do rodapé."""
    linhas = [linha.strip().strip("`") for linha in (corpo or "").splitlines() if linha.strip()]
    achado = re.fullmatch(re.escape(marcador(card_uuid)) + _RODAPE.pattern, linhas[-1]) if linhas else None
    if not achado:
        return None
    return dict(zip(("situacao", "contrato", "versao", "revisao", "execucao", "tentativa"), achado.groups()))


def comentario_do_porteiro(card: dict[str, Any], autor_id: str) -> tuple[dict[str, Any] | None, dict[str, str] | None]:
    """O comentário único do porteiro no card (o mais antigo do publicador com o rodapé válido) e o rodapé lido."""
    achados = [(c, rodape_do_comentario(c.get("body") or "", card["id"]))
               for c in ((card.get("comments") or {}).get("nodes") or [])
               if (c.get("user") or {}).get("id") == autor_id]
    validos = sorted((par for par in achados if par[1]), key=lambda par: par[0].get("createdAt") or "")
    return validos[0] if validos else (None, None)


def saiu_e_voltou(card: dict[str, Any], comentario: dict[str, Any], estados: dict[str, str]) -> bool:
    """O histórico mostra, depois da recusa registrada, o card saindo para Backlog e entrando de novo em Todo?"""
    marco = comentario.get("updatedAt") or comentario.get("createdAt") or ""
    transicoes = sorted((h for h in ((card.get("history") or {}).get("nodes") or []) if h.get("createdAt")),
                        key=lambda h: h["createdAt"])
    saida = next((h["createdAt"] for h in transicoes if h.get("toStateId") == estados["volta"] and h["createdAt"] > marco), None)
    return bool(marco and saida and any(h.get("toStateId") == estados["pronta"] and h["createdAt"] > saida for h in transicoes))


def decidir(card: dict[str, Any], autor_id: str, estados: dict[str, str] | None = None) -> dict[str, Any]:
    """O que fazer com um card que está em "Pronta" (Todo).

    acao: nada (já confirmado, sem mudança); confirmar (registra a versão do contrato); barrar
    (registra o que falta e devolve o card); devolver (a recusa já está registrada, mas a
    devolução não foi confirmada).

    Confirmar exige um gesto humano comprovado: o card nunca foi conferido, ou a última
    devolução foi confirmada pelo Linear (situação `devolvido`), então ele só está em Todo de
    novo porque alguém o moveu. Com a situação `barrado`, a saída de Todo não foi registrada:
    só vale como gesto novo se o histórico mostrar a saída e a reentrada depois da recusa;
    senão, mesmo que o texto tenha sido corrigido, só resta devolver.
    """
    aceite = extrair(card.get("description"))
    pendencias = conferir(aceite, card)
    atual = contrato(aceite)
    comentario, anterior = comentario_do_porteiro(card, autor_id)
    situacao = anterior["situacao"] if anterior else None
    if situacao == "barrado" and estados and saiu_e_voltou(card, comentario, estados):
        situacao = "devolvido"  # a devolução aconteceu e o card voltou; só faltou o registro
    ultimo = anterior["contrato"] if anterior else SEM_CONTRATO
    versao = int(anterior["versao"]) if anterior else 0
    base = {"aceite": aceite, "contrato": ultimo, "versao": versao, "pendencias": pendencias}
    if situacao == "barrado":
        return {**base, "acao": "devolver"}
    if pendencias:
        return {**base, "acao": "barrar"}
    if situacao == "confirmado":
        if ultimo == atual:
            return {**base, "acao": "nada"}
        mudou = [("aceite-alterado", "O aceite mudou depois de confirmado. Confira a nova versão e mova o card de novo para Todo.")]
        return {**base, "acao": "barrar", "pendencias": mudou}
    nova = versao if (ultimo == atual and versao) else versao + 1
    return {**base, "acao": "confirmar", "contrato": atual, "versao": nova}


def trocar_rodape(corpo: str, ctx: dict[str, Any], situacao: str) -> str:
    """O mesmo comentário com a última linha (o rodapé) refeita para a nova situação."""
    linhas = corpo.rstrip().splitlines()
    return "\n".join([*linhas[:-1], rodape(ctx, situacao)])


def renderizar_confirmado(aceite: dict[str, Any], ctx: dict[str, Any]) -> str:
    ids = ", ".join(c["id"] for c in aceite["criterios"])
    return "\n".join([
        TITULO, "",
        f"**Aceite confirmado.** {len(aceite['criterios'])} critério(s): {ids}. Contrato `{ctx['contrato'][:12]}`, versão {ctx['versao']}.", "",
        "O card está pronto para a implementação. Se o aceite mudar na descrição, o card volta para Backlog para uma nova confirmação.", "",
        "---", rodape(ctx, "confirmado")])


def renderizar_barrado(pendencias: list[tuple[str, str]], ctx: dict[str, Any]) -> str:
    modelo = f"https://github.com/{ctx['repo']}/blob/{ctx['sha']}/esteira/modelos/aceite.md"
    return "\n".join([
        TITULO, "",
        "**O card volta para Backlog: o aceite precisa de atenção.**", "",
        *[f"- {mensagem}" for _, mensagem in pendencias], "",
        f"O aceite fica na descrição do card, sob o título `Aceite`, no formato do [modelo do aceite]({modelo}). "
        "Depois de ajustar, mova o card de novo para Todo.", "",
        "---", rodape(ctx, "barrado")])
