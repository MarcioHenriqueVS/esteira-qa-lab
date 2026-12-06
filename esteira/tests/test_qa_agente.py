"""Agente QA no navegador (decisão 0015): relatório, veredito, capturas e protocolo do navegador."""

import base64
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import qa_agente as qa  # noqa: E402
import qa_navegador as qn  # noqa: E402

PERFIS = ["operador_alfa", "consulta_alfa"]
CFG = {"tetos": {"capturas": 2}, "max_bytes_captura": 3_000_000}


def png(largura=4, altura=3):
    linha = b"\x00" + b"\x00\x00\x00" * largura
    corpo = zlib.compress(linha * altura)

    def bloco(tipo, dados):
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados))
    return qa.PNG + bloco(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0)) + bloco(b"IDAT", corpo) + bloco(b"IEND", b"")


def criterio(**mudancas):
    base = {"id": "C1", "perfil": "operador_alfa", "resultado": "passou", "como_testou": "Confirmei o pedido.",
            "observado": "A tela mostrou o pedido confirmado.", "evidencias": ["E1"]}
    return {**base, **mudancas}


ACHADO = {"tipo": "ux", "severidade": "baixa", "titulo": "Botão sem estado de espera", "passos": "Clicar em Confirmar.",
          "esperado": "Botão desabilitado durante o envio.", "obtido": "Botão continua ativo.", "evidencias": ["E1"]}


class FalsoNavegador:
    def __init__(self, respostas):
        self.respostas, self.pedidos = list(respostas), []

    def pedir(self, pedido):
        self.pedidos.append(pedido)
        return dict(self.respostas.pop(0))


class TestRelatorio(unittest.TestCase):
    def test_relatorio_conferido(self):
        bom = {"resumo": "O pedido é confirmado e reserva o estoque.", "criterios": [criterio()], "achados": [ACHADO]}
        self.assertEqual(qa.validar_relatorio(bom, ["C1"], PERFIS, {"E1"}), [])
        ruins = [{**bom, "criterios": []}, {**bom, "criterios": [criterio(), criterio()]}, {**bom, "criterios": [criterio(evidencias=["E9"])]},
                 {**bom, "criterios": [criterio(perfil="admin")]}, {**bom, "criterios": [criterio(observado="")]},
                 {**bom, "achados": [{**ACHADO, "tipo": "outro"}]}, {**bom, "achados": [ACHADO] * 11}, {**bom, "extra": 1},
                 {**bom, "resumo": "chave sk-ant-abc123"}, None]
        for ruim in ruins:
            self.assertTrue(qa.validar_relatorio(ruim, ["C1"], PERFIS, {"E1"}), ruim)

    def test_veredito_exige_evidencia_do_mesmo_perfil_depois_de_login_e_interacao(self):
        capturas = [{"nome": "E1", "criterio": "C1", "perfil": "operador_alfa", "login_ok": True, "interagiu": True},
                    {"nome": "E2", "criterio": "C1", "perfil": "consulta_alfa", "login_ok": False, "interagiu": True},
                    {"nome": "E3", "criterio": "C1", "perfil": None, "login_ok": False, "interagiu": False},
                    {"nome": "E4", "criterio": "C2", "perfil": "operador_alfa", "login_ok": True, "interagiu": True}]
        finais, veredito = qa.julgar([criterio()], capturas)
        self.assertEqual((finais[0]["resultado"], veredito), ("passou", "aprovado"))
        # outro perfil, login que falhou, sem ação de teste, ou captura do teste de outro critério: não verificado
        for c in (criterio(perfil="consulta_alfa", evidencias=["E1"]), criterio(perfil="consulta_alfa", evidencias=["E2"]),
                  criterio(perfil="anonimo", evidencias=["E3"]), criterio(evidencias=["E4"])):
            finais, veredito = qa.julgar([c], capturas)
            self.assertEqual((finais[0]["resultado"], veredito), ("nao-verificado", "inconclusivo"), c)
        self.assertEqual(qa.julgar([criterio(), criterio(id="C2", resultado="falhou", evidencias=["E4"])], capturas)[1], "reprovado")

    def test_custo_com_as_parcelas_do_cache(self):
        cfg = {"modelo": "claude-opus-5-5", "preco_usd_por_mtok": {"claude-opus-5-5": {"entrada": 4.0, "saida": 20.0, "cache_escrita": 5.0, "cache_leitura": 0.4}}}
        uso = SimpleNamespace(input_tokens=1000, cache_creation_input_tokens=2000, cache_read_input_tokens=10000, output_tokens=500)
        self.assertEqual(qa.custo_da_resposta(cfg, "claude-opus-5-5", uso),
                         {"modelo": "claude-opus-5-5", "tokens_entrada": 13000, "tokens_saida": 500, "usd": 0.028, "sem_preco": None})
        self.assertEqual(qa.custo_da_resposta(cfg, "outro", uso)["sem_preco"], "modelo-sem-preco")


