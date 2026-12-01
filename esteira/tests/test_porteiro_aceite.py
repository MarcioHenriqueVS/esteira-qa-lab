"""Porteiro do aceite: leitura e conferência do aceite, decisão e fluxo com Linear falso."""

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

import aceite as ac  # noqa: E402
import analise as an  # noqa: E402
import linear  # noqa: E402
import porteiro_aceite  # noqa: E402

AUTOR = "usuario-1"
TODO, BACKLOG = "st-todo", "st-backlog"
COMPLETO = """Ao confirmar um pedido, reservar o estoque.

## Aceite

| ID | Dado | Ação | Esperado |
| --- | --- | --- | --- |
| C1 | 3 em estoque | confirmar pedido de 2 | disponível 1 e pedido confirmado |
| C2 | 1 em estoque | confirmar pedido de 2 | 409 e nada muda |

### Fora do escopo

- faturamento

## Notas

| isto | não | é | aceite |
"""


def card(descricao=COMPLETO, **mudancas):
    base = {
        "id": "uuid-5", "identifier": "LAB-5", "title": "Reservar estoque", "description": descricao,
        "priority": 2, "url": "https://linear.app/esteira-qa-lab/issue/LAB-5",
        "createdAt": "2026-12-01T10:00:00.000Z", "state": {"id": TODO, "name": "Todo", "type": "unstarted"},
        "team": {"id": "time-1", "key": "LAB"}, "labels": {"nodes": []}, "comments": {"nodes": []},
        "history": {"nodes": [{"id": "hist-1", "createdAt": "2026-12-01T11:00:00.000Z", "toStateId": TODO,
                               "actorId": "pessoa-1", "botActor": None}]},
    }
    base.update(mudancas)
    return base


CABECALHO = "## Aceite\n| ID | Dado | Ação | Esperado |\n|---|---|---|---|\n"


def codigos(descricao=COMPLETO, **mudancas):
    c = card(descricao, **mudancas)
    return [codigo for codigo, _ in ac.conferir(ac.extrair(c["description"]), c)]


