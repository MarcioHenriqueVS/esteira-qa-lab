import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import decidir  # noqa: E402
import resultado  # noqa: E402

SHA = "a" * 40
OUTRO_SHA = "b" * 40
POLITICA = {
    "versao": "teste",
    "checks": [
        {"nome": "backend", "obrigatorio": True},
        {"nome": "frontend", "obrigatorio": True},
        {"nome": "opcional", "obrigatorio": False},
    ],
}


class TestDecisor(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def gravar(self, nome: str, estado: str, sha: str = SHA) -> None:
        conteudo = {"job": nome, "sha": sha, "estado": estado, "motivo": f"{nome} {estado}"}
        (self.pasta / f"resultado-{nome}.json").write_text(json.dumps(conteudo))

    def test_tudo_aprovado(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar("frontend", "aprovado")
        self.assertEqual(decidir.decidir(POLITICA, self.pasta, SHA).resultado, "aprovado")

    def test_falha_obrigatoria_reprova(self) -> None:
        self.gravar("backend", "reprovado")
        self.gravar("frontend", "aprovado")
        self.assertEqual(decidir.decidir(POLITICA, self.pasta, SHA).resultado, "reprovado")

    def test_falha_comprovada_prevalece_sobre_evidencia_ausente(self) -> None:
        self.gravar("backend", "reprovado")
        decisao = decidir.decidir(POLITICA, self.pasta, SHA)
        self.assertEqual(decisao.resultado, "reprovado")
        self.assertIn("frontend: evidência ausente", decisao.motivo)

    def test_evidencia_ausente_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado")
        decisao = decidir.decidir(POLITICA, self.pasta, SHA)
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("frontend: evidência ausente", decisao.motivo)

    def test_evidencia_de_outra_versao_nao_conta_nem_como_reprovacao(self) -> None:
        self.gravar("backend", "reprovado", sha=OUTRO_SHA)
        self.gravar("frontend", "aprovado")
        decisao = decidir.decidir(POLITICA, self.pasta, SHA)
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("outra versão", decisao.motivo)

    def test_job_inconclusivo_deixa_inconclusivo(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar("frontend", "inconclusivo")
        self.assertEqual(decidir.decidir(POLITICA, self.pasta, SHA).resultado, "inconclusivo")

    def test_estado_invalido_e_inconclusivo(self) -> None:
        self.gravar("backend", "talvez")
        self.gravar("frontend", "aprovado")
        self.assertEqual(decidir.decidir(POLITICA, self.pasta, SHA).resultado, "inconclusivo")

    def test_json_ilegivel_e_inconclusivo(self) -> None:
        (self.pasta / "resultado-backend.json").write_text("{quebrado")
        self.gravar("frontend", "aprovado")
        self.assertEqual(decidir.decidir(POLITICA, self.pasta, SHA).resultado, "inconclusivo")

    def test_check_nao_obrigatorio_e_ignorado(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar("frontend", "aprovado")
        self.gravar("opcional", "reprovado")
        self.assertEqual(decidir.decidir(POLITICA, self.pasta, SHA).resultado, "aprovado")

    def test_politica_invalida_e_inconclusiva(self) -> None:
        decisao = decidir.decidir(ValueError("sem versao"), self.pasta, SHA)
        self.assertEqual(decisao.resultado, "inconclusivo")

    def test_candidata_nao_identificada_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar("frontend", "aprovado")
        self.assertEqual(decidir.decidir(POLITICA, self.pasta, "").resultado, "inconclusivo")

    def test_carregar_politica_rejeita_campos_faltando(self) -> None:
        caminho = self.pasta / "p.toml"
        caminho.write_text('versao = "x"\n')
        with self.assertRaises(ValueError):
            decidir.carregar_politica(caminho)

    def test_politica_do_repositorio_e_valida(self) -> None:
        raiz = Path(__file__).resolve().parents[1]
        politica = decidir.carregar_politica(raiz / "politicas" / "avanco.toml")
        self.assertTrue(all(c["obrigatorio"] for c in politica["checks"]))

    def test_codigo_de_saida_segue_o_resultado(self) -> None:
        self.gravar("backend", "aprovado")
        politica = self.pasta / "p.toml"
        politica.write_text(
            'versao = "t"\n[[checks]]\nnome = "backend"\nobrigatorio = true\n'
        )
        saida = self.pasta / "saida"
        codigo = decidir.main(
            ["--politica", str(politica), "--resultados", str(self.pasta),
             "--sha", SHA, "--saida", str(saida)]
        )
        self.assertEqual(codigo, 0)
        self.assertEqual(json.loads((saida / "decisao.json").read_text())["resultado"],
                         "aprovado")


class TestResultado(unittest.TestCase):
    def test_preparacao_falha_e_inconclusivo(self) -> None:
        estado, _ = resultado.estado_de([("checkout", "success"), ("ambiente", "failure")],
                                        [("smoke", "skipped")])
        self.assertEqual(estado, "inconclusivo")

    def test_execucao_falha_e_reprovado(self) -> None:
        estado, _ = resultado.estado_de([("checkout", "success")], [("testes", "failure")])
        self.assertEqual(estado, "reprovado")

    def test_execucao_cancelada_e_inconclusivo(self) -> None:
        estado, _ = resultado.estado_de([("checkout", "success")], [("testes", "cancelled")])
        self.assertEqual(estado, "inconclusivo")

    def test_sem_execucao_e_inconclusivo(self) -> None:
        estado, _ = resultado.estado_de([("checkout", "success")], [])
        self.assertEqual(estado, "inconclusivo")

    def test_tudo_certo_e_aprovado(self) -> None:
        estado, _ = resultado.estado_de([("checkout", "success")], [("testes", "success")])
        self.assertEqual(estado, "aprovado")


if __name__ == "__main__":
    unittest.main()
