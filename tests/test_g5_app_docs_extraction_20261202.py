"""G5 — contrato da documentação extraída de create_app."""

from __future__ import annotations

from flask import session as flask_session

from nucleo.openapi_schemas import OPENAPI_DEFINITIONS
from tests._cob_helpers import sessao_admin
from tests.test_cob_app_py import _app


def test_apispec_preserva_contrato_depois_da_extracao():
    app = _app()
    client = app.test_client()
    with app.test_request_context("/"):
        sessao_admin(app)
        session_state = dict(flask_session)
    with client.session_transaction() as client_session:
        client_session.update(session_state)

    response = client.get("/apispec.json")
    assert response.status_code == 200, response.get_data(as_text=True)
    document = response.get_json()
    assert document["swagger"] == "2.0"
    assert document["info"] == {"title": "Folha Ponto API", "version": "1.0"}
    assert set(document["securityDefinitions"]) == {"BearerAuth", "CookieSession"}
    assert document["paths"]
    assert document["definitions"] == OPENAPI_DEFINITIONS