class TestLeituraEConferencia(unittest.TestCase):
    def test_aceite_completo(self):
        aceite = ac.extrair(COMPLETO)
        self.assertEqual([c["id"] for c in aceite["criterios"]], ["C1", "C2"])
        self.assertEqual(aceite["fora_do_escopo"], ["faturamento"])
        self.assertEqual(codigos(), [])

    def test_sem_secao_secao_repetida_e_sem_criterios(self):
        self.assertEqual(codigos("Só uma frase."), ["sem-secao"])
        self.assertEqual(codigos(COMPLETO + "\n## Aceite\n"), ["secao-repetida"])
        self.assertEqual(codigos("## Aceite\n\nainda vou escrever\n"), ["sem-criterios"])

    def test_linha_com_colunas_a_mais_ou_a_menos(self):
        self.assertEqual(codigos(CABECALHO + "| C1 | a | b |\n| C2 | a | b | c | d |\n"), ["tabela-invalida", "tabela-invalida"])

    def test_tabela_e_um_bloco_continuo_com_cabecalho_separador_e_criterios(self):
        sem_separador = "## Aceite\n| ID | Dado | Ação | Esperado |\n| C1 | a | b | c |\n"
        self.assertEqual(codigos(sem_separador), ["cabecalho-invalido"])
        com_texto_no_meio = CABECALHO + "\num parágrafo no meio\n\n| C1 | a | b | c |\n"
        self.assertEqual(codigos(com_texto_no_meio), ["tabela-quebrada", "sem-criterios"])
        depois_da_tabela = CABECALHO + "| C1 | a | b | c |\n\n| C2 | a | b | c |\n"
        self.assertEqual(codigos(depois_da_tabela), ["tabela-quebrada"])

    def test_tabela_precisa_do_cabecalho_do_modelo_na_ordem(self):
        self.assertEqual(codigos("## Aceite\n| C1 | a | b | c |\n"), ["cabecalho-invalido"])
        trocado = "## Aceite\n| ID | Esperado | Ação | Dado |\n|---|---|---|---|\n| C1 | a | b | c |\n"
        self.assertEqual(codigos(trocado), ["cabecalho-invalido"])

    def test_id_e_campos(self):
        self.assertEqual(codigos(CABECALHO + "| 1 | a | b | c |\n"), ["id-invalido"])
        self.assertEqual(codigos(CABECALHO + "| C1 | a | b | c |\n| C1 | a | b | c |\n"), ["id-repetido"])
        self.assertEqual(codigos(CABECALHO + "| C1 | a | ... | TODO |\n"), ["campo-vazio", "campo-vazio"])

    def test_prioridade_e_reproducao_em_defeito(self):
        self.assertEqual(codigos(priority=0), ["sem-prioridade"])
        defeito = {"nodes": [{"name": "Bug"}]}
        self.assertEqual(codigos(labels=defeito), ["sem-reproducao"])
        self.assertEqual(codigos(COMPLETO.replace("## Notas", "### Passos de reprodução\n\n1. abrir\n\n## Notas"), labels=defeito), [])
        self.assertEqual(codigos(COMPLETO.replace("## Notas", "### Passos de reprodução\n\n1. TODO\n\n## Notas"), labels=defeito),
                         ["sem-reproducao"])

    def test_bloco_de_codigo_e_escapes_de_markdown(self):
        texto = ("## Aceite\n````\n| C9 | x | y | z |\n```\n| C8 | x | y | z |\n````\n"
                 "| ID | Dado | Ação | Esperado |\n|---|---|---|---|\n| C1 | 3 \\(três\\) | confirmar\\_pedido \\| já | ok |\n")
        self.assertEqual(ac.extrair(texto)["criterios"],
                         [{"id": "C1", "dado": "3 (três)", "acao": "confirmar_pedido | já", "esperado": "ok"}])

    def test_tabela_em_bloco_de_codigo_indentado_nao_conta(self):
        indentada = "## Aceite\n\n    | ID | Dado | Ação | Esperado |\n    |---|---|---|---|\n    | C1 | a | b | c |\n"
        self.assertEqual(codigos(indentada), ["sem-criterios"])
        self.assertEqual(codigos(indentada.replace("    |", " \t|")), ["sem-criterios"])  # espaço + tab também são 4 colunas
        self.assertEqual(codigos(indentada.replace("    |", "\t|")), ["sem-criterios"])
        self.assertEqual(codigos(indentada.replace("    |", "   |")), [])  # até 3 espaços ainda é tabela

    def test_mensagens_nao_repetem_o_texto_do_card(self):
        c = card(CABECALHO + "| segredo-do-card | a | ... | c |\n| C1 | a | b | c | texto-do-card |\n")
        mensagens = " ".join(m for _, m in ac.conferir(ac.extrair(c["description"]), c))
        self.assertNotIn("segredo-do-card", mensagens)
        self.assertNotIn("texto-do-card", mensagens)

    def test_contrato_ignora_espacos_e_muda_com_o_conteudo(self):
        base = ac.contrato(ac.extrair(COMPLETO))
        self.assertEqual(base, ac.contrato(ac.extrair(COMPLETO.replace("| C1 | 3 em estoque |", "|C1|   3 em   estoque|"))))
        self.assertNotEqual(base, ac.contrato(ac.extrair(COMPLETO.replace("disponível 1", "disponível 2"))))
        self.assertEqual(len(base), 64)

    def test_rascunho_do_analista_e_lido_pelo_porteiro(self):
        analise = {
            "resumo": "r", "tipo": "defeito", "onde_mexe": [], "duplicados": [], "regras": [], "riscos": [],
            "tamanho": {"estimativa": "P", "justificativa": "j"}, "perguntas": [], "limitacoes": ["não vi o front"],
            "aceite": {"criterios": [{"id": "C1", "dado": "3 (três) em estoque", "acao": "confirmar_pedido de 2", "esperado": "sobra 1 | ok"}],
                       "fora_do_escopo": ["faturamento"], "reproducao": ["abrir o pedido", "confirmar"]},
        }
        ctx = {"repo": "x/y", "sha": "a" * 40, "card_uuid": "uuid-5", "revisao": "b" * 64, "execucao": "1", "tentativa": "1",
               "config_versao": "t", "modelo": "m", "prioridade": 2}
        lido = ac.extrair(an.renderizar(analise, {}, ctx))
        self.assertEqual(lido["secoes"], 1)
        self.assertEqual(lido["criterios"], analise["aceite"]["criterios"])
        self.assertEqual((lido["fora_do_escopo"], lido["reproducao"]), (["faturamento"], ["abrir o pedido", "confirmar"]))


