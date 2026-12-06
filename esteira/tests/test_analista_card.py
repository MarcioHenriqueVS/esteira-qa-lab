"""Analista do card: conferência da saída, comentário e fluxo dos três passos com Linear e modelo falsos."""

import argparse
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import analise as an  # noqa: E402
import analista_card  # noqa: E402
import linear  # noqa: E402

AUTOR = "usuario-1"
ARQUIVOS = {"README.md", "docs/decisoes/0001.md", "app/backend/src/distribuidora/main.py"}
FONTES = {"F1": "README.md", "F2": "docs/decisoes/0001.md"}
ANALISE = {
    "resumo": "Reservar estoque ao confirmar o pedido.",
    "tipo": "feature",
    "onde_mexe": [{"caminho": "app/backend/src/distribuidora/main.py", "novo": False, "motivo": "nova rota"},
                  {"caminho": "app/backend/src/distribuidora/pedidos.py", "novo": True, "motivo": "regras do pedido"}],
    "duplicados": [{"card": "LAB-2", "motivo": "mesmo assunto"}],
    "regras": [{"regra": "Estoque disponível nunca fica negativo.", "fonte": "F2"}],
    "riscos": [{"risco": "Disputa pela última unidade.", "nivel": "alto", "fonte": "hipotese"}],
    "tamanho": {"estimativa": "M", "justificativa": "duas rotas e uma migração"},
    "perguntas": ["O pedido confirmado pode ser cancelado?"],
    "aceite": {"criterios": [{"id": "C1", "dado": "3 em estoque", "acao": "confirmar pedido de 2", "esperado": "1 disponível"}],
               "fora_do_escopo": ["faturamento"], "reproducao": []},
    "limitacoes": [],
}


def card(**mudancas):
    base = {
        "id": "uuid-5", "identifier": "LAB-5", "title": "Reservar estoque", "description": "Ao confirmar, reservar.",
        "priority": 2, "priorityLabel": "High", "url": "https://linear.app/esteira-qa-lab/issue/LAB-5",
        "createdAt": "2026-12-01T10:00:00.000Z", "updatedAt": "2026-12-01T10:00:00.000Z",
        "state": {"id": "st-backlog", "name": "Backlog", "type": "backlog"}, "team": {"id": "time-1", "key": "LAB"},
        "labels": {"nodes": []}, "comments": {"nodes": []},
    }
    base.update(mudancas)
    return base


def variante(caminho, valor):
    copia = copy.deepcopy(ANALISE)
    alvo = copia
    for parte in caminho[:-1]:
        alvo = alvo[parte]
    alvo[caminho[-1]] = valor
    return copia


def erros(analise):
    return an.validar(analise, ARQUIVOS, FONTES, {"LAB-2"})


class TestConferencia(unittest.TestCase):
    def test_analise_valida(self):
        self.assertEqual(erros(ANALISE), [])

    def assertRecusa(self, analise, trecho):
        self.assertTrue(any(trecho in e for e in erros(analise)), erros(analise))

    def test_caminho_que_nao_existe(self):
        self.assertRecusa(variante(["onde_mexe", 0, "caminho"], "app/inventado.py"), "não existe no repositório")

    def test_arquivo_novo_em_pasta_inexistente_ou_ja_existente(self):
        self.assertRecusa(variante(["onde_mexe", 1, "caminho"], "pasta/nova/x.py"), "arquivo novo")
        self.assertRecusa(variante(["onde_mexe", 1, "caminho"], "README.md"), "arquivo novo")

    def test_caminho_fora_do_repositorio(self):
        self.assertRecusa(variante(["onde_mexe", 0, "caminho"], "../../etc/passwd"), "fora do repositório")

    def test_fonte_inventada_e_regra_sem_fonte(self):
        self.assertRecusa(variante(["regras", 0, "fonte"], "F9"), "fonte")
        self.assertRecusa(variante(["regras", 0, "fonte"], "hipotese"), "fonte")

    def test_duplicado_fora_da_lista(self):
        self.assertRecusa(variante(["duplicados", 0, "card"], "LAB-99"), "lista de cards")

    def test_criterios(self):
        repetido = variante(["aceite", "criterios"], ANALISE["aceite"]["criterios"] * 2)
        self.assertRecusa(repetido, "sem repetir")
        self.assertRecusa(variante(["aceite", "criterios"], []), "pelo menos um")

    def test_campo_a_mais_texto_longo_e_segredo(self):
        self.assertRecusa({**ANALISE, "extra": 1}, "campos fora do esperado")
        self.assertRecusa(variante(["resumo"], "x" * 601), "acima de")
        self.assertRecusa(variante(["resumo"], "use a chave lin_api_abc"), "segredo")

    def test_erros_nao_repetem_o_que_o_modelo_escreveu(self):
        ruim = variante(["onde_mexe", 0, "caminho"], "valor-do-modelo/segredinho.py")
        ruim["duplicados"][0]["card"] = "valor-do-modelo"
        ruim["regras"][0]["fonte"] = "valor-do-modelo"
        self.assertFalse([e for e in erros(ruim) if "valor-do-modelo" in e], erros(ruim))
        com_segredo = variante(["onde_mexe", 0, "caminho"], "sk-ant-abc/x.py")
        self.assertEqual(erros(com_segredo), ["a análise contém texto com formato de segredo"])

    def test_chave_propria_na_saida(self):
        self.assertTrue(an.tem_segredo("... valor-secreto-123 ...", "valor-secreto-123"))
        self.assertFalse(an.tem_segredo("texto comum", "valor-secreto-123"))


