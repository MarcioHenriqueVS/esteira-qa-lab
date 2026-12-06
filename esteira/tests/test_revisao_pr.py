"""Revisão do PR aprovado pelo guia de implementação (decisão 0014)."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import agente_pr  # noqa: E402
import conflito_pr as cp  # noqa: E402
from test_aceite_pr import SHA, pr, run  # noqa: E402
from test_conflito import AMBIENTE, CTX, FalsoGitHub, comentario, do_bot  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]
OUTRO = "f" * 40
ANTES = "c" * 40  # SHA revisado antes; o SHA dos testes é "a" * 40
TELA = "app/frontend/src/pedidos/Tela.tsx"
DIFF = "@@ -1,3 +1,4 @@\n import x\n-const a = 1\n+const a: any = 1\n+fetch('/api/pedidos')\n export {}\n@@ -10 +11,2 @@\n x\n+y"
LINHAS = {TELA: {1, 2, 3, 4, 11, 12}}
ACHADO = {"regra": "FE-4", "arquivo": TELA, "linha": 3, "problema": "Chama fetch direto no componente.",
          "sugestao": "Mover a chamada para src/pedidos/api.ts."}
REVISAO = {"resumo": "Tela nova de pedidos.", "achados": [ACHADO]}
COBERTURA = {"do_app": 1, "analisados": 1, "cortados": 0, "sem_trecho": 0, "lista_completa": True}
REGRAS = {f"FE-{n}" for n in range(1, 17)} | {f"BE-{n}" for n in range(1, 25)}


class TestRevisao(unittest.TestCase):
    def test_regras_lidas_dos_guias_da_main(self):
        frontend = (RAIZ / "docs/guias/frontend.md").read_text()
        backend = (RAIZ / "docs/guias/backend.md").read_text()
        self.assertEqual(agente_pr.regras_do_guia(frontend), [f"FE-{n}" for n in range(1, 17)])
        self.assertEqual(agente_pr.regras_do_guia(backend), [f"BE-{n}" for n in range(1, 25)])  # inclui a tabela de invariantes

    def test_linhas_do_lado_novo_presentes_no_trecho(self):
        self.assertEqual(agente_pr.linhas_do_diff(DIFF), LINHAS[TELA])
        self.assertEqual(agente_pr.linhas_do_diff(""), set())
        self.assertEqual(agente_pr.linhas_do_diff("@@ -1 +1,2 @@\n+a\u2028b\n+c"), {1, 2})  # separador Unicode não quebra o patch
        self.assertEqual(agente_pr.linhas_do_diff("@@ -1 +1 @@\n+a\n"), {1})
        self.assertEqual(agente_pr.linhas_do_diff("@@ -1,2 +0,0 @@\n-a\n-b"), set())  # só remoção

    def test_trecho_cortado_termina_na_ultima_linha_inteira(self):
        cfg = {"max_caracteres_diff": 1000, "max_caracteres_por_arquivo": 40, "max_arquivos": 10}
        falso = FalsoGitHub(arquivos=[{"filename": TELA, "status": "modified", "patch": DIFF}])
        with mock.patch.object(agente_pr.gh, "chamar", falso):
            arquivos, cobertura = agente_pr.arquivos_para_revisao("t", "7", cfg)
        self.assertEqual((arquivos[0]["diff"], arquivos[0]["cortado"]), ("@@ -1,3 +1,4 @@\n import x\n-const a = 1", True))
        self.assertEqual(agente_pr.linhas_do_diff(arquivos[0]["diff"]), {1})
        self.assertEqual((cobertura["analisados"], cobertura["cortados"]), (1, 1))

    def test_revisao_conferida(self):
        validar = agente_pr.validar_revisao
        self.assertEqual(validar(REVISAO, REGRAS, LINHAS), [])
        self.assertEqual(validar({"resumo": "Nada a apontar.", "achados": []}, REGRAS, LINHAS), [])
        ruins = [{**ACHADO, "regra": "FE-99"}, {**ACHADO, "regra": "BE-3"}, {**ACHADO, "arquivo": "app/frontend/src/outro.ts"},
                 {**ACHADO, "linha": 7}, {**ACHADO, "linha": True}, {**ACHADO, "linha": "3"}, {**ACHADO, "problema": "x" * 501},
                 {**ACHADO, "extra": 1}, {**ACHADO, "regra": ["FE-4"]}, {**ACHADO, "arquivo": [TELA]}, "texto"]
        for achado in ruins:
            self.assertTrue(validar({**REVISAO, "achados": [achado]}, REGRAS, LINHAS), achado)
        self.assertTrue(validar({**REVISAO, "achados": [ACHADO, ACHADO]}, REGRAS, LINHAS))  # repetido
        varios = [{**ACHADO, "linha": n} for n in (1, 2, 3, 4, 11, 12)]
        self.assertTrue(validar({**REVISAO, "achados": varios}, REGRAS, LINHAS))  # mais de cinco
        self.assertTrue(validar({**REVISAO, "resumo": ""}, REGRAS, LINHAS))
        self.assertTrue(validar(None, REGRAS, LINHAS))

    def test_comentario_da_revisao(self):
        revisados = [ANTES, SHA]
        corpo = agente_pr.renderizar_revisao({**REVISAO, "resumo": "Veja [x](http://x) @fulano"}, CTX, revisados, COBERTURA, SHA)
        self.assertNotIn("](http", corpo)
        self.assertIn(f"**FE-4** · `{TELA}:3`", corpo)
        self.assertIn("1 de 1 arquivo(s) do app analisado(s)", corpo)
        self.assertNotIn("versão anterior", corpo)
        self.assertEqual(agente_pr.ler_marcador_revisao(corpo), {"pr": "7", "sha": SHA, "execucao": "500", "tentativa": "1", "revisados": revisados})
        self.assertEqual(agente_pr._comentario_do_bot([comentario(corpo), do_bot(corpo)], "7", agente_pr.ler_marcador_revisao)[0]["id"], 9)
        anterior = agente_pr.renderizar_revisao({**REVISAO, "achados": []}, CTX, [SHA], {**COBERTURA, "lista_completa": False}, OUTRO)
        self.assertTrue(anterior.splitlines()[2].startswith("**Revisão de versão anterior.**"))
        self.assertIn("Nenhum desvio no trecho analisado.", anterior)
        self.assertIn("lista de arquivos do PR incompleta", anterior)
        # o SHA da reserva tem de estar entre os revisados, e o marcador da triagem não é lido como revisão
        self.assertIsNone(agente_pr.ler_marcador_revisao(corpo.replace(f"revisados {ANTES},{SHA}", f"revisados {ANTES}")))
        self.assertIsNone(agente_pr.ler_marcador_revisao(agente_pr.renderizar_aviso("triagem em andamento.", CTX, 1)))

    def test_revisar_grava_a_revisao_conferida_ou_a_falha(self):
        pacote = {"pr": "7", "sha": SHA, "esteira": {"execucao": "500", "tentativa": "1"}, "guias_sha": "b" * 40, "cobertura": COBERTURA,
                  "guias": [{"area": "frontend", "guia": "docs/guias/frontend.md", "texto": "| FE-4 | ... |"}], "regras": ["FE-4"],
                  "arquivos": [{"arquivo": TELA, "situacao": "modified", "diff": DIFF, "cortado": False}]}
        saida = self.chamar(agente_pr.revisar, pacote, {"analise": REVISAO})
        boa = json.loads((saida / "revisao.json").read_text())
        self.assertEqual((boa["manifesto"]["falha"], boa["revisao"]["achados"][0]["regra"]), (None, "FE-4"))
        self.assertEqual(boa["manifesto"]["linhas"], {TELA: [1, 2, 3, 4, 11, 12]})
        evento = json.loads((saida / "eventos.json").read_text())[0]
        self.assertEqual((evento["resultado"], evento["acao"], "aguarda" in evento), ("ok", "Revisa o PR pelo guia de implementação", False))
        self.assertEqual(evento["custo"]["tokens_entrada"], 10)
        for resposta, falha in (({"analise": {**REVISAO, "achados": [{**ACHADO, "linha": 7}]}}, "conferencia"),
                                ({"erro": "api-500", "detalhe": "x"}, "modelo"),
                                ({"analise": {**REVISAO, "resumo": "chave sk-ant-abc"}}, "conferencia")):
            ruim = json.loads((self.chamar(agente_pr.revisar, pacote, resposta) / "revisao.json").read_text())
            self.assertEqual((ruim["manifesto"]["falha"], ruim["revisao"]), (falha, None))

    def chamar(self, passo, pacote, analise):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        entrada, saida = Path(pasta.name) / "entrada", Path(pasta.name) / "saida"
        entrada.mkdir()
        (entrada / "pacote-revisao.json").write_text(json.dumps(pacote))
        resposta = {"modelo": "claude-opus-5-5", "uso": {"entrada": 10, "saida": 5}, "fallback": False, **analise}
        ambiente = {c: v for c, v in os.environ.items() if c != "GITHUB_OUTPUT"}
        with mock.patch.object(agente_pr, "chamar_modelo", lambda *a: resposta), \
                mock.patch.dict(os.environ, {**ambiente, "RUN_ID": "900", "RUN_ATTEMPT": "1"}, clear=True):
            self.assertEqual(passo(mock.Mock(entrada=str(entrada), saida=str(saida))), 0)
        return saida


class HeadQueMuda(FalsoGitHub):
    """O head do PR muda depois da primeira leitura (a da conferência de identidade)."""

    leituras = 0

    def __call__(self, token, caminho, corpo=None, metodo=None):
        if corpo is None and caminho.endswith("/pulls/7"):
            self.leituras += 1
            if self.leituras > 1:
                return pr(head={**pr()["head"], "sha": OUTRO})
        return super().__call__(token, caminho, corpo, metodo)


class HeadIlegivel(FalsoGitHub):
    """A consulta do PR falha (a leitura dos comentários funciona)."""

    def __call__(self, token, caminho, corpo=None, metodo=None):
        if corpo is None and caminho.endswith("/pulls/7"):
            raise agente_pr.gh.ErroGitHub("HTTP 502")
        return super().__call__(token, caminho, corpo, metodo)


class ArquivosForaDoFormato(FalsoGitHub):
    """A API devolve um objeto (erro) no lugar da lista de arquivos do PR."""

    def __call__(self, token, caminho, corpo=None, metodo=None):
        if corpo is None and "/files?per_page=100" in caminho:
            return {"message": "Server Error"}
        return super().__call__(token, caminho, corpo, metodo)


class TestPassosDaRevisao(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.saida = Path(self.pasta.name)

    def passo(self, funcao, falso, artefatos=None, entrada=None):
        pasta = self.saida / "entrada"
        pasta.mkdir(exist_ok=True)
        if isinstance(entrada, bytes):
            (pasta / "revisao.json").write_bytes(entrada)
        elif entrada is not None:
            (pasta / "revisao.json").write_text(json.dumps(entrada))
        limpo = {c: v for c, v in os.environ.items() if c != "GITHUB_SHA"}
        extra = {**AMBIENTE, "ESTEIRA_EXECUCAO": "500", "ESTEIRA_TENTATIVA": "1", "PEDIDO_SHA": SHA, "PEDIDO_PR": "", "PEDIDO_ID": ""}
        with mock.patch.object(cp.gh, "chamar", falso), mock.patch.dict(os.environ, {**limpo, **extra}, clear=True), \
                mock.patch.object(cp.gh, "ler_do_artefato", lambda _t, _r, artefato, _arquivo: (artefatos or {}).get(artefato["name"])):
            self.assertEqual(funcao(mock.Mock(entrada=str(pasta), saida=str(self.saida))), 0)
        return falso.escritos

    def test_identificar_so_de_execucao_aprovada(self):
        saida = self.saida / "saida_do_passo"
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(saida)}):
            self.passo(agente_pr.identificar_revisao, FalsoGitHub())
        self.assertEqual(saida.read_text().splitlines(), ["pr=7", f"sha={SHA}", "execucao=500", "tentativa=1"])
        saida.unlink()
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(saida)}):
            self.passo(agente_pr.identificar_revisao, FalsoGitHub(execucao=run(conclusion="failure")))
        self.assertFalse(saida.exists())

    def test_preparar_reserva_uma_revisao_por_sha_e_monta_o_pacote_do_app(self):
        decisao = {"sha": SHA, "run_id": "500", "run_attempt": "1", "pr": "7", "simulacao": None, "resultado": "aprovado"}
        artefatos = {"decisao-1": json.dumps(decisao).encode()}
        arquivos = [{"filename": TELA, "status": "added", "patch": DIFF}, {"filename": "docs/notas.md", "status": "added", "patch": "+x"}]
        imagem = [{"filename": "app/frontend/public/logo.png", "status": "added"},
                  {"filename": "app/backend/src/velho.py", "status": "removed", "patch": "@@ -1,2 +0,0 @@\n-a\n-b"}]

        def github(cls=FalsoGitHub, **mudancas):
            return cls(artefatos=tuple(artefatos), arquivos=mudancas.pop("arquivos", arquivos), **mudancas)
        ((metodo, _, reserva),) = self.passo(agente_pr.preparar_revisao, github(arquivos=arquivos + imagem), artefatos)
        self.assertEqual((metodo, agente_pr.ler_marcador_revisao(reserva["body"])["revisados"]), ("POST", [SHA]))
        self.assertIn("revisão em andamento", reserva["body"])
        pacote = json.loads((self.saida / "pacote-revisao.json").read_text())
        self.assertEqual([a["arquivo"] for a in pacote["arquivos"]], [TELA])
        self.assertEqual(([g["area"] for g in pacote["guias"]], pacote["regras"][0], len(pacote["regras"])), (["frontend"], "FE-1", 16))
        # só o arquivo com trecho revisável entra; a imagem sem patch e o arquivo só removido contam como sem trecho
        self.assertEqual(pacote["cobertura"], {**COBERTURA, "do_app": 3, "sem_trecho": 2})
        (self.saida / "pacote-revisao.json").unlink()
        # mesmo SHA já revisado, teto do PR, decisão não aprovada, nada do app, head que muda na leitura: nada
        cinco = [c * 40 for c in "bcdef"]
        outros = agente_pr.renderizar_aviso_revisao("revisão em andamento.", {**CTX, "sha": "f" * 40}, cinco)
        reprovada = {"decisao-1": json.dumps({**decisao, "resultado": "reprovado"}).encode()}
        for falso, lidos in ((github(comentarios=[do_bot(reserva["body"])]), artefatos), (github(comentarios=[do_bot(outros)]), artefatos),
                             (github(), reprovada), (github(arquivos=arquivos[1:]), artefatos), (github(arquivos=imagem), artefatos),
                             (github(HeadQueMuda), artefatos), (github(execucao=run(conclusion="failure")), artefatos)):
            self.assertEqual(self.passo(agente_pr.preparar_revisao, falso, lidos), [])
        self.assertFalse((self.saida / "pacote-revisao.json").exists())
        with self.assertRaises(agente_pr.gh.ErroGitHub):  # lista de arquivos fora do formato interrompe, não parece vazia
            self.passo(agente_pr.preparar_revisao, github(ArquivosForaDoFormato), artefatos)
        # outro SHA revisado antes: revisa este e soma ao histórico
        antes = agente_pr.renderizar_aviso_revisao("x", {**CTX, "sha": ANTES}, [ANTES])
        ((metodo, _, reserva),) = self.passo(agente_pr.preparar_revisao, github(comentarios=[do_bot(antes)]), artefatos)
        self.assertEqual((metodo, agente_pr.ler_marcador_revisao(reserva["body"])["revisados"]), ("PATCH", [ANTES, SHA]))

    def test_publicar_so_com_a_reserva_desta_corrida(self):
        reserva = do_bot(agente_pr.renderizar_aviso_revisao("revisão em andamento.", CTX, [ANTES, SHA]))
        manifesto = {"execucao": "900", "tentativa": "1", "pr": "7", "sha": SHA, "falha": None, "cobertura": COBERTURA,
                     "regras": ["FE-4"], "linhas": {TELA: sorted(LINHAS[TELA])}}
        ((metodo, _, escrito),) = self.passo(agente_pr.publicar_revisao, FalsoGitHub([reserva]), entrada={"manifesto": manifesto, "revisao": REVISAO})
        self.assertEqual((metodo, agente_pr.ler_marcador_revisao(escrito["body"])["revisados"]), ("PATCH", [ANTES, SHA]))
        self.assertIn(f"`{TELA}:3`", escrito["body"])
        self.assertNotIn("versão anterior", escrito["body"])
        for entrada in ({"manifesto": {**manifesto, "falha": "modelo"}, "revisao": None}, None,
                        {"manifesto": manifesto, "revisao": {**REVISAO, "achados": [{**ACHADO, "linha": 7}]}},
                        {"manifesto": {**manifesto, "cobertura": None}, "revisao": REVISAO},
                        {"manifesto": {**manifesto, "linhas": {TELA: None}}, "revisao": REVISAO},
                        {"manifesto": {**manifesto, "regras": [["FE-4"]]}, "revisao": REVISAO}, ["lista"], b"{ilegivel"):
            ((_, _, escrito),) = self.passo(agente_pr.publicar_revisao, FalsoGitHub([reserva]), entrada=entrada)
            self.assertIn("não foi possível revisar", escrito["body"])
            self.assertEqual(agente_pr.ler_marcador_revisao(escrito["body"])["revisados"], [ANTES, SHA])
            (self.saida / "entrada" / "revisao.json").unlink(missing_ok=True)
        # head que mudou depois da revisão: publica com o aviso de versão anterior
        ((_, _, escrito),) = self.passo(agente_pr.publicar_revisao, FalsoGitHub([reserva], pull=pr(head={**pr()["head"], "sha": OUTRO})),
                                        entrada={"manifesto": manifesto, "revisao": REVISAO})
        self.assertIn("**Revisão de versão anterior.**", escrito["body"])
        # consulta do head que falha: publica a revisão dizendo que o head não foi conferido
        ((_, _, escrito),) = self.passo(agente_pr.publicar_revisao, HeadIlegivel([reserva]), entrada={"manifesto": manifesto, "revisao": REVISAO})
        self.assertIn("**Head atual não conferido.**", escrito["body"])
        self.assertIn(f"`{TELA}:3`", escrito["body"])
        # outra versão reservou no meio: nada é publicado
        posterior = do_bot(agente_pr.renderizar_aviso_revisao("revisão em andamento.", {**CTX, "sha": OUTRO}, [ANTES, SHA, OUTRO]))
        self.assertEqual(self.passo(agente_pr.publicar_revisao, FalsoGitHub([posterior]), entrada={"manifesto": manifesto, "revisao": REVISAO}), [])


if __name__ == "__main__":
    unittest.main()