def com_comentario(c, corpo):
    c = copy.deepcopy(c)
    c["comments"]["nodes"] = [{"id": "com-1", "body": corpo, "user": {"id": AUTOR}, "createdAt": "2026-12-01T12:00:00.000Z"}]
    return c


def ctx_de(c, decisao):
    return {"repo": "x/y", "sha": "a" * 40, "card_uuid": c["id"], "revisao": an.revisao(c), "execucao": "100", "tentativa": "1",
            "contrato": decisao["contrato"], "versao": decisao["versao"]}


def aplicar(c, devolucao_ok=True):
    """Decide e devolve (decisão, card como o porteiro o deixaria: comentário gravado e, se devolvido, rodapé `devolvido`)."""
    d = ac.decidir(c, AUTOR)
    ctx = ctx_de(c, d)
    if d["acao"] == "nada":
        return d, c
    if d["acao"] == "confirmar":
        return d, com_comentario(c, ac.renderizar_confirmado(d["aceite"], ctx))
    corpo = ac.renderizar_barrado(d["pendencias"], ctx) if d["acao"] == "barrar" else c["comments"]["nodes"][0]["body"]
    return d, com_comentario(c, ac.trocar_rodape(corpo, ctx, "devolvido") if devolucao_ok else corpo)


class TestDecisao(unittest.TestCase):
    def test_primeira_confirmacao_e_depois_nada(self):
        d, c = aplicar(card())
        self.assertEqual((d["acao"], d["versao"], d["contrato"]), ("confirmar", 1, ac.contrato(ac.extrair(COMPLETO))))
        self.assertEqual(aplicar(c)[0]["acao"], "nada")

    def test_aceite_alterado_depois_de_confirmado_exige_nova_confirmacao(self):
        _, c = aplicar(card())
        c["description"] = COMPLETO.replace("disponível 1", "disponível 2")
        d, c = aplicar(c)
        self.assertEqual((d["acao"], [codigo for codigo, _ in d["pendencias"]], d["versao"]), ("barrar", ["aceite-alterado"], 1))
        self.assertEqual(d["contrato"], ac.contrato(ac.extrair(COMPLETO)))  # preserva o último confirmado
        d, c = aplicar(c)  # devolvido e movido de novo para Todo por alguém
        self.assertEqual((d["acao"], d["versao"]), ("confirmar", 2))
        self.assertEqual(aplicar(c)[0]["acao"], "nada")

    def test_devolucao_nao_confirmada_nunca_vira_confirmacao(self):
        _, c = aplicar(card())
        c["description"] = COMPLETO.replace("disponível 1", "disponível 2")
        d, c = aplicar(c, devolucao_ok=False)  # barrado, mas o card ficou em Todo
        self.assertEqual(d["acao"], "barrar")
        self.assertEqual(ac.decidir(c, AUTOR)["acao"], "devolver")
        c["description"] = COMPLETO  # o humano até desfaz a mudança, sem sair de Todo
        self.assertEqual(ac.decidir(c, AUTOR)["acao"], "devolver")
        d, c = aplicar(c)  # agora a devolução é confirmada
        self.assertEqual(ac.rodape_do_comentario(c["comments"]["nodes"][0]["body"], "uuid-5")["situacao"], "devolvido")
        self.assertEqual((ac.decidir(c, AUTOR)["acao"], ac.decidir(c, AUTOR)["versao"]), ("confirmar", 1))  # mesmo contrato, mesma versão

    def test_volta_rapida_a_todo_so_e_reconhecida_com_o_historico(self):
        estados = {"pronta": TODO, "volta": BACKLOG}
        _, c = aplicar(card("Sem aceite."), devolucao_ok=False)  # movido, mas o rodapé ficou como barrado
        c["description"] = COMPLETO  # corrigido e de volta a Todo antes da execução seguinte
        self.assertEqual(ac.decidir(c, AUTOR, estados)["acao"], "devolver")  # sem prova no histórico: conservador
        c["history"]["nodes"] += [
            {"id": "h-2", "createdAt": "2026-12-01T12:01:00.000Z", "toStateId": BACKLOG},
            {"id": "h-3", "createdAt": "2026-12-01T12:20:00.000Z", "toStateId": TODO}]
        self.assertEqual(ac.decidir(c, AUTOR, estados)["acao"], "confirmar")
        c["history"]["nodes"][-1]["createdAt"] = "2026-12-01T11:30:00.000Z"  # entrada anterior à recusa não prova nada
        self.assertEqual(ac.decidir(c, AUTOR, estados)["acao"], "devolver")

    def test_incompleto_e_barrado_ate_ser_corrigido(self):
        d, c = aplicar(card(CABECALHO + "| C1 | a | b | ... |\n"))
        self.assertEqual((d["acao"], d["versao"], d["contrato"]), ("barrar", 0, ac.SEM_CONTRATO))
        self.assertEqual(aplicar(c)[0]["acao"], "barrar")  # voltou para Todo sem corrigir
        c["description"] = COMPLETO
        self.assertEqual((ac.decidir(c, AUTOR)["acao"], ac.decidir(c, AUTOR)["versao"]), ("confirmar", 1))

    def test_prioridade_removida_depois_de_confirmado_barra_sem_perder_a_versao(self):
        _, c = aplicar(card())
        c["priority"] = 0
        d, c = aplicar(c)
        self.assertEqual((d["acao"], d["versao"]), ("barrar", 1))
        c["priority"] = 2
        self.assertEqual((ac.decidir(c, AUTOR)["acao"], ac.decidir(c, AUTOR)["versao"]), ("confirmar", 1))

    def test_rodape_so_vale_na_ultima_linha_e_do_autor(self):
        d, c = aplicar(card())
        corpo = c["comments"]["nodes"][0]["body"]
        self.assertEqual(ac.rodape_do_comentario(corpo, "uuid-5")["situacao"], "confirmado")
        self.assertIsNone(ac.rodape_do_comentario(corpo + "\n\nmais texto", "uuid-5"))
        self.assertIsNone(ac.rodape_do_comentario(corpo, "outro"))
        c["comments"]["nodes"][0]["user"]["id"] = "outro-usuario"
        self.assertEqual(ac.decidir(c, AUTOR)["acao"], "confirmar")


