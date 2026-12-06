"""Agente QA no navegador (decisão 0015): relatório, veredito, capturas, código, banco e protocolo do navegador."""

import base64
import importlib.util
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))

import qa_agente as qa  # noqa: E402
import qa_fontes as qf  # noqa: E402
import qa_navegador as qn  # noqa: E402

PERFIS = {"operador_alfa": {"email": "ana@alfa.example", "descricao": "Ana"}, "consulta_alfa": {"email": "caio@alfa.example", "descricao": "Caio"}}
CFG = {"tetos": {"capturas": 2}, "max_bytes_captura": 3_000_000}
ANA = "ana@alfa.example"
COM_PGLAST = importlib.util.find_spec("pglast") is not None


def png(largura=4, altura=3):
    linha = b"\x00" + b"\x00\x00\x00" * largura
    corpo = zlib.compress(linha * altura)

    def bloco(tipo, dados):
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados))
    return qa.PNG + bloco(b"IHDR", struct.pack(">IIBBBBB", largura, altura, 8, 2, 0, 0, 0)) + bloco(b"IDAT", corpo) + bloco(b"IEND", b"")


def criterio(**mudancas):
    base = {"id": "C1", "usuario": ANA, "resultado": "passou", "como_testou": "Confirmei o pedido.",
            "observado": "A tela mostrou o pedido confirmado.", "evidencias": ["E1"]}
    return {**base, **mudancas}


ACHADO = {"tipo": "ux", "severidade": "baixa", "titulo": "Botão sem estado de espera", "passos": "Clicar em Confirmar.",
          "esperado": "Botão desabilitado durante o envio.", "obtido": "Botão continua ativo.", "evidencias": ["E1"], "codigo": []}


class FalsoNavegador:
    def __init__(self, respostas):
        self.respostas, self.pedidos = list(respostas), []

    def pedir(self, pedido):
        self.pedidos.append(pedido)
        return dict(self.respostas.pop(0))


class TestRelatorio(unittest.TestCase):
    def test_relatorio_conferido_e_usuario_normalizado(self):
        bom = {"resumo": "O pedido é confirmado e reserva o estoque.", "criterios": [criterio(usuario="operador_alfa", evidencias=["E1", "Q1"])],
               "achados": [{**ACHADO, "codigo": ["app/a.py:3"]}]}
        consultas = {"Q1": {"criterio": "C1"}, "Q2": {"criterio": "C2"}}
        self.assertEqual(qa.validar_relatorio(bom, ["C1"], PERFIS, {"E1"}, consultas, {"app/a.py": {3}}), [])
        self.assertEqual(bom["criterios"][0]["usuario"], ANA)
        ruins = [{**bom, "criterios": []}, {**bom, "criterios": [criterio(), criterio()]}, {**bom, "criterios": [criterio(evidencias=["E9"])]},
                 {**bom, "criterios": [criterio(usuario="admin")]}, {**bom, "criterios": [criterio(observado="")]},
                 {**bom, "achados": [{**ACHADO, "tipo": "outro"}]}, {**bom, "achados": [ACHADO] * 11}, {**bom, "extra": 1},
                 {**bom, "achados": [{**ACHADO, "codigo": ["app/a.py:4"]}]}, {**bom, "achados": [{**ACHADO, "codigo": ["app/b.py:3"]}]},
                 {**bom, "criterios": [criterio(evidencias=["E1", "Q2"])]},  # consulta feita no teste de outro critério
                 {**bom, "resumo": "chave sk-ant-abc123"}, None]
        for ruim in ruins:
            self.assertTrue(qa.validar_relatorio(ruim, ["C1"], PERFIS, {"E1"}, consultas, {"app/a.py": {3}}), ruim)

    def test_veredito_exige_captura_do_usuario_depois_de_login_e_interacao(self):
        capturas = [{"nome": "E1", "criterio": "C1", "usuario": ANA, "login_ok": True, "interagiu": True},
                    {"nome": "E2", "criterio": "C1", "usuario": "caio@alfa.example", "login_ok": False, "interagiu": True},
                    {"nome": "E3", "criterio": "C1", "usuario": None, "login_ok": False, "interagiu": False},
                    {"nome": "E4", "criterio": "C2", "usuario": ANA, "login_ok": True, "interagiu": True}]
        finais, veredito = qa.julgar([criterio(evidencias=["E1", "Q1"])], capturas)
        self.assertEqual((finais[0]["resultado"], veredito), ("passou", "aprovado"))
        # outro usuário, login que falhou, sem ação de teste, captura de outro critério, ou só consulta ao banco: não verificado
        for c in (criterio(usuario="caio@alfa.example", evidencias=["E1"]), criterio(usuario="caio@alfa.example", evidencias=["E2"]),
                  criterio(usuario="anonimo", evidencias=["E3"]), criterio(evidencias=["E4"]), criterio(evidencias=["Q1"])):
            finais, veredito = qa.julgar([c], capturas)
            self.assertEqual((finais[0]["resultado"], veredito), ("nao-verificado", "inconclusivo"), c)
        self.assertEqual(qa.julgar([criterio(), criterio(id="C2", resultado="falhou", evidencias=["E4"])], capturas)[1], "reprovado")

    def test_custo_com_as_parcelas_do_cache(self):
        cfg = {"modelo": "claude-opus-5-5", "preco_usd_por_mtok": {"claude-opus-5-5": {"entrada": 4.0, "saida": 20.0, "cache_escrita": 5.0, "cache_leitura": 0.2}}}
        uso = SimpleNamespace(input_tokens=1000, cache_creation_input_tokens=2000, cache_read_input_tokens=10000, output_tokens=500)
        self.assertEqual(qa.custo_da_resposta(cfg, "claude-opus-5-5", uso),
                         {"modelo": "claude-opus-5-5", "tokens_entrada": 13000, "tokens_saida": 500, "usd": 0.026, "sem_preco": None})
        self.assertEqual(qa.custo_da_resposta(cfg, "outro", uso)["sem_preco"], "modelo-sem-preco")


