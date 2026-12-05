"""O4: mapeamento das execuções reais da esteira, sem rede."""

from __future__ import annotations

import unittest

from observatorio.coletor.evento import fases_do_processo, validar_lote
from observatorio.coletor.github import eventos_do_github

URL = "https://github.com/x/y"

PRS = [
    {"number": 1, "title": "M0", "html_url": f"{URL}/pull/1", "head": {"ref": "m0", "repo": {"full_name": "x/y"}}, "base": {"ref": "main"}, "state": "closed",
     "merge_commit_sha": f"{11:040d}",
     "created_at": "2026-11-29T10:00:00Z", "merged_at": "2026-11-30T00:59:37Z", "closed_at": "2026-11-30T00:59:37Z"},
    {"number": 2, "title": "Credenciais", "html_url": f"{URL}/pull/2", "head": {"ref": "cred", "repo": {"full_name": "x/y"}}, "state": "open",
     "created_at": "2026-11-29T12:00:00Z", "merged_at": None, "closed_at": None},
]


def execucao(ident, evento, branch, criada, mensagem=""):
    return {"id": ident, "event": evento, "head_branch": branch, "created_at": criada, "run_attempt": 1,
            "head_sha": f"{ident:040d}", "html_url": f"{URL}/actions/runs/{ident}", "status": "completed",
            "head_commit": {"message": mensagem}, "head_repository": {"full_name": "x/y"}}


def job(ident, nome, conclusao, inicio="2026-11-29T11:00:00Z", fim="2026-11-29T11:04:00Z", status="completed"):
    return {"id": ident, "name": nome, "status": status, "conclusion": conclusao, "started_at": inicio,
            "completed_at": fim, "html_url": f"{URL}/actions/runs/0/job/{ident}"}


EXECUCOES = [
    execucao(10, "pull_request", "m0", "2026-11-29T11:00:00Z"),
    execucao(11, "push", "main", "2026-11-30T01:00:00Z", "M0: esteira mínima (#1)\n\ncorpo com (#2)"),
    execucao(12, "workflow_dispatch", "main", "2026-11-30T02:00:00Z"),
    execucao(13, "pull_request", "cred", "2026-11-30T03:00:00Z"),
]
JOBS = {
    10: [job(101, "candidata", "success"), job(102, "backend", "success"), job(103, "frontend", "success"),
         job(104, "verificacao", "failure"), job(105, "decisao", "failure")],
    11: [job(111, "backend", "success"), job(112, "decisao", "success")],
    12: [job(121, "verificacao", "failure"), job(122, "decisao", "failure")],
    13: [job(131, "backend", "cancelled"), job(132, "frontend", None, fim=None, status="in_progress")],
}
JOBS = {(k, 1): v for k, v in JOBS.items()}
DECISOES = {
    10: {"resultado": "inconclusivo", "motivo": "verificacao: manifesto ausente", "simulacao": None,
         "checks": [{"check": "backend", "estado": "aprovado", "motivo": "ok"},
                    {"check": "frontend", "estado": "aprovado", "motivo": "ok"},
                    {"check": "verificacao", "estado": "inconclusivo", "motivo": "manifesto ausente"}]},
    11: {"resultado": "aprovado", "motivo": "tudo aprovado", "simulacao": None,
         "checks": [{"check": "backend", "estado": "aprovado", "motivo": "ok"}]},
    12: {"resultado": "reprovado", "motivo": "falha obrigatória", "simulacao": "falha",
         "checks": [{"check": "verificacao", "estado": "reprovado", "motivo": "C6: afirmação reprovada"}]},
    13: None,
}
DECISOES = {(k, 1): v for k, v in DECISOES.items()}


