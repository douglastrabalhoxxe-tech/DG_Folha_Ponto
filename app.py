import configparser as _cp
import ipaddress
import json
import logging
import os
import socket
import sys
import threading
import time
from collections.abc import Collection, Mapping
from datetime import datetime, timedelta
from typing import cast

from flask import (
    Flask,
    Response,
    g,
    has_request_context,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask.sessions import SecureCookieSessionInterface
from flask.typing import ResponseReturnValue
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix


# --- systemd watchdog (sd_notify) ---
def _sd_notify(state: str) -> bool:
    """Envia notificacao para systemd via $NOTIFY_SOCKET."""
    notify_socket = os.getenv("NOTIFY_SOCKET")
    if not notify_socket:
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(state.encode("utf-8"), notify_socket)
        return True
    except OSError:
        return False


def _start_watchdog_ping(interval_seconds: int = 10) -> threading.Thread:
    """Inicia thread que envia WATCHDOG=1 periodicamente (interval < WatchdogSec)."""

    def _ping() -> None:
        while True:
            time.sleep(interval_seconds)
            _sd_notify("WATCHDOG=1")

    thread = threading.Thread(target=_ping, daemon=True, name="sd-watchdog")
    thread.start()
    return thread

type ConfigOverrides = Mapping[str, object] | None
type ContextValues = dict[str, object]


def _load_local_env() -> None:
    # O .env do projeto guarda as chaves da instalacao principal: a instancia
    # de outra empresa nunca o le (o supervisor ja entrega o ambiente dela).
    if os.getenv("FOLHA_PONTO_TENANT", "").strip():
        return
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    try:
        with open(env_path, encoding="utf-8") as env_file:
            lines = env_file.readlines()
    except OSError:
        return

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name and os.getenv(name) is None:
            os.environ[name] = value


_load_local_env()


def _project_root() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _read_app_version() -> str:
    return _build_info.read_app_version(_project_root())


def _read_git_commit_short() -> str:
    return _build_info.read_git_commit_short(_project_root())


def _read_git_branch() -> str:
    return _build_info.read_git_branch(_project_root())


def _read_git_worktree_state() -> str:
    return _build_info.read_git_worktree_state(_project_root())


DEFAULT_TRUSTED_HOSTS = ()

from modelos.auditoria_model import audit_key_configured
from modelos.empresa_model import get_empresa
from nucleo import app_metrics as _app_metrics
from nucleo import app_responses as _app_responses
from nucleo import build_info as _build_info

APP_VERSION = _read_app_version()
APP_COMMIT_SHORT = _read_git_commit_short()
APP_BRANCH = _read_git_branch()
APP_WORKTREE_STATE = _read_git_worktree_state()
from nucleo import paths as _paths
from nucleo.api_retirement import (
    is_retired_api_path,
    public_probe_paths,
    retire_legacy_api_routes,
)
from nucleo.app_assets import static_asset_version as _static_asset_version
from nucleo.app_docs import configure_app_docs
from nucleo.auth import has_permission, is_super_admin, permission_required
from nucleo.database import (
    get_conn,
    init_db,
    is_demo_mode_enabled,
    set_current_session,
)
from nucleo.database import (
    init_app as init_database_app,
)
from nucleo.identidade_empresa import conferir_identidade
from nucleo.security_headers import request_is_secure as _request_is_secure
from nucleo.utils import fmt_brl
from rotas import init_app_routes
from servicos.branding_service import branding_version
from servicos.demo_service import seed_demo_data_if_enabled
from servicos.jobs_service import jobs_service
from servicos.monitoring_service import (
    build_database_readiness_snapshot,
    runtime_monitor,
)
from servicos.security_monitor import SecurityMonitor
from servicos.tablet_piloto_db import init_tablet_piloto_db, migrate_legacy_tablet_db

# Reexport explícito para os contratos existentes (inclui o gauge do F3).
_register_sqlite_connections_gauge = _app_metrics._register_sqlite_connections_gauge
build_prometheus_metrics = _app_metrics.build_prometheus_metrics
_compress_static_response = _app_responses._compress_static_response
_limit_response_body = _app_responses._limit_response_body

try:
    from nucleo.api_retirement import public_probe_paths
except ImportError:
    # `nucleo.api_retirement` nao expoe `public_probe_paths` neste tree;
    # mantemos a allowlist de probes publicas sem registrar `/api/health`.
    def public_probe_paths() -> frozenset[str]:
        return frozenset(
            {
                "/health",
                "/live",
                "/ready",
                "/api/v1/system/health",
                "/api/v1/system/live",
                "/api/v1/system/ready",
            }
        )

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

_BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_CONFIG_PATH = str(_paths.config_file())
_default_app: Flask | None = None
_STARTED_AT = datetime.now().astimezone()
_PROBE_PATHS = public_probe_paths()
_BACKGROUND_LOCK = threading.Lock()
_background_started = False


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _cfg_bool(
    cfg: _cp.ConfigParser,
    section: str,
    key: str,
    default: bool = False,
) -> bool:
    try:
        return cfg.getboolean(section, key, fallback=default)
    except ValueError:
        return bool(default)


def _load_runtime_config() -> _cp.ConfigParser:
    cfg = _cp.ConfigParser()
    cfg.read(_CONFIG_PATH, encoding="utf-8")
    return cfg


def _config_int(value: object, default: int) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return default


def _app_config_value(app: Flask, key: str, default: object = None) -> object:
    config = cast(Mapping[str, object], app.config)
    return config.get(key, default)


def _resolve_secret(
    cfg: _cp.ConfigParser,
    config_overrides: ConfigOverrides = None,
) -> str:
    overrides = config_overrides or {}
    testing = bool(overrides.get("TESTING"))
    secret = (
        os.getenv("FOLHA_PONTO_SECRET")
        or overrides.get("SECRET_KEY")
        or cfg.get("server", "secret_key", fallback="")
    )
    secret = str(secret or "").strip()

    if testing and not secret:
        return "pytest-secret-key"

    if not secret or secret == "sua_chave_secreta_aqui":
        raise RuntimeError(
            "secret_key nao configurada em config.ini. "
            "Crie a chave [server] secret_key=<valor seguro> antes de iniciar."
        )

    # PT-02: mesma politica das chaves dedicadas (>=32 e sem placeholder).
    from nucleo.field_crypto import _validated_field_material

    if not testing and _validated_field_material(secret) is None:
        raise RuntimeError(
            "secret_key fraca: use pelo menos 32 caracteres aleatorios, "
            "sem valores de exemplo."
        )

    return secret


def _resolve_cookie_secure(
    cfg: _cp.ConfigParser,
    production: bool,
    force_https: bool,
) -> tuple[bool, bool]:
    """Resolve o modo do cookie de sessao.

    Retorna ``(cookie_secure, cookie_secure_auto)``. O modo ``auto`` (tambem
    aceito como ``adaptive``/``request``) marca o cookie como ``Secure`` apenas
    quando a requisicao corrente e reconhecida como HTTPS. Assim o login por
    ``http://127.0.0.1:5000`` funciona localmente sem enfraquecer o acesso
    publico HTTPS (Tailscale Funnel), onde o cookie continua ``Secure``.
    """

    raw = os.getenv("FOLHA_PONTO_COOKIE_SECURE")
    if raw is None:
        return (
            _cfg_bool(cfg, "server", "cookie_secure", production or force_https),
            False,
        )
    token = raw.strip().lower()
    if token in {"auto", "adaptive", "request"}:
        return False, True
    return token in {"1", "true", "yes", "on"}, False


class _AdaptiveSecureCookieSessionInterface(SecureCookieSessionInterface):
    """Session interface que decide o flag ``Secure`` por requisicao.

    Usada somente quando ``FOLHA_PONTO_COOKIE_SECURE=auto``. Fora de um request
    context (ex.: tarefas em background) cai no valor estatico configurado.
    """

    def get_cookie_secure(self, app: Flask) -> bool:
        if app.config.get("SESSION_COOKIE_SECURE_AUTO") and has_request_context():
            return bool(_request_is_secure())
        return bool(app.config.get("SESSION_COOKIE_SECURE", False))


# Rotas administrativas que aceitam pacotes de backup grandes (upload real de
# restauracao). Todas as demais continuam limitadas a 16 MB pelo Flask.
LARGE_RESTORE_UPLOAD_PATHS = frozenset(
    {
        "/api/v1/configuracao/backup/upload",
        "/api/v1/configuracao/full-backup/upload",
    }
)


def restore_upload_max_bytes() -> int:
    """Teto de upload para restauracao (padrao 2 GiB, limitado a 4 GiB)."""
    default = 2 * 1024 * 1024 * 1024
    try:
        value = int(os.getenv("FOLHA_PONTO_RESTORE_UPLOAD_MAX_BYTES", str(default)))
    except (TypeError, ValueError):
        value = default
    return max(16 * 1024 * 1024, min(value, 4 * 1024 * 1024 * 1024))


def waitress_serve_kwargs() -> dict[str, object]:
    """Opcoes do servidor de producao (isoladas para teste unitario).

    O padrao do waitress (1 GiB) tambem bloquearia pacotes de restauracao
    grandes. As demais rotas seguem limitadas pelo MAX_CONTENT_LENGTH do Flask.
    """
    kwargs: dict[str, object] = {"max_request_body_size": restore_upload_max_bytes()}
    if _env_bool("FOLHA_PONTO_TRUST_PROXY", False):
        # waitress 3.x descarta X-Forwarded-* por padrao quando nao ha
        # "trusted_proxy" configurado; sem isso o ProxyFix e o HSTS se perdem.
        kwargs["clear_untrusted_proxy_headers"] = False
    return kwargs


def _apply_base_config(app: Flask, cfg: _cp.ConfigParser, config_overrides: ConfigOverrides) -> bool:
    """Config base, secret, sessao, init_database_app e rota de teste (TESTING)."""
    trust_proxy = _env_bool("FOLHA_PONTO_TRUST_PROXY", False)
    secret = _resolve_secret(cfg, config_overrides)
    testing = bool((config_overrides or {}).get("TESTING"))
    # Auditoria e controle de seguranca: exige FOLHA_PONTO_AUDIT_KEY no boot
    # quando nao TESTING (minimo 32 caracteres; ver modelos.auditoria_model).
    if not testing and not audit_key_configured():
        raise RuntimeError(
            "FOLHA_PONTO_AUDIT_KEY obrigatoria no boot quando nao TESTING "
            "(minimo 32 caracteres)."
        )
    production = os.getenv("FLASK_ENV", "").strip().lower() == "production"
    force_https = _env_bool(
        "FOLHA_PONTO_FORCE_HTTPS",
        _cfg_bool(cfg, "server", "force_https", production),
    )
    cookie_secure, cookie_secure_auto = _resolve_cookie_secure(
        cfg, production, force_https
    )
    local_network_hosts = _discover_local_network_hosts()
    trusted_hosts = _resolve_trusted_hosts(local_network_hosts)
    # Adiciona IPs Tailscale (CGNAT 100.64.0.0/10) aos proxies confiáveis automaticamente
    tailscale_ips = set()
    for host in local_network_hosts:
        if host in ("localhost", "127.0.0.1", "::1"):
            continue
        try:
            parsed = ipaddress.ip_address(host)
            if parsed.version == 4 and ipaddress.IPv4Address("100.64.0.0") <= parsed <= ipaddress.IPv4Address("100.127.255.255"):
                tailscale_ips.add(host)
        except ValueError:
            continue
    trusted_proxy_ips = {
        item.strip()
        for item in os.getenv("FOLHA_PONTO_TRUSTED_PROXY_IPS", "127.0.0.1,::1").split(
            ","
        )
        if item.strip()
    } | tailscale_ips

    timeout_mins = int(cfg.get("server", "session_timeout_minutes", fallback="10"))
    funcionario_app_timeout_days = int(
        os.getenv(
            "FOLHA_PONTO_FUNCIONARIO_APP_SESSION_DAYS",
            cfg.get("server", "funcionario_app_session_days", fallback="7"),
        )
    )
    funcionario_app_timeout_minutes = max(1, funcionario_app_timeout_days) * 24 * 60

    # Controle de funcionalidades online (CNPJ, CEP, importação feriados, etc.)
    # True = funcionalidades online habilitadas; False = modo local/offline
    enable_online_features = _env_bool(
        "FOLHA_PONTO_ENABLE_ONLINE_FEATURES",
        _cfg_bool(cfg, "server", "enable_online_features", True),
    )

    runtime_settings: dict[str, object] = {
        "ENABLE_ONLINE_FEATURES": enable_online_features,
        "SECRET_KEY": secret,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": False if testing else cookie_secure,
        "SESSION_COOKIE_SECURE_AUTO": False if testing else cookie_secure_auto,
        "SESSION_REFRESH_EACH_REQUEST": False,
        "PREFERRED_URL_SCHEME": (
            "https"
            if force_https or cookie_secure or (cookie_secure_auto and trust_proxy)
            else "http"
        ),
        # Cadastro facial envia 2 imagens em base64 no JSON.
        "MAX_CONTENT_LENGTH": 16 * 1024 * 1024,
        "MAX_RESPONSE_CONTENT_LENGTH": 128 * 1024 * 1024,
        "MAX_FORM_MEMORY_SIZE": 2 * 1024 * 1024,
        "MAX_FORM_PARTS": 200,
        "TRUSTED_HOSTS": trusted_hosts or None,
        "LOCAL_NETWORK_HOSTS": local_network_hosts,
        "TRUSTED_PROXY_IPS": trusted_proxy_ips,
        "SESSION_TIMEOUT_MINUTES": timeout_mins,
        "FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES": funcionario_app_timeout_minutes,
        "FORCE_HTTPS": False if testing else force_https,
        "WTF_CSRF_ENABLED": True,
        "WTF_CSRF_SSL_STRICT": not testing,
        "APP_VERSION": APP_VERSION,
        "APP_COMMIT_SHORT": APP_COMMIT_SHORT,
        "APP_BRANCH": APP_BRANCH,
        "APP_WORKTREE_STATE": APP_WORKTREE_STATE,
        "APP_STARTED_AT": _STARTED_AT.isoformat(timespec="seconds"),
        "APP_PROCESS_ID": os.getpid(),
    }
    for key, value in runtime_settings.items():
        app.config[key] = value

    if config_overrides:
        for key, value in config_overrides.items():
            app.config[key] = value

    # Modo adaptativo: cookie Secure decidido por requisicao (HTTP local + HTTPS publico).
    if app.config.get("SESSION_COOKIE_SECURE_AUTO"):
        app.session_interface = _AdaptiveSecureCookieSessionInterface()

    init_database_app(app)
    app.secret_key = app.config["SECRET_KEY"]
    app.permanent_session_lifetime = timedelta(
        minutes=max(
            _config_int(_app_config_value(app, "SESSION_TIMEOUT_MINUTES"), timeout_mins),
            _config_int(
                _app_config_value(app, "FUNCIONARIO_APP_SESSION_TIMEOUT_MINUTES"),
                funcionario_app_timeout_minutes,
            ),
        )
    )

    if bool(_app_config_value(app, "TESTING", False)):
        def _test_error_route() -> ResponseReturnValue:
            raise RuntimeError("Teste de tratamento de erro 500")

        app.add_url_rule("/__test__/raise-error", view_func=_test_error_route)
    return testing


def _register_upload_guard(app: Flask) -> None:
    """before_request ANTES do CSRF: eleva o teto em rotas de restore grande."""
    # Uploads de restauracao (pacotes de backup com centenas de MB) precisam de
    # um teto maior que o MAX_CONTENT_LENGTH global de 16 MB. O ajuste tem de
    # acontecer ANTES do CSRFProtect: o CSRF le request.form para validar o
    # token e disparava 413 antes da view poder elevar o limite da rota.
    @app.before_request
    def _allow_large_restore_uploads():
        if request.path in LARGE_RESTORE_UPLOAD_PATHS:
            request.max_content_length = restore_upload_max_bytes()


def _register_boot_security_check(app: Flask) -> None:
    """Boot check (OBS-01/07): avisa no log quando configuracao de producao
    tem cookie sem Secure ou TRUST_PROXY inconsistente com FORCE_HTTPS."""

    @app.before_request
    def _boot_security_check():
        if getattr(g, "_boot_security_checked", False):
            return
        g._boot_security_checked = True

        cookie_secure = app.config.get("SESSION_COOKIE_SECURE", False)
        trust_proxy = _env_bool("FOLHA_PONTO_TRUST_PROXY", False)
        force_https = app.config.get("FORCE_HTTPS", False)
        force_hsts = _env_bool("FOLHA_PONTO_FORCE_HSTS", False)

        if not app.config.get("TESTING", False):
            # Producao: cookie deve ser Secure
            if not cookie_secure:
                logger.warning(
                    "BOOT CHECK: FOLHA_PONTO_COOKIE_SECURE=0 em producao. "
                    "Defina COOKIE_SECURE=1 (ou 'auto') e FORCE_HTTPS=1 atras de TLS."
                )
            # TRUST_PROXY sem FORCE_HTTPS pode quebrar HSTS/rate-limit
            if trust_proxy and not force_https:
                logger.warning(
                    "BOOT CHECK: TRUST_PROXY=1 mas FORCE_HTTPS=0. "
                    "Configure FORCE_HTTPS=1 para que HSTS e rate-limit por IP funcionem atras do proxy."
                )
            # HSTS sem FORCE_HTTPS nao faz efeito
            if force_hsts and not force_https:
                logger.warning(
                    "BOOT CHECK: FORCE_HSTS=1 mas FORCE_HTTPS=0. "
                    "HSTS so tem efeito atras de TLS (FORCE_HTTPS=1)."
                )


def _init_csrf(app: Flask) -> CSRFProtect:
    """CSRFProtect + isencao de /static."""
    csrf = CSRFProtect(app)
    # Isentar arquivos estáticos do CSRF (evita acesso à session → Vary: Cookie)
    csrf.exempt("static")
    return csrf


def _register_prometheus(app: Flask) -> None:
    """Metricas Prometheus em /metrics (somente fora de TESTING)."""
    # Observabilidade: métricas Prometheus
    if not app.config.get("TESTING", False):
        try:
            from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

            metrics = build_prometheus_metrics()
            _PROM_REGISTRY = metrics.registry
            _HTTP_REQUESTS_TOTAL = metrics.requests_total
            _HTTP_REQUEST_DURATION_SECONDS = metrics.request_duration_seconds
            _ACTIVE_REQUESTS = metrics.active_requests

            @app.before_request
            def _prometheus_before_request():
                if request.path == "/metrics":
                    return None
                endpoint = request.endpoint or request.path
                _ACTIVE_REQUESTS.labels(method=request.method, endpoint=endpoint).inc()
                g._prom_start = time.perf_counter()

            @app.after_request
            def _prometheus_after_request(response):
                if request.path == "/metrics":
                    return response
                endpoint = request.endpoint or request.path
                if hasattr(g, "_prom_start"):
                    duration = time.perf_counter() - g._prom_start
                    _HTTP_REQUEST_DURATION_SECONDS.labels(
                        method=request.method, endpoint=endpoint
                    ).observe(duration)
                _HTTP_REQUESTS_TOTAL.labels(
                    method=request.method, endpoint=endpoint, status=response.status_code
                ).inc()
                _ACTIVE_REQUESTS.labels(method=request.method, endpoint=endpoint).dec()
                return response

            @app.route("/metrics")
            @permission_required("system.metrics")
            def _prometheus_metrics():
                return Response(generate_latest(_PROM_REGISTRY), mimetype=CONTENT_TYPE_LATEST)

            logger.info("Métricas Prometheus habilitadas em /metrics")
        except Exception as exc:
            logger.warning("Prometheus client não disponível ou erro ao inicializar: %s", exc)


def _register_asset_version_processor(app: Flask) -> None:
    """Context processor de versao de assets estaticos."""
    def inject_asset_version() -> ContextValues:
        static_root = os.path.abspath(
            app.static_folder or os.path.join(app.root_path, "static")
        )

        # Hash por conteúdo: a URL só muda quando o arquivo muda, sem o risco de
        # duas edições no mesmo segundo compartilharem uma versão imutável.
        # O cache evita reler o mesmo asset em cada include do template.
        version_cache: dict[tuple[str, int, int, int], str] = {}

        def static_asset_version(filename: object) -> str:
            return _static_asset_version(filename, static_root, version_cache)

        # PT-01: commit, branch, estado do worktree e inicio so para admin
        # autenticado; o rodape anonimo mostra apenas a versao publicada.
        detalhe_build = bool(
            has_request_context()
            and session.get("logged_in")
            and str(session.get("role") or "").strip().lower() == "admin"
        )
        return {
            "asset_version": static_asset_version("style.css"),
            "static_asset_version": static_asset_version,
            "app_version": APP_VERSION,
            "app_commit_short": APP_COMMIT_SHORT if detalhe_build else "",
            "app_branch": APP_BRANCH if detalhe_build else "",
            "app_worktree_state": APP_WORKTREE_STATE if detalhe_build else "",
            "app_started_at": (
                _STARTED_AT.isoformat(timespec="seconds") if detalhe_build else ""
            ),
        }

    app.context_processor(inject_asset_version)


def _bootstrap_database(app: Flask, testing: bool) -> None:
    """init_db/tablet, migracao legada, seed demo e job de analytics."""
    # Otimizacao interna da suite: nunca permite pular migracoes fora de TESTING.
    skip_db_bootstrap = testing and bool(
        _app_config_value(app, "SKIP_DB_BOOTSTRAP", False)
    )
    if not skip_db_bootstrap:
        # Antes de abrir o banco: empresa com pasta ou chave trocada nao sobe.
        conferir_identidade()
        init_db()
        init_tablet_piloto_db()
    if not testing:
        tablet_migration = migrate_legacy_tablet_db()
        if tablet_migration.get("migrated"):
            logger.info(
                "Banco mobile/tablet unificado no banco principal: %s",
                tablet_migration.get("copied"),
            )
    if not skip_db_bootstrap:
        demo_activation = seed_demo_data_if_enabled()
        if demo_activation:
            logger.info("Modo demonstracao ativo: base ficticia validada.")
            if isinstance(demo_activation, dict) and demo_activation.get("password"):
                demo_password = demo_activation.get("password") or ""
                # Nunca logar a senha demo; logar usuario/tamanho/expiracao.
                logger.warning(
                    "Credencial demo temporaria (exibir uma unica vez): "
                    "usuario=%s tamanho=%s expira=%s",
                    demo_activation.get("username", "demo_admin"),
                    len(str(demo_password)),
                    demo_activation.get("expires_at", ""),
                )
    # Nao bloqueia o startup com rebuild pesado: enfileira job (P-32).
    # Em TESTING o worker nao sobe; testes que precisam de analytics montam sob demanda.
    if not testing:
        try:
            from servicos.jobs_service import jobs_service

            job_id = jobs_service.enqueue_analytics_refresh(
                created_by="startup",
                source="boot",
            )
            logger.info(
                "Analytics enfileirado para sincronizacao assincrona no boot (job_id=%s).",
                job_id,
            )
        except Exception as exc:  # pragma: no cover - degradacao operacional segura
            logger.warning(
                "Falha ao enfileirar analytics na inicializacao: %s",
                exc,
            )


def _register_request_hooks(app: Flask, testing: bool) -> None:
    """before_request (sessao/manutencao/docs) e teardown de manutencao."""
    def sync_db_session() -> ResponseReturnValue | None:
        from nucleo.maintenance import register_request
        from nucleo.maintenance import status as maintenance_status

        if (
            not testing
            and _env_bool("FOLHA_PONTO_TRUST_PROXY", False)
            and _request_has_forwarded_headers()
        ):
            original_value = request.environ.get("werkzeug.proxy_fix.orig")
            original: Mapping[str, object] = (
                cast(Mapping[str, object], original_value)
                if isinstance(original_value, dict)
                else {}
            )
            proxy_ip = str(original.get("REMOTE_ADDR") or "")
            if proxy_ip not in app.config["TRUSTED_PROXY_IPS"]:
                logger.warning(
                    "Requisicao rejeitada de proxy nao confiavel: %s", proxy_ip
                )
                return jsonify({"error": "Proxy nao confiavel."}), 400
            # R-03: somente depois da origem validada os cabecalhos de proxy
            # (inclusive CF-Visitor) podem ser consumidos.
            g.proxy_origin_trusted = True

        if not register_request():
            state = maintenance_status()
            if request.path.startswith("/api/v1/"):
                from nucleo.api_response import api_v1_error

                return api_v1_error(
                    "manutencao_em_andamento",
                    "Sistema temporariamente em manutencao.",
                    status=503,
                    detail=str(state.get("reason") or ""),
                )
            if request.path.startswith("/api/"):
                return (
                    jsonify(
                        {
                            "error": "Sistema temporariamente em manutencao.",
                            "reason": state.get("reason"),
                        }
                    ),
                    503,
                )
            return (
                render_template(
                    "error.html",
                    message="Sistema temporariamente em manutenção. Tente novamente em instantes.",
                ),
                503,
            )
        g.maintenance_request_registered = True
        g.request_started_at = time.perf_counter()
        if is_retired_api_path(request.path):
            runtime_monitor.record_retired_api_attempt(request.path, request.method)
        # Probes publicas de liveness/readiness via allowlist de api_retirement;
        # `/api/health` nao e registrado.
        lightweight_probe = request.path in public_probe_paths()
        local_health_probe = request.remote_addr in {
            "127.0.0.1",
            "::1",
        } and lightweight_probe
        if (
            bool(_app_config_value(app, "FORCE_HTTPS", False))
            and not _request_is_secure()
            and not local_health_probe            and not _request_is_direct_lan(app)
        ):
            return redirect(request.url.replace("http://", "https://", 1), code=301)

        # Não acessar session para arquivos estáticos (evita Vary: Cookie em Flask 3.1+)
        if request.path.startswith("/static/"):
            g.request_started_at = time.perf_counter()
            return None

        username_value = session.get("username")
        role_value = session.get("role")
        employee_value = session.get("funcionario_id")
        set_current_session(
            username_value if isinstance(username_value, str) else None,
            role_value if isinstance(role_value, str) else None,
            employee_value if isinstance(employee_value, (int, str)) else None,
        )
        if not lightweight_probe:
            try:
                SecurityMonitor.maybe_scan(app)
            except Exception as exc:
                logger.warning("Falha no monitor de seguranca: %s", exc)

        if _is_documentation_path(request.path) and session.get("role") != "admin":
            if "logged_in" not in session:
                if request.path.startswith("/api/") or request.path == "/apispec.json":
                    return jsonify({"error": "Nao autenticado"}), 401
                return redirect(url_for("login"))
            from nucleo.auth import access_denied

            return access_denied(
                "O usuário não tem permissão para isso",
                detail="Contate o setor de RH/Admin para obter acesso.",
            )

        return None

    app.before_request(sync_db_session)

    # OBS-02: CSRF Origin/Referer check (modo log -> enforce via ORIGIN_CHECK_MODE)
    @app.before_request
    def _verify_origin_for_state_changing():
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return
        # Endpoints isentos de CSRF (tablet/Bearer) nao precisam de Origin check
        endpoint = request.endpoint
        if endpoint and endpoint.startswith("api_tablet_"):
            return
        if endpoint in {"api_auth_login", "api_auth_refresh", "api_auth_logout"}:
            return
        origin = request.headers.get("Origin")
        referer = request.headers.get("Referer")
        if not origin and not referer:
            return  # Clientes sem Origin/Referer (APK, ferramentas CLI) -> CSRF normal
        target_host = request.host
        # Chegando aqui ao menos um dos dois existe (linha 745); Origin tem
        # precedencia sobre Referer. Um unico parse tambem evita um ramo de
        # decisao que nunca poderia ser alcancado com os dois ausentes.
        try:
            from urllib.parse import urlparse
            ok = urlparse(origin or referer).netloc == target_host
        except Exception:
            ok = False
        mode = app.config.get("ORIGIN_CHECK_MODE", "log")
        if not ok:
            if mode == "enforce":
                from flask import abort
                abort(403, description="Origin/Referer invalido para requisicao de escrita.")
            else:
                logger.warning(
                    "Origin/Referer divergente: origin=%s referer=%s host=%s path=%s",
                    origin or "-",
                    referer or "-",
                    target_host,
                    request.path,
                )

    # S-01: proteger /apidocs - exige permissao system.docs
    DOC_PREFIXES = ("/apidocs", "/api/docs", "/apispec")

    @app.before_request
    def _proteger_documentacao():
        from flask import abort, request

        from nucleo.auth import has_current_permission
        if request.path.startswith(DOC_PREFIXES) and not has_current_permission("system.docs"):
            abort(403)

    def release_maintenance_request(_exc: BaseException | None) -> None:
        if getattr(g, "maintenance_request_registered", False):
            from nucleo.maintenance import unregister_request

            unregister_request()

    app.teardown_request(release_maintenance_request)


def _register_response_hooks(app: Flask) -> None:
    """after_request: metricas de runtime, security headers, no-cache em HTML/JS."""
    def capture_request_metrics(response: Response) -> Response:
        started_at = getattr(g, "request_started_at", None)
        if started_at is not None and not request.path.startswith("/static/"):
            route = request.url_rule.rule if request.url_rule else request.path
            runtime_monitor.record_request(
                route=route,
                method=request.method,
                status_code=response.status_code,
                duration_ms=(time.perf_counter() - started_at) * 1000,
            )
        from nucleo.security_headers import apply_security_headers

        apply_security_headers(response)
        app_config = cast(Mapping[str, object], app.config)
        raw_response_limit = app_config.get(            "MAX_RESPONSE_CONTENT_LENGTH", 128 * 1024 * 1024
        )
        response_limit = 128 * 1024 * 1024
        if isinstance(raw_response_limit, int) and raw_response_limit > 0:
            response_limit = raw_response_limit
        elif isinstance(raw_response_limit, str):
            try:
                parsed_response_limit = int(raw_response_limit)
            except ValueError:
                parsed_response_limit = 0
            if parsed_response_limit > 0:
                response_limit = parsed_response_limit
        response = _limit_response_body(
            response,
            response_limit,
        )
        return _compress_static_response(response)

    app.after_request(capture_request_metrics)

    @app.after_request
    def _no_cache_html(response):
        # Paginas HTML e JS sempre frescos: evita que o navegador sirva versoes
        # antigas apos correcoes (causa de erros "acao de pagina nao encontrada").
        ctype = response.headers.get("Content-Type", "")
        if "text/html" in ctype or "javascript" in ctype:
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response


def _register_context_processors(app: Flask) -> None:
    """Context processors de permissoes, empresa, demo, csp_nonce e config."""
    def inject_security_helpers() -> ContextValues:
        return {"has_permission": has_permission, "dono_do_sistema": is_super_admin}

    app.context_processor(inject_security_helpers)

    def inject_empresa_global() -> ContextValues:
        try:
            empresa = get_empresa()
        except Exception:
            empresa = {}
        try:
            version = branding_version(empresa.get("logo_path"), app.root_path)
        except Exception:
            version = branding_version("", app.root_path)
        return {"empresa": empresa, "branding_version": version}

    app.context_processor(inject_empresa_global)

    def inject_demo_mode() -> ContextValues:
        return {"demo_mode": is_demo_mode_enabled()}

    app.context_processor(inject_demo_mode)

    def inject_csp_nonce() -> ContextValues:
        try:
            from nucleo.security_headers import csp_nonce

            return {"csp_nonce": csp_nonce}
        except Exception:
            return {"csp_nonce": lambda: ""}

    app.context_processor(inject_csp_nonce)
    try:
        from nucleo.security_headers import csp_nonce as _csp_nonce_global

        app.jinja_env.globals.setdefault("csp_nonce", _csp_nonce_global)
    except Exception:
        pass

    def inject_config() -> ContextValues:
        try:
            cfg = _load_runtime_config()
            return {
                "config": {
                    "ENABLE_ONLINE_FEATURES": _env_bool(
                        "FOLHA_PONTO_ENABLE_ONLINE_FEATURES",
                        _cfg_bool(cfg, "server", "enable_online_features", True),
                    ),
                },
            }
        except Exception:
            return {"config": {"ENABLE_ONLINE_FEATURES": True}}

    app.context_processor(inject_config)


def _register_template_filter(app: Flask) -> None:
    """Filtros Jinja horas_hm, from_json e brl."""
    def horas_hm(valor: object) -> str:
        try:
            val = float(str(valor))
            sinal = "-" if val < 0 else ""
            val = abs(val)
            horas = int(val)
            minutos = int(round((val - horas) * 60))
            if minutos == 60:
                horas += 1
                minutos = 0
            return f"{sinal}{horas:02d}:{minutos:02d}"
        except (ValueError, TypeError):
            return "00:00"

    app.add_template_filter(horas_hm, "horas_hm")
    app.add_template_filter(json.loads, "from_json")
    app.add_template_filter(fmt_brl, "brl")


def _register_health_routes(app: Flask) -> None:
    """Probes /health, /live, /ready (+ mirrors /api/v1/system/*)."""
    def health() -> Response:
        # Liveness nao consulta SQLite, Redis, auditoria ou servicos externos.
        return jsonify({"status": "ok"})

    app.add_url_rule("/health", endpoint="health", view_func=health)
    # `/api/health` nao e registrado; use `/health` ou `/api/v1/system/health`.

    def live() -> Response:
        return jsonify({"status": "ok"})

    app.add_url_rule("/live", endpoint="live", view_func=live)
    app.add_url_rule("/api/v1/system/live", endpoint="live", view_func=live)

    def ready() -> tuple[Response, int]:
        readiness = build_database_readiness_snapshot()
        database_ok = readiness["database_ok"]
        migrations = readiness["migrations"]
        ready_ok = database_ok and not migrations.get("pending_versions")
        return jsonify({"status": "ready" if ready_ok else "not_ready"}), (
            200 if ready_ok else 503
        )

    app.add_url_rule("/ready", endpoint="ready", view_func=ready)
    app.add_url_rule("/api/v1/system/ready", endpoint="ready", view_func=ready)


def _register_error_handlers(app: Flask) -> None:
    """Handlers 403, CSRFError e Exception."""
    def handle_forbidden(exc: Exception) -> ResponseReturnValue:
        from nucleo.auth import access_denied

        description = (
            getattr(exc, "description", None) or "O usuário não tem permissão para isso"
        )
        return access_denied(
            (
                description
                if description and description != "403 Forbidden: Forbidden"
                else "O usuário não tem permissão para isso"
            ),
            detail="Contate o setor de RH/Admin para obter acesso.",
        )

    app.register_error_handler(403, handle_forbidden)

    def handle_csrf_error(exc: CSRFError) -> ResponseReturnValue:
        logger.info("%s", exc.description)

        mensagem = "Sessao expirada ou formulario antigo. Tente novamente pela pagina carregada agora."

        if request.path == "/login":
            session.clear()
            return (
                render_template(
                    "login.html",
                    error=mensagem,
                    empresa=get_empresa(),
                ),
                400,
            )

        if request.path.startswith("/api/"):
            if request.path.startswith("/api/v1/"):
                from nucleo.api_response import api_v1_error

                return api_v1_error(
                    "csrf_invalido",
                    mensagem,
                    status=400,
                    detail=exc.description or "",
                )
            return jsonify({"error": mensagem}), 400

        return (
            render_template(
                "login.html",
                error=mensagem,
                empresa=get_empresa(),
            ),
            400,
        )

    app.register_error_handler(CSRFError, handle_csrf_error)

    def handle_generic_exception(exc: Exception) -> ResponseReturnValue:
        if isinstance(exc, HTTPException):
            if request.path.startswith("/api/v1/"):
                from nucleo.api_response import api_v1_error

                status = int(exc.code or 500)
                return api_v1_error(
                    f"http_{status}",
                    exc.name or "Erro HTTP",
                    status=status,
                )
            return exc

        logger.exception("Unhandled exception: %s", exc)
        from nucleo.error_logger import log_exception
        log_exception(
            exc,
            {
                "path": request.path,
                "method": request.method,
                "ua": request.headers.get("User-Agent", ""),
            },
        )
        if request.path.startswith("/api/"):
            if request.path.startswith("/api/v1/"):
                from nucleo.api_response import api_v1_error

                return api_v1_error(
                    "erro_interno",
                    "Erro interno no servidor",
                    status=500,
                )
            return jsonify({"error": "Erro interno no servidor"}), 500

        message = str(exc) if app.debug else "Ocorreu um erro interno no servidor."
        return render_template("error.html", message=message), 500

    app.register_error_handler(Exception, handle_generic_exception)


def _register_app_routes(app: Flask) -> None:
    """Rotas dos blueprints, retirement de APIs legadas, OpenAPI e guards."""
    init_app_routes(app)

    retired_api_routes = retire_legacy_api_routes(app)
    if retired_api_routes:
        logger.info(
            "APIs antigas retiradas do mapa público: %s rota(s).",
            len(retired_api_routes),
        )

    # Garante cobertura OpenAPI para toda rota v1 registrada. Docstrings YAML
    # especificas continuam complementando/sobrescrevendo este inventario base.
    from nucleo.openapi_inventory import install_v1_openapi_inventory

    install_v1_openapi_inventory(app)

    from nucleo.auth import register_access_guards

    register_access_guards(app)


def _register_cli_commands(app: Flask) -> None:
    """Comandos CLI db-migrate e db-migration-status."""
    def db_migrate_command() -> None:
        """Aplica migracoes pendentes e falha se alguma nao puder ser concluida."""
        import click

        from nucleo.migrations import migration_status, run_migrations

        applied = []
        status = {"current": 0, "target": 0, "pending": 0}
        with get_conn() as conn:
            applied = run_migrations(conn)
            status = migration_status(conn)
        click.echo(
            f"Migracoes aplicadas: {len(applied)}; versao {status['current']}/{status['target']}."
        )

    app.cli.command("db-migrate")(db_migrate_command)

    def db_migration_status_command() -> None:
        """Exibe a versao atual do schema principal."""
        import click

        from nucleo.migrations import migration_status

        status = {"current": 0, "target": 0, "pending": 0}
        with get_conn() as conn:
            status = migration_status(conn)
        click.echo(
            f"Schema {status['current']}/{status['target']}; pendentes={status['pending']}."
        )

    app.cli.command("db-migration-status")(db_migration_status_command)


def create_app(config_overrides: ConfigOverrides = None) -> Flask:
    """Orquestra o registro do app em funcoes dedicadas (G1/A-08/PE-01)."""
    cfg = _load_runtime_config()
    app = Flask(__name__)
    # Em servidor local de producao, refletir edicoes de template sem exigir
    # restart do servico Windows (custo operacional). Sem impacto em seguranca.
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    if _env_bool("FOLHA_PONTO_TRUST_PROXY", False):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)

    testing = _apply_base_config(app, cfg, config_overrides)
    _register_upload_guard(app)
    _register_boot_security_check(app)
    csrf = _init_csrf(app)
    _register_prometheus(app)
    _register_asset_version_processor(app)
    configure_app_docs(app)
    _bootstrap_database(app, testing)
    _register_request_hooks(app, testing)
    _register_response_hooks(app)
    _register_context_processors(app)
    _register_template_filter(app)
    _register_health_routes(app)
    _register_error_handlers(app)
    _register_app_routes(app)
    _register_cli_commands(app)
    _exempt_public_tablet_csrf(app, csrf)
    _start_background_services(app)

    # O teardown da conexao ja e registrado por `init_database_app(app)` em
    # _apply_base_config. Nao fechar conexoes de outras threads aqui: cada
    # requisicao tem sua propria conexao thread-local e fechar a de outra
    # thread viva corrompe o modulo _sqlite3 (SIGSEGV).

    return app