class TestRevisaoEEscolha(unittest.TestCase):
    def comentario(self, c, autor=AUTOR):
        corpo = an.renderizar(ANALISE, FONTES, contexto(c))
        return {"id": "com-1", "body": corpo, "user": {"id": autor}}

    def test_revisao_muda_com_o_conteudo_e_ignora_estado_e_comentarios(self):
        base = an.revisao(card())
        self.assertNotEqual(base, an.revisao(card(description="outra")))
        self.assertNotEqual(base, an.revisao(card(priority=0)))
        self.assertEqual(base, an.revisao(card(state={"type": "unstarted"}, comments={"nodes": [{"body": "oi"}]})))

    def test_card_analisado_nao_e_escolhido_de_novo(self):
        c = card()
        c["comments"]["nodes"].append(self.comentario(c))
        self.assertFalse(an.precisa_de_analise(c, AUTOR))
        self.assertIsNone(an.escolher([c], ["backlog"], AUTOR))

    def test_marcador_so_vale_na_ultima_linha_e_no_formato_completo(self):
        c = card()
        valido = self.comentario(c)["body"]
        self.assertEqual(an.revisao_no_comentario(valido, c["id"]), an.revisao(c)[:12])
        self.assertIsNone(an.revisao_no_comentario(valido + "\n\nmais uma linha", c["id"]))
        self.assertIsNone(an.revisao_no_comentario(f"citando {an.marcador(c['id'])} · revisão " + "a" * 12, c["id"]))
        self.assertIsNone(an.revisao_no_comentario(valido, "outro-uuid"))

    def test_card_alterado_ou_com_marcador_de_outro_autor_e_escolhido(self):
        c = card()
        c["comments"]["nodes"].append(self.comentario(c))
        alterado = {**c, "description": "mudou"}
        self.assertTrue(an.precisa_de_analise(alterado, AUTOR))
        forjado = card()
        forjado["comments"]["nodes"].append(self.comentario(forjado, autor="outro"))
        self.assertTrue(an.precisa_de_analise(forjado, AUTOR))

    def test_escolhe_o_mais_antigo_no_estado_elegivel(self):
        novo = card(id="uuid-7", identifier="LAB-7", createdAt="2026-12-02T10:00:00.000Z")
        pronto = card(id="uuid-3", identifier="LAB-3", createdAt="2026-11-01T10:00:00.000Z",
                      state={"id": "st-todo", "name": "Todo", "type": "unstarted"})
        self.assertEqual(an.escolher([novo, card(), pronto], ["triage", "backlog"], AUTOR)["identifier"], "LAB-5")


def contexto(c):
    return {"repo": "x/y", "sha": "a" * 40, "card_uuid": c["id"], "revisao": an.revisao(c), "execucao": "100",
            "tentativa": "1", "config_versao": "teste", "modelo": "modelo-x", "prioridade": c["priority"]}


