import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import decidir  # noqa: E402

SHA = "a" * 40
OUTRO_SHA = "b" * 40
EXECUCAO = decidir.Execucao(sha=SHA, run_id="100", run_attempt="1", pr="1")
POLITICA = {
    "versao": "teste",
    "checks": [
        {"nome": "backend", "obrigatorio": True},
        {"nome": "verificacao", "obrigatorio": True, "criterios_obrigatorios": ["C6"],
         "exige_manifesto": True},
        {"nome": "opcional", "obrigatorio": False},
    ],
}


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.raiz = Path(self._tmp.name)
        self.resultados = self.raiz / "resultados"
        self.evidencias = self.raiz / "evidencias"
        self.resultados.mkdir()
        self.evidencias.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def gravar(self, nome: str, estado: str, **extra) -> dict:
        conteudo = {"job": nome, "sha": SHA, "run_id": "100", "run_attempt": "1",
                    "estado": estado, "motivo": f"{nome} {estado}"}
        conteudo.update(extra)
        (self.resultados / f"resultado-{nome}.json").write_text(json.dumps(conteudo))
        return conteudo

    def manifesto_padrao(self, estado: str = "aprovado", criterio: str = "passou") -> dict:
        return {"sha_esperado": SHA, "run_id": "100", "run_attempt": "1", "estado": estado,
                "motivo": "m", "simulacao": "nenhuma", "sha_observado_api": SHA,
                "sha_observado_web": SHA, "semente_planejada": "m0-v1",
                "semente_observada": "m0-v1", "politica_versao": "teste",
                "criterios": [{"criterio": "C6", "estado": criterio}]}

    def gravar_verificacao(self, estado: str = "aprovado", criterio: str = "passou",
                           manifesto: dict | None = None, hash_errado: bool = False,
                           criterios_resultado: object = None) -> None:
        manifesto = manifesto or self.manifesto_padrao(estado, criterio)
        pasta = self.evidencias / "evidencia-verificacao-1"
        pasta.mkdir(exist_ok=True)
        conteudo = json.dumps(manifesto).encode()
        (pasta / "manifesto.json").write_bytes(conteudo)
        digest = "0" * 64 if hash_errado else hashlib.sha256(conteudo).hexdigest()
        criterios = (criterios_resultado if criterios_resultado is not None
                     else [{"criterio": "C6", "estado": criterio}])
        self.gravar("verificacao", estado, manifesto_sha256=digest, criterios=criterios)

    def decidir(self, politica=POLITICA, execucao=EXECUCAO) -> decidir.Decisao:
        return decidir.decidir(politica, self.resultados, self.evidencias, execucao)


