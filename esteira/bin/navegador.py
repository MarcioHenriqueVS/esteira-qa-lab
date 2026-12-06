"""Executa o roteiro do verificador no preview da candidata (decisão 0012).

Roda no contêiner do navegador, numa rede Docker interna, sem saída para fora e sem chave
nenhuma. Só fala com o preview: `http://web` (front, que encaminha /api) e `http://api:8000`
(versão e saúde). O roteiro já veio conferido do job confiável e é conferido de novo aqui.

Grava em /saida/resultado.json só códigos, identificadores e medidas: nenhum texto da página,
do card ou do roteiro. Sai sempre com código 0; o problema fica registrado no resultado.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import roteiro as rt

WEB = "http://web"
API = "http://api:8000"
TEMPO_MS = 5000
TEMPO_LOGIN_MS = 20000  # o primeiro login paga o arranque da API e o custo do hash da senha
CODIGOS = ("ok", "falhou", "alvo-ausente", "tempo", "erro", "nao-executado")


def _json(url: str) -> dict[str, Any] | None:
    try:
        with urllib.request.urlopen(url, timeout=5) as resposta:
            dados = json.loads(resposta.read(65536))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    return dados if isinstance(dados, dict) else None


def aguardar_prontidao(prazo: int) -> bool:
    fim = time.monotonic() + prazo
    while time.monotonic() < fim:
        try:
            with urllib.request.urlopen(f"{API}/api/health", timeout=5) as saude, urllib.request.urlopen(f"{WEB}/", timeout=5) as web:
                if saude.status == 200 and web.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(2)
    return False


def _sha(dados: dict[str, Any] | None) -> str | None:
    sha = (dados or {}).get("sha")
    return sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha) else None


def _localizar(pagina: Any, alvo: dict[str, Any]) -> Any:
    if "papel" in alvo:
        local = pagina.get_by_role(alvo["papel"], name=alvo["nome"], exact=True)
    elif "texto" in alvo:
        local = pagina.get_by_text(alvo["texto"], exact=True)
    elif "rotulo" in alvo:
        local = pagina.get_by_label(alvo["rotulo"], exact=True)
    else:
        local = pagina.get_by_test_id(alvo["id_de_teste"])
    return local.nth(alvo.get("ordem", 0))


def _medir(local: Any) -> dict[str, float]:
    medidas = local.evaluate("""el => {
        const r = el.getBoundingClientRect(), s = getComputedStyle(el);
        return {x: r.x, y: r.y, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight,
                sw: el.scrollWidth, cw: el.clientWidth, sh: el.scrollHeight, ch: el.clientHeight,
                oculto: s.visibility === 'hidden' || s.display === 'none' || s.opacity === '0' ? 1 : 0};
    }""")
    return {chave: round(float(valor), 1) for chave, valor in medidas.items()}


def regras_que_falham(medidas: dict[str, float], regras: list[str]) -> list[str]:
    falhas = []
    if "visivel" in regras and (medidas["w"] <= 0 or medidas["h"] <= 0 or medidas["oculto"]):
        falhas.append("visivel")
    if "na_tela" in regras and (medidas["x"] < -0.5 or medidas["x"] + medidas["w"] > medidas["vw"] + 0.5):
        falhas.append("na_tela")
    if "sem_corte" in regras and (medidas["sw"] > medidas["cw"] + 1 or medidas["sh"] > medidas["ch"] + 1):
        falhas.append("sem_corte")
    return falhas


def sobreposicao(a: dict[str, float], b: dict[str, float]) -> float:
    largura = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    altura = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    return round(max(0.0, largura) * max(0.0, altura), 1)


def _esgotou(erro: Exception) -> bool:
    """Tempo esgotado do Playwright: a única falha que diz algo sobre a página. O resto é do executor."""
    return type(erro).__name__ == "TimeoutError"


def _presente(local: Any) -> bool:
    try:
        local.wait_for(state="attached", timeout=TEMPO_MS)
        return True
    except Exception as erro:  # noqa: BLE001
        if _esgotou(erro):
            return False
        raise


def executar_passo(pagina: Any, passo: dict[str, Any], expect: Any) -> tuple[str, dict[str, Any] | None]:
    """Executa um passo e devolve (código, medidas). Ação que falha interrompe o cenário; asserção não."""
    acao = passo["acao"]
    if acao == "abrir":
        resposta = pagina.goto(WEB + passo["caminho"], wait_until="load")
        # Página de erro não é a página pedida: a ação falha e o cenário para.
        return ("ok" if resposta is not None and resposta.status < 400 else "erro"), None
    if acao == "tecla":
        pagina.keyboard.press(passo["tecla"])
        return "ok", None
    if acao == "esperar_caminho":
        fim = time.monotonic() + TEMPO_MS / 1000
        while time.monotonic() < fim:
            atual = urlparse(pagina.url)
            if (atual.path + (f"?{atual.query}" if atual.query else "")) == passo["caminho"]:
                return "ok", None
            time.sleep(0.2)
        return "falhou", None
    if acao == "sem_sobreposicao":
        locais = [_localizar(pagina, a) for a in passo["alvos"]]
        if not all(_presente(local) for local in locais):
            return "alvo-ausente", None
        area = sobreposicao(*(_medir(local) for local in locais))
        return ("ok" if area <= 1 else "falhou"), {"area": area}
    local = _localizar(pagina, passo["alvo"])
    if acao == "esperar_ausente":
        try:
            local.wait_for(state="hidden", timeout=TEMPO_MS)
            return "ok", None
        except Exception as erro:  # noqa: BLE001 - só o tempo esgotado prova que o alvo continuou lá
            if _esgotou(erro):
                return "falhou", None
            raise
    if not _presente(local):
        return "alvo-ausente", None
    if acao == "clicar":
        local.click(timeout=TEMPO_MS)
        return "ok", None
    if acao == "preencher":
        local.fill(passo["valor"], timeout=TEMPO_MS)
        return "ok", None
    if acao == "esperar_visivel":
        try:
            local.wait_for(state="visible", timeout=TEMPO_MS)
            return "ok", None
        except Exception as erro:  # noqa: BLE001 - está na página e o tempo esgotou sem ficar visível
            if _esgotou(erro):
                return "falhou", None
            raise
    if acao == "esperar_texto":
        try:
            if passo["modo"] == "igual":
                expect(local).to_have_text(passo["texto"], timeout=TEMPO_MS)
            else:
                expect(local).to_contain_text(passo["texto"], timeout=TEMPO_MS)
            return "ok", None
        except AssertionError:
            return "falhou", None
    if acao == "geometria":
        medidas = _medir(local)
        falhas = regras_que_falham(medidas, passo["regras"])
        return ("falhou" if falhas else "ok"), {**medidas, "regras_que_falham": falhas}
    return "erro", None


def entrar(pagina: Any, cfg: dict[str, Any], perfil: str, senha: str, expect: Any) -> bool:
    """Login pela tela, com o usuário semeado do perfil. A senha nunca sai deste processo."""
    return entrar_email(pagina, cfg, cfg["perfis"][perfil]["email"], senha, expect)


def entrar_email(pagina: Any, cfg: dict[str, Any], email: str, senha: str, expect: Any) -> bool:
    """Login pela tela com o e-mail dado e a senha da semente. A senha nunca sai deste processo."""
    login = cfg["login"]
    try:
        resposta = pagina.goto(WEB + "/", wait_until="load")
        if resposta is None or resposta.status >= 400:
            return False
        pagina.get_by_label(login["rotulo_email"], exact=True).fill(email, timeout=TEMPO_MS)
        pagina.get_by_label(login["rotulo_senha"], exact=True).fill(senha, timeout=TEMPO_MS)
        # O login só vale com a resposta da autenticação em sucesso e a tela de login fechada.
        with pagina.expect_response(lambda r: r.request.method == "POST" and urlparse(r.url).path == login["caminho_api"],
                                    timeout=TEMPO_LOGIN_MS) as autenticacao:
            pagina.get_by_role("button", name=login["botao"], exact=True).click(timeout=TEMPO_MS)
        if autenticacao.value.status >= 400:
            return False
        expect(pagina.get_by_label(login["rotulo_email"], exact=True)).to_be_hidden(timeout=TEMPO_LOGIN_MS)
        return True
    except Exception:  # noqa: BLE001 - qualquer falha no login interrompe o cenário
        return False


def executar(roteiro: dict[str, Any], cfg: dict[str, Any], senha: str) -> list[dict[str, Any]]:
    from playwright.sync_api import expect, sync_playwright

    cenarios = []
    with sync_playwright() as p:
        # Sem o sandbox interno do Chromium (exige o perfil seccomp do Playwright), o isolamento é o do
        # contêiner: usuário comum, sem capabilities, raiz só de leitura, rede interna sem gateway e
        # nenhum segredo. Por isso a agenda do verificador não roda sem ele (decisão 0012).
        navegador = p.chromium.launch(chromium_sandbox=bool(cfg.get("navegador_sandbox")))
        try:
            for cenario in roteiro["cenarios"]:
                largura, altura = rt.TELAS[cenario["tela"]]
                contexto = navegador.new_context(viewport={"width": largura, "height": altura}, service_workers="block")
                # Só o preview: qualquer outro destino é abortado, venha de onde vier a navegação.
                contexto.route("**/*", lambda rota: rota.continue_() if urlparse(rota.request.url).netloc == "web" else rota.abort())
                pagina = contexto.new_page()
                pagina.set_default_timeout(TEMPO_MS)
                resultado = {"id": cenario["id"], "codigo": "ok", "passos": []}
                interrompido = False
                if cenario.get("perfil") and not entrar(pagina, cfg, cenario["perfil"], senha, expect):
                    resultado["codigo"], interrompido = "login-falhou", True
                for passo in cenario["passos"]:
                    if interrompido:
                        resultado["passos"].append({"id": passo["id"], "codigo": "nao-executado"})
                        continue
                    try:
                        codigo, medidas = executar_passo(pagina, passo, expect)
                    except Exception as erro:  # noqa: BLE001 - tempo esgotado numa ação, página fechada, erro do navegador
                        codigo, medidas = ("tempo" if _esgotou(erro) else "erro"), None
                    item: dict[str, Any] = {"id": passo["id"], "codigo": codigo}
                    if medidas is not None:
                        item["medidas"] = medidas
                    resultado["passos"].append(item)
                    if codigo != "ok" and not rt.eh_assercao(passo):
                        interrompido = True
                        resultado["codigo"] = "interrompido"
                contexto.close()
                cenarios.append(resultado)
        finally:
            navegador.close()
    return cenarios


def main() -> int:
    sha, senha = os.environ.get("SHA", ""), os.environ.get("LAB_SENHA_SEED", "")
    cfg = json.loads(Path(os.environ["VERIFICADOR_CONFIG"]).read_text(encoding="utf-8"))
    saida: dict[str, Any] = {"formato": rt.FORMATO, "sha": sha, "run_id": os.environ.get("RUN_ID", ""),
                             "run_attempt": os.environ.get("RUN_ATTEMPT", ""), "roteiro": None, "pronto": False,
                             "identidade": {"api": None, "web": None}, "cenarios": [], "erro": None}
    try:
        roteiro = json.loads(Path("/roteiro/roteiro.json").read_text(encoding="utf-8"))
        saida["roteiro"] = rt.impressao(roteiro)
        citados = [c.get("criterio") for c in roteiro.get("cenarios", []) if isinstance(c, dict)]
        citados += [i.get("criterio") for i in roteiro.get("fora_do_navegador", []) if isinstance(i, dict)]
        criterios = sorted({c for c in citados if isinstance(c, str)})
        if rt.validar(roteiro, criterios, list(cfg["perfis"])):
            saida["erro"] = "roteiro-invalido"
        elif not aguardar_prontidao(int(cfg["prazo_prontidao_segundos"])):
            saida["erro"] = "preview-sem-prontidao"
        else:
            saida["pronto"] = True
            saida["identidade"] = {"api": _sha(_json(f"{API}/api/version")), "web": _sha(_json(f"{WEB}/versao.json"))}
            if saida["identidade"] != {"api": sha, "web": sha}:
                saida["erro"] = "versao-servida-diferente"
            else:
                saida["cenarios"] = executar(roteiro, cfg, senha)
    except Exception as erro:  # noqa: BLE001 - registra o tipo, nunca a mensagem
        saida["erro"] = "falha-do-executor"
        print(f"executor: {type(erro).__name__}", file=sys.stderr)
    Path("/saida/resultado.json").write_text(json.dumps(saida, ensure_ascii=False, indent=1), encoding="utf-8")
    passos = [p["codigo"] for c in saida["cenarios"] for p in c["passos"]]
    print(f"navegador: erro {saida['erro'] or 'nenhum'} | cenários {len(saida['cenarios'])} | "
          + ", ".join(f"{c} {passos.count(c)}" for c in CODIGOS if passos.count(c)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