class TestComentario(unittest.TestCase):
    def test_estrutura_e_marcador(self):
        c = card()
        corpo = an.renderizar(ANALISE, FONTES, contexto(c))
        self.assertTrue(corpo.startswith(an.TITULO))
        self.assertIn("| C1 | 3 em estoque | confirmar pedido de 2 | 1 disponível |", corpo)
        self.assertIn("https://github.com/x/y/blob/" + "a" * 40 + "/docs/decisoes/0001.md", corpo)
        self.assertIn("(arquivo novo)", corpo)
        self.assertIn(f"{an.marcador('uuid-5')} · revisão {an.revisao(c)[:12]}", corpo)

    def test_texto_do_agente_vira_texto_simples(self):
        sujo = variante(["resumo"], "veja ![x](https://mal.example/a.png) e <img src=x> @fulano | fim\nlinha")
        corpo = an.renderizar(sujo, FONTES, contexto(card()))
        resumo = next(linha for linha in corpo.splitlines() if linha.startswith("**Resumo:**"))
        for proibido in ("![", "](", "<img", "https://mal", "@fulano", " | "):
            self.assertNotIn(proibido, resumo)

    def test_link_do_bot_codifica_o_caminho(self):
        fontes = {"F1": "docs/com espaço (1).md"}
        analise = variante(["regras", 0, "fonte"], "F1")
        corpo = an.renderizar(analise, fontes, contexto(card()))
        self.assertIn("/docs/com%20espa%C3%A7o%20%281%29.md)", corpo)

    def test_comentario_de_falha_registra_a_revisao(self):
        c = card()
        corpo = an.renderizar_falha("conferencia", contexto(c))
        self.assertEqual(an.revisao_no_comentario(corpo, c["id"]), an.revisao(c)[:12])
        self.assertIn("Não foi possível analisar", corpo)

    def test_aviso_de_card_sem_prioridade(self):
        c = card(priority=0)
        self.assertIn("sem prioridade", an.renderizar(ANALISE, FONTES, contexto(c)))


