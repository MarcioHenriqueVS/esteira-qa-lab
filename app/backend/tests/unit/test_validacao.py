from fastapi.testclient import TestClient

from distribuidora.main import app


def test_senha_acima_de_72_bytes_e_rejeitada_sem_ecoar_o_valor() -> None:
    senha = "ç" * 37  # 74 bytes em UTF-8
    with TestClient(app) as cliente:
        resposta = cliente.post(
            "/api/auth/login", json={"email": "ana@alfa.example", "senha": senha}
        )
    assert resposta.status_code == 422
    assert senha not in resposta.text