class TestMapeamento(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.eventos = eventos_do_github(PRS, EXECUCOES, JOBS, DECISOES)
        cls.por_id = {e["id"]: e for e in cls.eventos}

    def resumo(self, ident):
        e = self.por_id[ident]
        return (e["tarefa"]["id"], e["fase"], e["participante"]["tipo"], e["participante"]["nome"], e["resultado"])

    def test_todos_dentro_do_contrato(self):
        validar_lote(self.eventos, fases_do_processo())

    def test_pr_aberto_e_mesclado(self):
        self.assertEqual(self.resumo("gh-pr-1-aberto"), ("PR-1", "implementa", "humano", "autor do PR", "info"))
        self.assertEqual(self.resumo("gh-pr-1-mesclado"), ("PR-1", "integra", "bot", "GitHub", "ok"))
        self.assertEqual(self.por_id["gh-pr-1-mesclado"]["fecha_tarefa"], "integrada")
        self.assertNotIn("gh-pr-2-mesclado", self.por_id)

    def test_jobs_de_pr_seguem_a_tabela_e_a_decisao(self):
        self.assertEqual(self.resumo("gh-10-1-101"), ("PR-1", "valida", "bot", "candidata", "ok"))
        self.assertEqual(self.resumo("gh-10-1-102"), ("PR-1", "valida", "teste", "backend", "ok"))
        # O job falhou, mas o check da decisão diz inconclusivo: vale a decisão.
        self.assertEqual(self.resumo("gh-10-1-104"), ("PR-1", "verifica", "teste", "verificação", "inconclusivo"))
        self.assertEqual(self.por_id["gh-10-1-104"]["motivo"], "manifesto ausente")
        decisao = self.por_id["gh-10-1-105"]
        self.assertEqual(self.resumo("gh-10-1-105"), ("PR-1", "verifica", "regra", "política de avanço", "inconclusivo"))
        self.assertEqual(decisao["motivo"], "verificacao: manifesto ausente")
        self.assertTrue(decisao["acao"].endswith("inconclusivo"))

    def test_push_na_main_vai_para_integra_e_liga_ao_pr_pelo_sha_do_merge(self):
        for ident in ("gh-11-1-111", "gh-11-1-112"):
            evento = self.por_id[ident]
            self.assertEqual((evento["tarefa"]["id"], evento["fase"]), ("PR-1", "integra"))
            self.assertTrue(evento["acao"].startswith("CI pós-merge: "))
        self.assertEqual(self.por_id["gh-11-1-112"]["resultado"], "ok")

    def test_disparo_manual_vira_simulacao_marcada(self):
        evento = self.por_id["gh-12-1-121"]
        self.assertEqual(evento["tarefa"], {"id": "SIM-12", "titulo": "Simulação: falha", "tipo": "simulacao",
                                            "url": f"{URL}/actions/runs/12"})
        self.assertTrue(evento["simulacao"])
        self.assertEqual(evento["resultado"], "falha")

    def test_sem_decisao_usa_a_conclusao_do_job(self):
        self.assertEqual(self.resumo("gh-13-1-131"), ("PR-2", "valida", "teste", "backend", "cancelado"))
        andamento = self.por_id["gh-13-1-132"]
        self.assertEqual((andamento["resultado"], andamento["fim"]), ("em_andamento", None))

    def test_evidencia_e_referencia_da_execucao(self):
        evento = self.por_id["gh-10-1-102"]
        self.assertEqual(evento["ref"], {"sha": f"{10:040d}", "execucao": "10", "tentativa": "1", "pr": "1"})
        self.assertTrue(evento["evidencias"][0]["url"].startswith("https://"))

    def test_card_so_e_ligado_com_a_branch_na_convencao_e_do_proprio_repositorio(self):
        def refs(branch, repo_da_branch="x/y", sha_do_merge=None, mensagem="Reserva (#7)"):
            pr = {"number": 7, "title": "Reserva", "html_url": f"{URL}/pull/7", "state": "closed", "base": {"ref": "main"},
                  "head": {"ref": branch, "repo": {"full_name": repo_da_branch}}, "created_at": "2026-12-02T10:00:00Z",
                  "merged_at": "2026-12-02T12:00:00Z", "closed_at": "2026-12-02T12:00:00Z", "merge_commit_sha": sha_do_merge}
            execucoes = [execucao(20, "pull_request", branch, "2026-12-02T10:05:00Z"),
                         execucao(21, "push", "main", "2026-12-02T12:01:00Z", mensagem)]
            jobs = {(20, 1): [job(201, "backend", "success")], (21, 1): [job(211, "backend", "success")]}
            eventos = eventos_do_github([pr], execucoes, jobs, {}, repo="x/y")
            validar_lote(eventos, fases_do_processo())
            return {e["id"]: e["ref"].get("card") for e in eventos}, {e["tarefa"]["id"] for e in eventos}

        cards, tarefas = refs("LAB-12-reserva-de-estoque", sha_do_merge=f"{21:040d}")
        self.assertEqual(set(cards.values()), {"LAB-12"})  # PR, execução do PR e CI pós-merge conferido pelo SHA
        self.assertEqual(tarefas, {"PR-7"})  # a identidade de origem continua sendo o PR
        eventos = eventos_do_github([dict(PRS[0], merge_commit_sha=None)], [EXECUCOES[1]], {(11, 1): JOBS[(11, 1)]}, {}, repo="x/y")
        pos_merge = [e for e in eventos if e["id"].startswith("gh-11-")]  # achado só pelo "(#1)" do commit
        self.assertEqual({(e["tarefa"]["id"], e["ref"].get("pr"), e["ref"].get("card")) for e in pos_merge},
                         {(f"MAIN-{11:040d}"[:12], "1", None)})
        for fora_da_convencao in ("lab-12-reserva", "LAB-12", "LAB-12_reserva", "feature/LAB-12-reserva", "LAB-12-Reserva"):
            self.assertEqual(set(refs(fora_da_convencao)[0].values()), {None}, fora_da_convencao)
        self.assertEqual(set(refs("LAB-12-reserva", repo_da_branch="outro/fork")[0].values()), {None})

    def test_execucao_de_fork_nao_entra_no_pr_nem_no_card_de_outro_repositorio(self):
        pr = {"number": 7, "title": "Reserva", "html_url": f"{URL}/pull/7", "state": "open", "base": {"ref": "main"},
              "head": {"ref": "LAB-12-reserva", "repo": {"full_name": "x/y"}}, "created_at": "2026-12-02T10:00:00Z",
              "merged_at": None, "closed_at": None}
        do_fork = dict(execucao(30, "pull_request", "LAB-12-reserva", "2026-12-02T10:05:00Z"), head_repository={"full_name": "outro/fork"})
        decisao = {"resultado": "aprovado", "motivo": "ok", "pr": "7", "checks": []}  # o artefato do fork diz que é do PR 7
        eventos = eventos_do_github([pr], [do_fork], {(30, 1): [job(301, "backend", "success")]}, {(30, 1): decisao}, repo="x/y")
        da_execucao = next(e for e in eventos if e["id"] == "gh-30-1-301")
        self.assertEqual((da_execucao["tarefa"]["id"], da_execucao["ref"].get("pr"), da_execucao["ref"].get("card")), ("EXEC-30", None, None))


if __name__ == "__main__":
    unittest.main()
