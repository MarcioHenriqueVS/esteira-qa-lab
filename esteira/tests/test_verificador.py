"""Verificador independente da fase 7: roteiro, executor, julgamento, reserva e publicação."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import aceite as ac  # noqa: E402
import navegador  # noqa: E402
import roteiro as rt  # noqa: E402
import verificador as vf  # noqa: E402
from test_aceite_pr import AUTOR, DESCRICAO, REPO, SHA, card  # noqa: E402

PERFIS = ["operador_alfa", "consulta_alfa"]


def passo(ident, acao, **campos):
    return {"id": ident, "acao": acao, **campos}


def roteiro_valido():
    return {"cenarios": [
        {"id": "S1", "criterio": "C1", "perfil": "operador_alfa", "tela": "desktop", "passos": [
            passo("P1", "clicar", alvo={"papel": "button", "nome": "Confirmar"}),
            passo("P2", "esperar_texto", alvo={"id_de_teste": "saldo"}, modo="igual", texto="1"),
            passo("P3", "geometria", alvo={"texto": "Saldo"}, regras=["visivel", "na_tela"])]},
        {"id": "S2", "criterio": "C2", "perfil": None, "tela": "celular", "passos": [
            passo("P1", "abrir", caminho="/pedidos?novo=1"),
            passo("P2", "preencher", alvo={"rotulo": "Quantidade"}, valor="2"),
            passo("P3", "tecla", tecla="Enter"),
            passo("P4", "esperar_visivel", alvo={"papel": "alert", "nome": "Sem estoque", "ordem": 1}),
            passo("P5", "sem_sobreposicao", alvos=[{"texto": "A"}, {"texto": "B"}])]}],
        "fora_do_navegador": []}


class TestRoteiro(unittest.TestCase):
    def test_roteiro_valido_e_impressao_estavel(self):
        r = roteiro_valido()
        self.assertEqual(rt.validar(r, ["C1", "C2"], PERFIS), [])
        self.assertEqual(rt.impressao(r), rt.impressao(json.loads(json.dumps(r, sort_keys=True))))
        self.assertTrue(rt.eh_assercao(r["cenarios"][0]["passos"][1]))
        self.assertFalse(rt.eh_assercao(r["cenarios"][0]["passos"][0]))

    def test_cobertura_dos_criterios(self):
        r = roteiro_valido()
        self.assertIn("critério sem cenário e sem motivo: C3", rt.validar(r, ["C1", "C2", "C3"], PERFIS))
        r["fora_do_navegador"] = [{"criterio": "C3", "motivo": "Código HTTP não aparece na tela."}]
        self.assertIn("fora_do_navegador: item fora do formato ou critério fora do aceite", rt.validar(r, ["C1", "C2", "C3"], PERFIS))
        r["fora_do_navegador"] = [{"criterio": "C3", "motivo": "so-na-api"}]
        self.assertEqual(rt.validar(r, ["C1", "C2", "C3"], PERFIS), [])
        r["fora_do_navegador"].append({"criterio": "C1", "motivo": "so-na-api"})
        self.assertIn("critério ao mesmo tempo em cenário e fora do navegador", rt.validar(r, ["C1", "C2", "C3"], PERFIS))
        self.assertTrue(rt.validar(roteiro_valido(), ["C1"], PERFIS))  # C2 não é do aceite

    def test_formato_dos_passos_e_alvos(self):
        def com(*passos, **cenario):
            r = roteiro_valido()
            r["cenarios"][0]["passos"] = list(passos) + [passo("P9", "esperar_visivel", alvo={"texto": "ok"})]
            r["cenarios"][0].update(cenario)
            return rt.validar(r, ["C1", "C2"], PERFIS)
        ruins = [
            passo("P1", "abrir", caminho="https://fora.example/"), passo("P1", "abrir", caminho="//fora.example"),
            passo("P1", "clicar", alvo={"papel": "button"}), passo("P1", "clicar", alvo={"papel": "botao", "nome": "x"}),
            passo("P1", "clicar", alvo={"texto": "a", "rotulo": "b"}), passo("P1", "clicar", alvo={"id_de_teste": "a b"}),
            passo("P1", "clicar", alvo={"texto": "a", "ordem": 99}), passo("P1", "tecla", tecla="F12"),
            passo("P1", "esperar_texto", alvo={"texto": "a"}, modo="regex", texto="x"),
            passo("P1", "geometria", alvo={"texto": "a"}, regras=["bonito"]), passo("P1", "sem_sobreposicao", alvos=[{"texto": "a"}]),
            passo("P1", "executar", codigo="x"), {**passo("P1", "clicar", alvo={"texto": "a"}), "script": "x"},
            {**passo("P1", "clicar", alvo={"texto": "a"}), "descricao": "prosa do card"}, passo("P1", "esperar_texto", alvo={"texto": "a"}, modo="igual", texto="x" * 121),
            passo("Q1", "clicar", alvo={"texto": "a"}), passo("P1", "preencher", alvo={"texto": "a"}, valor="linha\nquebrada"),
        ]
        for ruim in ruins:
            self.assertTrue(com(ruim), ruim)
        self.assertTrue(com(perfil="admin"))
        self.assertTrue(com(criterio="C9"))
        self.assertTrue(com(titulo="Prosa do card"))
        self.assertTrue(com(tela="tv"))
        self.assertTrue(com(passo("P1", "clicar", alvo={"texto": "a"}), passo("P1", "clicar", alvo={"texto": "b"})))  # id repetido
        r = roteiro_valido()
        r["cenarios"][1]["passos"] = [passo("P1", "abrir", caminho="/")]
        self.assertIn("S2: cenário sem nenhuma asserção", rt.validar(r, ["C1", "C2"], PERFIS))
        grande = roteiro_valido()
        grande["cenarios"] = [{**grande["cenarios"][0], "id": f"S{n}", "passos": [
            passo(f"P{i}", "esperar_texto", alvo={"texto": "y" * 120}, modo="igual", texto="z" * 120) for i in range(30)]} for n in range(1, 13)]
        self.assertEqual(rt.validar(grande, ["C1"], PERFIS), ["roteiro grande demais"])


class TestNavegador(unittest.TestCase):
    def test_regras_de_geometria(self):
        base = {"x": 10, "y": 10, "w": 100, "h": 20, "vw": 390, "vh": 844, "sw": 100, "cw": 100, "sh": 20, "ch": 20, "oculto": 0}
        self.assertEqual(navegador.regras_que_falham(base, ["visivel", "na_tela", "sem_corte"]), [])
        self.assertEqual(navegador.regras_que_falham({**base, "x": 350}, ["na_tela"]), ["na_tela"])
        self.assertEqual(navegador.regras_que_falham({**base, "sw": 180}, ["sem_corte"]), ["sem_corte"])
        self.assertEqual(navegador.regras_que_falham({**base, "oculto": 1}, ["visivel"]), ["visivel"])
        self.assertEqual(navegador.regras_que_falham({**base, "w": 0}, ["na_tela", "visivel"]), ["visivel"])

    def test_sobreposicao(self):
        a = {"x": 0, "y": 0, "w": 10, "h": 10}
        self.assertEqual(navegador.sobreposicao(a, {"x": 5, "y": 5, "w": 10, "h": 10}), 25.0)
        self.assertEqual(navegador.sobreposicao(a, {"x": 10, "y": 0, "w": 10, "h": 10}), 0.0)


def resultado(r=None, erro=None, codigos=None, **mudancas):
    r = r or roteiro_valido()
    codigos = codigos or {}
    dados = {"formato": 1, "sha": SHA, "run_id": "900", "run_attempt": "1", "roteiro": rt.impressao(r), "pronto": erro is None,
             "identidade": {"api": SHA, "web": SHA} if erro is None else {"api": None, "web": None}, "erro": erro,
             "cenarios": [] if erro else [
                 {"id": c["id"], "codigo": codigos.get(c["id"], "ok"),
                  "passos": [{"id": p["id"], "codigo": codigos.get(f"{c['id']}.{p['id']}", "ok")} for p in c["passos"]]}
                 for c in r["cenarios"]]}
    dados.update(mudancas)
    return json.dumps(dados).encode()


def julgar(bruto, r=None, criterios=("C1", "C2")):
    r = r or roteiro_valido()
    dados, problema = vf.ler_resultado(bruto, r, SHA, "900", "1")
    return vf.julgar(r, dados, problema, list(criterios))


class TestJulgamento(unittest.TestCase):
    def test_tudo_ok_aprova(self):
        v = julgar(resultado())
        self.assertEqual((v["resultado"], v["criterios"]), ("aprovado", {"C1": "passou", "C2": "passou"}))

    def test_assercao_que_falha_reprova_so_o_criterio_dela(self):
        v = julgar(resultado(codigos={"S1.P2": "falhou"}))
        self.assertEqual((v["resultado"], v["criterios"]), ("reprovado", {"C1": "falhou", "C2": "passou"}))

    def test_alvo_ausente_acao_interrompida_ou_login_que_falha_nao_reprovam(self):
        for codigos in ({"S1.P2": "alvo-ausente"}, {"S2": "interrompido", "S2.P2": "alvo-ausente", "S2.P3": "nao-executado",
                                                    "S2.P4": "nao-executado", "S2.P5": "nao-executado"},
                        {"S1": "login-falhou", "S1.P1": "nao-executado", "S1.P2": "nao-executado", "S1.P3": "nao-executado"}):
            v = julgar(resultado(codigos=codigos))
            self.assertEqual(v["resultado"], "inconclusivo", codigos)
            self.assertNotIn("falhou", v["criterios"].values())

    def test_fora_do_navegador_e_erro_do_executor(self):
        r = roteiro_valido()
        r["fora_do_navegador"] = [{"criterio": "C3", "motivo": "so-na-api"}]
        v = julgar(resultado(r), r, ("C1", "C2", "C3"))
        self.assertEqual((v["resultado"], v["criterios"]), ("inconclusivo", {"C1": "passou", "C2": "passou", "C3": "fora"}))
        so_fora = {"cenarios": [], "fora_do_navegador": [{"criterio": "C1", "motivo": "so-na-api"}]}
        self.assertEqual(julgar(resultado(so_fora), so_fora, ("C1",))["resultado"], "inconclusivo")
        v = julgar(resultado(erro="versao-servida-diferente"))
        self.assertEqual((v["resultado"], v["motivo"], set(v["criterios"].values())), ("inconclusivo", "versao-servida-diferente", {"nao_verificado"}))

    def test_resultado_conferido_contra_o_roteiro_e_a_execucao(self):
        outro = roteiro_valido()
        outro["cenarios"][0]["titulo"] = "outro"
        casos = {
            None: "resultado-ausente", b"{": "resultado-invalido", resultado(run_attempt="2"): "resultado-de-outra-execucao",
            resultado(sha="b" * 40): "resultado-de-outra-execucao", resultado(outro): "resultado-de-outra-execucao",
            resultado(erro="qualquer"): "resultado-invalido", resultado(identidade={"api": SHA, "web": "c" * 40}): "resultado-invalido",
            resultado(codigos={"S1.P1": "talvez"}): "resultado-invalido", resultado(codigos={"S1": "otimo"}): "resultado-invalido",
            resultado(pronto=False): "resultado-invalido", resultado(pronto="sim"): "resultado-invalido",
        }
        for bruto, problema in casos.items():
            self.assertEqual(vf.ler_resultado(bruto, roteiro_valido(), SHA, "900", "1")[1], problema, bruto)
        faltando = json.loads(resultado())
        faltando["cenarios"][0]["passos"].pop()
        self.assertEqual(vf.ler_resultado(json.dumps(faltando).encode(), roteiro_valido(), SHA, "900", "1")[1], "resultado-invalido")
        medida = json.loads(resultado())
        incoerentes = ({"S1": "login-falhou"}, {"S1": "login-falhou", "S1.P1": "nao-executado", "S1.P2": "falhou", "S1.P3": "nao-executado"},
                       {"S2": "interrompido"}, {"S2.P3": "nao-executado"}, {"S2": "interrompido", "S2.P2": "erro"},
                       {"S2": "interrompido", "S2.P1": "erro", "S2.P2": "ok"}, {"S2.P2": "erro"})
        for codigos in incoerentes:
            self.assertEqual(vf.ler_resultado(resultado(codigos=codigos), roteiro_valido(), SHA, "900", "1")[1], "resultado-invalido", codigos)
        coerente = {"S2": "interrompido", "S2.P2": "alvo-ausente", "S2.P3": "nao-executado", "S2.P4": "nao-executado", "S2.P5": "nao-executado"}
        self.assertIsNone(vf.ler_resultado(resultado(codigos=coerente), roteiro_valido(), SHA, "900", "1")[1])
        for medidas in ({"x": "texto"}, {"regras_que_falham": [["na_tela"]]}, {"regras_que_falham": ["bonito"]}, {"z": 1}):
            medida["cenarios"][0]["passos"][2]["medidas"] = medidas
            self.assertEqual(vf.ler_resultado(json.dumps(medida).encode(), roteiro_valido(), SHA, "900", "1")[1], "resultado-invalido", medidas)
        julgado = julgar(None)
        self.assertEqual((julgado["resultado"], julgado["motivo"]), ("inconclusivo", "resultado-ausente"))

    def test_relatorio_trata_o_roteiro_como_texto(self):
        r = roteiro_valido()
        r["cenarios"][0]["passos"][0]["alvo"] = {"papel": "button", "nome": "Veja [aqui](http://x) @fulano"}
        dados, _ = vf.ler_resultado(resultado(r, codigos={"S1.P2": "falhou"}), r, SHA, "900", "1")
        v = vf.julgar(r, dados, None, ["C1", "C2"])
        ctx = {"sha": SHA, "pr": "7", "execucao": "900", "tentativa": "1", "url": "https://github.com/x", "card_uuid": "uuid-12"}
        corpo = vf.renderizar_relatorio(v, r, dados, ctx, [{"sha": SHA[:12], "contrato": "c" * 12, "execucao": "900", "tentativa": "1"}])
        self.assertNotIn("](http://x)", corpo)
        self.assertIn("**Resultado: reprovado**", corpo)
        self.assertIn("| C1 | ❌ falhou | S1 |", corpo)
        self.assertIn('espera o texto id de teste "saldo" igual a "1"', corpo)
        self.assertIn('confere a geometria de elemento "Saldo" (visivel, na_tela)', corpo)
        self.assertIn("**S1 · C1** (operador_alfa, desktop)", corpo)
        self.assertEqual(vf.ler_rodape(corpo, "uuid-12")[0]["execucao"], "900")


class TestReservas(unittest.TestCase):
    def test_rodape_ida_e_volta(self):
        reservas = [{"sha": "a" * 12, "contrato": "b" * 12, "execucao": "1", "tentativa": "1"},
                    {"sha": "c" * 12, "contrato": "b" * 12, "execucao": "2", "tentativa": "3"}]
        corpo = "texto\n\n" + vf.rodape("uuid-1", reservas)
        self.assertEqual(vf.ler_rodape(corpo, "uuid-1"), reservas)
        self.assertIsNone(vf.ler_rodape(corpo, "uuid-2"))
        self.assertIsNone(vf.ler_rodape(vf.rodape("uuid-1", reservas) + "\nmais uma linha", "uuid-1"))

    def test_uma_verificacao_por_versao_e_contrato_e_teto(self):
        reservas = [{"sha": SHA[:12], "contrato": "f" * 12, "execucao": "1", "tentativa": "1"}]
        self.assertEqual(vf.problema_da_reserva(reservas, SHA, "f" * 64, 5, False), "ja-verificado")
        self.assertIsNone(vf.problema_da_reserva(reservas, SHA, "f" * 64, 5, True))
        self.assertIsNone(vf.problema_da_reserva(reservas, "b" * 40, "f" * 64, 5, False))
        self.assertEqual(vf.problema_da_reserva(reservas * 5, "b" * 40, "f" * 64, 5, True), "teto-de-verificacoes")

    def test_comentario_do_verificador_so_do_publicador(self):
        c = card()
        c["comments"]["nodes"].append({"id": "v1", "body": vf.rodape(c["id"], [{"sha": "a" * 12, "contrato": "b" * 12, "execucao": "1",
                                                                              "tentativa": "1"}]), "user": {"id": "outro"}})
        self.assertEqual(vf.comentario_do_verificador(c, AUTOR), (None, []))
        c["comments"]["nodes"][-1]["user"]["id"] = AUTOR
        self.assertEqual(vf.comentario_do_verificador(c, AUTOR)[0]["id"], "v1")

    def test_pr_do_card(self):
        def pull(ref, repo=REPO, base="main", numero=7):
            return {"number": numero, "head": {"ref": ref, "sha": SHA, "repo": {"full_name": repo}}, "base": {"ref": base}}
        self.assertEqual(vf.pr_do_card([pull("LAB-12-reserva")], "LAB-12")[0]["number"], 7)
        self.assertEqual(vf.pr_do_card([pull("LAB-13-x"), pull("LAB-12-x", repo="fork/x")], "LAB-12"), (None, "sem-pr"))
        self.assertEqual(vf.pr_do_card([pull("LAB-12-a"), pull("LAB-12-b", numero=8)], "LAB-12"), (None, "mais-de-um-pr"))
        self.assertEqual(vf.pr_do_card([pull("LAB-12-a", base="dev")], "LAB-12"), (None, "sem-pr"))


UUID = "11111111-2222-3333-4444-555555555555"
CONTRATO = ac.contrato(ac.extrair(DESCRICAO))
AMBIENTE = {"CARD": "LAB-12", "CARD_UUID": UUID, "PR": "7", "SHA_CANDIDATA": SHA, "CONTRATO": CONTRATO, "RUN_ID": "900",
            "ESTEIRA_EXECUCAO": "500", "ESTEIRA_TENTATIVA": "1",
            "RUN_ATTEMPT": "1", "GH_TOKEN": "t", "LINEAR_API_KEY_PUBLICADOR": "chave-do-publicador", "LINEAR_API_KEY": "chave-de-leitura"}


class FalsoLinear:
    def __init__(self, cartao):
        self.cartao, self.gravados = cartao, []

    def gravar(self, _chave, _uuid, existente, corpo):
        self.gravados.append((existente, corpo))
        self.cartao["comments"]["nodes"] = [c for c in self.cartao["comments"]["nodes"] if c is not existente] + [
            {"id": "v1", "body": corpo, "user": {"id": AUTOR}, "createdAt": "2026-12-05T13:00:00.000Z"}]
        return mock.Mock(), {"body": corpo}


class TestPassos(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.cartao = card(id=UUID, state={"id": "st-rt", "name": "Ready to test", "type": "started"})
        self.linear = FalsoLinear(self.cartao)
        self.ci_problema, self.artefatos = None, {}

    def rodar(self, funcao, pull=None, **extra):
        ambiente = {c: v for c, v in os.environ.items() if c not in ("GITHUB_OUTPUT", "GITHUB_STEP_SUMMARY")}
        with mock.patch.object(vf.linear, "exigir_destino", lambda: None), \
                mock.patch.object(vf.linear, "identidade", lambda _c: {"usuario": AUTOR, "workspace": "w"}), \
                mock.patch.object(vf.linear, "config", lambda: {"publicador_usuario_uuid": AUTOR}), \
                mock.patch.object(vf.linear, "estado_do_time", lambda *_a: "st-rt"), \
                mock.patch.object(vf.linear, "ler_card", lambda *_a, **_k: self.cartao), \
                mock.patch.object(vf.linear, "gravar_comentario", self.linear.gravar), \
                mock.patch.object(vf.gh, "chamar", lambda *_a: pull or {"state": "open", "head": {"sha": SHA}}), \
                mock.patch.object(vf, "ci_vigente", lambda *_a: ({}, self.ci_problema)), \
                mock.patch.object(vf, "_do_artefato", lambda _t, _r, nome, _a: self.artefatos.get(nome)), \
                mock.patch.dict(os.environ, {**ambiente, **AMBIENTE, **extra}, clear=True):
            return funcao(mock.Mock(saida=str(self.pasta / "saida"), candidata=str(self.pasta)))

    def reservar(self):
        self.assertEqual(self.rodar(vf.reservar), 0)
        return vf.comentario_do_verificador(self.cartao, AUTOR)[1]

    def test_reserva_e_publicacao_do_relatorio(self):
        (reserva,) = self.reservar()
        self.assertEqual((reserva["sha"], reserva["execucao"]), (SHA[:12], "900"))
        self.assertIn("verificação em andamento", self.linear.gravados[-1][1])
        roteiro = roteiro_valido()
        self.artefatos = {"roteiro-1": json.dumps(roteiro).encode(), "resultado-verificador-1": resultado(roteiro)}
        self.assertEqual(self.rodar(vf.publicar, ROTEIRO_HASH=rt.impressao(roteiro)), 0)
        corpo = self.linear.gravados[-1][1]
        self.assertIn("**Resultado: aprovado**", corpo)
        self.assertEqual(vf.ler_rodape(corpo, UUID), [reserva])
        eventos = json.loads((self.pasta / "saida" / "eventos.json").read_text())
        self.assertEqual([(e["participante"]["tipo"], e["fase"], e["resultado"]) for e in eventos],
                         [("teste", "verifica", "ok"), ("bot", "verifica", "ok")])
        # a mesma versão e o mesmo aceite não são reservados de novo, a não ser que peçam
        antes = len(self.linear.gravados)
        self.rodar(vf.reservar)
        self.assertEqual(len(self.linear.gravados), antes)
        self.rodar(vf.reservar, REPETIR="true")
        self.assertEqual(len(vf.comentario_do_verificador(self.cartao, AUTOR)[1]), 2)

    def test_publicacao_superada_ou_de_outra_reserva(self):
        self.reservar()
        self.rodar(vf.publicar, pull={"state": "open", "head": {"sha": "b" * 40}})
        self.assertIn("verificação superada: o PR avançou ou fechou. A próxima execução verifica a versão nova.", self.linear.gravados[-1][1])
        self.ci_problema = "tentativa-superada"
        self.rodar(vf.publicar)
        self.assertIn("verificação superada: a execução da esteira mudou. Para verificar de novo esta versão, dispare o verificador à mão "
                      "com repetir.", self.linear.gravados[-1][1])
        self.ci_problema = None
        self.cartao["comments"]["nodes"] = [c for c in self.cartao["comments"]["nodes"] if c["id"] != "com-1"]  # sem o registro do porteiro
        self.rodar(vf.publicar)
        self.assertIn("verificação superada: o aceite deixou de estar confirmado", self.linear.gravados[-1][1])
        antes = len(self.linear.gravados)
        self.rodar(vf.publicar, RUN_ID="901")  # a reserva vigente é de outra execução
        self.assertEqual(len(self.linear.gravados), antes)

    def test_sem_roteiro_ou_com_roteiro_divergente_publica_o_aviso_com_o_codigo(self):
        self.reservar()
        for falha, codigo in (("conferencia", "conferencia"), ("failure", "roteiro-failure"), ("Texto Livre!", "roteiro-ausente"),
                              ("success", "roteiro-ausente")):
            self.rodar(vf.publicar, ROTEIRO_HASH="", FALHA_ROTEIRO=falha)
            self.assertIn(f"**Resultado: inconclusivo** (`{codigo}`)", self.linear.gravados[-1][1])
        self.artefatos = {"roteiro-1": json.dumps(roteiro_valido()).encode()}
        self.rodar(vf.publicar, ROTEIRO_HASH="0" * 64)
        self.assertIn("(`roteiro-divergente`)", self.linear.gravados[-1][1])
    def test_agenda_recusada_sem_o_sandbox_do_navegador(self):
        saida = self.pasta / "saida_do_passo"
        self.rodar(vf.descobrir, GITHUB_EVENT_NAME="schedule", GITHUB_OUTPUT=str(saida))
        self.assertEqual(saida.read_text().splitlines(), ["ha_card=false"])

    def test_roteiro_com_a_chave_do_linear_e_recusado(self):
        saida = self.pasta / "saida_do_passo"
        vazado = roteiro_valido()
        vazado["cenarios"][1]["passos"][1]["valor"] = "chave-de-leitura"
        with mock.patch.object(vf, "chamar_modelo", lambda *a: {"modelo": "m", "uso": {"entrada": 1, "saida": 1}, "analise": vazado}):
            self.rodar(vf.roteirizar, GITHUB_OUTPUT=str(saida))
        self.assertEqual(saida.read_text().splitlines(), ["roteiro=", "falha=conferencia"])

    def test_reserva_exige_o_ci_ainda_vigente(self):
        self.ci_problema = "execucao-superada"
        self.rodar(vf.reservar)
        self.assertEqual(self.linear.gravados, [])

    def test_card_fora_da_coluna_ou_aceite_alterado_nao_reserva(self):
        self.cartao["state"] = {"id": "st-prog", "name": "In Progress", "type": "started"}
        self.rodar(vf.reservar)
        self.cartao["state"] = {"id": "st-rt", "name": "Ready to test", "type": "started"}
        self.rodar(vf.reservar, CONTRATO="0" * 64)
        self.assertEqual(self.linear.gravados, [])

    def test_roteirizar_entrega_o_roteiro_conferido_pela_saida_do_job(self):
        saida = self.pasta / "saida_do_passo"
        (self.pasta / "app" / "frontend" / "src").mkdir(parents=True)
        (self.pasta / "app" / "frontend" / "src" / "App.tsx").write_text("export const App = () => null;")
        (self.pasta / "app" / "frontend" / "src" / "App.test.tsx").write_text("teste")
        pedidos = []

        def modelo(_cfg, _instrucoes, mensagem, _esquema, analise=None):
            pedidos.append(json.loads(mensagem.split("\n\n", 1)[1]))
            return {"modelo": "claude-opus-5-5", "uso": {"entrada": 1, "saida": 1}, "analise": analise}
        boa = {**roteiro_valido(), "cenarios": roteiro_valido()["cenarios"]}
        with mock.patch.object(vf, "chamar_modelo", lambda *a: modelo(*a, analise=boa)):
            self.rodar(vf.roteirizar, GITHUB_OUTPUT=str(saida))
        linhas = dict(linha.split("=", 1) for linha in saida.read_text().splitlines())
        self.assertEqual(linhas["roteiro"], rt.impressao(boa))
        self.assertEqual(json.loads((self.pasta / "saida" / "roteiro.json").read_text()), boa)
        self.assertEqual([f["caminho"] for f in pedidos[0]["fontes"]], ["app/frontend/src/App.tsx"])
        self.assertEqual([c["id"] for c in pedidos[0]["criterios"]], ["C1", "C2"])
        saida.unlink()
        ruim = {**roteiro_valido(), "fora_do_navegador": [{"criterio": "C1", "motivo": "x"}]}
        with mock.patch.object(vf, "chamar_modelo", lambda *a: modelo(*a, analise=ruim)):
            self.rodar(vf.roteirizar, GITHUB_OUTPUT=str(saida))
        self.assertEqual(saida.read_text().splitlines(), ["roteiro=", "falha=conferencia"])
        evento = json.loads((self.pasta / "saida" / "eventos.json").read_text())[0]
        self.assertEqual((evento["participante"]["nome"], evento["fase"], evento["resultado"]),
                         ("verificador independente", "verifica", "inconclusivo"))
        self.assertEqual(evento["custo"], {"modelo": "claude-opus-5-5", "tokens_entrada": 1, "tokens_saida": 1, "usd": 2.4e-05, "sem_preco": None})


if __name__ == "__main__":
    unittest.main()
