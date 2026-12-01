"""O2: contrato do evento v1 e recusa da coleta inteira."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from observatorio.coletor import coletar
from observatorio.coletor.evento import EventoInvalido, fases_do_processo, validar_evento, validar_lote

FASES = fases_do_processo()

VALIDO = {
    "versao": 1,
    "id": "T-01",
    "origem": "github",
    "tarefa": {"id": "T", "titulo": "Tarefa", "tipo": "feature"},
    "fase": "valida",
    "participante": {"tipo": "bot", "nome": "CI"},
    "acao": "Roda o CI",
    "resultado": "ok",
    "inicio": "2026-11-02T10:00:00-03:00",
    "fim": "2026-11-02T10:05:00-03:00",
    "motivo": None,
    "evidencias": [{"rotulo": "execução", "url": "https://github.com/x/y/actions/runs/1"}],
    "simulacao": False,
}


def variante(**mudancas):
    evento = copy.deepcopy(VALIDO)
    for campo, valor in mudancas.items():
        if valor is KeyError:
            evento.pop(campo, None)
        else:
            evento[campo] = valor
    return evento


class TestContrato(unittest.TestCase):
    def test_evento_valido_passa(self):
        validar_evento(VALIDO, FASES)

    def test_fases_seguem_a_ordem_do_processo(self):
        self.assertEqual(FASES, ["card", "prioriza", "aceite", "plano", "implementa", "valida",
                                 "verifica", "integra", "libera", "observa", "continuo"])

    def assertRecusa(self, evento, trecho):
        with self.assertRaises(EventoInvalido) as ctx:
            validar_evento(evento, FASES)
        self.assertIn(trecho, str(ctx.exception))

    def test_campo_obrigatorio_ausente(self):
        self.assertRecusa(variante(acao=KeyError), "acao")
        self.assertRecusa(variante(tarefa={"id": "T", "titulo": "x"}), "tarefa.tipo")
        self.assertRecusa(variante(fim=KeyError), "fim")

    def test_fase_ou_participante_desconhecido(self):
        self.assertRecusa(variante(fase="deploy"), "fase")
        self.assertRecusa(variante(participante={"tipo": "robo", "nome": "x"}), "participante.tipo")

    def test_resultado_fora_da_lista(self):
        self.assertRecusa(variante(resultado="aprovado"), "resultado")

    def test_data_sem_fuso(self):
        self.assertRecusa(variante(inicio="2026-11-02T10:00:00"), "sem fuso")

    def test_fim_antes_do_inicio(self):
        self.assertRecusa(variante(fim="2026-11-02T09:59:00-03:00"), "anterior ao início")

    def test_fim_ausente_sem_estar_em_andamento(self):
        self.assertRecusa(variante(fim=None), "sem estar em andamento")
        validar_evento(variante(fim=None, resultado="em_andamento"), FASES)
        self.assertRecusa(variante(resultado="em_andamento"), "não tem fim")

    def test_evidencia_so_https(self):
        self.assertRecusa(variante(evidencias=[{"rotulo": "x", "url": "http://exemplo"}]), "só https")

    def test_id_repetido(self):
        with self.assertRaises(EventoInvalido) as ctx:
            validar_lote([VALIDO, copy.deepcopy(VALIDO)], FASES)
        self.assertIn("id repetido", str(ctx.exception))


class TestColetaRecusada(unittest.TestCase):
    def test_lote_invalido_nao_grava_e_preserva_o_anterior(self):
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / "eventos.json"
            destino.write_text('{"anterior": true}', encoding="utf-8")
            codigo = coletar.executar(destino, fontes={"github": lambda _cache: ([variante(fase="deploy")], [])})
            self.assertEqual(codigo, 2)
            self.assertEqual(json.loads(destino.read_text(encoding="utf-8")), {"anterior": True})

    def test_github_indisponivel_mantem_a_coleta_anterior(self):
        def falha(_cache):
            raise RuntimeError("sem rede")

        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / "eventos.json"
            coletar.executar(destino, fontes={"github": lambda _c: ([VALIDO], [])},
                             agora=datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc))
            codigo = coletar.executar(destino, fontes={"github": falha}, agora=datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc))
            self.assertEqual(codigo, 0)
            fonte = json.loads(destino.read_text(encoding="utf-8"))["fontes"]["github"]
            self.assertEqual((fonte["eventos"], fonte["desatualizada"]), (1, True))
            self.assertEqual(fonte["agora"], "2026-11-29T12:00:00+00:00")
            self.assertIn("sem rede", fonte["avisos"][0])


if __name__ == "__main__":
    unittest.main()
