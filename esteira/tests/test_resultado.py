import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import resultado as r  # noqa: E402

EXIGIDAS = {"C6": ["usuario", "empresa"]}


def fazer_relatorio_pytest(*testes: dict, codigo: int = 0, erros_coleta: list | None = None) -> dict:
    return {"codigo_saida": codigo, "erros_coleta": erros_coleta or [], "testes": list(testes)}


def fazer_teste_pytest(call: str = "passed", tipo: str | None = None, setup: str = "passed") -> dict:
    fases = {"setup": {"desfecho": setup, "tipo": None}}
    if setup == "passed":
        fases["call"] = {"desfecho": call, "tipo": tipo}
    return {"id": "t::x", "fases": fases}


def afirmacao(id_: str, ok: bool = True, matcher: str | None = None) -> dict:
    return {"id": id_, "ok": ok, "matcher": matcher}


def relatorio_navegador(status: str, afirmacoes, status_execucao: str = "passed",
                        repetir: bool = False) -> dict:
    registro = {"criterio": "C6", "status": status, "afirmacoes": afirmacoes}
    return {"status_execucao": status_execucao,
            "criterios": [registro, registro] if repetir else [registro]}


class TestPytest(unittest.TestCase):
    def test_tudo_passou(self) -> None:
        dados = fazer_relatorio_pytest(fazer_teste_pytest())
        self.assertEqual(r.classificar_pytest("p", dados).estado, "aprovado")

    def test_assercao_falhou_e_reprovado(self) -> None:
        dados = fazer_relatorio_pytest(fazer_teste_pytest("failed", "AssertionError"), codigo=1)
        self.assertEqual(r.classificar_pytest("p", dados).estado, "reprovado")

    def test_excecao_que_nao_e_assercao_e_inconclusivo(self) -> None:
        dados = fazer_relatorio_pytest(fazer_teste_pytest("failed", "OperationalError"), codigo=1)
        self.assertEqual(r.classificar_pytest("p", dados).estado, "inconclusivo")

    def test_erro_no_setup_e_inconclusivo(self) -> None:
        dados = fazer_relatorio_pytest(fazer_teste_pytest(setup="failed"), codigo=1)
        self.assertEqual(r.classificar_pytest("p", dados).estado, "inconclusivo")

    def test_teste_pulado_e_inconclusivo(self) -> None:
        dados = fazer_relatorio_pytest(fazer_teste_pytest(setup="skipped"))
        self.assertEqual(r.classificar_pytest("p", dados).estado, "inconclusivo")

    def test_zero_testes_e_inconclusivo(self) -> None:
        self.assertEqual(r.classificar_pytest("p", fazer_relatorio_pytest(codigo=5)).estado,
                         "inconclusivo")

    def test_erro_de_coleta_e_inconclusivo(self) -> None:
        dados = fazer_relatorio_pytest(fazer_teste_pytest(), erros_coleta=["tests/x.py"])
        self.assertEqual(r.classificar_pytest("p", dados).estado, "inconclusivo")

    def test_codigo_nao_zero_sem_falha_registrada_e_inconclusivo(self) -> None:
        for codigo in (1, 2, 3):
            dados = fazer_relatorio_pytest(fazer_teste_pytest(), codigo=codigo)
            self.assertEqual(r.classificar_pytest("p", dados).estado, "inconclusivo")

    def test_relatorio_ausente_e_inconclusivo(self) -> None:
        self.assertEqual(r.classificar_pytest("p", None).estado, "inconclusivo")


