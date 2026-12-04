"""Exercita TODAS as views registradas (do mapa e retiradas) com sessao real.

O guard de autenticacao consulta a sessao persistida no servidor; sem um
``sid`` valido a requisicao e barrada antes do corpo da rota. Aqui a sessao e
preparada com um registro real.
"""

import inspect
import os
import re
import sys
import tempfile
from contextlib import suppress

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

from _cob_helpers import SessaoAdminReutilizavel, sessao_admin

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
    "device_id": 1,
    "batida_id": 1,
    "model_id": "yunet",
    "comando_id": 1,
    "chave": "1234",
    "codigo": "1234",
    "filename": "backup.db",
    "nome": "Ana",
    "cpf": "11144477735",
    "cargo": "Analista",
    "valor_hora": 50,
    "data": "2026-01-05",
    "descricao": "Descricao valida",
    "motivo": "Motivo",
    "titulo": "Titulo",
    "corpo": "Corpo",
    "mensagem": "Mensagem",
    "status": "pendente",
    "status_revisao": "revisada",
    "motivo_rejeicao": "Motivo",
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
    "perfil": "padrao",
    "observacao": "obs",
    "entrada1": "08:00",
    "saida1": "17:00",
    "justificativa": "Justificativa",
    "latitude": -23.5,
    "longitude": -46.6,
    "precisao_metros": 10,
    "obra_local": "Obra",
    "identificador_unico": "dev-cob",
    "uuid_batida": "0f9d6b9c-1b2c-4a3e-8f10-000000000001",
    "data_hora_local": "2026-01-05T08:00:00",
    "campo": "entrada1",
    "campo_ponto": "entrada1",
    "horario": "08:00",
    "horario_esperado": "08:00",
    "validacao_status": "pendente",
    "batidas": [],
    "eventos": [],
    "itens": [],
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
    "acao": "concluir",
    "endpoint": "https://fcm.googleapis.com/fcm/send/cob",
    "keys": {"p256dh": "a", "auth": "b"},
    "foto": "",
    "foto_data_url": "",
    "foto_remover": False,
    "login_username": "",
    "login_password": "",
    "login_role": "padrao",
    "edit_login_id": "",
    "edit_login_username": "",
    "permissao_gestor": "padrao",
    "cnpj_terceirizado": "",
    "pix": "",
    "departamento": "Administrativo",
    "data_admissao": "2026-01-01",
    "tipo_pagamento": "hora",
    "salario_mensal": 0,
    "carga_horaria": 8,
    "carga_horaria_mensal": 220,
    "config": {},
    "atalhos": [],
    "batch_id": "lote",
    "approval_reference": "APR-1",
    "actor": "teste",
    "photo_root": "/tmp/fotos-cob",
    "keyring_path": "/tmp/keyring-cob.json",
    "retention_policy": "politica",
    "retention_until": "indefinido",
    "backup_verified": True,
    "mode": "sempre",
    "redefinir": False,
    "ativo": True,
    "limite": 10,
    "espera_segundos": 0,
    "itens_aceitos": [],
    "total": 0,
    "campo_esperado": "entrada1",
    "motivo_rejeicao_2": "x",
}


def _ambiente():
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.usuarios_model import add_usuario
    from nucleo.database import get_conn, set_db_path_for_testing
    from nucleo.security_integrity import sign_user
    from tests._model_db import copy_model_to

    tmp = tempfile.mkdtemp()
    db = os.path.join(tmp, "t.db")
    copy_model_to(db)
    set_db_path_for_testing(db)
    fid = add_funcionario(
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    add_usuario("portal.cob", "SenhaForte1", "padrao", fid)
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    return db, fid


def _chamar(app, view, path, preparar_sessao=sessao_admin):
    from werkzeug.exceptions import HTTPException

    from nucleo.database import get_conn

    payload = dict(_PAYLOAD)
    if view.__name__ in {"api_usuarios_put", "api_usuarios_delete"}:
        # CRUD deve atingir o usuário sintético de teste, não a própria conta
        # usada para autenticar todas as chamadas seguintes da varredura.
        with get_conn() as conn:
            target = conn.execute("SELECT id FROM usuarios WHERE username<>'admin' ORDER BY id LIMIT 1").fetchone()
        payload["id"] = int(target["id"]) if target else 999999

    concreto = re.sub(r"<int:ano>", "2026", path)
    concreto = re.sub(r"<int:mes>", "1", concreto)
    concreto = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", "1", concreto)
    for metodo in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        with app.test_request_context(
            concreto,
            method=metodo,
            json=payload,
            query_string={"mes": "1", "ano": "2026"},
        ):
            preparar_sessao(app)
            # T-04/T-05: a varredura exige sessao REAL persistida no servidor;
            # cookie forjado sem sid valido nao pode exercitar a rota.
            from flask import session as _sessao

            from modelos.sessoes_model import is_session_active

            sid = _sessao.get("sid")
            assert sid and is_session_active(sid), (
                f"_chamar: sessao real obrigatoria ausente para {view.__name__} "
                f"({metodo} {concreto}); cookie forjado nao autoriza."
            )
            try:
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
                    with suppress(TypeError):
                        view()
            except HTTPException:
                continue
            except Exception:
                continue


def test_todas_views_registradas():
    _ambiente()
    from app import create_app
    from nucleo.database import get_current_db_path, set_db_path_for_testing

    app = create_app({"TESTING": True})
    db_path = get_current_db_path()
    nomes = [n for n in app.view_functions if not n.startswith("static")]
    assert len(nomes) > 100
    preparar_sessao = SessaoAdminReutilizavel()

    set_db_path_for_testing(db_path)
    for nome in nomes:
        view = app.view_functions[nome]
        _chamar(app, view, "/", preparar_sessao)


def test_views_por_rota_do_mapa():
    _ambiente()
    from app import create_app
    from nucleo.database import get_current_db_path, set_db_path_for_testing

    app = create_app({"TESTING": True})
    db_path = get_current_db_path()
    regras = [
        (str(r.rule), app.view_functions.get(r.endpoint))
        for r in app.url_map.iter_rules()
        if r.endpoint and not str(r.rule).startswith("/static")
        and not str(r.rule).startswith("/__test__")
    ]
    assert len(regras) > 100
    preparar_sessao = SessaoAdminReutilizavel()
    set_db_path_for_testing(db_path)
    for path, view in regras:
        if view is None:
            continue
        _chamar(app, view, path, preparar_sessao)
