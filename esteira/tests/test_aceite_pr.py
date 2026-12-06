"""Check do aceite do PR: citações nos resultados, identidade da execução, evidência e decisão."""

import importlib.util
import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import aceite as ac  # noqa: E402
import aceite_pr  # noqa: E402
import analise as an  # noqa: E402
import linear  # noqa: E402
import resultado  # noqa: E402

# No CI, o plugin `pytest_resultado` já vem carregado da base (os controles vigentes). O teste confere o
# da candidata: carrega o arquivo dela com outro nome, sem depender do que já está em sys.modules.
_especificacao = importlib.util.spec_from_file_location(
    "pytest_resultado_da_candidata", Path(__file__).resolve().parents[1] / "bin" / "pytest_resultado.py")
pytest_resultado = importlib.util.module_from_spec(_especificacao)
_especificacao.loader.exec_module(pytest_resultado)

REPO = aceite_pr.REPO
SHA = "a" * 40
AUTOR = "usuario-1"
DESCRICAO = """## Aceite

| ID | Dado | Ação | Esperado |
|---|---|---|---|
| C1 | 3 em estoque | confirmar pedido de 2 | sobra 1 |
| C2 | 1 em estoque | confirmar pedido de 2 | 409 e nada muda |
"""


def run(**mudancas):
    base = {"id": 500, "run_attempt": 1, "head_sha": SHA, "event": "pull_request", "status": "completed",
            "path": ".github/workflows/esteira.yml", "repository": {"full_name": REPO},
            "head_repository": {"full_name": REPO}, "created_at": "2026-12-05T10:00:00Z",
            "pull_requests": [{"number": 7, "base": {"ref": "main"}}]}
    base.update(mudancas)
    return base


def pr(**mudancas):
    base = {"number": 7, "state": "open", "html_url": "https://github.com/x/y/pull/7",
            "head": {"ref": "LAB-12-reserva-de-estoque", "sha": SHA, "repo": {"full_name": REPO}},
            "base": {"ref": "main", "repo": {"full_name": REPO}}}
    base.update(mudancas)
    return base


def identidade(execucao=None, pedido=None, do_sha=None, pull=pr):
    execucao = execucao or run()
    return aceite_pr.conferir_identidade(execucao, pull() if pull else None, do_sha if do_sha is not None else [execucao], pedido or {})


class TestIdentidade(unittest.TestCase):
    def test_execucao_oficial_do_pr(self):
        ident, problemas = identidade()
        self.assertEqual(problemas, [])
        self.assertEqual((ident["pr"], ident["sha"], ident["sha_confiavel"], ident["branch"]), ("7", SHA, SHA, "LAB-12-reserva-de-estoque"))

    def test_execucao_de_outro_workflow_ou_repositorio_nao_da_sha_para_status(self):
        for outra in (run(path=".github/workflows/outro.yml"), run(repository={"full_name": "outro/repo"})):
            ident, problemas = identidade(outra)
            self.assertEqual((ident["sha_confiavel"], problemas), (None, ["execucao-de-outro-workflow"]))

    def test_fork_pr_fechado_avancado_ou_para_outro_destino(self):
        self.assertIn("pr-de-fork", identidade(run(head_repository={"full_name": "outro/fork"}))[1])
        self.assertIn("pr-fechado", identidade(pull=lambda: pr(state="closed"))[1])
        self.assertIn("pr-avancou", identidade(pull=lambda: pr(head={"ref": "LAB-12-x", "sha": "b" * 40, "repo": {"full_name": REPO}}))[1])
        self.assertIn("pr-para-outro-destino", identidade(pull=lambda: pr(base={"ref": "dev", "repo": {"full_name": REPO}}))[1])
        self.assertEqual(identidade(run(pull_requests=[]), pull=None)[1], ["pr-indeterminado"])

    def test_execucao_ou_tentativa_superada_e_pedido_divergente(self):
        nova = run(id=501, created_at="2026-12-05T11:00:00Z")
        self.assertIn("execucao-superada", identidade(do_sha=[run(), nova])[1])
        self.assertIn("tentativa-superada", identidade(run(run_attempt=2), pedido={"tentativa": "1"})[1])
        self.assertIn("pedido-divergente", identidade(pedido={"pr": "8"})[1])
        self.assertIn("pedido-divergente", identidade(pedido={"sha": "b" * 40})[1])
        self.assertEqual(identidade(pedido={"pr": "7", "sha": SHA, "tentativa": "1"})[1], [])