class TestFerramentas(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.saida = Path(self.pasta.name)

    def test_captura_registrada_com_criterio_perfil_e_interacao(self):
        estado = {"acoes": [], "capturas": [], "criterios": ["C1", "C2"], "criterio_atual": None}
        sessao = {"contexto": 2, "perfil": "operador_alfa", "login_ok": True}
        imagem = base64.b64encode(png()).decode()
        nav = FalsoNavegador([{"codigo": "ok", **sessao}, {"codigo": "ok", "png": imagem, **sessao}, {"codigo": "ok", "png": "nao-e-base64!", **sessao},
                              {"codigo": "ok", **sessao}, {"codigo": "ok", "png": imagem, **sessao}])
        self.assertIn("recusado", qa.executar_ferramenta("criterio", {"id": "C9"}, nav, estado, self.saida, CFG)[0]["text"])
        qa.executar_ferramenta("criterio", {"id": "C1"}, nav, estado, self.saida, CFG)
        qa.executar_ferramenta("clicar", {"papel": "button", "nome": "Confirmar", "x": "descartado"}, nav, estado, self.saida, CFG)
        self.assertEqual(nav.pedidos[0], {"acao": "clicar", "papel": "button", "nome": "Confirmar"})
        conteudo = qa.executar_ferramenta("capturar", {"descricao": "pedido confirmado"}, nav, estado, self.saida, CFG)
        self.assertEqual([b["type"] for b in conteudo], ["text", "image"])
        self.assertEqual(json.loads(conteudo[0]["text"])["evidencia"], "E1")
        self.assertTrue((self.saida / "E1.png").is_file())
        self.assertEqual({c: estado["capturas"][0][c] for c in ("criterio", "perfil", "login_ok", "interagiu")},
                         {"criterio": "C1", "perfil": "operador_alfa", "login_ok": True, "interagiu": True})
        conteudo = qa.executar_ferramenta("capturar", {"descricao": "x"}, nav, estado, self.saida, CFG)
        self.assertEqual(json.loads(conteudo[0]["text"])["codigo"], "captura-invalida")
        self.assertEqual(len(conteudo), 1)
        # no critério seguinte, só ver a tela não é interação: a captura não serve de evidência
        qa.executar_ferramenta("criterio", {"id": "C2"}, nav, estado, self.saida, CFG)
        qa.executar_ferramenta("ver_tela", {}, nav, estado, self.saida, CFG)
        qa.executar_ferramenta("capturar", {"descricao": "y"}, nav, estado, self.saida, CFG)
        self.assertEqual((estado["capturas"][1]["criterio"], estado["capturas"][1]["interagiu"]), ("C2", False))

    def test_png_conferido(self):
        self.assertTrue(qa.png_valido(png(), 10_000))
        self.assertFalse(qa.png_valido(png(), 10))
        self.assertFalse(qa.png_valido(png(9000, 2), 10_000_000))
        self.assertFalse(qa.png_valido(b"GIF89a" + png()[6:], 10_000))


class TestProtocoloDoNavegador(unittest.TestCase):
    CFG = {"max_resposta_navegador": 1000, "prazo_acao_segundos": 1}

    def navegador(self, script):
        return qa.Navegador(self.CFG, comando=[sys.executable, "-c", script])

    def test_ida_e_volta_por_linha(self):
        eco = ("import sys, json\nprint(json.dumps({'pronto': True}), flush=True)\n"
               "for linha in sys.stdin:\n    pedido = json.loads(linha)\n    if pedido['acao'] == 'fim': break\n"
               "    print(json.dumps({'codigo': 'ok', 'acao': pedido['acao']}), flush=True)\n")
        nav = self.navegador(eco)
        self.assertEqual(nav.iniciar(5), {"pronto": True})
        self.assertEqual(nav.pedir({"acao": "ver_tela"}), {"codigo": "ok", "acao": "ver_tela"})
        nav.encerrar()
        self.assertFalse(nav.perdido)

    def test_linha_incompleta_no_prazo_perde_o_navegador(self):
        lento = ("import sys, json, time\nprint(json.dumps({'pronto': True}), flush=True)\nsys.stdin.readline()\n"
                 "sys.stdout.write('{\"codigo\": \"ok\"'); sys.stdout.flush(); time.sleep(5)\n")
        nav = self.navegador(lento)
        self.assertTrue(nav.iniciar(5)["pronto"])
        self.assertEqual(nav.pedir({"acao": "ver_tela"}), {"codigo": "navegador-perdido"})
        self.assertTrue(nav.perdido)
        self.assertEqual(nav.pedir({"acao": "ver_tela"}), {"codigo": "navegador-perdido"})
        nav.encerrar()

    def test_caminho_so_relativo_do_preview(self):
        for bom in ("/", "/pedidos?pagina=2"):
            self.assertTrue(qn.caminho_valido(bom))
        for ruim in ("http://web/", "//evil.example/", "pedidos", "/a\\b", "/a\nb", "/" + "x" * 300, None):
            self.assertFalse(qn.caminho_valido(ruim), ruim)

    def test_senha_nunca_sai_na_resposta(self):
        self.assertEqual(qn.sem_senha('textbox "Senha": s3gr3d0-longo', "s3gr3d0-longo"), 'textbox "Senha": [senha]')
        self.assertEqual(qn.sem_senha("abc", ""), "abc")

    def test_pedido_limitado_antes_do_json(self):
        self.assertEqual(qn.ler_pedido(b'{"acao": "ver_tela"}'), {"acao": "ver_tela"})
        self.assertIsNone(qn.ler_pedido(b'{"acao": "' + b"x" * qn.MAX_PEDIDO + b'"}'))
        self.assertIsNone(qn.ler_pedido(b"[1]"))
        self.assertIsNone(qn.ler_pedido(b"nao json"))


class TestPublicacao(unittest.TestCase):
    def test_comentario_do_card_com_capturas_e_texto_simples(self):
        pedido = {"card": "LAB-5", "card_uuid": "u" * 36, "pr": "7", "sha": "a" * 40, "contrato": "b" * 64, "execucao_ci": "500", "tentativa_ci": "1"}
        rel = {"formato": 1, "run_id": "900", "run_attempt": "1", "card": "LAB-5", "card_uuid": "u" * 36, "pr": "7", "sha": "a" * 40,
               "contrato": "b" * 64, "esteira": {"execucao": "500", "tentativa": "1"}, "veredito": "aprovado",
               "concluido": True, "resumo": "Veja [x](http://x) @fulano", "criterios": [{**criterio(), "rebaixado": None}],
               "achados": [ACHADO], "capturas": [{"nome": "E1", "descricao": "pedido", "perfil": "operador_alfa", "contexto": 2, "criterio": "C1",
                             "login_ok": True, "interagiu": True}],
               "acoes": 9, "usd": 0.5}
        bruto = json.dumps(rel).encode()
        self.assertEqual(qa.ler_relatorio(bruto, pedido, "900", "1", ["C1"]), rel)
        self.assertEqual(qa.ler_relatorio(bruto, pedido, "900", "1", None), rel)
        for ruim, args in ((bruto, ("901", "1", ["C1"])), (bruto, ("900", "2", ["C1"])), (bruto, ("900", "1", ["C1", "C2"])),
                           (json.dumps({**rel, "veredito": "reprovado"}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "concluido": False}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "card_uuid": "v" * 36}).encode(), ("900", "1", ["C1"])), (b"{", ("900", "1", ["C1"])), (None, ("900", "1", None)),
                           # aprovado sem evidência, ou com captura de outro critério: o publicador refaz a conferência
                           (json.dumps({**rel, "criterios": [{**criterio(evidencias=[]), "rebaixado": None}]}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "capturas": [{**rel["capturas"][0], "criterio": "C2"}]}).encode(), ("900", "1", ["C1"]))):
            self.assertIsNone(qa.ler_relatorio(ruim, pedido, *args))
        self.assertIsNone(qa.ler_relatorio(bruto, {**pedido, "sha": "c" * 40}, "900", "1", ["C1"]))
        # captura citada ausente ou inválida no artefato: o critério vira não verificado e o veredito é refeito
        sem_png = qa.com_capturas_do_artefato(rel, set())
        self.assertEqual((sem_png["criterios"][0]["resultado"], sem_png["veredito"]), ("nao-verificado", "inconclusivo"))
        self.assertEqual(qa.com_capturas_do_artefato(rel, {"E1"})["veredito"], "aprovado")
        corpo = qa.renderizar_card(rel, pedido, {"execucao": "900", "tentativa": "1"}, {"E1": "https://uploads.linear.app/x.png"}, None)
        self.assertNotIn("](http://x)", corpo)
        self.assertIn("![E1](https://uploads.linear.app/x.png)", corpo)
        self.assertIn("✅ aprovado", corpo)
        self.assertTrue(corpo.rstrip().endswith("`"))
        self.assertIn(qa.marca_da_rodada("900"), corpo)
        sem_imagem = qa.renderizar_card(rel, pedido, {"execucao": "900", "tentativa": "1"}, {"E1": None}, "mudou")
        self.assertIn("_captura indisponível_", sem_imagem)
        self.assertIn("**Versão anterior.**", sem_imagem)


if __name__ == "__main__":
    unittest.main()