class FalsoCodigo:
    def ler(self, caminho, inicio, linhas):
        return {"codigo": "ok", "conteudo": "3: x"}, {3}

    def buscar(self, texto, pasta):
        return {"codigo": "ok", "ocorrencias": ["app/b.py:7: x"]}, {"app/b.py": {7}}


class FalsoBanco:
    def consultar(self, sql):
        return {"codigo": "ok", "sql_executado": sql.upper(), "linhas": [{"id": 1}], "truncado": False, "parcial": False}


class CodigoGrande:
    def ler(self, caminho, inicio, linhas):
        return {"codigo": "ok", "conteudo": "x" * (qa.MAX_RETORNO + 1)}, {1}


class TestFerramentas(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.addCleanup(self.pasta.cleanup)
        self.saida = Path(self.pasta.name)

    def estado(self):
        return {"acoes": [], "capturas": [], "consultas": [], "entregues": {}, "criterios": ["C1", "C2"], "criterio_atual": None}

    def test_captura_registrada_com_criterio_usuario_e_interacao(self):
        estado = self.estado()
        sessao = {"contexto": 2, "usuario": ANA, "login_ok": True}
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
        self.assertEqual({c: estado["capturas"][0][c] for c in ("criterio", "usuario", "login_ok", "interagiu")},
                         {"criterio": "C1", "usuario": ANA, "login_ok": True, "interagiu": True})
        conteudo = qa.executar_ferramenta("capturar", {"descricao": "x"}, nav, estado, self.saida, CFG)
        self.assertEqual((json.loads(conteudo[0]["text"])["codigo"], len(conteudo)), ("captura-invalida", 1))
        # no critério seguinte, só ver a tela não é interação: a captura não serve de evidência
        qa.executar_ferramenta("criterio", {"id": "C2"}, nav, estado, self.saida, CFG)
        qa.executar_ferramenta("ver_tela", {}, nav, estado, self.saida, CFG)
        qa.executar_ferramenta("capturar", {"descricao": "y"}, nav, estado, self.saida, CFG)
        self.assertEqual((estado["capturas"][1]["criterio"], estado["capturas"][1]["interagiu"]), ("C2", False))

    def test_codigo_e_banco_registram_o_que_foi_entregue(self):
        estado = self.estado()
        fontes = {"codigo": FalsoCodigo(), "banco": FalsoBanco(), "patches": {"app/a.py": "@@ -1 +1,2 @@\n a\n+b"}}
        nav = FalsoNavegador([{"codigo": "ok", "contexto": 1, "usuario": ANA, "login_ok": True}])
        executar = qa.executar_ferramenta
        executar("ler_diff", {"arquivo": "app/a.py"}, nav, estado, self.saida, CFG, fontes)
        executar("ler_arquivo", {"caminho": "app/c.py"}, nav, estado, self.saida, CFG, fontes)
        executar("buscar_codigo", {"texto": "reserva"}, nav, estado, self.saida, CFG, fontes)
        self.assertEqual(estado["entregues"], {"app/a.py": {1, 2}, "app/c.py": {3}, "app/b.py": {7}})
        self.assertIn("sem-diff", executar("ler_diff", {"arquivo": "fora.py"}, nav, estado, self.saida, CFG, fontes)[0]["text"])
        self.assertIn("sem-diff", executar("ler_diff", {"arquivo": ["app/a.py"]}, nav, estado, self.saida, CFG, fontes)[0]["text"])
        executar("criterio", {"id": "C1"}, nav, estado, self.saida, CFG, fontes)
        executar("consultar_banco", {"sql": "select 1"}, nav, estado, self.saida, CFG, fontes)  # antes de qualquer ação de teste
        executar("abrir", {"caminho": "/"}, nav, estado, self.saida, CFG, fontes)
        abrir = estado["acoes"][-1]["n"]
        executar("consultar_banco", {"sql": "select 2"}, nav, estado, self.saida, CFG, fontes)
        self.assertEqual([(q["nome"], q["criterio"], q["interagiu"], q["acao_anterior"], q["usuario"], q["sql"]) for q in estado["consultas"]],
                         [("Q1", "C1", False, None, None, "SELECT 1"), ("Q2", "C1", True, abrir, ANA, "SELECT 2")])
        # troca de usuário no mesmo critério: a consulta seguinte não herda a ação da sessão anterior
        nav.respostas.append({"codigo": "ok", "contexto": 2, "usuario": "caio@alfa.example", "login_ok": True})
        executar("entrar", {"usuario": "consulta_alfa"}, nav, estado, self.saida, CFG, fontes)
        executar("consultar_banco", {"sql": "select 3"}, nav, estado, self.saida, CFG, fontes)
        self.assertEqual((estado["consultas"][-1]["interagiu"], estado["consultas"][-1]["acao_anterior"]), (False, None))
        # resposta que não cabe no retorno: não é entregue nem registrada como lida
        grande = qa.executar_ferramenta("ler_arquivo", {"caminho": "app/z.py"}, nav, estado, self.saida, CFG, {**fontes, "codigo": CodigoGrande()})
        self.assertEqual((json.loads(grande[0]["text"]), "app/z.py" in estado["entregues"]), ({"codigo": "resposta-grande-demais"}, False))
        sem_banco = {**fontes, "banco": None}
        self.assertIn("banco-indisponivel", executar("consultar_banco", {"sql": "select 1"}, nav, estado, self.saida, CFG, sem_banco)[0]["text"])

    def test_png_conferido(self):
        self.assertTrue(qa.png_valido(png(), 10_000))
        self.assertFalse(qa.png_valido(png(), 10))
        self.assertFalse(qa.png_valido(png(9000, 2), 10_000_000))
        self.assertFalse(qa.png_valido(b"GIF89a" + png()[6:], 10_000))


def git(raiz, *args):
    return subprocess.run(["git", "-C", str(raiz), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          capture_output=True, text=True, check=True).stdout.strip()


class TestCodigo(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        git(self.raiz, "init", "-q", ".")
        (self.raiz / "app").mkdir()
        (self.raiz / "app" / "pedido.py").write_text("def reservar():\n    return 'Reserva'\n")
        (self.raiz / ".env").write_text("SEGREDO=x\n")
        (self.raiz / "app" / "bin.dat").write_bytes(b"\x00\x01\x02")
        (self.raiz / "node_modules").mkdir()
        (self.raiz / "node_modules" / "x.js").write_text("reserva\n")
        os.symlink("pedido.py", self.raiz / "app" / "atalho.py")
        git(self.raiz, "add", "-A", "-f")
        git(self.raiz, "commit", "-q", "-m", "base")
        self.sha = git(self.raiz, "rev-parse", "HEAD")
        self.codigo = qf.Codigo(self.raiz, self.sha, {"max_bytes_rodada": 10_000, "max_bytes_arquivo": 1000})

    def test_so_arquivos_regulares_do_sha(self):
        self.assertEqual(sorted(self.codigo.arquivos), ["app/bin.dat", "app/pedido.py"])
        resposta, linhas = self.codigo.ler("app/pedido.py", 2, 10)
        self.assertEqual((resposta["conteudo"], linhas), ("2:     return 'Reserva'\n3: ", {2, 3}))
        for caminho in (".env", "app/atalho.py", "node_modules/x.js", "../fora", "/etc/passwd"):
            self.assertEqual(self.codigo.ler(caminho)[0]["codigo"], "arquivo-desconhecido", caminho)
        self.assertEqual(self.codigo.ler("app/bin.dat")[0]["codigo"], "binario")

    def test_busca_literal_e_limites(self):
        resposta, entregues = self.codigo.buscar("reserva")
        self.assertEqual((resposta["ocorrencias"], entregues), (["app/pedido.py:1: def reservar():", "app/pedido.py:2: return 'Reserva'"],
                                                                 {"app/pedido.py": {1, 2}}))
        for texto, pasta in (("r", None), ("reserva", ":(exclude)app"), ("reserva", "../"), ("reserva", "nao-existe/")):
            self.assertEqual(self.codigo.buscar(texto, pasta)[0]["codigo"], "recusado", (texto, pasta))
        pequeno = qf.Codigo(self.raiz, self.sha, {"max_bytes_rodada": 10, "max_bytes_arquivo": 1000})
        self.assertEqual(pequeno.ler("app/pedido.py")[0]["codigo"], "teto-de-codigo")


class TestBanco(unittest.TestCase):
    @unittest.skipUnless(COM_PGLAST, "pglast não instalado (o job do QA instala)")
    def test_so_um_select_sem_escrita_em_nenhum_nivel(self):
        self.assertEqual(qf.consulta_permitida("select email, perfil from usuario where empresa_id = 1 -- fim"),
                         (None, "SELECT email, perfil FROM usuario WHERE empresa_id = 1"))
        self.assertEqual(qf.consulta_permitida("SELECT 1;"), (None, "SELECT 1"))
        self.assertIsNone(qf.consulta_permitida("(select 1) union (select 2)")[0])
        for sql in ("update usuario set nome = 'x'", "select 1; drop table usuario", "select * into t2 from usuario",
                    "select * from usuario for update", "select * from (with x as (delete from usuario returning *) select * from x) t",
                    "select a from t where b in (select c from u for update)", "1) t; drop table x; --", "", "x" * 2001):
            self.assertEqual(qf.consulta_permitida(sql)[1], None, sql)
            self.assertIsNotNone(qf.consulta_permitida(sql)[0], sql)

    def test_sem_o_validador_a_consulta_e_recusada(self):
        with mock.patch.dict(sys.modules, {"pglast": None}):
            self.assertEqual(qf.consulta_permitida("select 1"), ("validador de SQL indisponível", None))

    def consultar(self, saida, cortado=False, codigo=0, erro=b""):
        chamadas = []

        def falso_rodar(comando, entrada, max_saida, prazo, ambiente):
            chamadas.append((comando, entrada))
            return codigo, saida, erro, cortado
        banco = qf.Banco(["docker", "compose"], {"PATH": "/usr/bin"}, segredos=["s3nha-da-semente"])
        with mock.patch.object(qf, "consulta_permitida", lambda sql: (None, "SELECT id FROM pedido")), mock.patch.object(qf, "rodar", falso_rodar):
            return banco.consultar("select id from pedido;"), chamadas

    def test_consulta_pelo_script_fixo_com_o_sql_reescrito_so_como_variavel(self):
        resposta, chamadas = self.consultar(b'{"id": 1}\n' * 101)
        comando, script = chamadas[0]
        self.assertEqual(script.decode(), qf.CONSULTA)
        self.assertIn("sql=SELECT id FROM pedido", comando)
        self.assertEqual(comando[comando.index("-U") + 1], "qa_leitura")
        self.assertEqual((len(resposta["linhas"]), resposta["truncado"], resposta["parcial"]), (100, True, False))

    def test_resultado_cortado_ilegivel_e_segredos(self):
        resposta, _ = self.consultar(b'{"id": 1}\n{"id": 2}\n{"id"', cortado=True)
        self.assertEqual((resposta["linhas"], resposta["parcial"], resposta["truncado"]), ([{"id": 1}, {"id": 2}], True, True))
        self.assertEqual(self.consultar(b'{"id": 1}\nnao-json\n')[0], {"codigo": "resultado-ilegivel"})
        separador = '{"nota": "a\u2028b"}\n'.encode()  # separador Unicode dentro do JSON não quebra a linha
        self.assertEqual(self.consultar(separador)[0]["linhas"], [{"nota": "a\u2028b"}])
        self.assertEqual(self.consultar(b'{"t": "s3nha-da-semente"}\n')[0]["linhas"], [{"t": "[segredo]"}])
        erro = self.consultar(b"", codigo=3, erro=b"ERROR:  coluna s3nha-da-semente\n")[0]
        self.assertEqual(erro, {"codigo": "erro-sql", "erro": "coluna [segredo]"})

    def test_processo_que_fecha_a_saida_e_segue_vivo_respeita_o_prazo(self):
        comeco = __import__("time").monotonic()
        with self.assertRaises(subprocess.TimeoutExpired):
            qf.rodar([sys.executable, "-c", "import os, time; os.close(1); os.close(2); time.sleep(5)"], b"", 1000, 0.5, dict(os.environ))
        self.assertLess(__import__("time").monotonic() - comeco, 3)

    def test_saida_limitada_durante_a_leitura(self):
        codigo, saida, _, cortado = qf.rodar([sys.executable, "-c", "print('x' * 100000)"], b"", 1000, 10, dict(os.environ))
        self.assertEqual((len(saida), cortado), (1000, True))
        with self.assertRaises(subprocess.TimeoutExpired):
            qf.rodar([sys.executable, "-c", "import time; time.sleep(5)"], b"", 1000, 0.5, dict(os.environ))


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

    def test_usuario_por_perfil_ou_email(self):
        self.assertEqual(qn.email_do_usuario("operador_alfa", PERFIS), ANA)
        self.assertEqual(qn.email_do_usuario(" Bia@Beta.Example ", PERFIS), "bia@beta.example")
        for ruim in ("admin", "a@b@c", "", None, "x" * 300 + "@y"):
            self.assertIsNone(qn.email_do_usuario(ruim, PERFIS), ruim)

    def test_senha_nunca_sai_na_resposta(self):
        self.assertEqual(qn.sem_senha('textbox "Senha": s3gr3d0-longo', "s3gr3d0-longo"), 'textbox "Senha": [senha]')
        self.assertEqual(qn.sem_senha("abc", ""), "abc")

    def test_pedido_limitado_antes_do_json(self):
        self.assertEqual(qn.ler_pedido(b'{"acao": "ver_tela"}'), {"acao": "ver_tela"})
        self.assertIsNone(qn.ler_pedido(b'{"acao": "' + b"x" * qn.MAX_PEDIDO + b'"}'))
        self.assertIsNone(qn.ler_pedido(b"[1]"))
        self.assertIsNone(qn.ler_pedido(b"nao json"))


class TestPublicacao(unittest.TestCase):
    def test_relatorio_lido_conferido_e_renderizado(self):
        pedido = {"card": "LAB-5", "card_uuid": "u" * 36, "pr": "7", "sha": "a" * 40, "contrato": "b" * 64, "execucao_ci": "500", "tentativa_ci": "1"}
        rel = {"formato": 1, "run_id": "900", "run_attempt": "1", "card": "LAB-5", "card_uuid": "u" * 36, "pr": "7", "sha": "a" * 40,
               "contrato": "b" * 64, "esteira": {"execucao": "500", "tentativa": "1"}, "veredito": "aprovado",
               "concluido": True, "resumo": "Veja [x](http://x) @fulano", "criterios": [{**criterio(evidencias=["E1", "Q1"]), "rebaixado": None}],
               "achados": [{**ACHADO, "codigo": ["app/a.py:3"]}],
               "capturas": [{"nome": "E1", "descricao": "pedido", "usuario": ANA, "contexto": 2, "criterio": "C1", "login_ok": True, "interagiu": True}],
               "consultas": [{"nome": "Q1", "criterio": "C1", "sql": "select id from pedido", "linhas": 1, "truncado": False,
                              "resultado": '[{"nota": "~~~ fim @x"}]', "exibicao_cortada": False, "interagiu": True, "acao_anterior": 4,
                              "usuario": ANA, "contexto": 2}],
               "referencias_entregues": ["app/a.py:3"], "acoes": 9, "usd": 0.5}
        bruto = json.dumps(rel).encode()
        self.assertEqual(qa.ler_relatorio(bruto, pedido, "900", "1", ["C1"]), rel)
        self.assertEqual(qa.ler_relatorio(bruto, pedido, "900", "1", None), rel)
        for ruim, args in ((bruto, ("901", "1", ["C1"])), (bruto, ("900", "2", ["C1"])), (bruto, ("900", "1", ["C1", "C2"])),
                           (json.dumps({**rel, "veredito": "reprovado"}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "concluido": False}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "card_uuid": "v" * 36}).encode(), ("900", "1", ["C1"])), (b"{", ("900", "1", ["C1"])), (None, ("900", "1", None)),
                           # aprovado sem captura (só consulta), captura de outro critério, consulta ou código fora do formato
                           (json.dumps({**rel, "criterios": [{**criterio(evidencias=["Q1"]), "rebaixado": None}]}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "capturas": [{**rel["capturas"][0], "criterio": "C2"}]}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "consultas": [{**rel["consultas"][0], "sql": ""}]}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "achados": [{**ACHADO, "codigo": ["sem-linha"]}]}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "achados": [{**ACHADO, "codigo": ["app/a.py:9"]}]}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "achados": [{**ACHADO, "codigo": [["app/a.py:3"]]}]}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "consultas": [{**rel["consultas"][0], "criterio": "C2"}]}).encode(), ("900", "1", ["C1"])),
                           (json.dumps({**rel, "consultas": [{**rel["consultas"][0], "acao_anterior": None}]}).encode(), ("900", "1", ["C1"]))):
            self.assertIsNone(qa.ler_relatorio(ruim, pedido, *args))
        self.assertIsNone(qa.ler_relatorio(bruto, {**pedido, "sha": "c" * 40}, "900", "1", ["C1"]))
        # captura citada ausente ou inválida no artefato: o critério vira não verificado e o veredito é refeito
        sem_png = qa.com_capturas_do_artefato(rel, set())
        self.assertEqual((sem_png["criterios"][0]["resultado"], sem_png["veredito"]), ("nao-verificado", "inconclusivo"))
        self.assertEqual(qa.com_capturas_do_artefato(rel, {"E1"})["veredito"], "aprovado")
        e = {"execucao": "900", "tentativa": "1"}
        corpo = qa.renderizar_card(rel, pedido, e, {"E1": "https://uploads.linear.app/x.png"}, None)
        self.assertNotIn("](http://x)", corpo)
        self.assertIn("![E1](https://uploads.linear.app/x.png)", corpo)
        self.assertIn("✅ aprovado", corpo)
        self.assertIn("~~~sql\nselect id from pedido\n~~~", corpo)
        self.assertNotIn('"~~~ fim', corpo)  # a cerca de dentro do resultado não fecha o bloco
        self.assertIn("`app/a.py:3`", corpo)
        self.assertTrue(corpo.rstrip().endswith("`"))
        self.assertIn(qa.marca_da_rodada("900"), corpo)
        sem_imagem = qa.renderizar_card(rel, pedido, e, {"E1": None}, "mudou")
        self.assertIn("_captura indisponível_", sem_imagem)
        self.assertIn("**Versão anterior.**", sem_imagem)


if __name__ == "__main__":
    unittest.main()