def _exempt_public_tablet_csrf(app: Flask, csrf: CSRFProtect) -> None:
    for endpoint in (
        "api_tablet_parear",
        "api_tablet_batidas",
        "api_tablet_reconhecer",
        "api_tablet_sync",
        "api_tablet_apk_atualizacao",
        "download_android_apk_dispositivo",
        "api_tablet_offline_provisionar",
        "api_tablet_offline_modelo",
        # T7: auth por Bearer — cliente externo sem cookie/CSRF
        "api_auth_login",
        "api_auth_refresh",
        "api_auth_logout",
        "api_auth_me",
    ):
        view = app.view_functions.get(endpoint)
        if view:
            csrf.exempt(view)
    for view in app.view_functions.values():
        if getattr(view, "_device_csrf_exempt", False):
            csrf.exempt(view)


def _is_documentation_path(path: str) -> bool:
    return (
        path == "/apispec.json"
        or path == "/api/docs"
        or path.startswith("/api/docs/")
        or path.startswith("/flasgger_static/")
    )


def _discover_local_network_hosts() -> set[str]:
    hosts = {"127.0.0.1", "::1", "localhost"}
    
    # Try psutil first (more complete - gets all interfaces)
    try:
        import psutil
        for _iface, addrs in psutil.net_if_addrs().items():
            for addr in addrs:
                if addr.family == socket.AF_INET:
                    raw_host = str(addr.address).split("%", 1)[0]
                    try:
                        parsed = ipaddress.ip_address(raw_host)
                    except ValueError:
                        continue
                    # Tailscale usa CGNAT 100.64.0.0/10
                    is_tailscale = (
                        parsed.version == 4
                        and ipaddress.IPv4Address("100.64.0.0") <= parsed <= ipaddress.IPv4Address("100.127.255.255")
                    )
                    if parsed.is_private or parsed.is_loopback or parsed.is_link_local or is_tailscale:
                        hosts.add(raw_host)
                elif addr.family == socket.AF_INET6:
                    raw_host = str(addr.address).split("%", 1)[0]
                    try:
                        parsed = ipaddress.ip_address(raw_host)
                    except ValueError:
                        continue
                    # Tailscale IPv6 ULA (fd7a::/64 typically)
                    is_tailscale_v6 = (
                        parsed.version == 6
                        and parsed.is_private
                        and str(parsed).startswith("fd")
                    )
                    if parsed.is_private or parsed.is_loopback or parsed.is_link_local or is_tailscale_v6:
                        hosts.add(raw_host)
        return hosts
    except (ImportError, OSError):
        pass
    
    # Fallback to socket.getaddrinfo
    try:
        addresses = socket.getaddrinfo(socket.gethostname(), None)
    except OSError:
        return hosts
    for address in addresses:
        raw_host = str(address[4][0]).split("%", 1)[0]
        try:
            parsed = ipaddress.ip_address(raw_host)
        except ValueError:
            continue
        is_tailscale = (
            parsed.version == 4
            and ipaddress.IPv4Address("100.64.0.0") <= parsed <= ipaddress.IPv4Address("100.127.255.255")
        )
        if parsed.is_private or parsed.is_loopback or parsed.is_link_local or is_tailscale:
            hosts.add(raw_host)
    return hosts


