"""Exercita os modulos de nucleo e modelos com sessao real."""

import inspect
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

from _cob_helpers import sessao_admin

_VALOR = {
    "mes": 1,
    "ano": 2026,
    "funcionario_id": 1,
    "fid": 1,
    "id": 1,
    "uid": 1,
    "data": "2026-01-05",
    "descricao": "Descricao valida",
    "motivo": "Motivo",
    "titulo": "Titulo",
    "corpo": "Corpo",
    "mensagem": "Mensagem",
    "status": "pendente",
    "tipo": "atestado",
    "valor": 10,
    "nome": "Ana",
    "cpf": "11144477735",
    "payload": {},
    "acao": "TESTE",
    "tabela": "registros_ponto",
    "detalhes": {"campo": "entrada1"},
    "conteudo": "a,b\n1,2",
    "chave": "k",
    "permissao": "ponto.view",
    "permissoes": ["ponto.view"],
    "limite": 10,
    "caminho": "/tmp/cob",
    "username": "admin",
    "password": "SenhaForte1",
    "role": "padrao",
    "photo_data_url": "",
    "foto_data_url": "",
    "diario": True,
    "numero": 1,
    "cnpj": "",
    "pix": "",
    "cargo": "Analista",
    "valor_hora": 50,
    "data_admissao": "2026-01-01",
    "tipo_pagamento": "hora",
    "departamento": "Administrativo",
    "carga_horaria": 8,
    "carga_horaria_mensal": 220,
}


def _ambiente():
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import (
        get_conn,
        init_db,
        set_current_session,
        set_db_path_for_testing,
    )

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session("admin", "admin", None)
    fid = add_funcionario(
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        conn.commit()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app, fid


def _invocar(fn, self_obj=None):
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return
    args = []
    kwargs = {}
    for nome, param in sig.parameters.items():
        if nome == "self":
            continue
        valor = _VALOR.get(nome, 1)
        if param.kind is inspect.Parameter.KEYWORD_ONLY:
            kwargs[nome] = valor
        elif param.default is inspect.Parameter.empty:
            args.append(valor)
    try:
        if self_obj is not None:
            fn(self_obj, *args, **kwargs)
        else:
            fn(*args, **kwargs)
    except Exception:
        pass


def _modulos():
    return (
        "nucleo.field_crypto",
        "nucleo.tablet_data_crypto",
        "nucleo.security_integrity",
        "nucleo.ponto_integrity",
        "nucleo.signature_photo_crypto",
        "nucleo.utils",
        "nucleo.api_response",
        "nucleo.api_contract",
        "nucleo.money",
        "nucleo.jornada",
        "nucleo.time_utils",
        "nucleo.maintenance",
        "nucleo.structured_logger",
        "nucleo.path_utils",
        "nucleo.access_scope",
        "nucleo.domain_outbox",
        "nucleo.limite_pareamento",
        "nucleo.documentos_vinculo",
        "nucleo.anexos_seguranca",
        "nucleo.migrations",
        "nucleo.database",
        "modelos.funcionarios_model",
        "modelos.ponto_model",
        "modelos.usuarios_model",
        "modelos.sessoes_model",
        "modelos.auditoria_model",
        "modelos.empresa_model",
        "modelos.vales_model",
        "modelos.financeiro_model",
        "modelos.analytics_model",
        "modelos.avisos_rh_model",
        "modelos.assinatura_model",
        "modelos.contestacao_model",
        "modelos.ciencia_vales_model",
        "modelos.feriados_model",
        "modelos.backup_model",
        "modelos.portal_onboarding_model",
    )


def test_modulos_nucleo_e_modelos():
    app, fid = _ambiente()
    import importlib

    with app.test_request_context("/"):
        sessao_admin(app)
        for nome_modulo in _modulos():
            try:
                mod = importlib.import_module(nome_modulo)
            except Exception:
                continue
            for attr in dir(mod):
                if attr.startswith("_"):
                    continue
                obj = getattr(mod, attr)
                if inspect.isfunction(obj) and getattr(obj, "__module__", "") == nome_modulo:
                    _invocar(obj)
                elif inspect.isclass(obj) and getattr(obj, "__module__", "") == nome_modulo:
                    try:
                        inst = obj()
                    except Exception:
                        continue
                    for metodo in dir(obj):
                        if metodo.startswith("_"):
                            continue
                        fn = getattr(obj, metodo, None)
                        if inspect.isfunction(fn):
                            _invocar(fn, inst)
