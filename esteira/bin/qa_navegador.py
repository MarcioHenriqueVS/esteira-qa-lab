"""Navegador do agente QA (decisão 0015): executa, uma a uma, as ações que o agente pede.

Roda no contêiner do navegador, só na rede interna do preview (sem saída para fora, sem porta) e
sem chave nenhuma. Fala com o controlador por stdin/stdout: um pedido JSON por linha, uma resposta
JSON por linha. A primeira linha da saída diz se o preview está pronto e serve o SHA da candidata.

A senha dos usuários sintéticos só existe aqui: `entrar(usuario)` faz o login pela tela e nunca a
devolve. A página é dado: o que ela mostra vai ao agente como observação, nunca como instrução.
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import navegador as nv

MAX_PEDIDO = 16384  # bytes por linha de pedido, conferidos antes de decodificar o JSON
MAX_TEXTO_TELA = 8000
MAX_CAPTURA = 3_000_000
TEMPO_MS = 8000
TELAS = {"desktop": (1280, 800), "celular": (390, 844)}
_PROTOCOLO = sys.stdout  # só as respostas do protocolo saem por aqui; qualquer outro print vai para o stderr
PAPEIS = ("button", "link", "textbox", "checkbox", "radio", "combobox", "listbox", "option", "tab", "menuitem", "switch",
          "row", "cell", "heading", "dialog", "spinbutton", "searchbox")
TECLAS = ("Enter", "Tab", "Shift+Tab", "Escape", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Backspace", "Delete",
          "Home", "End", "PageDown", "PageUp", "Space")


def caminho_valido(caminho: Any) -> bool:
    """Só caminho relativo do próprio preview: começa com uma barra, sem esquema nem host."""
    return (isinstance(caminho, str) and 0 < len(caminho) <= 300 and caminho.startswith("/") and not caminho.startswith("//")
            and "\\" not in caminho and not re.search(r"[\x00-\x1f]", caminho))


def ler_pedido(linha: bytes) -> dict[str, Any] | None:
    """Pedido de uma linha, com o tamanho conferido antes do JSON; None se fora do formato."""
    if len(linha) > MAX_PEDIDO:
        return None
    try:
        pedido = json.loads(linha)
    except ValueError:
        return None
    return pedido if isinstance(pedido, dict) and isinstance(pedido.get("acao"), str) else None


EMAIL = re.compile(r"[^@\s]{1,100}@[^@\s]{1,100}")


def email_do_usuario(usuario: Any, perfis: dict[str, Any]) -> str | None:
    """A chave de um perfil vira o e-mail dele; um e-mail vale como está (em minúsculas). Outra coisa: None."""
    if isinstance(usuario, str) and usuario in perfis:
        return perfis[usuario]["email"]
    return usuario.strip().lower() if isinstance(usuario, str) and EMAIL.fullmatch(usuario.strip()) else None


def _texto(valor: Any, limite: int) -> str | None:
    return valor if isinstance(valor, str) and 0 < len(valor) <= limite else None


class Sessao:
    """Uma sessão de navegador: um contexto por vez (novo a cada `entrar` ou `sair`)."""

    def __init__(self, navegador: Any, cfg: dict[str, Any], senha: str, expect: Any):
        self.navegador, self.cfg, self.senha, self.expect = navegador, cfg, senha, expect
        self.contexto, self.pagina = None, None
        self.contexto_id, self.usuario, self.login_ok, self.tela = 0, None, False, "desktop"
        self.identidade: dict[str, Any] | None = None
        self.console: list[dict[str, str]] = []
        self.rede: list[dict[str, Any]] = []
        self._novo_contexto()

    def _novo_contexto(self) -> None:
        if self.contexto is not None:
            self.contexto.close()
        largura, altura = TELAS[self.tela]
        self.contexto = self.navegador.new_context(viewport={"width": largura, "height": altura}, service_workers="block")
        # Só a origem exata do preview; WebSocket fechado (o app não usa).
        self.contexto.route("**/*", lambda rota: rota.continue_() if urlparse(rota.request.url).netloc == "web" else rota.abort())
        self.contexto.route_web_socket("**", lambda ws: ws.close())
        self.pagina = self.contexto.new_page()
        self.pagina.set_default_timeout(TEMPO_MS)
        self.pagina.on("console", self._no_console)
        self.pagina.on("pageerror", lambda erro: self._anotar_console("erro-js", type(erro).__name__))
        self.pagina.on("response", self._na_resposta)
        self.pagina.on("requestfailed", lambda r: self._anotar_rede(r.method, r.url, "bloqueada-ou-falhou"))
        self.contexto_id += 1
        self.usuario, self.login_ok, self.identidade = None, False, None

    def _anotar_console(self, tipo: str, texto: str) -> None:
        if len(self.console) < 10:
            self.console.append({"tipo": tipo, "texto": texto[:200]})

    def _no_console(self, mensagem: Any) -> None:
        if mensagem.type in ("error", "warning"):
            self._anotar_console(mensagem.type, mensagem.text)

    def _anotar_rede(self, metodo: str, url: str, situacao: Any) -> None:
        if len(self.rede) < 10:
            alvo = urlparse(url)
            self.rede.append({"metodo": metodo, "caminho": (alvo.path if alvo.netloc == "web" else "(fora do preview)")[:200],
                              "situacao": situacao})

    def _na_resposta(self, resposta: Any) -> None:
        if resposta.status >= 400:
            self._anotar_rede(resposta.request.method, resposta.url, resposta.status)

    def _estado(self) -> dict[str, Any]:
        url = urlparse(self.pagina.url)
        try:
            titulo = self.pagina.title()[:200]
        except Exception:  # noqa: BLE001 - página em navegação
            titulo = ""
        estado = {"caminho": (url.path + (f"?{url.query}" if url.query else ""))[:300] if url.netloc == "web" else url.geturl()[:60],
                  "titulo": titulo, "contexto": self.contexto_id, "usuario": self.usuario, "login_ok": self.login_ok, "tela": self.tela,
                  "console": self.console, "rede": self.rede}
        self.console, self.rede = [], []
        return estado

    def _quem_entrou(self) -> dict[str, Any] | None:
        """O /api/me com o token que a própria tela guardou: usuário, perfil e empresa servidos pela API."""
        login = self.cfg["login"]
        try:
            dados = self.pagina.evaluate(
                """async ([chave, caminho]) => {
                    const token = sessionStorage.getItem(chave);
                    if (!token) return null;
                    const r = await fetch(caminho, {headers: {Authorization: "Bearer " + token}});
                    return r.ok ? await r.json() : null;
                }""", [login["chave_token"], login["caminho_me"]])
        except Exception:  # noqa: BLE001 - página fechada ou resposta fora do formato
            return None
        if not isinstance(dados, dict) or not isinstance(dados.get("usuario"), dict):
            return None
        usuario, empresa = dados["usuario"], dados.get("empresa") if isinstance(dados.get("empresa"), dict) else {}
        return {"usuario": {c: str(usuario.get(c, ""))[:120] for c in ("email", "nome", "perfil")},
                "empresa": {c: str(empresa.get(c, ""))[:120] for c in ("id", "nome")}}

    def _alvo_por_papel(self, papel: str, nome: str, indice: int) -> tuple[Any, str | None]:
        for exato in (True, False):
            local = self.pagina.get_by_role(papel, name=nome, exact=exato)
            total = local.count()
            if total:
                return (local.nth(indice), None) if indice < total else (None, f"so-ha-{total}")
        return None, "alvo-ausente"

    def _campo(self, rotulo: str) -> tuple[Any, str | None]:
        for exato in (True, False):
            local = self.pagina.get_by_label(rotulo, exact=exato)
            if local.count():
                return local.first, None
        return None, "alvo-ausente"

    def executar(self, pedido: dict[str, Any]) -> dict[str, Any]:
        acao = pedido["acao"]
        extra: dict[str, Any] = {}
        if acao == "abrir":
            if not caminho_valido(pedido.get("caminho")):
                return {"codigo": "recusado", "motivo": "só caminho relativo do preview, começando com /", **self._estado()}
            resposta = self.pagina.goto(nv.WEB + pedido["caminho"], wait_until="load")
            extra["status"] = resposta.status if resposta else None
            if extra["status"] is not None and extra["status"] >= 400:  # página de erro: não conta como navegação bem-sucedida
                return {"codigo": f"http-{extra['status']}", **extra, **self._estado()}
        elif acao == "entrar":
            email = email_do_usuario(pedido.get("usuario"), self.cfg["perfis"])
            if email is None:
                return {"codigo": "recusado", "motivo": "usuário deve ser a chave de um perfil ou um e-mail", **self._estado()}
            self._novo_contexto()
            self.usuario = email
            entrou = nv.entrar_email(self.pagina, self.cfg, email, self.senha, self.expect)
            self.identidade = self._quem_entrou() if entrou else None
            # Só vale o login confirmado pela API: o /api/me tem de devolver o e-mail pedido.
            self.login_ok = bool(self.identidade) and str((self.identidade.get("usuario") or {}).get("email", "")).lower() == email
            if not self.login_ok:
                # O formulário falho ainda tem a senha digitada (a estrutura acessível mostra o valor do campo):
                # a sessão inteira é descartada, e a página nova fica em branco.
                self._novo_contexto()
                self.usuario = email
                return {"codigo": "login-falhou", **self._estado()}
            extra["quem_entrou"] = self.identidade
        elif acao == "sair":
            self._novo_contexto()
        elif acao == "ver_tela":
            try:
                # A estrutura acessível mostra o valor dos campos, inclusive de senha: a da semente sai antes do corte.
                extra["tela_texto"] = sem_senha(self.pagina.locator("body").aria_snapshot(timeout=TEMPO_MS), self.senha)[:MAX_TEXTO_TELA]
            except Exception:  # noqa: BLE001 - página sem corpo ainda
                extra["tela_texto"] = ""
        elif acao == "clicar":
            papel, nome, indice = pedido.get("papel"), _texto(pedido.get("nome"), 200), pedido.get("indice", 0)
            if papel not in PAPEIS or nome is None or type(indice) is not int or not 0 <= indice < 50:
                return {"codigo": "recusado", "motivo": "papel, nome ou índice fora do formato", **self._estado()}
            alvo, problema = self._alvo_por_papel(papel, nome, indice)
            if problema:
                return {"codigo": problema, **self._estado()}
            alvo.click()
        elif acao in ("preencher", "selecionar"):
            rotulo = _texto(pedido.get("rotulo"), 200)
            valor = pedido.get("valor") if acao == "preencher" else pedido.get("opcao")
            if rotulo is None or not isinstance(valor, str) or len(valor) > 500:
                return {"codigo": "recusado", "motivo": "rótulo ou valor fora do formato", **self._estado()}
            campo, problema = self._campo(rotulo)
            if problema:
                return {"codigo": problema, **self._estado()}
            if acao == "preencher":
                campo.fill(valor)
            else:
                campo.select_option(label=valor)
        elif acao == "tecla":
            if pedido.get("tecla") not in TECLAS:
                return {"codigo": "recusado", "motivo": "tecla fora da lista", **self._estado()}
            self.pagina.keyboard.press(pedido["tecla"])
        elif acao == "rolar":
            self.pagina.mouse.wheel(0, 600 if pedido.get("direcao") != "cima" else -600)
        elif acao == "tela":
            if pedido.get("tamanho") not in TELAS:
                return {"codigo": "recusado", "motivo": "tamanho fora da lista", **self._estado()}
            self.tela = pedido["tamanho"]
            largura, altura = TELAS[self.tela]
            self.pagina.set_viewport_size({"width": largura, "height": altura})
        elif acao == "esperar":
            segundos = pedido.get("segundos", 1)
            self.pagina.wait_for_timeout(1000 * (segundos if type(segundos) is int and 1 <= segundos <= 5 else 1))
        elif acao == "capturar":
            # A comparação é feita aqui: a senha só chega à página pela ação de login.
            valores = self.pagina.locator("input, textarea").evaluate_all("campos => campos.map(c => c.value)")
            if self.senha and isinstance(valores, list) and self.senha in valores:
                return {"codigo": "recusado", "motivo": "a tela tem um campo com a senha da semente", **self._estado()}
            inteira = bool(pedido.get("pagina_inteira")) and self.pagina.evaluate("document.documentElement.scrollHeight") <= 8000
            senhas = [self.pagina.locator("input[type=password]")]  # campos de senha saem mascarados na captura
            png = self.pagina.screenshot(full_page=inteira, type="png", mask=senhas)
            if len(png) > MAX_CAPTURA:
                png = self.pagina.screenshot(full_page=False, type="png", mask=senhas)
            if len(png) > MAX_CAPTURA:
                return {"codigo": "captura-grande-demais", **self._estado()}
            extra["png"] = base64.b64encode(png).decode("ascii")
        else:
            return {"codigo": "recusado", "motivo": "ação desconhecida", **self._estado()}
        return {"codigo": "ok", **extra, **self._estado()}


def sem_senha(texto: str, senha: str) -> str:
    """Última barreira: a senha da semente nunca sai deste processo, em nenhuma resposta."""
    return texto.replace(senha, "[senha]") if senha and len(senha) >= 8 else texto


def _responder(dados: dict[str, Any], senha: str = "") -> None:
    _PROTOCOLO.write(sem_senha(json.dumps(dados, ensure_ascii=False), senha) + "\n")
    _PROTOCOLO.flush()


def main() -> int:
    from playwright.sync_api import expect, sync_playwright

    sys.stdout = sys.stderr
    sha, senha = os.environ.get("SHA", ""), os.environ.get("LAB_SENHA_SEED", "")
    cfg = json.loads(Path(os.environ["VERIFICADOR_CONFIG"]).read_text(encoding="utf-8"))
    if not nv.aguardar_prontidao(int(cfg["prazo_prontidao_segundos"])):
        _responder({"pronto": False, "erro": "preview-sem-prontidao"})
        return 0
    identidade = {"api": nv._sha(nv._json(f"{nv.API}/api/version")), "web": nv._sha(nv._json(f"{nv.WEB}/versao.json"))}
    if identidade != {"api": sha, "web": sha}:
        _responder({"pronto": False, "erro": "versao-servida-diferente", "identidade": identidade})
        return 0
    with sync_playwright() as p:
        # Sem o sandbox interno do Chromium (exige o perfil seccomp): o isolamento é o do contêiner, sem chave,
        # sem rede para fora e sem porta (decisão 0015, limites).
        navegador = p.chromium.launch(chromium_sandbox=bool(cfg.get("navegador_sandbox")))
        sessao = Sessao(navegador, cfg, senha, expect)
        _responder({"pronto": True, "identidade": identidade})
        while True:
            linha = sys.stdin.buffer.readline(MAX_PEDIDO + 1)
            if not linha:
                break
            if len(linha) > MAX_PEDIDO and not linha.endswith(b"\n"):
                while linha and not linha.endswith(b"\n"):  # descarta o resto da linha grande demais
                    linha = sys.stdin.buffer.readline(MAX_PEDIDO + 1)
                _responder({"codigo": "recusado", "motivo": "pedido grande demais"})
                continue
            pedido = ler_pedido(linha.rstrip(b"\n"))
            if pedido is None:
                _responder({"codigo": "recusado", "motivo": "pedido fora do formato"})
                continue
            if pedido["acao"] == "fim":
                break
            try:
                _responder(sessao.executar(pedido), senha)
            except Exception as erro:  # noqa: BLE001 - tempo esgotado, alvo instável, página fechada: o agente decide
                codigo = "tempo" if nv._esgotou(erro) else "erro"
                try:
                    estado = sessao._estado()
                except Exception:  # noqa: BLE001
                    estado = {}
                _responder({"codigo": codigo, "erro_tipo": type(erro).__name__, **estado}, senha)
        navegador.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