def _resolve_trusted_hosts(local_network_hosts: set[str]) -> list[str]:
    configured_hosts = [
        item.strip()
        for item in os.getenv("FOLHA_PONTO_TRUSTED_HOSTS", "").split(",")
        if item.strip()
    ]
    return list(
        dict.fromkeys(
            [
                *DEFAULT_TRUSTED_HOSTS,
                *configured_hosts,
                *sorted(local_network_hosts),
            ]
        )
    )


def _request_has_forwarded_headers() -> bool:
    return any(
        request.headers.get(header)
        for header in (
            "X-Forwarded-For",
            "X-Forwarded-Host",
            "X-Forwarded-Port",
            "X-Forwarded-Proto",
            # R-03: o Cloudflare Tunnel tambem anuncia o protocolo externo por
            # aqui. Sem entrar na verificacao, um cliente que atinja o servico
            # diretamente poderia se passar por HTTPS sem passar pela origem
            # confiavel.
            "CF-Visitor",
        )
    )


def _request_is_direct_lan(app: Flask) -> bool:
    host = request.host.split(":", 1)[0].strip("[]").split("%", 1)[0]
    remote_addr = str(request.remote_addr or "").split("%", 1)[0]
    try:
        remote_ip = ipaddress.ip_address(remote_addr)
    except ValueError:
        return False
    remote_is_private = (
        remote_ip.is_private or remote_ip.is_loopback or remote_ip.is_link_local
    )
    local_hosts_value = _app_config_value(app, "LOCAL_NETWORK_HOSTS", set[str]())
    local_hosts: Collection[object] = (
        cast(Collection[object], local_hosts_value)
        if isinstance(local_hosts_value, (set, list, tuple))
        else ()
    )
    return remote_is_private and host in local_hosts


