import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import resultado as r  # noqa: E402


def fazer_relatorio_pytest(*testes: dict, codigo: int = 0, erros_coleta: list | None = None) -> dict:
    return {"codigo_saida": codigo, "erros_coleta": erros_coleta or [], "testes": list(testes)}


def fazer_teste_pytest(call: str = "passed", tipo: str | None = None, setup: str = "passed") -> dict:
    fases = {"setup": {"desfecho": setup, "tipo": None}}
    if setup == "passed":
        fases["call"] = {"desfecho": call, "tipo": tipo}
    return {"id": "t::x", "fases": fases}


class TestPytest(unittest.TestCase):
    def test_tudo_passou(self) -> None:
        self.assertEqual(r.classificar_pytest("p", fazer_relatorio_pytest(fazer_teste_pytest())).estado,
                         "aprovado")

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

    def test_execucao_interrompida_e_inconclusivo(self) -> None:
        self.assertEqual(r.classificar_pytest("p", fazer_relatorio_pytest(fazer_teste_pytest(), codigo=2))
                         .estado, "inconclusivo")

    def test_relatorio_ausente_e_inconclusivo(self) -> None:
        self.assertEqual(r.classificar_pytest("p", None).estado, "inconclusivo")


class TestVitest(unittest.TestCase):
    def test_classificacao(self) -> None:
        ok = {"testes": [{"id": "a", "estado": "pass", "erro": None}]}
        assercao = {"testes": [{"id": "a", "estado": "fail", "erro": "AssertionError"}]}
        outro = {"testes": [{"id": "a", "estado": "fail", "erro": "TypeError"}]}
        pulado = {"testes": [{"id": "a", "estado": "skip", "erro": None}]}
        self.assertEqual(r.classificar_vitest("v", ok).estado, "aprovado")
        self.assertEqual(r.classificar_vitest("v", assercao).estado, "reprovado")
        self.assertEqual(r.classificar_vitest("v", outro).estado, "inconclusivo")
        self.assertEqual(r.classificar_vitest("v", pulado).estado, "inconclusivo")
        self.assertEqual(r.classificar_vitest("v", {"testes": []}).estado, "inconclusivo")
        self.assertEqual(r.classificar_vitest("v", None).estado, "inconclusivo")


class TestPlaywright(unittest.TestCase):
    def relatorio(self, status: str, afirmacoes: list | None = None) -> dict:
        return {"criterios": [{"criterio": "C6", "status": status,
                               "afirmacoes": afirmacoes or []}]}

    def test_passou(self) -> None:
        achado, criterios = r.classificar_playwright(self.relatorio("passed"), ["C6"])
        self.assertEqual(achado.estado, "aprovado")
        self.assertEqual(criterios[0]["estado"], "passou")

    def test_afirmacao_avaliada_e_reprovada_reprova(self) -> None:
        dados = self.relatorio("failed", [{"id": "empresa", "ok": False, "matcher": "toHaveText"}])
        self.assertEqual(r.classificar_playwright(dados, ["C6"])[0].estado, "reprovado")

    def test_falha_sem_afirmacao_avaliada_e_inconclusiva(self) -> None:
        dados = self.relatorio("failed", [{"id": "empresa", "ok": False, "matcher": None}])
        self.assertEqual(r.classificar_playwright(dados, ["C6"])[0].estado, "inconclusivo")

    def test_pulado_ou_timeout_e_inconclusivo(self) -> None:
        for status in ("skipped", "timedOut", "interrupted"):
            self.assertEqual(r.classificar_playwright(self.relatorio(status), ["C6"])[0].estado,
                             "inconclusivo")

    def test_criterio_nao_executado_e_inconclusivo(self) -> None:
        self.assertEqual(r.classificar_playwright({"criterios": []}, ["C6"])[0].estado,
                         "inconclusivo")

    def test_relatorio_ausente_e_inconclusivo(self) -> None:
        achado, criterios = r.classificar_playwright(None, ["C6"])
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

    def test_main_grava_manifesto_e_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            relatorio = pasta / "criterios.json"
            relatorio.write_text(json.dumps({"criterios": [
                {"criterio": "C6", "status": "passed", "afirmacoes": []}]}))
            r.main(["--job", "verificacao", "--sha", "a" * 40, "--run-id", "1",
                    "--run-attempt", "1", "--fase", "checkout=success",
                    "--playwright", str(relatorio), "--criterio", "C6",
                    "--manifesto", str(pasta / "manifesto.json"), "--saida", str(pasta)])
            resultado = json.loads((pasta / "resultado-verificacao.json").read_text())
            self.assertEqual(resultado["estado"], "aprovado")
            self.assertEqual(len(resultado["manifesto_sha256"]), 64)
            manifesto = json.loads((pasta / "manifesto.json").read_text())
            self.assertEqual(manifesto["estado"], "aprovado")
            self.assertEqual(manifesto["criterios"][0]["estado"], "passou")


if __name__ == "__main__":
    unittest.main()