class TestPacote(unittest.TestCase):
    def test_fontes_com_id_e_cortes(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            (raiz / "docs" / "decisoes").mkdir(parents=True)
            (raiz / "README.md").write_text("leia", encoding="utf-8")
            (raiz / "docs" / "decisoes" / "0001.md").write_text("regra", encoding="utf-8")
            (raiz / "grande.md").write_text("x" * 50, encoding="utf-8")
            cfg = {"contexto": {"com_conteudo": ["README.md", "docs/decisoes/*.md", "grande.md"],
                                "max_bytes_por_arquivo": 20, "max_bytes_total": 1000, "max_caracteres_card": 10}}
            arquivos = ["README.md", "docs/decisoes/0001.md", "grande.md", "outro.py"]
            mensagem, fontes, avisos = an.montar_pacote(raiz, arquivos, cfg, card(description="d" * 30), [])
            self.assertEqual(fontes, {"F1": "README.md", "F2": "docs/decisoes/0001.md"})
            self.assertIn('<fonte id="F2" caminho="docs/decisoes/0001.md">', mensagem)
            self.assertIn("outro.py", mensagem)
            self.assertEqual(len(avisos), 2)

    def test_padrao_recursivo(self):
        arquivos = ["app/src/a.py", "app/src/sub/b.py", "app/src/c.txt", "app/a.py"]
        self.assertEqual(an.selecionar_fontes(arquivos, ["app/src/**/*.py"]), ["app/src/a.py", "app/src/sub/b.py"])


class LinearFalso:
    """Responde às consultas e mutações usadas pelos passos, guardando o que foi escrito."""

    def __init__(self, c):
        self.card = c
        self.escritas = []
        self.recusar = False
        self.corpo_devolvido = None  # para simular o Linear devolvendo um comentário diferente do pedido

    def __call__(self, chave, consulta, variaveis=None):
        if "viewer" in consulta:
            return linear.Resposta({"viewer": {"id": AUTOR}, "organization": {"id": "org-1", "urlKey": "esteira-qa-lab"}}, [])
        if "query Card" in consulta:
            return linear.Resposta({"issue": self.card}, [])
        if "query Candidatos" in consulta:
            return linear.Resposta({"issues": {"nodes": [self.card], "pageInfo": {"hasNextPage": False}}}, [])
        if "query Outros" in consulta:
            return linear.Resposta({"issues": {"nodes": [{"identifier": "LAB-2", "title": "Outro", "state": {"name": "Todo"}}]}}, [])
        if self.recusar:
            return linear.Resposta(None, [{"tipo": "forbidden", "mensagem": "sem permissão"}])
        campo = "commentUpdate" if "commentUpdate" in consulta else "commentCreate"
        self.escritas.append((campo, variaveis))
        self.card["comments"]["nodes"] = [{"id": "com-1", "body": variaveis["corpo"], "user": {"id": AUTOR},
                                           "createdAt": "2026-12-01T10:10:00.000Z"}]
        corpo = self.corpo_devolvido if self.corpo_devolvido is not None else variaveis["corpo"]
        return linear.Resposta({campo: {"success": True, "comment": {"id": "com-1", "url": "https://linear.app/c/1", "body": corpo}}}, [])


class TestFluxo(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        base = Path(self.pasta.name)
        self.privado, self.saida, self.saida2 = base / "privado", base / "saida", base / "saida2"
        self.falso = LinearFalso(card())
        ambiente = {"LINEAR_API_KEY": "chave-leitura-xyz", "LINEAR_API_KEY_PUBLICADOR": "chave-escrita-xyz",
                    "ANTHROPIC_API_KEY": "chave-modelo-xyz", "RUN_ID": "100", "RUN_ATTEMPT": "1", "GITHUB_SHA": "a" * 40,
                    "LINEAR_WORKSPACE_UUID": "org-1", "LINEAR_TIME_UUID": "time-1", "LINEAR_PUBLICADOR_USUARIO_UUID": AUTOR}
        for alvo in (mock.patch.dict(os.environ, ambiente), mock.patch.object(linear, "graphql", self.falso),
                     mock.patch.object(analista_card, "arquivos_do_repo", lambda: sorted(ARQUIVOS)),
                     mock.patch.object(an, "montar_pacote", lambda *a, **k: ("mensagem", FONTES, []))):
            alvo.start()
            self.addCleanup(alvo.stop)

    def modelo(self, analise=None, **extra):
        resposta = {"modelo": "modelo-x", "uso": {"entrada": 1000, "saida": 500}, "pedido": "req_1", **extra}
        if analise is not None:
            resposta["analise"] = analise
        return mock.patch.object(analista_card, "chamar_modelo", lambda *a, **k: resposta)

    def rodar(self, passo, **args):
        return getattr(analista_card, passo)(argparse.Namespace(**args))

    def analisar_e_publicar(self):
        self.assertEqual(self.rodar("descobrir", card="", privado=str(self.privado)), 0)
        with self.modelo(ANALISE):
            self.assertEqual(self.rodar("analisar", privado=str(self.privado), saida=str(self.saida)), 0)
        return self.rodar("publicar", entrada=str(self.saida), saida=str(self.saida2))

    def test_card_novo_vira_um_comentario_e_nao_e_analisado_de_novo(self):
        self.assertEqual(self.analisar_e_publicar(), 0)
        self.assertEqual([e[0] for e in self.falso.escritas], ["commentCreate"])
        eventos = json.loads((self.saida / "eventos.json").read_text()) + json.loads((self.saida2 / "eventos.json").read_text())
        self.assertEqual([(e["participante"]["tipo"], e["resultado"]) for e in eventos],
                         [("humano", "info"), ("agente", "ok"), ("bot", "ok"), ("bot", "ok")])
        self.assertEqual({e["tarefa"]["id"] for e in eventos}, {"LAB-5"})
        custo = eventos[1]["custo"]  # só o evento do agente leva o custo da chamada ao modelo
        self.assertEqual((custo["modelo"], custo["tokens_entrada"], custo["tokens_saida"]), ("modelo-x", 1000, 500))
        self.assertEqual([e for e in eventos if "custo" in e], [eventos[1]])
        self.assertEqual(self.rodar("descobrir", card="", privado=str(self.privado)), 0)
        self.assertFalse((self.saida / "nada").exists())
        self.assertIsNone(an.escolher([self.falso.card], ["backlog"], AUTOR))

    def test_card_alterado_atualiza_o_mesmo_comentario(self):
        self.analisar_e_publicar()
        self.falso.card["description"] = "Nova descrição"
        self.assertEqual(self.analisar_e_publicar(), 0)
        self.assertEqual([e[0] for e in self.falso.escritas], ["commentCreate", "commentUpdate"])
        self.assertEqual(self.falso.escritas[1][1]["id"], "com-1")

    def test_analise_invalida_fica_registrada_no_card_e_nao_se_repete(self):
        self.rodar("descobrir", card="", privado=str(self.privado))
        with self.modelo(variante(["regras", 0, "fonte"], "F9")):
            self.assertEqual(self.rodar("analisar", privado=str(self.privado), saida=str(self.saida)), 1)
        pacote = json.loads((self.saida / "analise.json").read_text())
        self.assertEqual((pacote["manifesto"]["falha"], pacote["analise"]), ("conferencia", None))
        eventos = json.loads((self.saida / "eventos.json").read_text())
        self.assertEqual((eventos[-1]["participante"]["nome"], eventos[-1]["resultado"]), ("conferência da análise", "falha"))
        self.assertEqual(self.rodar("publicar", entrada=str(self.saida), saida=str(self.saida2)), 0)
        self.assertIn("Não foi possível analisar", self.falso.escritas[0][1]["corpo"])
        self.assertIsNone(an.escolher([self.falso.card], ["backlog"], AUTOR))  # a agenda não tenta de novo
        self.assertEqual(self.rodar("descobrir", card="LAB-5", privado=str(self.privado)), 0)  # o manual reabre
        self.assertTrue((self.privado / "card.json").exists())

    def test_falha_do_modelo_fica_inconclusiva_e_sem_mensagem_crua_no_evento(self):
        self.rodar("descobrir", card="", privado=str(self.privado))
        falha = {"erro": "api-400", "detalhe": "pedido req_1: mensagem do provedor"}
        with mock.patch.object(analista_card, "chamar_modelo", lambda *a, **k: falha):
            self.assertEqual(self.rodar("analisar", privado=str(self.privado), saida=str(self.saida)), 1)
        eventos = json.loads((self.saida / "eventos.json").read_text())
        self.assertEqual((eventos[-1]["participante"]["tipo"], eventos[-1]["resultado"], eventos[-1]["motivo"]),
                         ("agente", "inconclusivo", "api-400"))
        self.assertEqual(json.loads((self.saida / "analise.json").read_text())["manifesto"]["falha"], "modelo")

    def test_card_que_mudou_durante_a_analise_nao_e_publicado(self):
        self.rodar("descobrir", card="", privado=str(self.privado))
        with self.modelo(ANALISE):
            self.rodar("analisar", privado=str(self.privado), saida=str(self.saida))
        self.falso.card["title"] = "Título novo"
        self.assertEqual(self.rodar("publicar", entrada=str(self.saida), saida=str(self.saida2)), 0)
        self.assertEqual(self.falso.escritas, [])
        self.assertEqual(json.loads((self.saida2 / "eventos.json").read_text())[0]["resultado"], "inconclusivo")

    def test_analise_de_outra_execucao_ou_recusa_do_linear_falham(self):
        self.rodar("descobrir", card="", privado=str(self.privado))
        with self.modelo(ANALISE):
            self.rodar("analisar", privado=str(self.privado), saida=str(self.saida))
        with mock.patch.dict(os.environ, {"RUN_ID": "101"}):
            self.assertEqual(self.rodar("publicar", entrada=str(self.saida), saida=str(self.saida2)), 1)
        self.falso.recusar = True
        self.assertEqual(self.rodar("publicar", entrada=str(self.saida), saida=str(self.saida2)), 1)
        self.assertEqual(self.falso.escritas, [])

    def test_publicacao_so_vale_com_o_comentario_confirmado_pelo_linear(self):
        self.rodar("descobrir", card="", privado=str(self.privado))
        with self.modelo(ANALISE):
            self.rodar("analisar", privado=str(self.privado), saida=str(self.saida))
        self.falso.corpo_devolvido = "## Análise técnica (esteira)\n\ncorpo antigo, sem o rodapé desta revisão"
        self.assertEqual(self.rodar("publicar", entrada=str(self.saida), saida=str(self.saida2)), 1)
        self.assertEqual(json.loads((self.saida2 / "eventos.json").read_text())[0]["resultado"], "falha")

    def test_rodape_antigo_com_a_execucao_atual_em_outra_linha_nao_confirma(self):
        self.rodar("descobrir", card="", privado=str(self.privado))
        with self.modelo(ANALISE):
            self.rodar("analisar", privado=str(self.privado), saida=str(self.saida))
        c = self.falso.card
        antigo = an.rodape({**contexto(c), "execucao": "99"})
        self.falso.corpo_devolvido = f"## Análise técnica (esteira)\n\nexecução 100/1 · citada no meio\n\n{antigo}"
        self.assertEqual(self.rodar("publicar", entrada=str(self.saida), saida=str(self.saida2)), 1)

    def test_analista_nao_roda_sem_os_uuids_fixados(self):
        for variavel in ("LINEAR_WORKSPACE_UUID", "LINEAR_TIME_UUID", "LINEAR_PUBLICADOR_USUARIO_UUID"):
            with mock.patch.dict(os.environ, {variavel: ""}):
                with self.assertRaises(linear.ErroLinear):
                    self.rodar("descobrir", card="", privado=str(self.privado))
                with self.assertRaises(linear.ErroLinear):
                    self.rodar("publicar", entrada=str(self.saida), saida=str(self.saida2))
        self.assertEqual(self.falso.escritas, [])

    def test_card_de_outro_time_ou_workspace_e_recusado(self):
        self.falso.card["team"]["key"] = "DEV"
        with self.assertRaises(linear.ErroLinear):
            linear.ler_card("chave", "LAB-5")
        with self.assertRaises(linear.ErroLinear):
            linear.ler_card("chave", "DEV-5")


class TestLinear(unittest.TestCase):
    def test_recusa_de_permissao_exige_tipo_forbidden_ou_falta_de_escopo(self):
        def r(tipo, mensagem):
            return linear.Resposta(None, [{"tipo": tipo, "mensagem": mensagem}])
        self.assertTrue(r("forbidden", "x").recusa_de_permissao)
        self.assertTrue(r("user error", "Invalid scope: write required").recusa_de_permissao)
        self.assertFalse(r("authentication error", "Invalid scope: write required").recusa_de_permissao)
        self.assertFalse(r("authentication error", "Unauthorized").recusa_de_permissao)
        self.assertFalse(r("ratelimited", "devagar").recusa_de_permissao)
        self.assertFalse(linear.Resposta({"x": 1}, []).recusa_de_permissao)

    def test_mensagem_de_terceiro_so_sai_conferida(self):
        self.assertIn("omitida", linear.publico("erro com lin_api_abc dentro"))
        self.assertIn("omitida", linear.publico("erro com minha-chave-123 dentro", "minha-chave-123"))
        self.assertEqual(linear.publico("erro  comum\ncom quebra"), "erro comum com quebra")
        self.assertIn("omitida", linear.publico("x" * 195 + "minha-chave-123", "minha-chave-123"))  # confere antes de cortar
        resposta = linear.Resposta(None, [{"tipo": "forbidden", "mensagem": "veja lin_api_abc"}])
        self.assertEqual(resposta.tipos, "forbidden")
        self.assertNotIn("lin_api_abc", resposta.detalhe("chave"))

    def test_uuids_fixados_viram_exigencia(self):
        falso = LinearFalso(card())
        with mock.patch.object(linear, "graphql", falso):
            with mock.patch.dict(os.environ, {"LINEAR_WORKSPACE_UUID": "org-1", "LINEAR_TIME_UUID": "time-1"}):
                self.assertEqual(linear.identidade("chave")["workspace"], "org-1")
                self.assertEqual(linear.ler_card("chave", "LAB-5")["identifier"], "LAB-5")
            with mock.patch.dict(os.environ, {"LINEAR_WORKSPACE_UUID": "outro"}):
                with self.assertRaises(linear.ErroLinear):
                    linear.identidade("chave")
            with mock.patch.dict(os.environ, {"LINEAR_TIME_UUID": "outro"}):
                with self.assertRaises(linear.ErroLinear):
                    linear.ler_card("chave", "LAB-5")

    def test_exercicio_nao_escreve_sem_o_card_descartavel_fixado(self):
        import linear_permissoes
        falso = LinearFalso(card())
        with mock.patch.object(linear, "graphql", falso), mock.patch.dict(os.environ, {"LINEAR_API_KEY": "chave-leitura-xyz"}):
            with self.assertRaises(linear.ErroLinear):
                linear_permissoes.leitor("LAB-5")
            self.assertEqual(linear_permissoes.identificar("LINEAR_API_KEY", "LAB-5"), 0)
            fixos = {"LINEAR_WORKSPACE_UUID": "org-1", "LINEAR_TIME_UUID": "time-1", "LINEAR_CARD_DESCARTAVEL_UUID": "outro-card"}
            with mock.patch.dict(os.environ, fixos):
                with self.assertRaises(linear.ErroLinear):
                    linear_permissoes.leitor("LAB-5")
        self.assertEqual(falso.escritas, [])

    def test_leitor_restaura_o_estado_mesmo_se_a_resposta_da_ida_se_perder(self):
        import linear_permissoes
        chamadas = []

        def falso(chave, consulta, variaveis=None):
            if "viewer" in consulta:
                return linear.Resposta({"viewer": {"id": AUTOR}, "organization": {"id": "org-1", "urlKey": "esteira-qa-lab"}}, [])
            if "query Card" in consulta:
                return linear.Resposta({"issue": card()}, [])
            if "workflowStates" in consulta:
                return linear.Resposta({"workflowStates": {"nodes": [{"id": "st-backlog", "type": "backlog"},
                                                                     {"id": "st-todo", "type": "unstarted"}]}}, [])
            if "commentCreate" in consulta:
                return linear.Resposta(None, [{"tipo": "forbidden", "mensagem": "sem permissão"}])
            chamadas.append(variaveis["estado"])
            if len(chamadas) == 1:
                raise linear.ErroLinear("sem resposta do Linear (TimeoutError)")
            return linear.Resposta({"issueUpdate": {"success": True, "issue": {"state": {"id": variaveis["estado"]}}}}, [])

        fixos = {"LINEAR_API_KEY": "chave-leitura-xyz", "LINEAR_WORKSPACE_UUID": "org-1", "LINEAR_TIME_UUID": "time-1",
                 "LINEAR_CARD_DESCARTAVEL_UUID": "uuid-5"}
        with mock.patch.object(linear, "graphql", falso), mock.patch.dict(os.environ, fixos):
            with self.assertRaises(linear.ErroLinear):
                linear_permissoes.leitor("LAB-5")
        self.assertEqual(chamadas, ["st-todo", "st-backlog"])

    def test_custo_so_e_estimado_para_modelo_com_preco_e_sem_fallback(self):
        cfg = {"preco_usd_por_mtok": {"modelo-x": {"entrada": 4.0, "saida": 20.0}}}
        uso = {"entrada": 1_000_000, "saida": 100_000}
        self.assertEqual(analista_card.custo_estimado(cfg, {"modelo": "modelo-x", "uso": uso}), 6.0)
        self.assertIsNone(analista_card.custo_estimado(cfg, {"modelo": "modelo-x", "uso": uso, "fallback": True}))
        self.assertIsNone(analista_card.custo_estimado(cfg, {"modelo": "outro", "uso": uso}))

    def test_custo_da_chamada_para_o_observatorio(self):
        cfg = {"modelo": "modelo-x", "preco_usd_por_mtok": {"modelo-x": {"entrada": 4.0, "saida": 20.0}}}
        uso = {"entrada": 1234, "saida": 567}
        self.assertEqual(analista_card.custo_da_chamada(cfg, {"modelo": "modelo-x", "uso": uso}),
                         {"modelo": "modelo-x", "tokens_entrada": 1234, "tokens_saida": 567, "usd": 0.016276, "sem_preco": None})
        casos = {"fallback": {"modelo": "modelo-x", "uso": uso, "fallback": True},
                 "recusa": {"modelo": "modelo-x", "uso": uso, "erro": "parou-refusal"},
                 "modelo-sem-preco": {"modelo": "outro", "uso": uso}}
        for motivo, resultado in casos.items():
            custo = analista_card.custo_da_chamada(cfg, resultado)
            self.assertEqual((custo["usd"], custo["sem_preco"], custo["tokens_entrada"]), (None, motivo, 1234), motivo)
        # Erro ou tempo esgotado: a chamada conta, com tokens e custo desconhecidos.
        self.assertEqual(analista_card.custo_da_chamada(cfg, {"erro": "sem-conexao", "detalhe": "x"}),
                         {"modelo": "modelo-x", "tokens_entrada": None, "tokens_saida": None, "usd": None, "sem_preco": "sem-resposta"})
        self.assertIsNone(analista_card.custo_da_chamada(cfg, {}))  # sem chamada


if __name__ == "__main__":
    unittest.main()