def get_app(
    config_overrides: ConfigOverrides = None,
    force_recreate: bool = False,
) -> Flask:
    global _default_app

    if config_overrides:
        return create_app(config_overrides)

    if force_recreate or _default_app is None:
        _default_app = create_app()

    return _default_app


def _running_under_pytest() -> bool:
    """Detecta execucao sob pytest.

    Importar ``app`` cria a aplicacao quando FOLHA_PONTO_EAGER_APP esta
    ligado. Durante os testes isso aplicaria migracoes no banco operacional.
    """
    if os.getenv("PYTEST_CURRENT_TEST"):
        return True
    return "pytest" in sys.modules


def _should_eager_load_app() -> bool:
    if _running_under_pytest():
        return False
    return os.getenv("FOLHA_PONTO_EAGER_APP", "1") != "0"


def _is_production_mode() -> bool:
    return os.getenv("FLASK_ENV", "").strip().lower() == "production"


def _should_use_waitress() -> bool:
    return _is_production_mode() or _env_bool("FOLHA_PONTO_USE_WAITRESS", False)


def _waitress_thread_count() -> int:
    try:
        return max(1, int(os.getenv("WAITRESS_THREADS", "4")))
    except (TypeError, ValueError):
        return 4


def _rotina_backup_automatico() -> None:
    while True:
        from nucleo.maintenance import status as maintenance_status

        if maintenance_status()["active"]:
            time.sleep(1)
            continue
        try:
            cfg = _load_runtime_config()
            backup_hora = int(cfg.get("server", "backup_hora", fallback="12"))
            from nucleo.time_utils import local_now

            _agendar_backup_automatico(local_now(), backup_hora)
        except Exception as exc:
            logger.error("Erro no backup automatico: %s", exc)
        time.sleep(30)


