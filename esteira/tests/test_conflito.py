"""Check de resolução de conflito (coleta e lado confiável) e agente consultivo da fase 6."""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import agente_pr  # noqa: E402
import analise  # noqa: E402
import conflito  # noqa: E402
import conflito_pr as cp  # noqa: E402
import resultado  # noqa: E402
from test_aceite_pr import REPO, SHA, pr, run  # noqa: E402


def git(repo: Path, *args: str) -> str:
    feito = subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                           capture_output=True, text=True, check=False)
    return feito.stdout.strip()


class Repo:
    """Repositório sintético: base com um arquivo e um teste; a branch `feat` parte dela."""

    def __init__(self, pasta: str):
        self.raiz = Path(pasta)
        git(self.raiz, "init", "-q", "-b", "main", ".")
        self.gravar("f.txt", "a\nb\nc\n")
        self.gravar("tests/test_a.py", "def test_a():\n    assert soma(1, 1) == 2\n")
        self.commit("base")
        git(self.raiz, "checkout", "-q", "-b", "feat")

    def gravar(self, caminho: str, texto: str) -> None:
        destino = self.raiz / caminho
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto)

    def commit(self, mensagem: str) -> str:
        git(self.raiz, "add", "-A")
        git(self.raiz, "commit", "-q", "-m", mensagem)
        return git(self.raiz, "rev-parse", "HEAD")

    def na_main(self, caminho: str, texto: str, mensagem: str) -> None:
        git(self.raiz, "checkout", "-q", "main")
        self.gravar(caminho, texto)
        self.commit(mensagem)
        git(self.raiz, "checkout", "-q", "feat")

    def analisar(self) -> dict:
        return conflito.analisar(self.raiz, git(self.raiz, "rev-parse", "main"), git(self.raiz, "rev-parse", "feat"))