class FalsoGitHub:
    """Troca `github_api.chamar` por respostas fixas e guarda o que foi publicado."""

    def __init__(self, execucao=None, pull=None, do_sha=None):
        self.execucao, self.pull = execucao or run(conclusion="success"), pull or pr()
        self.do_sha, self.publicados = do_sha if do_sha is not None else [self.execucao], []

    def __call__(self, _token, caminho, corpo=None):
        if corpo is not None:
            self.publicados.append((caminho, corpo))
            return {}
        if "/actions/workflows/" in caminho:
            return {"workflow_runs": self.do_sha}
        return self.execucao if "/actions/runs/" in caminho else self.pull


class TestPublicacao(unittest.TestCase):
    AMBIENTE = {"GH_TOKEN": "t", "SHA_CONFERIDO": SHA, "PR_CONFERIDO": "7", "EXECUCAO_CONFERIDA": "500",
                "TENTATIVA_CONFERIDA": "1", "RESULTADO": "reprovado"}

    def publicar(self, falso, **ambiente):
        with mock.patch.object(aceite_pr.gh, "chamar", falso), mock.patch.dict(os.environ, {**self.AMBIENTE, **ambiente}):
            self.assertEqual(aceite_pr.publicar(None), 0)
        return falso.publicados

    def test_publica_no_sha_conferido_com_estado_de_tabela(self):
        (caminho, corpo), = self.publicar(FalsoGitHub())
        self.assertTrue(caminho.endswith(f"/statuses/{SHA}"))
        self.assertEqual((corpo["state"], corpo["context"]), ("failure", "aceite"))

    def test_nao_publica_quando_a_execucao_deixou_de_ser_a_vigente(self):
        nova = run(id=501, created_at="2026-12-05T11:00:00Z")
        outro_head = pr(head={"ref": "LAB-12-x", "sha": "b" * 40, "repo": {"full_name": REPO}})
        for falso in (FalsoGitHub(do_sha=[run(), nova]), FalsoGitHub(run(run_attempt=2)), FalsoGitHub(pull=outro_head),
                      FalsoGitHub(pull=pr(state="closed"))):
            self.assertEqual(self.publicar(falso), [])

    def test_nao_publica_sem_identidade_conferida(self):
        self.assertEqual(self.publicar(FalsoGitHub(), PR_CONFERIDO=""), [])
        self.assertEqual(self.publicar(FalsoGitHub(), SHA_CONFERIDO="main"), [])

    def test_so_publica_com_identidade_sem_problema_e_sha_no_pedido(self):
        self.assertTrue(aceite_pr.publicavel([], {"pr": "7", "sha": SHA}))
        self.assertFalse(aceite_pr.publicavel([], {"pr": "7", "sha": ""}))  # diagnóstico
        self.assertFalse(aceite_pr.publicavel(["pr-de-fork"], {"pr": "7", "sha": SHA}))

    def test_entrada_do_disparo_e_conferida_sem_aparar_espacos(self):
        with mock.patch.dict(os.environ, {"PEDIDO_PR": "7", "PEDIDO_SHA": SHA}):
            self.assertEqual(aceite_pr._pedido()["sha"], SHA)
        for ruim in (" " + SHA, SHA + " ", SHA + "\n", SHA.upper()):
            with mock.patch.dict(os.environ, {"PEDIDO_PR": "7", "PEDIDO_SHA": ruim}), self.assertRaises(aceite_pr.gh.ErroGitHub):
                aceite_pr._pedido()

    def test_disparo_manual_so_com_o_pr_usa_a_execucao_mais_recente_do_head(self):
        with mock.patch.object(aceite_pr.gh, "chamar", FalsoGitHub()):
            _, ident, problemas = aceite_pr.buscar_identidade("t", {"pr": "7"})
        self.assertEqual((ident["execucao"], ident["pr"], problemas), ("500", "7", []))


IDENT = {"execucao": "500", "tentativa": "1", "sha": SHA, "pr": "7"}


def arquivo(job=None, **mudancas):
    base = {"sha": SHA, "run_id": "500", "run_attempt": "1"}
    if job:
        base.update(job=job, estado="aprovado", motivo="ok", formato_evidencia=2,
                    citacoes=[{"card": "LAB-12", "criterio": "C1", "runner": "testes-backend", "teste": "t", "estado": "passou"}])
    else:
        base.update(resultado="aprovado", pr="7", simulacao=None)
    base.update(mudancas)
    return json.dumps(base).encode()


def evidencia(**arquivos):
    padrao = {"decisao": arquivo(), "backend": arquivo("backend"), "frontend": arquivo("frontend", citacoes=[])}
    padrao.update(arquivos)
    return aceite_pr.ler_evidencia(padrao, IDENT, ["backend", "frontend"])


