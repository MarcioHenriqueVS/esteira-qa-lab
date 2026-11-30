import datetime as dt

import jwt
import pytest

from distribuidora.security import (
    TokenInvalido,
    conferir_senha,
    emitir_token,
    gerar_hash,
    ler_token,
)


def test_hash_confere_so_com_a_senha_certa() -> None:
    hash_ = gerar_hash("abc")
    assert conferir_senha("abc", hash_)
    assert not conferir_senha("abd", hash_)


def test_sem_usuario_nunca_confere() -> None:
    assert not conferir_senha("qualquer", None)


def test_token_ida_e_volta() -> None:
    dados = ler_token(emitir_token(7, 2, "operador"))
    assert (dados.usuario_id, dados.empresa_id, dados.perfil) == (7, 2, "operador")


def test_token_adulterado_e_rejeitado() -> None:
    token = emitir_token(7, 2, "operador")
    cabecalho, corpo, assinatura = token.split(".")
    adulterado = f"{cabecalho}.{corpo}.{assinatura[:-2]}xx"
    with pytest.raises(TokenInvalido):
        ler_token(adulterado)


def test_token_expirado_e_rejeitado() -> None:
    passado = dt.datetime.now(dt.UTC) - dt.timedelta(days=1)
    with pytest.raises(TokenInvalido):
        ler_token(emitir_token(7, 2, "operador", agora=passado))


def test_token_sem_exp_e_rejeitado() -> None:
    sem_exp = jwt.encode(
        {"sub": "7", "emp": 2, "perfil": "operador", "iat": dt.datetime.now(dt.UTC)},
        "segredo-de-teste-da-suite-com-32-bytes-ou-mais",
        algorithm="HS256",
    )
    with pytest.raises(TokenInvalido):
        ler_token(sem_exp)


def test_token_assinado_com_outro_segredo_e_rejeitado() -> None:
    agora = dt.datetime.now(dt.UTC)
    outro = jwt.encode(
        {
            "sub": "7",
            "emp": 2,
            "perfil": "operador",
            "iat": agora,
            "exp": agora + dt.timedelta(minutes=5),
        },
        "outro-segredo-tambem-com-32-bytes-ou-mais",
        algorithm="HS256",
    )
    with pytest.raises(TokenInvalido):
        ler_token(outro)
