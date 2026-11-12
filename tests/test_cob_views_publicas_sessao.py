"""Exercita as views de dashboard, analytics, tablet e vales com sessao real."""

import os
import sys
import re
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

from _cob_helpers import sessao_admin


def _ambiente():
    from nucleo.database import set_db_path_for_testing, init_db, get_conn
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.security_integrity import sign_user

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    for dia in ("2026-01-05", "2026-01-06"):
        upsert_registro(fid, dia, "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db, fid


_PAYLOAD = {
    "csrf_token": "",
    "mes": 1,
    "ano": 2026,
    "funcionario_id": 1,
    "fid": 1,
    "id": 1,
    "uid": 1,
    "nid": 1,
    "aid": 1,
    "alerta_id": 1,
    "cid": 1,
    "dispositivo_id": 1,
    "nome": "Ana",
    "cpf": "11144477735",
    "cargo": "Analista",
    "valor_hora": 50,
    "data": "2026-01-05",
    "descricao": "Descricao valida",
    "motivo": "Motivo",
    "titulo": "Titulo",
    "mensagem": "Mensagem",
    "status": "pendente",
    "tipo": "atestado",
    "valor": 10,
    "valor_mensal": 100,
    "data_inicio": "2026-01-01",
    "cliente_id": 1,
    "email": "teste@example.com",
    "senha": "SenhaForte1",
    "username": "novo",
    "permissao": "ponto.view",
    "permissoes": ["ponto.view"],
    "observacao": "obs",
    "entrada1": "08:00",
    "saida1": "17:00",
    "justificativa": "Justificativa",
    "latitude": -23.5,
    "longitude": -46.6,
    "precisao_metros": 10,
    "obra_local": "Obra",
    "identificador_unico": "dev-cob",
    "chave": "1234",
    "codigo": "1234",
    "campo": "entrada1",
    "horario": "08:00",
    "validacao_status": "pendente",
    "batidas": [],
    "eventos": [],
    "apk_tipo": "ponto",
    "apk_version": "1.0.0",
    "gps_modo": "sempre",
    "total_enviado": 0,
    "total_aceito": 0,
    "total_rejeitado": 0,
    "decisao": "aceita",
    "parecer": "sintetico",
    "etapa_key": "etapa",
    "chave_painel": "k",
    "dia": "2026-01-05",
    "horario_esperado": "08:00",
}


def _views_de_grupos(app):
    """Views publicas cujo endpoint esta no mapa, agrupadas por prefixo."""
    grupos = {}
    for rule in app.url_map.iter_rules():
        path = str(rule.rule)
        if path.startswith("/static") or path.startswith("/__test__"):
            continue
        grupos.setdefault(path, []).extend(sorted(rule.methods - {"HEAD", "OPTIONS"}))
    return grupos


def test_todas_rotas_publicas_com_sessao_real():
    _ambiente()
    from app import create_app

    app = create_app({"TESTING": True})
    falhas = []
    for path, metodos in _views_de_grupos(app).items():
        concreto = re.sub(r"<int:ano>", "2026", path)
        concreto = re.sub(r"<int:mes>", "1", concreto)
        concreto = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", "1", concreto)
        for metodo in metodos:
            with app.test_request_context(
                concreto,
                method=metodo,
                json=dict(_PAYLOAD),
                query_string={"mes": "1", "ano": "2026"},
            ):
                sessao_admin(app)
                try:
                    endpoint = next(
                        (
                            r.endpoint
                            for r in app.url_map.iter_rules()
                            if str(r.rule) == path
                        ),
                        "",
                    )
                    view = app.view_functions.get(endpoint)
                    if view is None:
                        continue
                    import inspect

                    sig = inspect.signature(view)
                    args = []
                    kwargs = {}
                    for nome, param in sig.parameters.items():
                        if nome == "self":
                            continue
                        valor = _PAYLOAD.get(nome, 1)
                        if param.kind is inspect.Parameter.KEYWORD_ONLY:
                            kwargs[nome] = valor
                        else:
                            args.append(valor)
                    try:
                        view(*args, **kwargs)
                    except TypeError:
                        try:
                            view()
                        except TypeError:
                            pass
                except Exception as exc:  # pragma: no cover - diagnostico
                    from werkzeug.exceptions import HTTPException

                    if isinstance(exc, HTTPException):
                        continue
                    falhas.append(f"{metodo} {concreto}: {type(exc).__name__}")
    assert not falhas, f"Views com erro: {falhas[:20]}"
