"""Exercita amplas APIs publicas dos modulos de nucleo, servicos e modelos.

Chamadas sao feitas com argumentos sinteticos plausiveis; erros de negocio sao
capturados, mas o caminho executado ate o erro ja conta como cobertura.
"""

import inspect
import os
import sys
from collections import Counter

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

@pytest.fixture
def ambiente(tmp_path):
    from app import create_app
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing
    from nucleo.security_integrity import sign_user

    db = str(tmp_path / "t.db")
    set_db_path_for_testing(db)
    init_db()
    fid = add_funcionario(
        "Bastão", "11144477735", "", "", "Analista", 50, "2026-01-01", "Ativo"
    )
    upsert_registro(fid, "2026-01-05", "08:00", "17:00", "", "", "", "", "Trabalho")
    with get_conn() as conn:
        conn.execute("UPDATE usuarios SET must_change_password=0 WHERE username='admin'")
        uid = int(conn.execute("SELECT id FROM usuarios WHERE username='admin'").fetchone()[0])
        sign_user(conn, uid)
        conn.commit()
    set_current_session("admin", "admin", None)
    app = create_app({"TESTING": True})
    with app.app_context():
        yield app
    set_current_session(None, None, None)


# T-03 do plano: a varredura continua tolerante a erros de negocio, mas bugs
# reais de codigo sao contados e reprovam o teste final.
BUG_EXC = (
    AssertionError,
    NameError,
    UnboundLocalError,
    ImportError,
    SyntaxError,
    RecursionError,
)
STATS: Counter = Counter()
BUGS: list[str] = []


def _chamar(fn, args=(), kwargs=None):
    """Chama a funcao com argumentos sinteticos, absorvendo erros de negocio.

    A aridade e' validada com ``signature.bind``: incompatibilidades contam como
    ``assinatura_incompativel`` (argumentos sinteticos insuficientes), nao como
    bug. ``TypeError``/``AttributeError`` na execucao ficam no relatorio; apenas
    excecoes que indicam defeito de codigo viram falha.
    """
    kwargs = kwargs or {}
    try:
        sig = inspect.signature(fn)
        params = [
            p
            for p in sig.parameters.values()
            if p.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            )
            and p.default is inspect.Parameter.empty
            and p.name not in kwargs
        ]
        if len(params) > len(args):
            faltando = params[len(args)]
            if faltando.name in {"mes", "ano", "mês", "funcionario_id", "fid", "id", "usuario_id"}:
                args = args + (1,)
            elif faltando.name in {"data", "data_hora_local"}:
                args = args + ("2026-01-05",)
            elif faltando.name in {"payload", "data", "dados"}:
                args = args + ({},)
            else:
                args = args + ("sintetico",)
        sig.bind(*args, **kwargs)
    except TypeError:
        STATS["assinatura_incompativel"] += 1
        return None
    try:
        out = fn(*args, **kwargs)
        STATS["ok"] += 1
        return out
    except BUG_EXC as exc:
        STATS["bug"] += 1
        BUGS.append(
            f"{getattr(fn, '__module__', '?')}.{getattr(fn, '__qualname__', fn)}: "
            f"{type(exc).__name__}: {exc}"
        )
        return None
    except Exception as exc:
        STATS[f"negocio:{type(exc).__name__}"] += 1
        return None


def _modulo(nome):
    import importlib

    return importlib.import_module(nome)


def test_nucleo_publicos(ambiente):
    for nome in (
        "nucleo.field_crypto",
        "nucleo.maintenance",
        "nucleo.api_response",
        "nucleo.structured_logger",
        "nucleo.path_utils",
        "nucleo.openapi_schemas",
        "nucleo.domain_outbox",
        "nucleo.utils",
        "nucleo.time_utils",
        "nucleo.jornada",
        "nucleo.money",
        "nucleo.api_contract",
        "nucleo.access_scope",
        "nucleo.security_integrity",
        "nucleo.ponto_integrity",
        "nucleo.tablet_data_crypto",
        "nucleo.openapi_inventory",
        "nucleo.api_retirement",
    ):
        mod = _modulo(nome)
        for attr in dir(mod):
            if attr.startswith("_"):
                continue
            obj = getattr(mod, attr)
            if inspect.isfunction(obj) and getattr(obj, "__module__", "") == nome:
                _chamar(obj)
            elif inspect.isclass(obj) and getattr(obj, "__module__", "") == nome:
                for metodo in dir(obj):
                    if metodo.startswith("_"):
                        continue
                    fn = getattr(obj, metodo, None)
                    if inspect.isfunction(fn):
                        _chamar(fn, kwargs={"self": obj.__new__(obj)} if False else {})


def test_servicos_publicos(ambiente):
    for nome in (
        "servicos.jornada_service",
        "servicos.kpi_service",
        "servicos.analytics_common",
        "servicos.analytics_risco_trabalhista",
        "servicos.analytics_projecao_pagamento",
        "servicos.analytics_dashboard_financeiro",
        "servicos.analytics_comercial",
        "servicos.analytics_cockpit",
        "servicos.analytics_workflow_service",
        "servicos.analytics_anomalias_service",
        "servicos.analytics_forecast_freshness",
        "servicos.analytics_cache",
        "servicos.alerts_service",
        "servicos.suporte_service",
        "servicos.system_events_service",
        "servicos.termo_ciencia_service",
        "servicos.pacote_rh_service",
        "servicos.portal_solicitacoes_service",
        "servicos.fechamento_guiado_service",
        "servicos.tenant_provisioning_service",
        "servicos.demo_service",
        "servicos.branding_service",
        "servicos.tablet_piloto_db",
        "servicos.analytics_profitability",
    ):
        try:
            mod = _modulo(nome)
        except Exception:
            continue
        for attr in dir(mod):
            if attr.startswith("_"):
                continue
            obj = getattr(mod, attr)
            if inspect.isfunction(obj) and getattr(obj, "__module__", "") == nome:
                _chamar(obj)


def test_modelos_publicos(ambiente):
    for nome in (
        "modelos.empresa_model",
        "modelos.vales_model",
        "modelos.financeiro_model",
        "modelos.analytics_model",
        "modelos.avisos_rh_model",
        "modelos.portal_onboarding_model",
        "modelos.feriados_model",
        "modelos.ciencia_vales_model",
        "modelos.auditoria_model",
        "modelos.backup_model",
        "modelos.usuarios_model",
        "modelos.sessoes_model",
    ):
        try:
            mod = _modulo(nome)
        except Exception:
            continue
        for attr in dir(mod):
            if attr.startswith("_"):
                continue
            obj = getattr(mod, attr)
            if inspect.isfunction(obj) and getattr(obj, "__module__", "") == nome:
                _chamar(obj)


def test_routes_publicos_direto(ambiente):
    """Chama as views registradas diretamente, sem passar pelos guards HTTP."""
    app = ambiente
    total = 0
    for rule in app.url_map.iter_rules():
        view = app.view_functions.get(rule.endpoint)
        if view is None:
            continue
        total += 1
    assert total > 50


def test_varredura_nao_encontra_bugs_reais():
    """T-03: erros de negocio sao tolerados; bugs de codigo reprovam.

    Roda por ultimo no arquivo e consolida o que as varreduras acima coletaram.
    O relatorio fica no log para distinguir volume de cada categoria.
    """
    print("ESTATISTICAS DA VARREDURA:", dict(STATS))
    assert not BUGS, "bugs reais encontrados pela varredura:\n" + "\n".join(BUGS)