class TestEvidencia(unittest.TestCase):
    def test_evidencia_completa(self):
        citacoes, problemas = evidencia()
        self.assertEqual(problemas, [])
        self.assertEqual(citacoes, [{"card": "LAB-12", "criterio": "C1", "estado": "passou"}])

    def test_decisao_ausente_de_outra_execucao_simulada_ou_nao_aprovada(self):
        self.assertEqual(evidencia(decisao=None)[1], ["decisao-ausente"])
        self.assertEqual(evidencia(decisao=b"nao e json")[1], ["decisao-ausente"])
        self.assertEqual(evidencia(decisao=arquivo(run_attempt="2"))[1], ["decisao-de-outra-execucao"])
        self.assertEqual(evidencia(decisao=arquivo(pr="8"))[1], ["decisao-de-outra-execucao"])
        self.assertEqual(evidencia(decisao=arquivo(simulacao="falha"))[1], ["decisao-de-outra-execucao"])
        self.assertEqual(evidencia(decisao=arquivo(resultado="reprovado"))[1], ["candidata-nao-aprovada"])

    def test_resultado_ausente_de_outra_execucao_ou_sem_citacoes(self):
        self.assertEqual(evidencia(backend=None)[1], ["resultado-ausente"])
        self.assertEqual(evidencia(backend=arquivo("frontend"))[1], ["resultado-de-outra-execucao"])
        self.assertEqual(evidencia(backend=arquivo("backend", sha="b" * 40))[1], ["resultado-de-outra-execucao"])
        self.assertEqual(evidencia(backend=arquivo("backend", formato_evidencia=1, citacoes=None))[1], ["evidencia-sem-citacoes"])

    def test_citacao_fora_do_esquema_invalida_o_relatorio(self):
        resto = {"runner": "testes-backend", "teste": "t"}
        for ruim in ({"card": "LAB-12", "criterio": "C1", "estado": "aprovadíssimo", **resto}, {"card": "../x", "criterio": "C1", "estado": "passou", **resto},
                     {"card": "LAB-12", "criterio": "1", "estado": "passou", **resto}, {"card": "LAB-12", "criterio": "C1", "estado": "passou"},
                     {"card": "LAB-12", "criterio": "C1", "estado": "passou", "runner": "testes-backend", "teste": ""}, "texto"):
            boa = {"card": "LAB-12", "criterio": "C2", "runner": "testes-backend", "teste": "t", "estado": "passou"}
            self.assertEqual(evidencia(backend=arquivo("backend", citacoes=[boa, ruim])), ([], ["citacoes-malformadas"]), ruim)
        self.assertEqual(evidencia(backend=arquivo("backend", citacoes=None))[1], ["citacoes-malformadas"])

    def test_resultado_nao_aprovado_nao_empresta_citacoes(self):
        citacoes, problemas = evidencia(backend=arquivo("backend", estado="reprovado"))
        self.assertEqual((citacoes, problemas), ([], ["resultado-nao-aprovado"]))


def card(descricao=DESCRICAO, situacao="confirmado", **mudancas):
    c = {"id": "uuid-12", "identifier": "LAB-12", "title": "Reservar estoque", "description": descricao, "priority": 2,
         "url": "https://linear.app/x/LAB-12", "state": {"id": "st-prog", "name": "In Progress", "type": "started"},
         "team": {"id": "time-1", "key": "LAB"}, "labels": {"nodes": []}, "comments": {"nodes": []}}
    c.update(mudancas)
    if situacao:
        ctx = {"repo": "x/y", "sha": SHA, "card_uuid": c["id"], "revisao": an.revisao(c), "execucao": "1", "tentativa": "1",
               "contrato": ac.contrato(ac.extrair(DESCRICAO)), "versao": 1}
        corpo = ac.renderizar_confirmado(ac.extrair(DESCRICAO), ctx)
        corpo = corpo if situacao == "confirmado" else ac.trocar_rodape(corpo, ctx, situacao)
        c["comments"]["nodes"] = [{"id": "com-1", "body": corpo, "user": {"id": AUTOR}, "createdAt": "2026-12-01T12:00:00.000Z"}]
    return c


def entrada(citacoes=None, **mudancas):
    base = {"identidade": {**IDENT, "sha_confiavel": SHA}, "problemas_identidade": [], "problemas_evidencia": [], "card": "LAB-12",
            "citacoes": citacoes if citacoes is not None else [
                {"card": "LAB-12", "criterio": "C1", "estado": "passou"}, {"card": "LAB-12", "criterio": "C2", "estado": "passou"}]}
    base.update(mudancas)
    return base