def _agendar_backup_automatico(agora: datetime, backup_hora: int) -> tuple[int, bool, str] | None:
    """Recupera a janela perdida usando a chave diaria persistida do job."""
    if not 0 <= backup_hora <= 23:
        raise ValueError("Hora do backup automatico fora de 0..23.")
    if agora.hour < backup_hora:
        return None
    result = jobs_service.enqueue_backup_job_with_status(
        created_by="scheduler", source="scheduled"
    )
    if result[1]:
        logger.info("Backup automatico enfileirado com sucesso: job=%s", result[0])
    return result


def _rotina_limpeza_sessoes() -> None:
    """Revoga tokens expirados e purga sessoes antigas (manutencao leve)."""
    import time

    # Primeira passagem apos boot (evita pico no start)
    time.sleep(45)
    while True:
        try:
            from nucleo.maintenance import status as maintenance_status

            if maintenance_status()["active"]:
                time.sleep(5)
                continue
            from modelos.sessoes_model import cleanup_expired_sessions

            stats = cleanup_expired_sessions()
            total = sum(int(v or 0) for v in stats.values())
            if total:
                logger.info("Limpeza de sessoes: %s", stats)
            from servicos.privacidade_service import (
                descartar_referencias_faciais_antigas,
            )

            descartar_referencias_faciais_antigas()
        except Exception as exc:
            logger.warning("Falha na limpeza de sessoes: %s", exc)
        # A cada 6 horas
        time.sleep(6 * 3600)