class TestColeta(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.repo = Repo(self.pasta.name)

    def test_merge_resolvido_a_mao_vira_item_e_o_id_resiste_a_commit_novo(self):
        self.repo.gravar("f.txt", "a\nB-feat\nc\n")
        self.repo.commit("feat muda")
        self.repo.na_main("f.txt", "a\nB-main\nc\n", "main muda (#3)")
        git(self.repo.raiz, "merge", "-q", "main")  # conflito
        self.repo.gravar("f.txt", "a\nB-feat\nc\n")  # resolvido ficando só com o lado da branch
        self.repo.commit("merge da main")
        saida = self.repo.analisar()
        (item,) = saida["achados"]
        self.assertEqual((saida["erro"], saida["atualizada"], [m["tipo"] for m in saida["merges"]]), (None, True, ["atualizacao"]))
        self.assertEqual((item["tipo"], item["arquivo"], item["teste"]), ("resolucao-a-revisar", "f.txt", False))
        self.assertIn("B-main", item["trecho"])
        self.assertEqual([c["assunto"] for c in item["commits_da_main"]], ["main muda (#3)"])
        self.assertRegex(item["id"], r"^K-[0-9a-f]{10}$")
        self.repo.gravar("novo.txt", "x\n")
        self.repo.commit("commit depois do merge")
        self.assertEqual([a["id"] for a in self.repo.analisar()["achados"]], [item["id"]])

    def test_merge_limpo_e_branch_sem_merge_nao_geram_item(self):
        self.repo.gravar("outro.txt", "x\n")
        self.repo.commit("feat acrescenta")
        self.assertEqual(self.repo.analisar()["achados"], [])
        self.repo.na_main("f.txt", "a\nb\nc\nd\n", "main muda")
        git(self.repo.raiz, "merge", "-q", "--no-edit", "main")
        saida = self.repo.analisar()
        self.assertEqual((saida["achados"], [m["tipo"] for m in saida["merges"]]), ([], ["atualizacao"]))

    def test_merge_de_outra_branch_e_item(self):
        git(self.repo.raiz, "checkout", "-q", "-b", "outra", "main")
        self.repo.gravar("outra.txt", "x\n")
        self.repo.commit("outra")
        git(self.repo.raiz, "checkout", "-q", "feat")
        self.repo.gravar("feat.txt", "x\n")
        self.repo.commit("feat")
        git(self.repo.raiz, "merge", "-q", "--no-edit", "outra")
        saida = self.repo.analisar()
        self.assertEqual([(a["tipo"], a["arquivo"]) for a in saida["achados"]], [("merge-de-outra-origem", None)])

    def test_teste_da_base_removido_ou_com_linha_trocada_e_item_so_acrescimo_nao(self):
        self.repo.gravar("tests/test_a.py", "def test_a():\n    assert soma(1, 1) == 2\n\n\ndef test_b():\n    assert True\n")
        self.repo.commit("só acrescenta teste")
        self.assertEqual(self.repo.analisar()["achados"], [])
        self.repo.gravar("tests/test_a.py", "def test_a():\n    assert True\n")
        self.repo.commit("afrouxa o teste")
        (alterado,) = self.repo.analisar()["achados"]
        self.assertEqual((alterado["tipo"], alterado["arquivo"], alterado["teste"]), ("teste-alterado", "tests/test_a.py", True))
        (self.repo.raiz / "tests/test_a.py").unlink()
        self.repo.commit("remove o teste")
        (removido,) = self.repo.analisar()["achados"]
        self.assertEqual(removido["tipo"], "teste-removido")
        self.assertNotEqual(removido["id"], alterado["id"])

    def test_versao_desconhecida_vira_erro_e_nao_excecao(self):
        self.assertEqual(conflito.analisar(self.repo.raiz, "0" * 40, "f" * 40)["erro"], "historico-incompleto")
        self.assertEqual(conflito.analisar(self.repo.raiz, "main", "feat")["erro"], "versao-invalida")

    def test_arquivos_de_teste(self):
        for caminho in ("tests/unit/test_x.py", "app/backend/tests/conftest.py", "src/tela.test.tsx", "e2e/tests/smoke.spec.ts", "pkg/x_test.py"):
            self.assertTrue(conflito.eh_teste(caminho), caminho)
        for caminho in ("src/contest.py", "app/atestado.py", "docs/testes.md"):
            self.assertFalse(conflito.eh_teste(caminho), caminho)


IDENT = {"execucao": "500", "tentativa": "1", "sha": SHA, "pr": "7"}
K1, K2 = "K-" + "1" * 10, "K-" + "2" * 10


def achado(ident=K1, tipo="resolucao-a-revisar", **mudancas):
    base = {"id": ident, "tipo": tipo, "arquivo": "app/f.py", "merge": "c" * 40, "teste": False, "adicionadas": 0, "removidas": 4,
            "trecho": "@@ -1 +1 @@\n-<<<<<<< feat\n x\n", "truncado": False, "commits_da_main": [{"sha": "d" * 40, "assunto": "muda f (#3)"}]}
    base.update(mudancas)
    return base


def coleta(achados=None, **mudancas):
    base = {"job": "conflito", "formato": 1, "sha": SHA, "run_id": "500", "run_attempt": "1", "erro": None,
            "achados": [achado()] if achados is None else achados}
    base.update(mudancas)
    return json.dumps(base).encode()


def comentario(corpo, login="dev", tipo="User", ident=1):
    return {"id": ident, "body": corpo, "user": {"login": login, "type": tipo}, "created_at": "2026-12-05T12:00:00Z",
            "html_url": f"https://github.com/{REPO}/pull/7#issuecomment-{ident}"}


class TestColetaLidaComoDado(unittest.TestCase):
    def test_coleta_valida(self):
        lida, problema = cp.ler_coleta(coleta(), IDENT)
        self.assertEqual((problema, [a["id"] for a in lida["achados"]]), (None, [K1]))

    def test_ausente_de_outra_execucao_ou_fora_do_formato(self):
        self.assertEqual(cp.ler_coleta(None, IDENT)[1], "coleta-ausente")
        self.assertEqual(cp.ler_coleta(b"{", IDENT)[1], "coleta-invalida")
        self.assertEqual(cp.ler_coleta(coleta(run_attempt="2"), IDENT)[1], "coleta-de-outra-execucao")
        ruins = [achado(ident="K-1"), achado(tipo="outro"), achado(arquivo=None), achado(trecho="x" * 4001), achado(teste="sim"),
                 achado(removidas=-1), achado(commits_da_main=[{"sha": "x", "assunto": "y"}]), achado(merge="abc"), "texto",
                 achado(tipo="merge-de-outra-origem"), achado(tipo=["resolucao-a-revisar"]), achado(tipo={"a": 1})]
        for ruim in ruins:
            self.assertEqual(cp.ler_coleta(coleta([ruim]), IDENT)[1], "coleta-invalida", ruim)
        self.assertEqual(cp.ler_coleta(coleta([achado(), achado()]), IDENT)[1], "coleta-invalida")  # id repetido
        self.assertEqual(cp.ler_coleta(coleta(erro="Texto livre!"), IDENT)[1], "coleta-invalida")
        self.assertEqual(cp.ler_coleta(coleta(formato=2), IDENT)[1], "coleta-invalida")


class TestConfirmacoes(unittest.TestCase):
    def confirmar(self, *comentarios, escrita=("dev",)):
        return cp.confirmacoes(list(comentarios), {K1, K2}, lambda login: login in escrita)

    def test_comentario_conferi_de_quem_pode_escrever(self):
        confirmados = self.confirmar(comentario(f"/conferi {K1}  {K2} \n"))
        self.assertEqual({i: c["login"] for i, c in confirmados.items()}, {K1: "dev", K2: "dev"})

    def test_nao_vale_sem_escrita_de_bot_com_outro_texto_ou_de_outro_item(self):
        self.assertEqual(self.confirmar(comentario(f"/conferi {K1}", login="visitante")), {})
        self.assertEqual(self.confirmar(comentario(f"/conferi {K1}", tipo="Bot")), {})
        self.assertEqual(self.confirmar(comentario(f"acho que /conferi {K1}")), {})
        self.assertEqual(self.confirmar(comentario(f"/conferi {K1} e mais texto")), {})
        self.assertEqual(self.confirmar(comentario(f"Conferi os dois.\n/conferi {K1}")), {})
        self.assertEqual(self.confirmar(comentario(f"```\n/conferi {K1}\n```")), {})
        self.assertEqual(self.confirmar(comentario(f"/Conferi {K1}")), {})
        self.assertEqual(self.confirmar(comentario(f"  /conferi {K1}")), {})  # o filtro do workflow exige o início exato

    def test_falha_ao_conferir_a_permissao_nao_vira_sem_permissao(self):
        def indisponivel(_login):
            raise cp.gh.ErroGitHub("a API do GitHub respondeu 500")
        with self.assertRaises(cp.gh.ErroGitHub):
            cp.confirmacoes([comentario(f"/conferi {K1}")], {K1}, indisponivel)
        self.assertEqual(self.confirmar(comentario("/conferi K-" + "9" * 10)), {})
        self.assertEqual(self.confirmar(comentario("/conferi tudo")), {})

    def test_decisao(self):
        lida, _ = cp.ler_coleta(coleta([achado(), achado(K2, "teste-alterado", merge=None, teste=True)]), IDENT)
        pendente = cp.decidir(lida, None, self.confirmar(comentario(f"/conferi {K1}")))
        self.assertEqual((pendente["resultado"], pendente["pendentes"], pendente["motivos"]),
                         ("inconclusivo", [K2], [f"item-sem-confirmacao: {K2}"]))
        tudo = cp.decidir(lida, None, self.confirmar(comentario(f"/conferi {K1}"), comentario(f"/conferi {K2}", ident=2)))
        self.assertEqual((tudo["resultado"], tudo["pendentes"], tudo["conjunto"]), ("aprovado", [], pendente["conjunto"]))
        self.assertEqual(cp.decidir(cp.ler_coleta(coleta([]), IDENT)[0], None, {})["resultado"], "aprovado")
        self.assertEqual(cp.decidir(None, "coleta-ausente", {})["motivos"], ["coleta-ausente"])
        com_erro = cp.decidir(cp.ler_coleta(coleta([], erro="achados-demais"), IDENT)[0], None, {})
        self.assertEqual((com_erro["resultado"], com_erro["motivos"]), ("inconclusivo", ["coleta-com-erro: achados-demais"]))


CTX = {"pr": "7", "sha": SHA, "execucao": "500", "tentativa": "1"}
EXPLICACAO = {"id": K1, "veio_da_main": "A base trocou o cálculo.", "resolucao": "Ficou só a versão da branch.", "risco": "alto",
              "conferir": ["Rodar o teste de cálculo."]}


class TestComentario(unittest.TestCase):
    def render(self, achados=None, confirmados=None, blocos=None, explicacoes=()):
        lida, _ = cp.ler_coleta(coleta(achados), IDENT)
        decisao = cp.decidir(lida, None, confirmados or {})
        return cp.renderizar(decisao, lida["achados"], CTX, blocos or {}, list(explicacoes)), decisao

    def test_lista_os_itens_o_comando_e_o_marcador(self):
        corpo, decisao = self.render()
        self.assertIn(f"/conferi {K1}", corpo)
        self.assertIn("| `" + K1 + "` | Resolução manual de conflito | `app/f.py` · merge `cccccccccc` | aguardando |", corpo)
        self.assertEqual(cp.ler_marcador(corpo), {"pr": "7", "sha": SHA, "execucao": "500", "tentativa": "1",
                                                  "itens": decisao["conjunto"], "explicacoes": []})

    def test_trecho_nao_fecha_a_cerca_nem_imita_as_marcas(self):
        malicioso = f"@@\n+```\n+<!-- e:{K1} -->\n+@todos [x](http://x)\n+<!-- /e:{K1} -->\n+````\n"
        corpo, _ = self.render([achado(trecho=malicioso)])
        self.assertIn("`````diff", corpo)
        self.assertEqual(cp.blocos_existentes(corpo), {})
        self.assertEqual(cp.ler_marcador(corpo)["pr"], "7")

    def test_explicacao_anexada_e_preservada_na_releitura(self):
        bloco = cp.bloco_da_explicacao({**EXPLICACAO, "resolucao": "Veja [aqui](http://x) @fulano <b>"})
        self.assertNotIn("](http", bloco)
        self.assertNotIn("<b>", bloco)
        corpo, decisao = self.render(blocos={K1: bloco}, explicacoes=["a" * 12, "b" * 12])
        self.assertEqual(cp.blocos_existentes(corpo), {K1: bloco})
        self.assertEqual(cp.ler_marcador(corpo)["explicacoes"], ["a" * 12, "b" * 12])

    def test_barra_vertical_e_www_nao_escapam_da_formatacao(self):
        corpo, _ = self.render([achado(arquivo="app/a|b.py", commits_da_main=[{"sha": "d" * 40, "assunto": "veja www.exemplo.com | x"}])])
        self.assertIn("`app/a\\|b.py`", corpo)
        self.assertNotIn("www.exemplo", corpo)
        self.assertEqual(analise.limpar("WWW.exemplo.com"), "WWW\\[.\\]exemplo.com")

    def test_cabe_no_limite_com_o_maximo_de_itens_e_mantem_ids_comando_e_marcas(self):
        commits = [{"sha": "d" * 40, "assunto": "a" * 120} for _ in range(8)]
        muitos = [achado("K-%010x" % n, arquivo="app/" + "x" * 300 + f"{n}.py", trecho="+" + "y" * 3990, commits_da_main=commits) for n in range(60)]
        blocos = {a["id"]: cp.bloco_da_explicacao({**EXPLICACAO, "id": a["id"], "resolucao": "r" * 600}) for a in muitos}
        corpo, decisao = self.render(muitos, blocos=blocos)
        self.assertLessEqual(len(corpo), cp.MAX_COMENTARIO)
        self.assertEqual(cp.ler_marcador(corpo)["itens"], decisao["conjunto"])
        self.assertEqual(set(re.findall(r"<!-- e:(K-[0-9a-f]{10}) -->", corpo)), {a["id"] for a in muitos})
        self.assertIn("/conferi " + " ".join(a["id"] for a in muitos), corpo)
        self.assertIn("ficou de fora pelo tamanho", corpo)

    def test_comentario_do_bot_exige_autor_bot_e_marcador_do_pr(self):
        corpo, _ = self.render()
        self.assertEqual(cp.comentario_do_bot([comentario(corpo), do_bot(corpo)], "7")[0]["id"], 9)
        self.assertEqual(cp.comentario_do_bot([comentario(corpo)], "7"), (None, None))  # de uma pessoa, não do bot
        self.assertEqual(cp.comentario_do_bot([do_bot(corpo)], "8"), (None, None))

    def test_explicacao_conferida(self):
        self.assertEqual(cp.validar_explicacao({"itens": [EXPLICACAO]}, {K1}), [])
        self.assertTrue(cp.validar_explicacao({"itens": [EXPLICACAO]}, {K1, K2}))
        self.assertTrue(cp.validar_explicacao({"itens": [{**EXPLICACAO, "risco": "enorme"}]}, {K1}))
        self.assertTrue(cp.validar_explicacao({"itens": [{**EXPLICACAO, "conferir": []}]}, {K1}))
        self.assertTrue(cp.validar_explicacao({"itens": [{**EXPLICACAO, "resolucao": "x" * 601}]}, {K1}))
        self.assertTrue(cp.validar_explicacao("texto", {K1}))


class FalsoGitHub:
    """Respostas fixas da API; guarda o que foi escrito (status e comentários)."""

    def __init__(self, comentarios=None, execucao=None, pull=None, escrita=("dev",), artefatos=("conflito-1",), arquivos=None):
        self.execucao, self.pull = execucao or run(conclusion="success"), pull or pr()
        self.comentarios, self.escrita, self.escritos = list(comentarios or []), escrita, []
        self.artefatos, self.arquivos = artefatos, arquivos or []

    def __call__(self, _token, caminho, corpo=None, metodo=None):
        if corpo is not None:
            self.escritos.append((metodo or "POST", caminho, corpo))
            return {}
        if "/collaborators/" in caminho:
            return {"permission": "write" if caminho.split("/")[-2] in self.escrita else "read"}
        unico = re.search(r"/issues/comments/([0-9]+)$", caminho)
        if unico:
            return next(c for c in self.comentarios if str(c["id"]) == unico[1])
        if "/comments" in caminho:
            return self.comentarios
        if "/files?per_page=100" in caminho:  # a revisão pagina (&page=N); só a primeira página tem arquivos
            pagina = re.search(r"&page=([0-9]+)$", caminho)
            return self.arquivos if pagina is None or pagina[1] == "1" else []
        if caminho.endswith("/artifacts?per_page=100"):
            return {"artifacts": [{"id": n, "name": nome, "size_in_bytes": 10} for n, nome in enumerate(self.artefatos)]}
        if "/actions/workflows/" in caminho:
            return {"workflow_runs": [self.execucao]}
        return self.execucao if "/actions/runs/" in caminho else self.pull


AMBIENTE = {"GH_TOKEN": "t", "PR_IDENTIFICADO": "7", "SHA_IDENTIFICADO": SHA, "EXECUCAO_IDENTIFICADA": "500",
            "TENTATIVA_IDENTIFICADA": "1", "RUN_ID": "900", "RUN_ATTEMPT": "1"}


def do_bot(corpo, ident=9):
    return comentario(corpo, login=cp.BOT, tipo="Bot", ident=ident)


class TestPassos(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.saida = Path(self.pasta.name)

    def ambiente(self, **extra):
        limpo = {c: v for c, v in os.environ.items() if c not in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY", "AGENTE_DO_PR", "COMENTARIO_ID")}
        return mock.patch.dict(os.environ, {**limpo, **AMBIENTE, **extra}, clear=True)

    def conferir(self, falso, bruto=None, agente="ligado"):
        with mock.patch.object(cp.gh, "chamar", falso), mock.patch.object(cp.gh, "ler_do_artefato", lambda *a: bruto), \
                self.ambiente(AGENTE_DO_PR=agente):
            self.assertEqual(cp.conferir(mock.Mock(saida=str(self.saida))), 0)
        return falso.escritos

    def test_item_pendente_publica_erro_cria_o_comentario_e_reserva_a_explicacao(self):
        (_, caminho, status), (metodo, destino, corpo) = self.conferir(FalsoGitHub(), coleta())
        self.assertTrue(caminho.endswith(f"/statuses/{SHA}"))
        self.assertEqual((status["state"], status["context"]), ("error", "conflito"))
        self.assertEqual((metodo, destino.endswith("/issues/7/comments")), ("POST", True))
        self.assertIn(f"/conferi {K1}", corpo["body"])
        lido = cp.ler_marcador(corpo["body"])
        self.assertEqual(lido["explicacoes"], [lido["itens"]])  # reservada antes do job com a chave
        self.assertEqual(json.loads((self.saida / "pacote-conflito.json").read_text())["itens"][0]["id"], K1)
        eventos = json.loads((self.saida / "eventos.json").read_text())
        self.assertEqual([(e["participante"]["nome"], e["resultado"]) for e in eventos], [("check de conflito", "inconclusivo")])

    def test_agente_desligado_nao_reserva_nem_monta_pacote(self):
        corpo = self.conferir(FalsoGitHub(), coleta(), agente="")[1][2]["body"]
        lido = cp.ler_marcador(corpo)
        self.assertEqual((lido["explicacoes"], (self.saida / "pacote-conflito.json").exists()), ([], False))

    def test_confirmacao_publica_sucesso_atualiza_o_comentario_e_registra_o_gesto(self):
        primeira = self.conferir(FalsoGitHub(), coleta())
        escritos = self.conferir(FalsoGitHub([do_bot(primeira[1][2]["body"]), comentario(f"/conferi {K1}", ident=10)]), coleta())
        self.assertEqual(escritos[0][2]["state"], "success")
        self.assertEqual((escritos[1][0], escritos[1][1].endswith("/issues/comments/9")), ("PATCH", True))
        self.assertIn("conferido por `dev`", escritos[1][2]["body"])
        eventos = json.loads((self.saida / "eventos.json").read_text())
        self.assertEqual([(e["participante"]["tipo"], e["resultado"]) for e in eventos], [("bot", "ok"), ("humano", "ok")])

    def test_sem_item_publica_sucesso_e_nao_comenta_sem_coleta_publica_erro(self):
        (unico,) = self.conferir(FalsoGitHub(), coleta([]))
        self.assertEqual(unico[2]["state"], "success")
        (unico,) = self.conferir(FalsoGitHub(), None)
        self.assertEqual((unico[2]["state"], (self.saida / "pacote-conflito.json").exists()), ("error", False))

    def test_nao_publica_quando_a_execucao_deixou_de_ser_a_vigente(self):
        avancou = pr(head={"ref": "LAB-12-x", "sha": "b" * 40, "repo": {"full_name": REPO}})
        self.assertEqual(self.conferir(FalsoGitHub(pull=avancou), coleta()), [])
        self.assertEqual(self.conferir(FalsoGitHub(execucao=run(run_attempt=2)), coleta()), [])

    def test_explicacao_reservada_uma_vez_por_conjunto_e_ate_o_teto(self):
        corpo = self.conferir(FalsoGitHub(), coleta())[1][2]["body"]
        (self.saida / "pacote-conflito.json").unlink()
        (status,) = self.conferir(FalsoGitHub([do_bot(corpo)]), coleta())  # mesmo conjunto: nem comentário novo nem pacote
        self.assertEqual((status[2]["context"], (self.saida / "pacote-conflito.json").exists()), ("conflito", False))
        gastos = ["%012x" % n for n in range(cp.TETO_EXPLICACOES)]
        no_teto = corpo.rstrip().rsplit("\n", 1)[0] + "\n" + cp.marcador("7", SHA, ("500", "1"), "f" * 12, gastos)
        self.conferir(FalsoGitHub([do_bot(no_teto)]), coleta())  # outro conjunto, mas o PR já gastou o teto
        self.assertFalse((self.saida / "pacote-conflito.json").exists())

    def test_conjunto_ja_reservado_nao_volta_a_ser_pedido_depois_de_outra_versao(self):
        corpo = self.conferir(FalsoGitHub(), coleta())[1][2]["body"]
        reservado = cp.ler_marcador(corpo)["explicacoes"]
        sem_coleta = self.conferir(FalsoGitHub([do_bot(corpo)]), None)[1][2]["body"]  # uma versão sem a coleta no meio
        self.assertEqual(cp.ler_marcador(sem_coleta)["explicacoes"], reservado)
        (self.saida / "pacote-conflito.json").unlink()
        de_volta = self.conferir(FalsoGitHub([do_bot(sem_coleta)]), coleta())[1][2]["body"]
        self.assertEqual((cp.ler_marcador(de_volta)["explicacoes"], (self.saida / "pacote-conflito.json").exists()), (reservado, False))

    def anexar(self, falso, itens, **manifesto):
        entrada = self.saida / "entrada"
        entrada.mkdir(exist_ok=True)
        base = {"execucao": "900", "tentativa": "1", "pr": "7", "sha": SHA, "falha": None}
        (entrada / "explicacao.json").write_text(json.dumps({"manifesto": {**base, **manifesto}, "itens": itens}))
        with mock.patch.object(cp.gh, "chamar", falso), self.ambiente():
            cp.anexar(mock.Mock(entrada=str(entrada)))
        return falso.escritos

    def test_anexar_poe_a_explicacao_sem_mexer_na_contagem(self):
        corpo = self.conferir(FalsoGitHub(), coleta())[1][2]["body"]
        itens = cp.ler_marcador(corpo)["itens"]
        ((metodo, _, escrito),) = self.anexar(FalsoGitHub([do_bot(corpo)]), [EXPLICACAO], conjunto=itens)
        self.assertEqual((metodo, cp.ler_marcador(escrito["body"])), ("PATCH", cp.ler_marcador(corpo)))
        self.assertIn("A base trocou o cálculo.", cp.blocos_existentes(escrito["body"])[K1])
        # a explicação anexada sobrevive à conferência seguinte
        de_novo = self.conferir(FalsoGitHub([do_bot(escrito["body"]), comentario(f"/conferi {K1}", ident=10)]), coleta())
        self.assertIn("A base trocou o cálculo.", de_novo[1][2]["body"])

    def test_anexar_nao_escreve_em_falha_outro_conjunto_sem_reserva_ou_pr_que_avancou(self):
        corpo = self.conferir(FalsoGitHub(), coleta())[1][2]["body"]
        itens = cp.ler_marcador(corpo)["itens"]
        self.assertEqual(self.anexar(FalsoGitHub([do_bot(corpo)]), None, conjunto=itens, falha="modelo"), [])
        self.assertEqual(self.anexar(FalsoGitHub([do_bot(corpo)]), [EXPLICACAO], conjunto="f" * 12), [])
        self.assertEqual(self.anexar(FalsoGitHub([do_bot(corpo)]), [{**EXPLICACAO, "risco": "enorme"}], conjunto=itens), [])
        sem_reserva = self.conferir(FalsoGitHub(), coleta(), agente="")[1][2]["body"]
        self.assertEqual(self.anexar(FalsoGitHub([do_bot(sem_reserva)]), [EXPLICACAO], conjunto=itens), [])
        avancou = pr(head={"ref": "LAB-12-x", "sha": "b" * 40, "repo": {"full_name": REPO}})
        self.assertEqual(self.anexar(FalsoGitHub([do_bot(corpo)], pull=avancou), [EXPLICACAO], conjunto=itens), [])

    def test_comentario_que_dispara_so_segue_se_for_confirmacao_que_vale(self):
        def motivo(corpo, login="dev", pr_do_comentario="7"):
            c = {**comentario(corpo, login=login, ident=10), "issue_url": f"https://api.github.com/repos/{REPO}/issues/{pr_do_comentario}"}
            with mock.patch.object(cp.gh, "chamar", FalsoGitHub([c])):
                return cp.comentario_de_confirmacao("t", "10", "7")
        self.assertIsNone(motivo(f"/conferi {K1}"))
        self.assertIn("só a linha", motivo(f"ok\n/conferi {K1}"))
        self.assertIn("escrita", motivo(f"/conferi {K1}", login="visitante"))
        self.assertIn("deste PR", motivo(f"/conferi {K1}", pr_do_comentario="8"))

    # --- triagem da falha -------------------------------------------------------------

    def triagem(self, passo, falso, artefatos=None, entrada=None):
        pasta = self.saida / "entrada"
        pasta.mkdir(exist_ok=True)
        if entrada is not None:
            (pasta / "triagem.json").write_text(json.dumps(entrada))
        extra = {"ESTEIRA_EXECUCAO": "500", "ESTEIRA_TENTATIVA": "1", "PEDIDO_SHA": SHA, "PEDIDO_PR": "", "PEDIDO_ID": ""}
        if "GITHUB_OUTPUT" in os.environ:
            extra["GITHUB_OUTPUT"] = os.environ["GITHUB_OUTPUT"]
        with mock.patch.object(cp.gh, "chamar", falso), self.ambiente(**extra), \
                mock.patch.object(cp.gh, "ler_do_artefato", lambda _t, _r, artefato, _arquivo: (artefatos or {}).get(artefato["name"])):
            self.assertEqual(passo(mock.Mock(entrada=str(pasta), saida=str(self.saida))), 0)
        return falso.escritos

    def test_identificar_resolve_o_pr_so_de_execucao_reprovada(self):
        saida = self.saida / "saida_do_passo"
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(saida)}):
            self.triagem(agente_pr.identificar, FalsoGitHub(execucao=run(conclusion="failure")))
        self.assertEqual(saida.read_text().splitlines(), ["pr=7", f"sha={SHA}", "execucao=500", "tentativa=1"])
        saida.unlink()
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(saida)}):
            self.triagem(agente_pr.identificar, FalsoGitHub())  # execução sem falha
        self.assertFalse(saida.exists())

    def test_preparar_reserva_a_tentativa_e_monta_o_pacote_so_de_falha_comprovada(self):
        def resultado_do_job(job, **extra):
            return json.dumps({"job": job, "sha": SHA, "run_id": "500", "run_attempt": "1", "estado": "aprovado", "motivo": "ok", **extra}).encode()
        decisao = {"sha": SHA, "run_id": "500", "run_attempt": "1", "pr": "7", "simulacao": None, "resultado": "reprovado"}
        falha = {"runner": "testes-backend", "teste": "t::soma", "fase": "call", "tipo": "AssertionError"}
        artefatos = {"decisao-1": json.dumps(decisao).encode(), "resultado-frontend-1": resultado_do_job("frontend"),
                     "resultado-verificacao-1": resultado_do_job("verificacao"),
                     "resultado-backend-1": resultado_do_job("backend", estado="reprovado", motivo="asserção falhou", falhas=[falha])}

        def github(**mudancas):
            return FalsoGitHub(execucao=run(conclusion="failure"), artefatos=tuple(artefatos), arquivos=[{"filename": "app/soma.py", "status": "modified", "patch": "-a\n+b"}], **mudancas)
        ((metodo, _, reserva),) = self.triagem(agente_pr.preparar, github(), artefatos)
        self.assertEqual((metodo, agente_pr.ler_marcador(reserva["body"])["tentativas"]), ("POST", 1))
        self.assertIn("triagem em andamento", reserva["body"])
        pacote = json.loads((self.saida / "pacote-falha.json").read_text())
        self.assertEqual((pacote["falhas"], [a["arquivo"] for a in pacote["arquivos"]]), ([falha], ["app/soma.py"]))
        (self.saida / "pacote-falha.json").unlink()
        # a mesma tentativa já reservada, decisão inconclusiva ou execução sem falha: nada
        self.assertEqual(self.triagem(agente_pr.preparar, github(comentarios=[do_bot(reserva["body"])]), artefatos), [])
        inconclusiva = {**artefatos, "decisao-1": json.dumps({**decisao, "resultado": "inconclusivo"}).encode()}
        self.assertEqual(self.triagem(agente_pr.preparar, github(), inconclusiva), [])
        self.assertEqual(self.triagem(agente_pr.preparar, FalsoGitHub(artefatos=tuple(artefatos)), artefatos), [])
        self.assertFalse((self.saida / "pacote-falha.json").exists())

    def test_publicar_troca_a_reserva_pela_triagem_ou_pelo_aviso_sem_mudar_a_contagem(self):
        reserva = do_bot(agente_pr.renderizar_aviso("triagem em andamento.", CTX, 3))
        manifesto = {"execucao": "900", "tentativa": "1", "pr": "7", "sha": SHA, "falha": None, "testes": ["t::soma"], "arquivos": ["app/soma.py"]}

        def github(*comentarios):
            return FalsoGitHub(list(comentarios), execucao=run(conclusion="failure"))
        ((metodo, _, escrito),) = self.triagem(agente_pr.publicar, github(reserva), entrada={"manifesto": manifesto, "triagem": TRIAGEM})
        self.assertEqual((metodo, agente_pr.ler_marcador(escrito["body"])["tentativas"]), ("PATCH", 3))
        self.assertIn("defeito na mudança", escrito["body"])
        for entrada in ({"manifesto": {**manifesto, "falha": "modelo"}, "triagem": None}, None,
                        {"manifesto": manifesto, "triagem": {**TRIAGEM, "testes": ["inventado"]}}):
            ((_, _, escrito),) = self.triagem(agente_pr.publicar, github(reserva), entrada=entrada)
            self.assertIn("não foi possível triar", escrito["body"])
            self.assertEqual(agente_pr.ler_marcador(escrito["body"])["tentativas"], 3)
            (self.saida / "entrada" / "triagem.json").unlink(missing_ok=True)
        # sem a reserva desta tentativa, nada é publicado
        outra = do_bot(agente_pr.renderizar_aviso("triagem em andamento.", {**CTX, "tentativa": "2"}, 3))
        self.assertEqual(self.triagem(agente_pr.publicar, github(outra), entrada={"manifesto": manifesto, "triagem": TRIAGEM}), [])


