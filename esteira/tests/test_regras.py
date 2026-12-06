"""Fase 8 (decisão 0013): os controles do CODEOWNERS e do mesclar.sh são os mesmos, e o conferidor de rulesets."""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import regras  # noqa: E402

RAIZ = Path(__file__).resolve().parents[2]


def padrao_do_mesclar() -> re.Pattern:
    linha = next(linha for linha in (RAIZ / "esteira/bin/mesclar.sh").read_text().splitlines() if linha.startswith("padrao='"))
    return re.compile(linha.split("'")[1])


def donos() -> list[str]:
    linhas = (RAIZ / ".github/CODEOWNERS").read_text().splitlines()
    return [linha.split()[0] for linha in linhas if linha.strip() and not linha.startswith("#")]


def tem_dono(caminho: str) -> bool:
    """O subconjunto do CODEOWNERS que a lista usa: caminhos a partir da raiz, pasta com barra no fim ou arquivo exato."""
    for padrao in donos():
        relativo = padrao.lstrip("/")
        if (padrao.endswith("/") and caminho.startswith(relativo)) or caminho == relativo:
            return True
    return False


class TestControles(unittest.TestCase):
    def test_codeowners_so_usa_o_formato_simples(self):
        for padrao in donos():
            self.assertTrue(padrao.startswith("/") and "*" not in padrao, padrao)
        linhas = [linha.split() for linha in (RAIZ / ".github/CODEOWNERS").read_text().splitlines() if linha.strip() and not linha.startswith("#")]
        self.assertTrue(linhas)
        self.assertEqual({tuple(linha[1:]) for linha in linhas}, {("@MarcioHenriqueVS",)})

    def test_codeowners_e_mesclar_classificam_igual(self):
        feito = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(RAIZ), "ls-files"], capture_output=True, text=True, check=True)
        arquivos = [a for a in feito.stdout.splitlines() if a] + [
            ".github/CODEOWNERS", ".github/pull_request_template.md", ".github/workflows/novo.yml", "esteira/bin/novo.py",
            "app/backend/uv.lock", "app/frontend/package-lock.json", "app/frontend/src/App.tsx", "app/backend/src/x.py",
            "docker-compose.yml", "docker-compose.override.yml", "e2e/tests/novo.spec.ts", "docs/decisoes/0099.md",
            "docs/guias/novo.md"]
        mesclar = padrao_do_mesclar()
        divergentes = [a for a in arquivos if bool(mesclar.search(a)) != tem_dono(a)]
        self.assertEqual(divergentes, [])
        self.assertTrue(tem_dono(".github/CODEOWNERS") and tem_dono("app/frontend/package-lock.json") and tem_dono("docs/guias/backend.md"))
        self.assertFalse(tem_dono("app/frontend/src/App.tsx") or tem_dono("docker-compose.override.yml"))


DESEJADO = json.loads((RAIZ / "esteira/regras/main.json").read_text())


def vivo(**mudancas):
    copia = json.loads(json.dumps(DESEJADO))
    copia.update(id=1, source_type="Repository", current_user_can_bypass="never")  # campos de leitura, fora da comparação
    copia.update(mudancas)
    return copia


class TestConferencia(unittest.TestCase):
    def test_igual(self):
        self.assertEqual(regras.comparar(DESEJADO, vivo()), [])

    def test_parametro_que_o_versionado_nao_declara_e_diferenca(self):
        controles = json.loads((RAIZ / "esteira/regras/controles.json").read_text())
        com_revisores = json.loads(json.dumps(controles))
        com_revisores["rules"][0]["parameters"]["required_reviewers"] = [{"file_patterns": ["*"], "minimum_approvals": 1}]
        self.assertEqual(len(regras.comparar(controles, com_revisores)), 1)
        novo = json.loads(json.dumps(controles))
        novo["rules"][0]["parameters"]["campo_novo"] = True
        self.assertIn("a mais no GitHub", regras.comparar(controles, novo)[0])

    def test_diferencas(self):
        self.assertEqual(regras.comparar(DESEJADO, None), ["ausente no GitHub"])
        self.assertEqual(regras.comparar(DESEJADO, vivo(enforcement="evaluate")), ['enforcement: esperado "active", está "evaluate"'])
        sem_status = vivo(rules=[r for r in vivo()["rules"] if r["type"] != "required_status_checks"])
        self.assertEqual(regras.comparar(DESEJADO, sem_status), ["regra required_status_checks: ausente"])
        a_mais = vivo(rules=vivo()["rules"] + [{"type": "update"}])
        self.assertEqual(regras.comparar(DESEJADO, a_mais), ["regra update: a mais no GitHub"])
        com_bypass = vivo(bypass_actors=[{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}])
        self.assertEqual(len(regras.comparar(DESEJADO, com_bypass)), 1)
        metodos = vivo()
        for regra in metodos["rules"]:
            if regra["type"] == "pull_request":
                regra["parameters"]["allowed_merge_methods"] = ["merge", "squash"]
        self.assertIn("allowed_merge_methods", regras.comparar(DESEJADO, metodos)[0])

    def test_bypass_que_a_leitura_nao_mostra_e_nao_verificavel(self):
        sem = vivo()
        sem.pop("bypass_actors")
        for leitura in (sem, vivo(bypass_actors=None)):
            (diferenca,) = regras.comparar(DESEJADO, leitura)
            self.assertIn(regras.NAO_VERIFICAVEL, diferenca)

    def test_os_dois_rulesets_versionados(self):
        controles = json.loads((RAIZ / "esteira/regras/controles.json").read_text())
        (pr,) = controles["rules"]
        self.assertEqual((pr["type"], pr["parameters"]["require_code_owner_review"], pr["parameters"]["required_approving_review_count"]),
                         ("pull_request", True, 0))
        self.assertEqual(controles["bypass_actors"], [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"}])
        principal = next(r for r in DESEJADO["rules"] if r["type"] == "pull_request")["parameters"]
        self.assertEqual(set(pr["parameters"]), set(principal))  # os dois declaram todos os parâmetros
        self.assertEqual(pr["parameters"]["required_reviewers"], [])
        self.assertEqual(DESEJADO["bypass_actors"], [])  # a decisão obrigatória nunca se contorna
        status = next(r for r in DESEJADO["rules"] if r["type"] == "required_status_checks")["parameters"]
        self.assertEqual((status["required_status_checks"], status["strict_required_status_checks_policy"]),
                         ([{"context": "decisao", "integration_id": 15368}], True))


if __name__ == "__main__":
    unittest.main()
