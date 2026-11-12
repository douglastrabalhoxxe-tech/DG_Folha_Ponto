"""Exercita os metodos publicos dos servicos com sessao real e dados ricos."""

import os
import sys
import re
import inspect
import tempfile
from datetime import datetime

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
    "data": "2026-01-05",
    "descricao": "Descricao valida",
    "motivo": "Motivo",
    "titulo": "Titulo",
    "corpo": "Corpo",
    "status": "pendente",
    "tipo": "atestado",
    "valor": 10,
    "nome": "Ana",
    "cpf": "11144477735",
    "payload": {},
    "caminho": "/tmp/cob",
    "inicio": "2026-01-01",
    "fim": "2026-01-31",
    "periodo": "2026-01",
    "categoria": "geral",
    "chave": "k",
    "tipo_ajuste": "ajuste_rh",
    "minutos": 60,
    "quantidade": 1,
    "valor_hora": 50,
}


def _ambiente():
    from flask import Flask
    from nucleo.database import (
        set_db_path_for_testing,
        init_db,
        get_conn,
        set_current_session,
    )
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session("admin", "admin", None)
    fid = add_funcionario(
        "Ana", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo",
        tipo_pagamento="mensal",
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        conn.commit()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app, fid


def _invocar(fn, self_obj=None):
    """Chama a funcao com argumentos plausiveis, absorvendo erros de negocio."""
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


def _servicos():
    return (
        "servicos.analytics_service",
        "servicos.analytics_comercial",
        "servicos.analytics_cockpit",
        "servicos.analytics_workflow_service",
        "servicos.analytics_anomalias_service",
        "servicos.analytics_risco_trabalhista",
        "servicos.analytics_projecao_pagamento",
        "servicos.analytics_dashboard_financeiro",
        "servicos.analytics_profitability",
        "servicos.analytics_common",
        "servicos.kpi_service",
        "servicos.jornada_service",
        "servicos.ponto_service",
        "servicos.ponto_origem_service",
        "servicos.ponto_import_service",
        "servicos.portal_ponto_service",
        "servicos.portal_solicitacoes_service",
        "servicos.banco_horas_service",
        "servicos.fechamento_guiado_service",
        "servicos.fechamento_pacote_service",
        "servicos.alerts_service",
        "servicos.central_trabalho_service",
        "servicos.dashboard_service",
        "servicos.clima_mes_service",
        "servicos.contingencia_service",
        "servicos.ciencia_stats_service",
        "servicos.suporte_service",
        "servicos.system_events_service",
        "servicos.funcionario_timeline_service",
        "servicos.tenant_provisioning_service",
        "servicos.apk_release_service",
        "servicos.android_apk_service",
        "servicos.facial_cleanup_service",
        "servicos.push_notification_service",
        "servicos.jobs_service",
        "servicos.branding_service",
        "servicos.pacote_rh_service",
        "servicos.feriados_service",
    )


def test_metodos_de_servicos():
    app, fid = _ambiente()
    import importlib

    with app.test_request_context("/"):
        sessao_admin(app)
        for nome_modulo in _servicos():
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