TRIAGEM = {"classificacao": "defeito-na-mudanca", "causa_provavel": "A função soma passou a subtrair.", "testes": ["t::soma"],
           "arquivos": ["app/soma.py"], "correcao_proposta": "Voltar a operação em soma, no arquivo app/soma.py.", "confianca": "media"}


class TestAgente(unittest.TestCase):
    def test_triagem_conferida(self):
        self.assertEqual(agente_pr.validar_triagem(TRIAGEM, {"t::soma"}, {"app/soma.py"}), [])
        self.assertTrue(agente_pr.validar_triagem({**TRIAGEM, "testes": ["t::outro"]}, {"t::soma"}, {"app/soma.py"}))
        self.assertTrue(agente_pr.validar_triagem({**TRIAGEM, "arquivos": ["../segredo"]}, {"t::soma"}, {"app/soma.py"}))
        self.assertTrue(agente_pr.validar_triagem({**TRIAGEM, "classificacao": "instavel"}, {"t::soma"}, {"app/soma.py"}))
        self.assertTrue(agente_pr.validar_triagem({**TRIAGEM, "classificacao": ["ambiente"]}, {"t::soma"}, {"app/soma.py"}))
        self.assertTrue(agente_pr.validar_triagem({**TRIAGEM, "causa_provavel": "x" * 901}, {"t::soma"}, {"app/soma.py"}))
        self.assertTrue(agente_pr.validar_triagem(None, set(), set()))

    def test_comentario_da_triagem(self):
        corpo = agente_pr.renderizar_triagem({**TRIAGEM, "causa_provavel": "Veja [x](http://x) @fulano"}, CTX, 2)
        self.assertNotIn("](http", corpo)
        self.assertIn("defeito na mudança · confiança média", corpo)
        self.assertEqual(agente_pr.ler_marcador(corpo), {"pr": "7", "sha": SHA, "execucao": "500", "tentativa": "1", "tentativas": 2})
        self.assertEqual(agente_pr.comentario_da_triagem([comentario(corpo), do_bot(corpo)], "7")[0]["id"], 9)
        self.assertEqual(agente_pr.comentario_da_triagem([comentario(corpo)], "7"), (None, None))

    def test_pacote_da_triagem_respeita_os_limites(self):
        cfg = {"max_caracteres_diff": 10, "max_caracteres_por_arquivo": 8, "max_arquivos": 2}
        bruto = [{"filename": "a.py", "status": "modified", "patch": "x" * 20}, {"filename": "b.py", "status": "added", "patch": "y" * 5},
                 {"filename": "c.py", "status": "added", "patch": "z"}]
        arquivos = agente_pr.arquivos_do_pr(bruto, cfg)
        self.assertEqual([(a["arquivo"], len(a["diff"]), a["cortado"]) for a in arquivos], [("a.py", 8, True), ("b.py", 2, True)])
        boas = [{"runner": "testes-backend", "teste": "t::soma", "fase": "call", "tipo": "AssertionError"}]
        self.assertEqual(agente_pr.falhas_validas(boas + [{"runner": "x"}, "texto", {**boas[0], "teste": ""}]), boas)

    def test_falhas_registradas_sem_mensagem(self):
        pytests = [("testes-backend", {"testes": [
            {"id": "t::soma", "fases": {"setup": {"desfecho": "passed"}, "call": {"desfecho": "failed", "tipo": "AssertionError"}}},
            {"id": "t::ok", "fases": {"call": {"desfecho": "passed"}}}]})]
        vitests = [("testes-front", {"testes": [{"id": "tela > soma", "estado": "fail", "erro": "TypeError"}]})]
        criterios = [{"criterio": "C6", "estado": "reprovado"}, {"criterio": "C7", "estado": "passou"}]
        falhas = resultado.reunir_falhas(pytests, vitests, criterios)
        self.assertEqual([(f["runner"], f["teste"], f["fase"], f["tipo"]) for f in falhas],
                         [("testes-backend", "t::soma", "call", "AssertionError"), ("testes-front", "tela > soma", "call", "TypeError"),
                          ("navegador", "C6", "call", "criterio-reprovado")])
        self.assertEqual(agente_pr.falhas_validas(falhas), falhas)

    def chamar(self, passo, pacote, nome, analise):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        entrada, saida = Path(pasta.name) / "entrada", Path(pasta.name) / "saida"
        entrada.mkdir()
        (entrada / nome).write_text(json.dumps(pacote))
        resposta = {"modelo": "claude-opus-5-5", "uso": {"entrada": 10, "saida": 5}, "fallback": False, **analise}
        ambiente = {c: v for c, v in os.environ.items() if c != "GITHUB_OUTPUT"}
        with mock.patch.object(agente_pr, "chamar_modelo", lambda *a: resposta), \
                mock.patch.dict(os.environ, {**ambiente, "RUN_ID": "900", "RUN_ATTEMPT": "1"}, clear=True):
            self.assertEqual(passo(mock.Mock(entrada=str(entrada), saida=str(saida))), 0)
        return saida

    def test_explicar_grava_a_explicacao_conferida_ou_a_falha(self):
        pacote = {"pr": "7", "sha": SHA, "conjunto": "a" * 12, "esteira": {"execucao": "500", "tentativa": "1"},
                  "itens": [{c: v for c, v in achado().items() if c in ("id", "tipo", "arquivo", "teste", "trecho", "truncado", "commits_da_main")}]}
        boa = json.loads((self.chamar(agente_pr.explicar, pacote, "pacote-conflito.json", {"analise": {"resumo": "x", "itens": [EXPLICACAO]}}) / "explicacao.json").read_text())
        self.assertEqual((boa["manifesto"]["falha"], boa["manifesto"]["conjunto"], boa["itens"][0]["id"]), (None, "a" * 12, K1))
        for resposta, falha in (({"analise": {"resumo": "x", "itens": []}}, "conferencia"), ({"erro": "api-500", "detalhe": "x"}, "modelo"),
                               ({"analise": {"resumo": "x", "itens": [{**EXPLICACAO, "resolucao": "chave sk-ant-abc"}]}}, "conferencia")):
            ruim = json.loads((self.chamar(agente_pr.explicar, pacote, "pacote-conflito.json", resposta) / "explicacao.json").read_text())
            self.assertEqual((ruim["manifesto"]["falha"], ruim["itens"]), (falha, None))

    def test_triar_grava_a_triagem_conferida_ou_a_falha(self):
        pacote = {"pr": "7", "sha": SHA, "esteira": {"execucao": "500", "tentativa": "1"}, "checks": [],
                  "falhas": [{"runner": "testes-backend", "teste": "t::soma", "fase": "call", "tipo": "AssertionError"}],
                  "arquivos": [{"arquivo": "app/soma.py", "situacao": "modified", "diff": "-a\n+b", "cortado": False}]}
        saida = self.chamar(agente_pr.triar, pacote, "pacote-falha.json", {"analise": TRIAGEM})
        boa = json.loads((saida / "triagem.json").read_text())
        self.assertEqual((boa["manifesto"]["falha"], boa["triagem"]["classificacao"]), (None, "defeito-na-mudanca"))
        evento = json.loads((saida / "eventos.json").read_text())[0]
        self.assertEqual((evento["participante"], evento["resultado"], evento["tarefa"]["id"]),
                         ({"tipo": "agente", "nome": "agente do PR", "modo": "nuvem"}, "ok", "PR-7"))
        self.assertEqual(evento["custo"], {"modelo": "claude-opus-5-5", "tokens_entrada": 10, "tokens_saida": 5, "usd": 0.00014, "sem_preco": None})
        ruim = json.loads((self.chamar(agente_pr.triar, pacote, "pacote-falha.json", {"analise": {**TRIAGEM, "testes": ["inventado"]}}) / "triagem.json").read_text())
        self.assertEqual((ruim["manifesto"]["falha"], ruim["triagem"]), ("conferencia", None))


if __name__ == "__main__":
    unittest.main()