class TestDecisor(Base):
    def test_tudo_aprovado(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao()
        self.assertEqual(self.decidir().resultado, "aprovado")

    def test_falha_obrigatoria_reprova(self) -> None:
        self.gravar("backend", "reprovado")
        self.gravar_verificacao()
        self.assertEqual(self.decidir().resultado, "reprovado")

    def test_falha_comprovada_prevalece_sobre_evidencia_ausente(self) -> None:
        self.gravar("backend", "reprovado")
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "reprovado")
        self.assertIn("verificacao: evidência ausente", decisao.motivo)

    def test_evidencia_ausente_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado")
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_evidencia_de_outra_versao_nao_conta_nem_como_reprovacao(self) -> None:
        self.gravar("backend", "reprovado", sha=OUTRO_SHA)
        self.gravar_verificacao()
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("outra versão", decisao.motivo)

    def test_evidencia_de_outra_tentativa_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado", run_attempt="2")
        self.gravar_verificacao()
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("outra tentativa", decisao.motivo)

    def test_evidencia_de_outra_execucao_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado", run_id="99")
        self.gravar_verificacao()
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_evidencia_de_outro_job_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado", job="frontend")
        self.gravar_verificacao()
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_estado_de_tipo_invalido_nao_derruba_o_decisor(self) -> None:
        self.gravar("backend", ["aprovado"])  # type: ignore[arg-type]
        self.gravar_verificacao()
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("estado inválido", decisao.motivo)

    def test_resultado_sem_motivo_e_inconclusivo(self) -> None:
        self.gravar("backend", "aprovado", motivo=None)
        self.gravar_verificacao()
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_json_ilegivel_e_inconclusivo(self) -> None:
        (self.resultados / "resultado-backend.json").write_text("{quebrado")
        self.gravar_verificacao()
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_criterio_obrigatorio_ausente_e_inconclusivo(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao()
        dados = json.loads((self.resultados / "resultado-verificacao.json").read_text())
        dados["criterios"] = []
        (self.resultados / "resultado-verificacao.json").write_text(json.dumps(dados))
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("C6", decisao.motivo)

    def test_aprovado_sem_criterio_passar_e_inconclusivo(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao(estado="aprovado", criterio="inconclusivo")
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_manifesto_ausente_e_inconclusivo(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao()
        (self.evidencias / "evidencia-verificacao-1" / "manifesto.json").unlink()
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_manifesto_com_hash_diferente_e_inconclusivo(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao(hash_errado=True)
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("hash", decisao.motivo)

    def test_manifesto_de_outra_tentativa_e_inconclusivo(self) -> None:
        self.gravar("backend", "aprovado")
        manifesto = self.manifesto_padrao()
        manifesto["run_attempt"] = "2"
        self.gravar_verificacao(manifesto=manifesto)
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_manifesto_sem_campos_obrigatorios_e_inconclusivo(self) -> None:
        self.gravar("backend", "aprovado")
        manifesto = self.manifesto_padrao()
        del manifesto["motivo"]
        self.gravar_verificacao(manifesto=manifesto)
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_aprovacao_sem_shas_observados_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado")
        manifesto = self.manifesto_padrao()
        manifesto["sha_observado_web"] = None
        self.gravar_verificacao(manifesto=manifesto)
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("SHAs observados", decisao.motivo)

    def test_aprovacao_com_semente_diferente_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado")
        manifesto = self.manifesto_padrao()
        manifesto["semente_observada"] = "outra"
        self.gravar_verificacao(manifesto=manifesto)
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_aprovacao_sem_sementes_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado")
        manifesto = self.manifesto_padrao()
        manifesto["semente_planejada"] = None
        manifesto["semente_observada"] = None
        self.gravar_verificacao(manifesto=manifesto)
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("semente", decisao.motivo)

    def test_aprovacao_com_manifesto_de_outra_versao_da_politica_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado")
        manifesto = self.manifesto_padrao()
        manifesto["politica_versao"] = "outra"
        self.gravar_verificacao(manifesto=manifesto)
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "inconclusivo")
        self.assertIn("versão da política", decisao.motivo)

    def test_reprovacao_aceita_valores_observados_ausentes(self) -> None:
        self.gravar("backend", "aprovado")
        manifesto = self.manifesto_padrao("reprovado", "reprovado")
        manifesto["sha_observado_api"] = None
        manifesto["semente_observada"] = None
        self.gravar_verificacao("reprovado", "reprovado", manifesto=manifesto)
        self.assertEqual(self.decidir().resultado, "reprovado")

    def test_criterios_do_manifesto_divergentes_sao_inconclusivos(self) -> None:
        self.gravar("backend", "aprovado")
        manifesto = self.manifesto_padrao()
        manifesto["criterios"] = [{"criterio": "C6", "estado": "inconclusivo"}]
        self.gravar_verificacao(manifesto=manifesto)
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_criterio_com_identificador_de_tipo_invalido_nao_derruba_o_decisor(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao(criterios_resultado=[{"criterio": ["C6"], "estado": "passou"}])
        decisao = self.decidir()
        self.assertEqual(decisao.resultado, "inconclusivo")

    def test_criterio_repetido_e_inconclusivo(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao(criterios_resultado=[{"criterio": "C6", "estado": "passou"},
                                                     {"criterio": "C6", "estado": "passou"}])
        self.assertEqual(self.decidir().resultado, "inconclusivo")

    def test_decisao_registra_a_base(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao()
        execucao = decidir.Execucao(sha=SHA, run_id="100", run_attempt="1", pr="1",
                                    base_sha=OUTRO_SHA)
        self.assertEqual(self.decidir(execucao=execucao).base_sha, OUTRO_SHA)

    def test_check_nao_obrigatorio_e_ignorado(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao()
        self.gravar("opcional", "reprovado")
        self.assertEqual(self.decidir().resultado, "aprovado")

    def test_politica_invalida_e_inconclusiva(self) -> None:
        decisao = decidir.decidir(ValueError("sem versao"), self.resultados, self.evidencias,
                                  EXECUCAO)
        self.assertEqual(decisao.resultado, "inconclusivo")

    def test_candidata_nao_identificada_e_inconclusiva(self) -> None:
        self.gravar("backend", "aprovado")
        self.gravar_verificacao()
        execucao = decidir.Execucao(sha="", run_id="100", run_attempt="1")
        self.assertEqual(self.decidir(execucao=execucao).resultado, "inconclusivo")


class TestPolitica(Base):
    def escrever(self, texto: str) -> Path:
        caminho = self.raiz / "p.toml"
        caminho.write_text(texto)
        return caminho

    def test_rejeita_campos_faltando(self) -> None:
        with self.assertRaises(ValueError):
            decidir.carregar_politica(self.escrever('versao = "x"\n'))

    def test_rejeita_politica_sem_check_obrigatorio(self) -> None:
        with self.assertRaises(ValueError):
            decidir.carregar_politica(self.escrever(
                'versao = "x"\n[[checks]]\nnome = "a"\nobrigatorio = false\n'))

    def test_rejeita_criterios_mal_formados(self) -> None:
        with self.assertRaises(ValueError):
            decidir.carregar_politica(self.escrever(
                'versao = "x"\n[[checks]]\nnome = "a"\nobrigatorio = true\n'
                'criterios_obrigatorios = "C6"\n'))

    def test_rejeita_afirmacoes_mal_formadas(self) -> None:
        with self.assertRaises(ValueError):
            decidir.carregar_politica(self.escrever(
                'versao = "x"\n[[checks]]\nnome = "a"\nobrigatorio = true\n'
                'afirmacoes_obrigatorias = { C6 = "usuario" }\n'))

    def test_politica_do_repositorio_e_valida(self) -> None:
        raiz = Path(__file__).resolve().parents[1]
        politica = decidir.carregar_politica(raiz / "politicas" / "avanco.toml")
        verificacao = next(c for c in politica["checks"] if c["nome"] == "verificacao")
        self.assertEqual(verificacao["criterios_obrigatorios"], ["C6"])
        self.assertTrue(verificacao["exige_manifesto"])

    def test_main_grava_json_e_devolve_codigo_nao_zero_quando_inconclusivo(self) -> None:
        politica = self.escrever('versao = "x"\n[[checks]]\nnome = "backend"\nobrigatorio = true\n')
        saida = self.raiz / "saida"
        codigo = decidir.main([
            "--politica", str(politica), "--resultados", str(self.resultados),
            "--evidencias", str(self.evidencias), "--sha", SHA, "--run-id", "100",
            "--run-attempt", "1", "--saida", str(saida)])
        self.assertEqual(codigo, 2)
        self.assertEqual(json.loads((saida / "decisao.json").read_text())["resultado"],
                         "inconclusivo")


if __name__ == "__main__":
    unittest.main()