def _start_background_services(app: Flask) -> None:
    global _background_started

    if bool(_app_config_value(app, "TESTING", False)):
        return

    if not _should_use_waitress() and os.getenv("WERKZEUG_RUN_MAIN") != "true":
        return

    with _BACKGROUND_LOCK:
        if _background_started:
            return

        jobs_service.start_worker()
        from servicos.telemetry_service import telemetry_service

        telemetry_service.start()
        if os.getenv("FOLHA_PONTO_ENABLE_SCHEDULER", "1") != "0":
            threading.Thread(
                target=_rotina_backup_automatico,
                daemon=True,
                name="folha-ponto-backup-scheduler",
            ).start()
            threading.Thread(
                target=_rotina_limpeza_sessoes,
                daemon=True,
                name="folha-ponto-sessoes-cleanup",
            ).start()

        _background_started = True


app = get_app() if _should_eager_load_app() else None


def _ssl_context() -> tuple[str, str] | None:
    """Retorna (cert, key) para HTTPS se os arquivos existirem e SSL estiver
    habilitado via FOLHA_PONTO_USE_SSL=1. Retorna None caso contrario."""
    if not _env_bool("FOLHA_PONTO_USE_SSL", False):
        return None
    cert_dir = os.path.join(_BASE_DIR, "config", "ssl")
    cert_path = os.path.join(cert_dir, "folha_ponto.crt")
    key_path = os.path.join(cert_dir, "folha_ponto.key")
    if not (os.path.exists(cert_path) and os.path.exists(key_path)):
        logger.warning(
            "FOLHA_PONTO_USE_SSL=1 mas certificados nao encontrados em %s",
            cert_dir,
        )
        return None
    return cert_path, key_path