def decidir(e=None, c=card, problema=None):
    return aceite_pr.decidir(e or entrada(), c() if c else None, AUTOR, problema)


class TestDecisao(unittest.TestCase):
    def test_aprovado_com_card_confirmado_e_todos_os_criterios_cobertos(self):
        d = decidir()
        self.assertEqual((d["resultado"], d["motivos"], d["versao_contrato"]), ("aprovado", [], 1))
        self.assertEqual(d["criterios"], [{"id": "C1", "aprovados": 1, "citacoes": 1}, {"id": "C2", "aprovados": 1, "citacoes": 1}])
        self.assertEqual(d["contrato"], ac.contrato(ac.extrair(DESCRICAO)))

    def test_reprovado_so_com_tudo_conferido_e_criterio_sem_teste_aprovado(self):
        so_c1 = [{"card": "LAB-12", "criterio": "C1", "estado": "passou"}, {"card": "LAB-12", "criterio": "C2", "estado": "outro"},
                 {"card": "LAB-99", "criterio": "C2", "estado": "passou"}, {"card": "LAB-12", "criterio": "C9", "estado": "passou"}]
        d = decidir(entrada(so_c1))
        self.assertEqual((d["resultado"], d["motivos"], d["citacoes_sem_criterio"]), ("reprovado", ["criterio-sem-teste-aprovado: C2"], 1))

    def test_inconclusivo_sem_identidade_sem_card_ou_com_card_indisponivel(self):
        self.assertEqual(decidir(entrada(problemas_identidade=["pr-de-fork"]))["motivos"], ["pr-de-fork"])
        self.assertEqual(decidir(entrada(card=None))["motivos"], ["sem-card"])
        self.assertEqual(decidir(c=None, problema="card-indisponivel")["motivos"], ["card-indisponivel"])

    def test_inconclusivo_quando_o_aceite_nao_esta_confirmado(self):
        casos = {
            "aceite-sem-registro": lambda: card(situacao=None),
            "aceite-nao-confirmado": lambda: card(situacao="devolvido"),
            "aceite-alterado-depois-da-confirmacao": lambda: card(DESCRICAO.replace("sobra 1", "sobra 2")),
            "aceite-incompleto": lambda: card(priority=0),
            "card-fora-do-fluxo": lambda: card(state={"id": "st-b", "name": "Backlog", "type": "backlog"}),
        }
        for motivo, fabrica in casos.items():
            d = decidir(c=fabrica)
            self.assertEqual(d["resultado"], "inconclusivo", motivo)
            self.assertIn(motivo, d["motivos"])

    def test_registro_de_outro_autor_nao_conta(self):
        def forjado():
            c = card()
            c["comments"]["nodes"][0]["user"]["id"] = "outro"
            return c
        self.assertIn("aceite-sem-registro", decidir(c=forjado)["motivos"])

    def test_falta_de_evidencia_fica_inconclusiva_mesmo_com_criterio_descoberto(self):
        d = decidir(entrada([], problemas_evidencia=["evidencia-sem-citacoes"]))
        self.assertEqual((d["resultado"], d["motivos"]), ("inconclusivo", ["evidencia-sem-citacoes"]))