class TestVitest(unittest.TestCase):
    def relatorio(self, estado: str, erro: str | None = None, erros_globais: int = 0) -> dict:
        return {"erros_globais": erros_globais,
                "testes": [{"id": "a", "estado": estado, "erro": erro}]}

    def test_classificacao(self) -> None:
        self.assertEqual(r.classificar_vitest("v", self.relatorio("pass")).estado, "aprovado")
        self.assertEqual(r.classificar_vitest("v", self.relatorio("fail", "AssertionError")).estado,
                         "reprovado")
        self.assertEqual(r.classificar_vitest("v", self.relatorio("fail", "TypeError")).estado,
                         "inconclusivo")
        self.assertEqual(r.classificar_vitest("v", self.relatorio("skip")).estado, "inconclusivo")
        self.assertEqual(r.classificar_vitest("v", {"erros_globais": 0, "testes": []}).estado,
                         "inconclusivo")
        self.assertEqual(r.classificar_vitest("v", None).estado, "inconclusivo")

    def test_erro_global_sem_assercao_reprovada_e_inconclusivo(self) -> None:
        dados = self.relatorio("pass", erros_globais=1)
        self.assertEqual(r.classificar_vitest("v", dados).estado, "inconclusivo")

    def test_relatorio_sem_contagem_de_erros_globais_e_inconclusivo(self) -> None:
        dados = {"testes": [{"id": "a", "estado": "pass", "erro": None}]}
        self.assertEqual(r.classificar_vitest("v", dados).estado, "inconclusivo")


class TestPlaywright(unittest.TestCase):
    def classificar(self, dados) -> str:
        return r.classificar_playwright(dados, ["C6"], EXIGIDAS)[0].estado

    def test_passou_com_todas_as_afirmacoes(self) -> None:
        dados = relatorio_navegador("passed", [afirmacao("usuario"), afirmacao("empresa")])
        achado, criterios = r.classificar_playwright(dados, ["C6"], EXIGIDAS)
        self.assertEqual(achado.estado, "aprovado")
        self.assertEqual(criterios[0]["estado"], "passou")

    def test_passou_sem_afirmacoes_e_inconclusivo(self) -> None:
        self.assertEqual(self.classificar(relatorio_navegador("passed", [])), "inconclusivo")

    def test_passou_com_afirmacao_faltando_e_inconclusivo(self) -> None:
        dados = relatorio_navegador("passed", [afirmacao("usuario")])
        self.assertEqual(self.classificar(dados), "inconclusivo")

    def test_anexo_ilegivel_e_inconclusivo(self) -> None:
        self.assertEqual(self.classificar(relatorio_navegador("passed", None)), "inconclusivo")

    def test_criterio_duplicado_e_inconclusivo(self) -> None:
        dados = relatorio_navegador("passed", [afirmacao("usuario"), afirmacao("empresa")],
                                    repetir=True)
        self.assertEqual(self.classificar(dados), "inconclusivo")

    def test_afirmacao_repetida_e_inconclusiva(self) -> None:
        dados = relatorio_navegador(
            "passed", [afirmacao("usuario"), afirmacao("usuario"), afirmacao("empresa")]
        )
        self.assertEqual(self.classificar(dados), "inconclusivo")

    def test_afirmacao_com_id_de_tipo_invalido_e_inconclusiva(self) -> None:
        for status in ("passed", "failed"):
            dados = relatorio_navegador(
                status, [{"id": ["usuario"], "ok": False, "matcher": "toHaveText"}],
                status_execucao=status)
            self.assertEqual(self.classificar(dados), "inconclusivo", status)

    def test_afirmacao_com_ok_de_tipo_invalido_e_inconclusiva(self) -> None:
        dados = relatorio_navegador("passed", [{"id": "usuario", "ok": "sim", "matcher": None},
                                               afirmacao("empresa")])
        self.assertEqual(self.classificar(dados), "inconclusivo")

    def test_id_repetido_com_afirmacao_reprovada_e_inconclusivo(self) -> None:
        dados = relatorio_navegador(
            "failed", [afirmacao("empresa"), afirmacao("empresa", False, "toHaveText")],
            status_execucao="failed")
        self.assertEqual(self.classificar(dados), "inconclusivo")

    def test_status_final_da_execucao_diferente_de_passed_e_inconclusivo(self) -> None:
        dados = relatorio_navegador("passed", [afirmacao("usuario"), afirmacao("empresa")],
                                    status_execucao="failed")
        self.assertEqual(self.classificar(dados), "inconclusivo")

    def test_afirmacao_avaliada_e_reprovada_reprova(self) -> None:
        dados = relatorio_navegador(
            "failed", [afirmacao("usuario"), afirmacao("empresa", False, "toHaveText")],
            status_execucao="failed")
        self.assertEqual(self.classificar(dados), "reprovado")

    def test_falha_sem_afirmacao_avaliada_e_inconclusiva(self) -> None:
        dados = relatorio_navegador("failed", [afirmacao("empresa", False, None)],
                                    status_execucao="failed")
        self.assertEqual(self.classificar(dados), "inconclusivo")

    def test_pulado_ou_timeout_e_inconclusivo(self) -> None:
        for status in ("skipped", "timedOut", "interrupted"):
            self.assertEqual(self.classificar(relatorio_navegador(status, [])), "inconclusivo")

    def test_criterio_nao_executado_e_inconclusivo(self) -> None:
        self.assertEqual(self.classificar({"status_execucao": "passed", "criterios": []}),
                         "inconclusivo")

    def test_relatorio_ausente_e_inconclusivo(self) -> None:
        achado, criterios = r.classificar_playwright(None, ["C6"], EXIGIDAS)
        self.assertEqual(achado.estado, "inconclusivo")
        self.assertEqual(criterios[0]["estado"], "inconclusivo")


