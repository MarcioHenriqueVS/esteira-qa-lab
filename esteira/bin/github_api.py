"""Cliente mínimo da API do GitHub para os workflows confiáveis da esteira (decisão 0009).

Só biblioteca padrão. O token vem da variável GH_TOKEN e nunca é impresso. Artefatos são
lidos em memória, com limite de tamanho, e só os arquivos esperados: nada é extraído em disco.
"""

from __future__ import annotations

import io
import json
import os
import urllib.error
import urllib.request
import zipfile
from typing import Any

API = "https://api.github.com"
MAX_ARTEFATO = 2 * 1024 * 1024  # bytes do zip
MAX_ARQUIVO = 1024 * 1024  # bytes de cada arquivo lido de um artefato


class ErroGitHub(Exception):
    """Falha de transporte ou resposta inesperada. A mensagem é pública."""


def token_do_ambiente() -> str:
    valor = os.environ.get("GH_TOKEN", "").strip()
    if not valor:
        raise ErroGitHub("variável GH_TOKEN ausente")
    return valor


def _cabecalhos(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "esteira-qa-lab"}


def chamar(token: str, caminho: str, corpo: dict[str, Any] | None = None, metodo: str | None = None) -> Any:
    """GET (ou POST, com corpo; ou o método pedido) num caminho da API; devolve o JSON."""
    dados = json.dumps(corpo).encode() if corpo is not None else None
    pedido = urllib.request.Request(f"{API}/{caminho.lstrip('/')}", data=dados, headers=_cabecalhos(token),
                                    method=metodo or ("POST" if corpo is not None else "GET"))
    try:
        with urllib.request.urlopen(pedido, timeout=30) as resposta:
            return json.loads(resposta.read() or b"null")
    except urllib.error.HTTPError as erro:
        raise ErroGitHub(f"a API do GitHub respondeu {erro.code}") from None
    except (urllib.error.URLError, TimeoutError, ValueError) as erro:
        raise ErroGitHub(f"sem resposta válida da API do GitHub ({type(erro).__name__})") from None


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # o destino é buscado à parte, sem o token
        return None


def ler_do_artefato(token: str, repo: str, artefato: dict[str, Any], arquivo: str) -> bytes | None:
    """Conteúdo de um arquivo do artefato, ou None se o artefato ou o arquivo não servem (tamanho, ausência)."""
    return (ler_membros_do_artefato(token, repo, artefato, [arquivo]) or {}).get(arquivo)


def ler_membros_do_artefato(token: str, repo: str, artefato: dict[str, Any], nomes: list[str], max_zip: int = MAX_ARTEFATO,
                            max_arquivo: int = MAX_ARQUIVO) -> dict[str, bytes] | None:
    """Os arquivos pedidos de um artefato, lidos em memória com limites (nada é extraído em disco).

    Devolve só os que existem uma vez e cabem no limite; None se o artefato não serve."""
    if artefato.get("expired") or not isinstance(artefato.get("size_in_bytes"), int) or artefato["size_in_bytes"] > max_zip:
        return None
    pedido = urllib.request.Request(f"{API}/repos/{repo}/actions/artifacts/{int(artefato['id'])}/zip", headers=_cabecalhos(token))
    try:
        urllib.request.build_opener(_SemRedirecionar).open(pedido, timeout=30)
        return None  # sem redirecionamento não há de onde baixar
    except urllib.error.HTTPError as erro:
        destino = erro.headers.get("Location") if erro.code in (301, 302, 303, 307) else None
    except (urllib.error.URLError, TimeoutError):
        return None
    if not destino or not destino.startswith("https://"):
        return None
    lidos: dict[str, bytes] = {}
    try:
        with urllib.request.urlopen(urllib.request.Request(destino, headers={"User-Agent": "esteira-qa-lab"}), timeout=60) as resposta:
            bruto = resposta.read(max_zip + 1)
        if len(bruto) > max_zip:
            return None
        with zipfile.ZipFile(io.BytesIO(bruto)) as pacote:
            for nome in nomes:
                membros = [m for m in pacote.infolist() if m.filename == nome]
                if len(membros) != 1 or membros[0].file_size > max_arquivo:
                    continue
                with pacote.open(membros[0]) as conteudo:
                    dados = conteudo.read(max_arquivo + 1)
                if len(dados) <= max_arquivo:
                    lidos[nome] = dados
    except (urllib.error.URLError, TimeoutError, zipfile.BadZipFile, OSError):
        return None
    return lidos