def main() -> None:
    cfg = _load_runtime_config()
    port = int(
        os.getenv("FOLHA_PONTO_PORT") or cfg.get("server", "port", fallback="5000")
    )
    threads = _waitress_thread_count()

    # systemd watchdog: inicia ping periodico e avisa READY=1
    _start_watchdog_ping(interval_seconds=10)

    ssl_ctx = _ssl_context()
    if ssl_ctx is not None:
        # Waitress nao suporta SSL nativamente; use o servidor de desenvolvimento
        # do Flask (que aceita ssl_context) quando HTTPS estiver habilitado.
        app_instance = get_app()
        # S-03 (2026-12-03): padrao local-only. Exponha na rede apenas com
        # FOLHA_PONTO_HOST=0.0.0.0 explicito (container/LAN).
        bind_host = (
            os.getenv("FOLHA_PONTO_HOST", "127.0.0.1").strip() or "127.0.0.1"
        )
        logger.info(
            "Servidor iniciando em HTTPS na porta %s (cert=%s)",
            port,
            ssl_ctx[0],
        )
        _sd_notify("READY=1")
        app_instance.run(
            host=bind_host,
            port=port,
            debug=False,
            use_reloader=False,
            ssl_context=ssl_ctx,
        )
        return

    if _should_use_waitress():
        from waitress import serve

        logger.info("Servidor iniciando na porta %d", port)
        if is_demo_mode_enabled():
            configured_demo_host = os.getenv(
                "FOLHA_PONTO_DEMO_HOST", "127.0.0.1"
            ).strip()
            bind_host = (
                configured_demo_host
                if _env_bool("FOLHA_PONTO_DEMO_ALLOW_LAN", False)
                else "127.0.0.1"
            )
        else:
            # S-03 (2026-12-03): padrao local-only (127.0.0.1). Para atender a
            # LAN/tablet, defina FOLHA_PONTO_HOST=0.0.0.0 explicitamente.
            bind_host = (
                os.getenv("FOLHA_PONTO_HOST", "127.0.0.1").strip() or "127.0.0.1"
            )
        # O gate de origem confiavel em create_app valida o REMOTE_ADDR
        # original contra TRUSTED_PROXY_IPS antes de consumir os cabecalhos.
        serve_kwargs = waitress_serve_kwargs()

        app_instance = get_app()
        # Notifica systemd que o app esta pronto
        _sd_notify("READY=1")
        serve(
            app_instance,
            host=bind_host,
            port=port,
            threads=threads,
            **serve_kwargs,
        )
    else:
        server_app = get_app()
        dev_debug = _env_bool("FOLHA_PONTO_DEV_DEBUG", False)
        dev_host = os.getenv("FOLHA_PONTO_DEV_HOST", "127.0.0.1").strip()
        logger.info(
            "Servidor de desenvolvimento iniciando em %s:%d (debug=%s)",
            dev_host,
            port,
            dev_debug,
        )
        _sd_notify("READY=1")
        server_app.run(
            host=dev_host,
            port=port,
            debug=dev_debug,
            use_reloader=dev_debug,
        )


if __name__ == "__main__":  # pragma: no cover
    main()