class LinearFalso:
    def __init__(self, cards):
        self.cards = {c["identifier"]: c for c in cards}
        self.escritas = []
        self.falhar_mover = False
        self.perder_resposta_ao_mover = None  # "antes" (o card não é movido) ou "depois" (é movido, e a resposta se perde)
        self.falhar_atualizacao = 0  # quantas atualizações de comentário o Linear recusa
        self.falhar_busca_de_pendentes = False
        self.leituras = 0
        self.ao_reler = None  # chamado a partir da segunda leitura detalhada de um card

    def __call__(self, chave, consulta, variaveis=None):
        if "viewer" in consulta:
            return linear.Resposta({"viewer": {"id": AUTOR}, "organization": {"id": "org-1", "urlKey": "esteira-qa-lab"}}, [])
        if "workflowStates" in consulta:
            return linear.Resposta({"workflowStates": {"nodes": [{"id": BACKLOG, "name": "Backlog", "type": "backlog"},
                                                                 {"id": TODO, "name": "Todo", "type": "unstarted"}]}}, [])
        if "query Candidatos" in consulta:
            self.leituras = 0
            nos = [{k: c[k] for k in ("id", "identifier", "createdAt", "state", "team")}
                   for c in self.cards.values() if c["state"]["type"] in variaveis["estados"]]
            return linear.Resposta({"issues": {"nodes": nos, "pageInfo": {"hasNextPage": False}}}, [])
        if "query ComComentario" in consulta:
            if self.falhar_busca_de_pendentes:
                return linear.Resposta(None, [{"tipo": "internal error", "mensagem": "fora do ar"}])
            nos = [{k: c[k] for k in ("id", "identifier", "createdAt", "state", "team")} for c in self.cards.values()
                   if c["state"]["id"] == variaveis["estado"]
                   and any(variaveis["marca"] in x["body"] and variaveis["trecho"] in x["body"] for x in c["comments"]["nodes"])]
            return linear.Resposta({"issues": {"nodes": nos, "pageInfo": {"hasNextPage": False}}}, [])
        if "query Card" in consulta:
            self.leituras += 1
            if self.ao_reler and self.leituras > 1:
                self.ao_reler(self.cards[variaveis["id"]])
            return linear.Resposta({"issue": copy.deepcopy(self.cards[variaveis["id"]])}, [])
        if "issueUpdate" in consulta:
            alvo = next(c for c in self.cards.values() if c["id"] == variaveis["card"])
            if self.falhar_mover:
                return linear.Resposta(None, [{"tipo": "forbidden", "mensagem": "sem permissão"}])
            if self.perder_resposta_ao_mover == "antes":
                raise linear.ErroLinear("sem resposta do Linear (TimeoutError)")
            alvo["state"] = {"id": variaveis["estado"], "name": "Backlog", "type": "backlog"}
            self.escritas.append(("mover", variaveis["estado"]))
            if self.perder_resposta_ao_mover == "depois":
                raise linear.ErroLinear("sem resposta do Linear (TimeoutError)")
            return linear.Resposta({"issueUpdate": {"success": True, "issue": {"state": {"id": variaveis["estado"]}}}}, [])
        campo = "commentUpdate" if "commentUpdate" in consulta else "commentCreate"
        if campo == "commentUpdate" and self.falhar_atualizacao:
            self.falhar_atualizacao -= 1
            return linear.Resposta(None, [{"tipo": "internal error", "mensagem": "tente de novo"}])
        alvo = next(iter(self.cards.values())) if campo == "commentUpdate" else next(
            c for c in self.cards.values() if c["id"] == variaveis["card"])
        self.escritas.append((campo, variaveis["corpo"]))
        alvo["comments"]["nodes"] = [{"id": "com-1", "body": variaveis["corpo"], "user": {"id": AUTOR},
                                      "createdAt": "2026-12-01T12:00:00.000Z"}]
        return linear.Resposta({campo: {"success": True, "comment": {"id": "com-1", "url": "https://linear.app/c/1", "body": variaveis["corpo"]}}}, [])


