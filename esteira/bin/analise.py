"""Peças determinísticas do analista do card (decisão 0006): revisão do card, escolha do
próximo card, pacote de contexto, conferência da saída do agente e comentário publicado.

Nada aqui chama rede nem modelo. O agente propõe; estas funções decidem o que é aceito.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

MARCA = "esteira:analise-tecnica"
TITULO = "## Análise técnica (esteira)"
MAX_TEXTO = 600
MAX_ITENS = 12
MAX_CRITERIOS = 15
TIPOS = ("feature", "defeito", "melhoria", "tarefa")
NIVEIS = ("baixo", "medio", "alto")
TAMANHOS = ("P", "M", "G")
_ID_CRITERIO = re.compile(r"^C[0-9]{1,2}$")
_ID_FONTE = re.compile(r"^F[0-9]{1,3}$")
_ID_CARD = re.compile(r"^LAB-[0-9]{1,6}$")
_SEGREDOS = re.compile(r"sk-ant-|lin_api_|sk-proj-|ghp_|github_pat_|gho_|xox[bap]-")


# --- revisão e escolha do card -------------------------------------------------------

def rotulos(card: dict[str, Any]) -> list[str]:
    return sorted(n["name"] for n in ((card.get("labels") or {}).get("nodes") or []) if isinstance(n, dict))


def revisao(card: dict[str, Any]) -> str:
    """Hash dos campos do card que mudam a análise. Comentários e estado não entram."""
    base = {"titulo": card.get("title") or "", "descricao": card.get("description") or "",
            "prioridade": card.get("priority") or 0, "rotulos": rotulos(card)}
    return hashlib.sha256(json.dumps(base, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def marcador(card_uuid: str) -> str:
    return f"{MARCA} · card {card_uuid}"


def rodape_do_comentario(corpo: str, card_uuid: str) -> tuple[str, str, str] | None:
    """(revisão, execução, tentativa) da ÚLTIMA linha do comentário, que tem de estar no formato completo do rodapé."""
    linhas = [linha.strip().strip("`") for linha in (corpo or "").splitlines() if linha.strip()]
    achado = re.fullmatch(
        re.escape(marcador(card_uuid)) + r" · revisão ([0-9a-f]{12}) · execução ([0-9]+)/([0-9]+) · .+", linhas[-1]) if linhas else None
    return (achado.group(1), achado.group(2), achado.group(3)) if achado else None


def revisao_no_comentario(corpo: str, card_uuid: str) -> str | None:
    rodape_lido = rodape_do_comentario(corpo, card_uuid)
    return rodape_lido[0] if rodape_lido else None


def comentario_da_esteira(card: dict[str, Any], autor_id: str) -> tuple[dict[str, Any] | None, str | None]:
    """O comentário único da esteira no card (o mais antigo do publicador com o marcador) e a revisão dele."""
    achados = [(c, revisao_no_comentario(c.get("body") or "", card["id"]))
               for c in ((card.get("comments") or {}).get("nodes") or [])
               if (c.get("user") or {}).get("id") == autor_id]
    validos = sorted((par for par in achados if par[1]), key=lambda par: par[0].get("createdAt") or "")
    return validos[0] if validos else (None, None)


def estado_do_card(card: dict[str, Any]) -> str:
    return (card.get("state") or {}).get("type") or ""


def precisa_de_analise(card: dict[str, Any], autor_id: str) -> bool:
    _, publicada = comentario_da_esteira(card, autor_id)
    return publicada != revisao(card)[:12]


def escolher(cards: list[dict[str, Any]], estados: list[str], autor_id: str) -> dict[str, Any] | None:
    """O card elegível mais antigo sem análise da revisão atual."""
    pendentes = [c for c in cards if estado_do_card(c) in estados and precisa_de_analise(c, autor_id)]
    return min(pendentes, key=lambda c: (c.get("createdAt") or "", c.get("identifier") or "")) if pendentes else None


# --- pacote de contexto --------------------------------------------------------------

def _casa(caminho: str, padrao: str) -> bool:
    if "**/" in padrao:
        prefixo, sufixo = padrao.split("**/", 1)
        return caminho.startswith(prefixo) and fnmatch.fnmatch(caminho.rsplit("/", 1)[-1], sufixo)
    return fnmatch.fnmatch(caminho, padrao) and caminho.count("/") == padrao.count("/")


def selecionar_fontes(arquivos: list[str], padroes: list[str]) -> list[str]:
    return sorted(a for a in arquivos if any(_casa(a, p) for p in padroes))


def montar_pacote(raiz: Path, arquivos: list[str], config: dict[str, Any], card: dict[str, Any],
                  outros: list[dict[str, str]]) -> tuple[str, dict[str, str], list[str]]:
    """Mensagem do usuário, mapa ID → caminho das fontes e avisos de corte."""
    limites = config["contexto"]
    avisos: list[str] = []
    fontes: dict[str, str] = {}
    blocos: list[str] = []
    total = 0
    for caminho in selecionar_fontes(arquivos, limites["com_conteudo"]):
        bruto = (raiz / caminho).read_bytes()
        if len(bruto) > limites["max_bytes_por_arquivo"] or total + len(bruto) > limites["max_bytes_total"]:
            avisos.append(f"fonte fora do pacote por tamanho: {caminho}")
            continue
        total += len(bruto)
        ident = f"F{len(fontes) + 1}"
        fontes[ident] = caminho
        conteudo = bruto.decode("utf-8", errors="replace")
        blocos.append(f'<fonte id="{ident}" caminho="{caminho}">\n{conteudo}\n</fonte>')
    descricao = card.get("description") or ""
    if len(descricao) > limites["max_caracteres_card"]:
        descricao = descricao[: limites["max_caracteres_card"]]
        avisos.append("descrição do card cortada no limite do pacote")
    dados_card = {
        "identificador": card.get("identifier"), "titulo": card.get("title"), "descricao": descricao,
        "prioridade": card.get("priorityLabel") or "", "rotulos": rotulos(card),
        "estado": (card.get("state") or {}).get("name") or "",
    }
    mensagem = "\n\n".join([
        "Analise o card abaixo e devolva o objeto do schema.",
        "<card>\n" + json.dumps(dados_card, ensure_ascii=False, indent=1) + "\n</card>",
        "<outros_cards>\n" + json.dumps(outros, ensure_ascii=False, indent=1) + "\n</outros_cards>",
        "<arquivos>\n" + "\n".join(arquivos) + "\n</arquivos>",
        "<fontes>\n" + "\n\n".join(blocos) + "\n</fontes>",
    ])
    return mensagem, fontes, avisos


# --- conferência da saída do agente --------------------------------------------------

def tem_segredo(texto: str, proprio: str | None = None) -> bool:
    return bool(_SEGREDOS.search(texto)) or bool(proprio and len(proprio) >= 8 and proprio in texto)


def _texto(valor: Any, onde: str, erros: list[str]) -> None:
    if not isinstance(valor, str) or not valor.strip():
        erros.append(f"{onde}: texto obrigatório")
    elif len(valor) > MAX_TEXTO:
        erros.append(f"{onde}: texto acima de {MAX_TEXTO} caracteres")


def _lista(valor: Any, onde: str, erros: list[str], maximo: int = MAX_ITENS) -> list[Any]:
    if not isinstance(valor, list):
        erros.append(f"{onde}: lista obrigatória")
        return []
    if len(valor) > maximo:
        erros.append(f"{onde}: mais de {maximo} itens")
    return valor


def validar(analise: Any, arquivos: set[str], fontes: dict[str, str], outros_cards: set[str]) -> list[str]:
    """Erros que impedem a publicação. Lista vazia: a análise pode ser publicada."""
    erros: list[str] = []
    if not isinstance(analise, dict):
        return ["análise não é um objeto"]
    if tem_segredo(json.dumps(analise, ensure_ascii=False)):  # antes de qualquer outra mensagem
        return ["a análise contém texto com formato de segredo"]
    esperados = {"resumo", "tipo", "onde_mexe", "duplicados", "regras", "riscos", "tamanho", "perguntas", "aceite", "limitacoes"}
    if set(analise) != esperados:
        return ["campos fora do esperado"]
    _texto(analise["resumo"], "resumo", erros)
    if analise["tipo"] not in TIPOS:
        erros.append("tipo: fora da lista")

    pastas = {str(Path(a).parent) for a in arquivos} | {"."}
    for i, item in enumerate(_lista(analise["onde_mexe"], "onde_mexe", erros)):
        onde = f"onde_mexe[{i}]"
        if not isinstance(item, dict) or set(item) != {"caminho", "novo", "motivo"}:
            erros.append(f"{onde}: formato inválido")
            continue
        _texto(item["motivo"], f"{onde}.motivo", erros)
        caminho = item["caminho"]
        if not isinstance(caminho, str) or not isinstance(item["novo"], bool):
            erros.append(f"{onde}: formato inválido")
        elif caminho.startswith("/") or ".." in Path(caminho).parts:
            erros.append(f"{onde}.caminho: fora do repositório")
        elif item["novo"] and (caminho in arquivos or str(Path(caminho).parent) not in pastas):
            erros.append(f"{onde}.caminho: arquivo novo precisa ser inédito e ficar numa pasta que existe")
        elif not item["novo"] and caminho not in arquivos:
            erros.append(f"{onde}.caminho: arquivo não existe no repositório")

    for i, item in enumerate(_lista(analise["duplicados"], "duplicados", erros)):
        onde = f"duplicados[{i}]"
        if not isinstance(item, dict) or set(item) != {"card", "motivo"}:
            erros.append(f"{onde}: formato inválido")
            continue
        _texto(item["motivo"], f"{onde}.motivo", erros)
        if item["card"] not in outros_cards:
            erros.append(f"{onde}.card: não está na lista de cards recebida")

    def fonte_valida(valor: Any, aceita_hipotese: bool) -> bool:
        return valor == "card" or (aceita_hipotese and valor == "hipotese") or (isinstance(valor, str) and valor in fontes)

    for i, item in enumerate(_lista(analise["regras"], "regras", erros)):
        onde = f"regras[{i}]"
        if not isinstance(item, dict) or set(item) != {"regra", "fonte"}:
            erros.append(f"{onde}: formato inválido")
            continue
        _texto(item["regra"], f"{onde}.regra", erros)
        if not fonte_valida(item["fonte"], aceita_hipotese=False):
            erros.append(f"{onde}.fonte: precisa ser o ID de uma fonte recebida ou card")

    for i, item in enumerate(_lista(analise["riscos"], "riscos", erros)):
        onde = f"riscos[{i}]"
        if not isinstance(item, dict) or set(item) != {"risco", "nivel", "fonte"}:
            erros.append(f"{onde}: formato inválido")
            continue
        _texto(item["risco"], f"{onde}.risco", erros)
        if item["nivel"] not in NIVEIS:
            erros.append(f"{onde}.nivel: fora da lista")
        if not fonte_valida(item["fonte"], aceita_hipotese=True):
            erros.append(f"{onde}.fonte: precisa ser o ID de uma fonte recebida, card ou hipotese")

    tamanho = analise["tamanho"]
    if not isinstance(tamanho, dict) or set(tamanho) != {"estimativa", "justificativa"} or tamanho["estimativa"] not in TAMANHOS:
        erros.append("tamanho: formato inválido")
    else:
        _texto(tamanho["justificativa"], "tamanho.justificativa", erros)

    for campo in ("perguntas", "limitacoes"):
        for i, item in enumerate(_lista(analise[campo], campo, erros)):
            _texto(item, f"{campo}[{i}]", erros)

    aceite = analise["aceite"]
    if not isinstance(aceite, dict) or set(aceite) != {"criterios", "fora_do_escopo", "reproducao"}:
        erros.append("aceite: formato inválido")
    else:
        vistos: set[str] = set()
        criterios = _lista(aceite["criterios"], "aceite.criterios", erros, MAX_CRITERIOS)
        if not criterios:
            erros.append("aceite.criterios: pelo menos um critério")
        for i, item in enumerate(criterios):
            onde = f"aceite.criterios[{i}]"
            if not isinstance(item, dict) or set(item) != {"id", "dado", "acao", "esperado"}:
                erros.append(f"{onde}: formato inválido")
                continue
            if not isinstance(item["id"], str) or not _ID_CRITERIO.match(item["id"]) or item["id"] in vistos:
                erros.append(f"{onde}.id: precisa ser C<número>, sem repetir")
            vistos.add(str(item["id"]))
            for parte in ("dado", "acao", "esperado"):
                _texto(item[parte], f"{onde}.{parte}", erros)
        for campo in ("fora_do_escopo", "reproducao"):
            for i, item in enumerate(_lista(aceite[campo], f"aceite.{campo}", erros)):
                _texto(item, f"aceite.{campo}[{i}]", erros)

    return erros


# --- comentário publicado -------------------------------------------------------------

def limpar(texto: str) -> str:
    """Texto do agente como texto simples: toda sintaxe de markdown escapada, sem HTML, menção ou URL clicável."""
    plano = " ".join(str(texto).split())
    plano = plano.replace("<", "‹").replace(">", "›").replace("`", "'").replace("@", "@​")
    plano = re.sub(r"(?i)\b(https?)://", r"\1[:]//", plano)
    plano = re.sub(r"(?i)\b(www)\.", r"\1[.]", plano)
    return re.sub(r"([\\\[\]()*_#|!~])", r"\\\1", plano)


def _link(caminho: str, ctx: dict[str, Any]) -> str:
    """Link gerado pelo bot, só para caminho já validado."""
    rotulo = caminho.replace("`", "'")
    return f"[`{rotulo}`](https://github.com/{ctx['repo']}/blob/{ctx['sha']}/{quote(caminho)})"


def _fonte(valor: str, fontes: dict[str, str], ctx: dict[str, Any]) -> str:
    if valor == "card":
        return "fonte: o card"
    if valor == "hipotese":
        return "hipótese, sem fonte"
    return "fonte: " + _link(fontes[valor], ctx)


def renderizar(analise: dict[str, Any], fontes: dict[str, str], ctx: dict[str, Any]) -> str:
    """Comentário em markdown, montado só a partir de campos validados."""
    linhas = [TITULO, "", "_Proposta do analista do card para a versão atual do card. Quem decide é o humano: revise, corrija e confirme o aceite._", ""]
    if not ctx.get("prioridade"):
        linhas += ["> O card está sem prioridade. Defina a prioridade no card.", ""]
    linhas += [f"**Resumo:** {limpar(analise['resumo'])}", "",
               f"**Tipo:** {analise['tipo']} · **Tamanho:** {analise['tamanho']['estimativa']} ({limpar(analise['tamanho']['justificativa'])})", ""]

    def secao(titulo: str, itens: list[str]) -> None:
        if itens:
            linhas.extend([f"### {titulo}", *[f"- {i}" for i in itens], ""])

    secao("Onde mexe", [
        (f"{limpar(i['caminho'])} (arquivo novo)" if i["novo"] else _link(i["caminho"], ctx)) + f": {limpar(i['motivo'])}"
        for i in analise["onde_mexe"]])
    secao("Possíveis duplicados", [f"{i['card']}: {limpar(i['motivo'])}" for i in analise["duplicados"]])
    secao("Regras e requisitos implícitos", [f"{limpar(i['regra'])} ({_fonte(i['fonte'], fontes, ctx)})" for i in analise["regras"]])
    secao("Riscos", [f"**{i['nivel']}** · {limpar(i['risco'])} ({_fonte(i['fonte'], fontes, ctx)})" for i in analise["riscos"]])
    secao("Perguntas", [limpar(p) for p in analise["perguntas"]])

    secao("O que não foi possível verificar", [limpar(p) for p in analise["limitacoes"]])

    # O rascunho sai na mesma gramática do modelo do aceite, pronto para ir para a descrição do card.
    aceite = analise["aceite"]
    linhas += ["### Rascunho do aceite", "",
               "_Para confirmar: copie o bloco abaixo, do título Aceite até a linha horizontal, para a descrição do card; "
               "ajuste o que for preciso e mova o card para Todo._", "",
               "## Aceite", "", "| ID | Dado | Ação | Esperado |", "|---|---|---|---|"]
    linhas += [f"| {c['id']} | {limpar(c['dado'])} | {limpar(c['acao'])} | {limpar(c['esperado'])} |" for c in aceite["criterios"]]
    linhas.append("")
    secao("Fora do escopo", [limpar(p) for p in aceite["fora_do_escopo"]])
    secao("Passos de reprodução", [limpar(p) for p in aceite["reproducao"]])

    linhas += ["---", "Reaja a este comentário com 👍 se a análise foi útil ou 👎 se não foi.", "", rodape(ctx)]
    return "\n".join(linhas)


def rodape(ctx: dict[str, Any]) -> str:
    """Última linha do comentário: identifica o comentário único e a revisão do card a que ele se refere."""
    return (f"`{marcador(ctx['card_uuid'])} · revisão {ctx['revisao'][:12]} · execução {ctx['execucao']}/{ctx['tentativa']} · "
            f"config {ctx['config_versao']} · modelo {ctx['modelo']} · código {ctx['sha'][:7]}`")


FALHAS = {
    "modelo": "o modelo não devolveu uma análise",
    "conferencia": "a análise proposta foi recusada na conferência (formato, fontes citadas ou caminhos)",
}


def renderizar_falha(codigo: str, ctx: dict[str, Any]) -> str:
    """Comentário que registra a tentativa sem sucesso, para a mesma revisão não ser analisada de novo sozinha."""
    return "\n".join([
        TITULO, "",
        f"Não foi possível analisar esta versão do card: {FALHAS.get(codigo, 'falha na análise')}.", "",
        "Para tentar de novo, altere o card ou peça uma nova análise dele (disparo manual do `analista-card`). "
        f"Detalhes na [execução](https://github.com/{ctx['repo']}/actions/runs/{ctx['execucao']}).", "",
        "---", rodape(ctx)])


# --- eventos do observatório (contrato v1) ---------------------------------------------

def evento(ident: str, card: dict[str, Any], tipo: str, nome: str, acao: str, resultado: str, inicio: str, fim: str,
           *, motivo: str | None = None, aguarda: dict[str, str] | None = None, evidencias: list[dict[str, str]] | None = None,
           ref: dict[str, str] | None = None, modo: str | None = None, custo: dict[str, Any] | None = None) -> dict[str, Any]:
    participante = {"tipo": tipo, "nome": nome}
    if modo:
        participante["modo"] = modo
    saida: dict[str, Any] = {
        "versao": 1, "id": ident, "origem": "esteira",
        "tarefa": {"id": card["identifier"], "titulo": card["title"], "tipo": "card", "url": card["url"]},
        "fase": "card", "participante": participante, "acao": acao, "resultado": resultado,
        "inicio": inicio, "fim": fim, "motivo": motivo, "evidencias": evidencias or [], "simulacao": False,
        "ref": {"card_uuid": card["id"], **(ref or {})},
    }
    if aguarda:
        saida["aguarda"] = aguarda
    if custo:
        saida["custo"] = custo
    return saida