class TestCitacoesNosResultados(unittest.TestCase):
    PYTEST = {"formato": 2, "testes": [
        {"id": "t::passou", "falha_esperada": False, "fases": {"setup": {"desfecho": "passed"}, "call": {"desfecho": "passed"}, "teardown": {"desfecho": "passed"}},
         "citacoes": [{"card": "LAB-12", "criterio": "C1"}, {"card": "LAB-12", "criterio": "C2"}]},
        {"id": "t::falhou", "falha_esperada": False, "fases": {"setup": {"desfecho": "passed"}, "call": {"desfecho": "failed"}}, "citacoes": [{"card": "LAB-12", "criterio": "C3"}]},
        {"id": "t::pulado", "falha_esperada": False, "fases": {"setup": {"desfecho": "skipped"}}, "citacoes": [{"card": "LAB-12", "criterio": "C4"}]}]}
    VITEST = {"formato": 2, "testes": [{"id": "a > [LAB-12 C5] x", "estado": "pass", "falha_esperada": False, "citacoes": [{"card": "LAB-12", "criterio": "C5"}]}]}
    PLAYWRIGHT = {"formato": 2, "citacoes": [
        {"card": "LAB-12", "criterio": "C6", "teste": "[LAB-12 C6] tela", "status": "timedOut", "esperado": "passed"}]}

    def test_formato_comum(self):
        citacoes = resultado.reunir_citacoes([("testes-backend", self.PYTEST)], [("testes-front", self.VITEST)], self.PLAYWRIGHT, True)
        self.assertEqual([(c["criterio"], c["runner"], c["estado"]) for c in citacoes],
                         [("C1", "testes-backend", "passou"), ("C2", "testes-backend", "passou"), ("C3", "testes-backend", "falhou"),
                          ("C4", "testes-backend", "outro"), ("C5", "testes-front", "passou"), ("C6", "navegador", "falhou")])

    def test_falha_esperada_nunca_conta_como_passou(self):
        passou = {"setup": {"desfecho": "passed"}, "call": {"desfecho": "passed"}}
        c = [{"card": "LAB-12", "criterio": "C1"}]
        xfail = {"formato": 2, "testes": [{"id": "t::xpass", "fases": passou, "citacoes": c, "falha_esperada": True}]}
        fails = {"formato": 2, "testes": [{"id": "[LAB-12 C1] x", "estado": "pass", "citacoes": c, "falha_esperada": True}]}
        tela = {"formato": 2, "citacoes": [
            {"card": "LAB-12", "criterio": "C1", "teste": "t", "status": "failed", "esperado": "failed"},
            {"card": "LAB-12", "criterio": "C1", "teste": "t", "status": "passed", "esperado": "failed"},
            {"card": "LAB-12", "criterio": "C1", "teste": "t", "status": "passed"}]}
        citacoes = resultado.reunir_citacoes([("b", xfail)], [("f", fails)], tela, True)
        self.assertEqual([c["estado"] for c in citacoes], ["outro"] * 5)

    def test_citacao_malformada_invalida_a_lista_inteira(self):
        passou = {"setup": {"desfecho": "passed"}, "call": {"desfecho": "passed"}}
        for ruim in ({"card": "lab 12", "criterio": "C1"}, {"card": "LAB-12"}, "x"):
            dados = {"formato": 2, "testes": [{"id": "t", "fases": passou, "falha_esperada": False, "citacoes": [{"card": "LAB-12", "criterio": "C1"}, ruim]}]}
            self.assertIsNone(resultado.reunir_citacoes([("b", dados)], [], None, False), ruim)
        citada = [{"card": "LAB-12", "criterio": "C1"}]
        for incompleto in ({"id": "t", "fases": passou, "falha_esperada": False}, {"id": "t", "fases": passou, "citacoes": citada},
                           {"id": "t", "fases": passou, "citacoes": citada, "falha_esperada": "não"}):
            self.assertIsNone(resultado.reunir_citacoes([("b", {"formato": 2, "testes": [incompleto]})], [], None, False), incompleto)
            self.assertIsNone(resultado.reunir_citacoes([], [("f", {"formato": 2, "testes": [{**incompleto, "estado": "pass"}]})], None, False), incompleto)

    def test_relatorio_antigo_ou_ausente_nao_e_lista_vazia(self):
        self.assertEqual(resultado.reunir_citacoes([("b", {"formato": 2, "testes": []})], [], None, False), [])
        self.assertIsNone(resultado.reunir_citacoes([("b", {"testes": []})], [], None, False))
        self.assertIsNone(resultado.reunir_citacoes([("b", None)], [], None, False))
        self.assertIsNone(resultado.reunir_citacoes([], [], {"criterios": []}, True))

    def test_marcador_do_pytest(self):
        def item(*args_dos_marcadores):
            return SimpleNamespace(iter_markers=lambda nome: [SimpleNamespace(args=a) for a in args_dos_marcadores] if nome == "criterio" else [])
        self.assertEqual(pytest_resultado.citacoes_do_item(item(("LAB-12", "C1"), ("LAB-12", "C2"))),
                         [{"card": "LAB-12", "criterio": "C1"}, {"card": "LAB-12", "criterio": "C2"}])
        self.assertEqual(pytest_resultado.citacoes_do_item(item(("LAB-12",), ("LAB-12", 1), ())), [])

    def test_card_da_branch(self):
        self.assertEqual(linear.card_da_branch("LAB-12-reserva-de-estoque"), "LAB-12")
        for fora in ("lab-12-reserva", "LAB-12", "LAB-12_reserva", "feature/LAB-12-reserva", "LAB-12-Reserva", "DEV-12-reserva", ""):
            self.assertIsNone(linear.card_da_branch(fora), fora)


if __name__ == "__main__":
    unittest.main()