class TestJob(unittest.TestCase):
    def test_preparacao_falha_e_inconclusivo_mesmo_com_execucao_reprovada(self) -> None:
        achado = r.decidir_job([("ambiente", "failure")], [r.Achado("reprovado", "x")])
        self.assertEqual(achado.estado, "inconclusivo")

    def test_checagem_que_falha_reprova(self) -> None:
        self.assertEqual(r.classificar_checagem("lint", "failure").estado, "reprovado")
        self.assertEqual(r.classificar_checagem("lint", "skipped").estado, "inconclusivo")

    def test_sem_evidencia_de_execucao_e_inconclusivo(self) -> None:
        self.assertEqual(r.decidir_job([("checkout", "success")], []).estado, "inconclusivo")

    def test_comando_que_falha_sem_assercao_nao_aprova(self) -> None:
        aprovado = r.Achado("aprovado", "ok")
        self.assertEqual(r.aplicar_desfecho("x", aprovado, "failure").estado, "inconclusivo")
        self.assertEqual(r.aplicar_desfecho("x", aprovado, "success").estado, "aprovado")
        reprovado = r.Achado("reprovado", "asserção")
        self.assertEqual(r.aplicar_desfecho("x", reprovado, "failure").estado, "reprovado")

    def test_main_grava_manifesto_e_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            relatorio = pasta / "criterios.json"
            relatorio.write_text(json.dumps(relatorio_navegador(
                "passed", [afirmacao("usuario"), afirmacao("empresa")])))
            r.main(["--job", "verificacao", "--sha", "a" * 40, "--run-id", "1",
                    "--run-attempt", "1", "--fase", "checkout=success",
                    "--playwright", str(relatorio), "--criterio", "C6",
                    "--afirmacoes", "C6=usuario,empresa", "--desfecho", "navegador=success",
                    "--manifesto", str(pasta / "manifesto.json"), "--saida", str(pasta)])
            resultado = json.loads((pasta / "resultado-verificacao.json").read_text())
            self.assertEqual(resultado["estado"], "aprovado")
            self.assertEqual(len(resultado["manifesto_sha256"]), 64)
            manifesto = json.loads((pasta / "manifesto.json").read_text())
            self.assertEqual(manifesto["estado"], "aprovado")
            self.assertEqual(manifesto["criterios"], resultado["criterios"])

    def test_main_com_navegador_falhando_marca_criterio_inconclusivo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            relatorio = pasta / "criterios.json"
            relatorio.write_text(json.dumps(relatorio_navegador(
                "passed", [afirmacao("usuario"), afirmacao("empresa")])))
            r.main(["--job", "verificacao", "--sha", "a" * 40, "--run-id", "1",
                    "--run-attempt", "1", "--fase", "checkout=success",
                    "--playwright", str(relatorio), "--criterio", "C6",
                    "--afirmacoes", "C6=usuario,empresa", "--desfecho", "navegador=failure",
                    "--saida", str(pasta)])
            resultado = json.loads((pasta / "resultado-verificacao.json").read_text())
            self.assertEqual(resultado["estado"], "inconclusivo")
            self.assertEqual(resultado["criterios"][0]["estado"], "inconclusivo")


if __name__ == "__main__":
    unittest.main()