class TestFluxo(unittest.TestCase):
    def preparar(self, *cards):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.saida = Path(self.pasta.name) / "saida"
        self.falso = LinearFalso(cards)
        ambiente = {"LINEAR_API_KEY_PUBLICADOR": "chave-escrita-xyz", "RUN_ID": "100", "RUN_ATTEMPT": "1", "GITHUB_SHA": "a" * 40,
                    "LINEAR_WORKSPACE_UUID": "org-1", "LINEAR_TIME_UUID": "time-1", "LINEAR_PUBLICADOR_USUARIO_UUID": AUTOR,
                    "LINEAR_CARD_DESCARTAVEL_UUID": "uuid-1"}
        for alvo in (mock.patch.dict(os.environ, ambiente), mock.patch.object(linear, "graphql", self.falso)):
            alvo.start()
            self.addCleanup(alvo.stop)

    def rodar(self):
        return porteiro_aceite.conferir(argparse.Namespace(saida=str(self.saida)))

    def eventos(self):
        return json.loads((self.saida / "eventos.json").read_text())

    def situacao(self):
        return ac.rodape_do_comentario(self.falso.cards["LAB-5"]["comments"]["nodes"][0]["body"], "uuid-5")["situacao"]

    def test_aceite_completo_e_confirmado_uma_vez(self):
        self.preparar(card())
        self.assertEqual(self.rodar(), 0)
        self.assertEqual([e[0] for e in self.falso.escritas], ["commentCreate"])
        self.assertIn("Aceite confirmado", self.falso.escritas[0][1])
        self.assertEqual([(e["fase"], e["participante"]["tipo"], e["resultado"]) for e in self.eventos()],
                         [("aceite", "humano", "info"), ("aceite", "bot", "ok")])
        self.assertEqual(self.eventos()[0]["id"], "aceite-pedido-hist-1")
        self.assertEqual(self.rodar(), 0)
        self.assertEqual(len(self.falso.escritas), 1)

    def test_aceite_incompleto_e_barrado_devolvido_e_so_confirma_depois_de_voltar(self):
        self.preparar(card(CABECALHO + "| C1 | a | b | ... |\n", priority=0))
        self.assertEqual(self.rodar(), 0)
        self.assertEqual([e[0] for e in self.falso.escritas], ["commentCreate", "mover", "commentUpdate"])
        self.assertEqual((self.falso.escritas[1][1], self.situacao()), (BACKLOG, "devolvido"))
        bloqueio = self.eventos()[1]
        self.assertEqual((bloqueio["resultado"], bloqueio["motivo"]), ("bloqueado", "campo-vazio, sem-prioridade"))
        self.assertEqual((self.eventos()[2]["acao"], self.eventos()[2]["resultado"]), ("Devolve o card para Backlog", "ok"))
        self.assertEqual(self.rodar(), 0)  # o card saiu de Todo: nada mais a fazer
        self.assertEqual(len(self.falso.escritas), 3)
        self.falso.cards["LAB-5"].update(description=COMPLETO, priority=2, state={"id": TODO, "name": "Todo", "type": "unstarted"})
        self.assertEqual(self.rodar(), 0)  # corrigido e movido de novo para Todo
        self.assertEqual(self.situacao(), "confirmado")

    def test_devolucao_que_falha_aparece_e_nao_vira_confirmacao(self):
        self.preparar(card("Sem aceite."))
        self.falso.falhar_mover = True
        self.assertEqual(self.rodar(), 1)
        self.assertEqual([(e["acao"], e["resultado"]) for e in self.eventos()[1:]],
                         [("Barra a Pronta: aceite incompleto ou alterado", "bloqueado"), ("Devolve o card para Backlog", "falha")])
        self.falso.cards["LAB-5"]["description"] = COMPLETO  # corrigido sem sair de Todo
        self.falso.falhar_mover = False
        self.assertEqual(self.rodar(), 0)
        self.assertEqual((self.falso.escritas[-2], self.situacao()), (("mover", BACKLOG), "devolvido"))
        self.assertNotIn("Aceite confirmado", self.falso.escritas[-1][1])

    def test_resposta_perdida_ao_devolver_sem_o_card_ter_sido_movido(self):
        self.preparar(card("Sem aceite."))
        self.falso.perder_resposta_ao_mover = "antes"
        self.assertEqual(self.rodar(), 1)
        self.assertEqual([(e["acao"], e["resultado"]) for e in self.eventos()[1:]],
                         [("Barra a Pronta: aceite incompleto ou alterado", "bloqueado"), ("Devolve o card para Backlog", "inconclusivo")])
        self.assertEqual(self.situacao(), "barrado")

    def test_resposta_perdida_com_o_card_ja_movido_e_reconhecida_pela_releitura(self):
        self.preparar(card("Sem aceite."))
        self.falso.perder_resposta_ao_mover = "depois"
        self.assertEqual(self.rodar(), 0)
        self.assertEqual(self.situacao(), "devolvido")
        self.assertEqual([e[0] for e in self.falso.escritas], ["commentCreate", "mover", "commentUpdate"])

    def test_devolucao_feita_e_nao_registrada_e_finalizada_depois_sem_mover_de_novo(self):
        self.preparar(card("Sem aceite."))
        self.falso.falhar_atualizacao = 1
        self.assertEqual(self.rodar(), 1)  # moveu, mas o rodapé ficou como barrado
        self.assertEqual((self.situacao(), self.falso.cards["LAB-5"]["state"]["id"]), ("barrado", BACKLOG))
        self.assertEqual([(e["acao"], e["resultado"]) for e in self.eventos()[2:]],
                         [("Devolve o card para Backlog", "ok"), ("Registra a devolução no card", "falha")])
        self.assertEqual(self.rodar(), 0)  # a execução seguinte só acerta o registro
        self.assertEqual(self.situacao(), "devolvido")
        self.assertEqual([e[0] for e in self.falso.escritas].count("mover"), 1)
        self.falso.cards["LAB-5"].update(description=COMPLETO, state={"id": TODO, "name": "Todo", "type": "unstarted"})
        self.assertEqual(self.rodar(), 0)  # corrigido e movido para Todo: confirma, sem devolver outra vez
        self.assertEqual(self.situacao(), "confirmado")
        self.assertEqual([e[0] for e in self.falso.escritas].count("mover"), 1)

    def test_falha_na_busca_de_pendentes_nao_impede_a_conferencia_de_todo(self):
        self.preparar(card())
        self.falso.falhar_busca_de_pendentes = True
        self.assertEqual(self.rodar(), 1)  # a busca falhou e isso fica à vista
        self.assertEqual(self.situacao(), "confirmado")  # mas o card em Todo foi conferido

    def test_registro_devolvido_ja_resolvido_nao_entra_na_busca_de_pendentes(self):
        resolvido = card("Sem aceite.")
        self.preparar(resolvido)
        self.assertEqual(self.rodar(), 0)  # barrado, movido e registrado como devolvido
        escritas = len(self.falso.escritas)
        self.assertEqual(self.rodar(), 0)
        self.assertEqual(len(self.falso.escritas), escritas)  # nada a finalizar

    def test_card_que_mudou_antes_da_devolucao_nao_e_movido(self):
        self.preparar(card("Sem aceite."))
        self.falso.ao_reler = lambda c: c.update(description=COMPLETO)
        self.assertEqual(self.rodar(), 0)
        self.assertEqual([e[0] for e in self.falso.escritas], ["commentCreate"])  # barrou, mas não moveu
        self.assertEqual((self.eventos()[-1]["acao"], self.eventos()[-1]["resultado"]), ("Devolve o card para Backlog", "inconclusivo"))
        self.falso.ao_reler = None
        self.assertEqual(self.rodar(), 0)  # na execução seguinte, devolve
        self.assertEqual(self.situacao(), "devolvido")

    def test_transicao_feita_por_automacao_ou_fora_do_historico_nao_e_atribuida_a_humano(self):
        self.preparar(card(history={"nodes": [{"id": "hist-9", "createdAt": "2026-12-01T11:00:00.000Z", "toStateId": TODO,
                                               "actorId": None, "botActor": {"id": "app-1"}}]}))
        self.rodar()
        self.assertEqual((self.eventos()[0]["participante"]["tipo"], self.eventos()[0]["participante"]["nome"]), ("bot", "automação do Linear"))
        self.preparar(card(history={"nodes": []}))
        self.rodar()
        self.assertEqual((self.eventos()[0]["participante"]["nome"], self.eventos()[0]["id"][:17]), ("porteiro do aceite", "aceite-observado-"))

    def test_fora_do_alcance_card_descartavel_outro_estado_e_backlog(self):
        descartavel = card("Sem aceite.", id="uuid-1", identifier="LAB-1")
        em_backlog = card("Sem aceite.", id="uuid-2", identifier="LAB-2", state={"id": BACKLOG, "name": "Backlog", "type": "backlog"})
        outra_coluna = card("Sem aceite.", id="uuid-3", identifier="LAB-3", state={"id": "st-outro", "name": "Depois", "type": "unstarted"})
        self.preparar(descartavel, em_backlog, outra_coluna)
        self.assertEqual(self.rodar(), 0)
        self.assertEqual(self.falso.escritas, [])

    def test_nao_roda_sem_os_uuids_fixados_nem_com_chave_de_outro_usuario(self):
        self.preparar(card())
        with mock.patch.dict(os.environ, {"LINEAR_TIME_UUID": ""}):
            with self.assertRaises(linear.ErroLinear):
                self.rodar()
        with mock.patch.dict(os.environ, {"LINEAR_PUBLICADOR_USUARIO_UUID": "outro"}):
            with self.assertRaises(linear.ErroLinear):
                self.rodar()
        self.assertEqual(self.falso.escritas, [])


if __name__ == "__main__":
    unittest.main()
