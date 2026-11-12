"""O limite de respostas não deve materializar streams nem atrasar o SSE."""

import pytest
from flask import Flask, Response

from app import _limit_response_body


def test_limite_preserva_stream_preguicoso_e_fecha_gerador():
    consumed = []

    def stream():
        try:
            consumed.append("iniciado")
            yield "event: conectado\ndata: {}\n\n"
            consumed.append("segundo")
            yield "event: reconectar\ndata: {}\n\n"
        finally:
            consumed.append("fechado")

    response = Response(stream(), mimetype="text/event-stream")
    assert _limit_response_body(response, 128) is response
    assert consumed == []
    assert response.is_streamed
    iterator = iter(response.response)
    assert next(iterator).startswith("event: conectado")
    assert consumed == ["iniciado"]
    response.close()
    assert consumed == ["iniciado", "fechado"]


@pytest.mark.parametrize("streamed", [False, True])
def test_limite_de_tamanho_declarado_continua_obrigatorio(streamed):
    app = Flask(__name__)
    with app.app_context():
        response = Response(iter([b"a" * 32]) if streamed else b"a" * 32)
        response.headers["Content-Length"] = "32"
        result = _limit_response_body(response, 16)
        assert result.status_code == 413
        assert result.get_json() == {"error": "resposta_excede_limite"}
        assert result.headers["X-Response-Limit"] == "16"


def test_limite_calcula_tamanho_de_resposta_ja_materializada():
    app = Flask(__name__)
    with app.app_context():
        response = Response([b"a" * 32])
        response.headers.pop("Content-Length", None)
        assert not response.is_streamed
        assert _limit_response_body(response, 16).status_code == 413
