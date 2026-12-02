import configparser
import contextlib
import logging
import os
import re
import secrets
import sqlite3
import threading
import time
import traceback
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, cast

from flask import Flask, g, has_app_context
from werkzeug.security import generate_password_hash

_logger = logging.getLogger(__name__)

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONFIG_PATH = os.path.join(_BASE_DIR, "config.ini")
_DEFAULT_DB_PATH = os.path.join(_BASE_DIR, "dados", "folha_ponto.db")
_DEFAULT_DEMO_ROOT = os.path.join(_BASE_DIR, "runtime", "demo")
_DEFAULT_DEMO_DB_PATH = os.path.join(_DEFAULT_DEMO_ROOT, "folha_ponto_demo.db")
_DEFAULT_BACKUP_DIR = os.path.join(_BASE_DIR, "dados", "backup")
_thread_locals = threading.local()

_FLASK_DB_KEY = "_folha_ponto_db"

type SessionEmployeeId = int | str | None

_active_db_path: str | None = None
_db_path: str | None = None
_backup_dir: str | None = None

# Conexoes vivas por thread, acompanhadas do caminho do banco a que pertencem.
# A chave e o objeto Thread (nao get_ident): identificadores de thread sao
# reciclados pelo sistema operacional e uma thread nova herdaria uma conexao
# aberta por outra ja encerrada.
# Somente a propria thread pode fechar a conexao que registrou (ver
# close_all_connections); fechar a conexao de outra thread viva corrompe o
# estado interno do modulo _sqlite3 e derruba o processo com SIGSEGV.
_thread_local_connections: dict[threading.Thread, tuple[str, sqlite3.Connection]] = {}
_thread_local_lock = threading.Lock()


def open_connection_count() -> int:
    """Conta conexões registradas cujas threads proprietárias estão vivas.

    A leitura é apenas observacional: não fecha conexões, não remove entradas e
    não expõe caminhos de banco nem objetos ``sqlite3.Connection``.
    """
    with _thread_local_lock:
        return sum(1 for owner in _thread_local_connections if owner.is_alive())


def _env_truthy(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on", "sim"}


def is_demo_mode_enabled() -> bool:
    return _env_truthy("FOLHA_PONTO_DEMO_MODE")


def _ensure_parent_dir(path: str | None) -> None:
    if not path or path == ":memory:":
        return

    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)


def _approved_path_roots() -> tuple[Path, ...]:
    configured = os.getenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", "").strip()
    values = [item.strip() for item in configured.split(os.pathsep) if item.strip()]
    roots = [Path(item).expanduser().resolve(strict=False) for item in values]
    if not roots:
        roots.append(Path(_BASE_DIR).resolve(strict=False))
    return tuple(dict.fromkeys(roots))


def validate_managed_path(path: str, *, kind: Literal["database", "backup"]) -> str:
    """Valida caminho local aprovado antes de qualquer criação ou escrita."""
    raw = str(path or "").strip()
    if kind == "database" and raw == ":memory:":
        return raw
    if not raw:
        raise ValueError("Caminho obrigatorio.")
    if (
        raw.startswith(("\\\\", "//", "\\\\?\\", "\\\\.\\"))
        or any(part == ".." for part in Path(raw).parts)
    ):
        raise ValueError("Caminho UNC, device ou traversal nao permitido.")
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute() or (
        len(raw) >= 2 and raw[1] == ":" and raw[2:3] not in {"\\", "/"}
    ):
        raise ValueError("O caminho deve ser absoluto.")
    candidate = candidate.resolve(strict=False)
    target = candidate.parent if kind == "database" else candidate
    if not any(
        target == root or root in target.parents for root in _approved_path_roots()
    ):
        raise ValueError("Caminho fora das raizes locais aprovadas.")
    if kind == "database" and candidate.exists() and candidate.is_dir():
        raise ValueError("O caminho do banco deve apontar para um arquivo.")
    return str(candidate)


_SQL_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def validate_sql_identifier(name: str, *, kind: str = "identifier") -> str:
    """Valida identificador SQL (tabela/coluna) para evitar SQL injection dinamico."""
    raw = str(name or "").strip()
    if not raw or not _SQL_IDENTIFIER_RE.fullmatch(raw):
        raise ValueError(f"Identificador SQL invalido ({kind}): {raw!r}")
    return raw


def _resolve_operational_db_path() -> str:
    env_path = os.getenv("FOLHA_PONTO_DB", "").strip()
    if env_path:
        return validate_managed_path(env_path, kind="database")

    if os.path.exists(_CONFIG_PATH):
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        config_path = cfg.get("database", "path", fallback="").strip()
        if config_path:
            return validate_managed_path(config_path, kind="database")

    return validate_managed_path(_DEFAULT_DB_PATH, kind="database")


def _demo_root_path() -> Path:
    configured = os.getenv("FOLHA_PONTO_DEMO_ROOT", "").strip()
    return Path(configured or _DEFAULT_DEMO_ROOT).expanduser().resolve(strict=False)


def _validate_demo_db_path(path: str) -> str:
    if not path or path == ":memory:":
        raise RuntimeError("A base de demonstração deve ser um arquivo isolado.")

    candidate = Path(path).expanduser().resolve(strict=False)
    root = _demo_root_path()
    operational = Path(_resolve_operational_db_path()).expanduser().resolve(strict=False)

    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise RuntimeError(
            "A base de demonstração deve ficar dentro da raiz autorizada."
        ) from exc
    if candidate == root:
        raise RuntimeError("A base de demonstração não pode ser a raiz autorizada.")
    if candidate == operational or candidate in operational.parents:
        raise RuntimeError(
            "A base de demonstração não pode coincidir com a base operacional."
        )
    if root == operational or root in operational.parents:
        raise RuntimeError(
            "A raiz de demonstração conflita com a base operacional."
        )
    if root.exists() and not root.is_dir():
        raise RuntimeError("A raiz de demonstração não é um diretório.")
    return str(candidate)


def validate_demo_database_path(path: str | None = None) -> str:
    """Valida a base demo sem criar diretórios, arquivos ou tabelas."""
    if not is_demo_mode_enabled():
        raise RuntimeError("Modo demonstracao nao esta ativo.")
    candidate = path or os.getenv("FOLHA_PONTO_DEMO_DB", "").strip()
    return _validate_demo_db_path(candidate or _DEFAULT_DEMO_DB_PATH)


def _resolve_default_db_path() -> str:
    if is_demo_mode_enabled():
        return validate_demo_database_path(
            os.getenv("FOLHA_PONTO_DEMO_DB", "").strip()
            or _DEFAULT_DEMO_DB_PATH
        )
    return _resolve_operational_db_path()


def _resolve_backup_dir(db_path: str, *, validate: bool = True) -> str:
    env_path = os.getenv("FOLHA_PONTO_BACKUP_DIR", "").strip()
    if env_path:
        return (
            validate_managed_path(env_path, kind="backup")
            if validate
            else env_path
        )

    if os.path.exists(_CONFIG_PATH):
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        config_path = cfg.get("backup", "path", fallback="").strip()
        if config_path:
            return (
                validate_managed_path(config_path, kind="backup")
                if validate
                else config_path
            )

    if db_path and db_path != ":memory:":
        default = os.path.join(os.path.dirname(os.path.abspath(db_path)), "backup")
    else:
        default = _DEFAULT_BACKUP_DIR
    return validate_managed_path(default, kind="backup") if validate else default


def _sync_paths(path: str | None, *, validate: bool = True) -> None:
    global _active_db_path, _backup_dir, _db_path

    resolved = path or _DEFAULT_DB_PATH
    if validate:
        resolved = validate_managed_path(resolved, kind="database")
    _active_db_path = resolved
    _db_path = resolved
    _backup_dir = _resolve_backup_dir(resolved, validate=validate)
    _ensure_parent_dir(resolved)
    os.makedirs(_backup_dir, exist_ok=True)


def _load_db_path() -> str:
    resolved = _resolve_default_db_path()
    _sync_paths(resolved)
    return resolved


_load_db_path()


def set_db_path_for_testing(path: str) -> None:
    """Troca o banco ativo (uso em testes).

    O worker de jobs e o telemetry podem manter conexoes abertas no banco
    anterior. Sem encerrar esses servicos a troca de caminho deixa transacoes
    pendentes e provoca "database is locked" nos testes seguintes.

    A troca pula a validacao de caminho gerenciado (``validate=False``), por
    isso exige o marcador explicito ``FOLHA_PONTO_TESTING=1`` definido pelo
    ``tests/conftest.py``: codigo de producao nao consegue apontar o banco
    ativo para um arquivo arbitrario por engano.
    """
    if os.getenv("FOLHA_PONTO_TESTING") != "1":
        raise RuntimeError(
            "set_db_path_for_testing exige FOLHA_PONTO_TESTING=1 "
            "(definido por tests/conftest.py)"
        )
    _stop_background_services()
    # Uma unidade de trabalho Flask pode sobreviver à troca da base sintética.
    # Não reutilizar a conexão de g, ainda vinculada ao arquivo anterior.
    close_db()
    # Fechar as conexões desta thread e as das threads ja encerradas; conexoes
    # de threads vivas pertencem a elas e nao podem ser fechadas daqui.
    close_all_connections()
    _sync_paths(path, validate=False)


def _stop_background_services() -> None:
    """Encerra os servicos que escrevem no banco ativo."""
    try:
        from servicos.jobs_service import jobs_service

        jobs_service.stop_worker(wait=True, timeout=15.0)
    except Exception as exc:  # pragma: no cover - defensivo
        _logger.warning("Nao foi possivel encerrar o worker de jobs: %s", exc)
    try:
        from servicos.telemetry_service import telemetry_service

        telemetry_service.stop(timeout=15)
    except Exception as exc:  # pragma: no cover - defensivo
        _logger.warning("Nao foi possivel encerrar o telemetry: %s", exc)


def get_current_db_path() -> str:
    if _active_db_path is None:
        _load_db_path()
    return _active_db_path or _DEFAULT_DB_PATH


def get_current_backup_dir() -> str:
    if _backup_dir is None:
        _load_db_path()
    return _backup_dir or _DEFAULT_BACKUP_DIR


def set_current_session(
    username: str | None,
    role: str | None,
    func_id: SessionEmployeeId,
) -> None:
    _thread_locals.user = username
    _thread_locals.role = role
    _thread_locals.func_id = func_id


def get_current_user() -> str | None:
    return cast(str | None, getattr(_thread_locals, "user", None))


def get_current_role() -> str | None:
    return cast(str | None, getattr(_thread_locals, "role", None))


def get_current_func_id() -> SessionEmployeeId:
    return cast(SessionEmployeeId, getattr(_thread_locals, "func_id", None))


def _get_slow_query_threshold() -> float:
    """Obtém o threshold de query lenta em segundos."""
    env_val = os.getenv("FOLHA_PONTO_SLOW_QUERY_MS", "500")
    try:
        return int(env_val) / 1000.0
    except ValueError:
        return 0.5  # default 500ms


# PRAGMAs de defesa em profundidade. Valores lidos por conexão: ``defensive``
# só existe em SQLite >= 3.31 e por isso pode devolver None em builds antigas.
_SECURITY_PRAGMA_SETTINGS: tuple[tuple[str, str, int | None], ...] = (
    ("secure_delete", "ON", 1),
    ("trusted_schema", "OFF", 0),
    ("defensive", "ON", 1),
)


def get_security_pragmas(conn: sqlite3.Connection) -> dict[str, int | None]:
    """Lê o estado dos PRAGMAs de segurança da conexão (None = indisponível)."""
    state: dict[str, int | None] = {}
    for name, _setting, _expected in _SECURITY_PRAGMA_SETTINGS:
        try:
            row = conn.execute(f"PRAGMA {name}").fetchone()
        except sqlite3.DatabaseError:
            state[name] = None
            continue
        if row is None or row[0] is None:
            state[name] = None
            continue
        state[name] = int(row[0])
    return state


def _apply_security_pragmas(
    conn: sqlite3.Connection, *, reaffirm: bool = False
) -> None:
    """Aplica os PRAGMAs de segurança.

    ``reaffirm=True`` reaplica mesmo quando o valor atual já é o esperado; é
    usado ao reaproveitar conexões nas quais algum chamador pode ter desligado
    uma proteção. Erros de PRAGMAs não suportados são silenciados apenas para
    a declaração individual, preservando os demais.
    """
    current = get_security_pragmas(conn)
    for name, setting, expected in _SECURITY_PRAGMA_SETTINGS:
        if not reaffirm and current.get(name) == expected:
            continue
        with contextlib.suppress(sqlite3.DatabaseError):
            conn.execute(f"PRAGMA {name} = {setting}")


_SLOW_QUERY_SENSITIVE_KEYS = frozenset({
    "username", "user", "usuario", "login", "password", "senha", "passwd",
    "authorization", "token", "access_token", "refresh_token", "id_token",
    "cookie", "session", "secret", "chave", "private_key", "api_key",
    "funcionario", "funcionario_id", "fid", "cpf", "cnpj", "pix", "email",
    "nome", "cargo", "departamento", "detalhes", "detalhes_json", "details",
    "foto", "biometria", "embedding", "gps", "latitude", "longitude",
    "geolocalizacao", "localizacao", "ip_origem", "obra_local",
})

_INSERT_COLUMNS_RE = re.compile(
    r"(?is)^\s*INSERT\s+(?:OR\s+[A-Za-z_]+\s+)?INTO\s+"
    r"(?:\"[^\"]+\"|`[^`]+`|\[[^\]]+\]|[A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)"
)
_IDENTIFIER_ASSIGNMENT_RE = re.compile(
    r"(?i)([A-Za-z_][A-Za-z0-9_]*(?:\s*\.\s*[A-Za-z_][A-Za-z0-9_]*)*)"
    r"\s*(?:=|IS)\s*\?"
)


def _clean_query_column(token: object) -> str:
    value = str(token or "").strip().strip(" \t\r\n\"'`[]")
    if "." in value:
        value = value.rsplit(".", 1)[-1].strip()
    return value


def _slow_query_param_keys(query: str) -> list[str]:
    """Infere os nomes das colunas correspondentes aos placeholders da query."""
    text = str(query or "").strip()
    insert = _INSERT_COLUMNS_RE.match(text)
    if insert:
        return [
            clean
            for part in insert.group(1).split(",")
            if (clean := _clean_query_column(part))
        ]
    return [
        _clean_query_column(match.group(1))
        for match in _IDENTIFIER_ASSIGNMENT_RE.finditer(text)
    ]


def _redact_slow_query_value(value: object, key: str = "") -> object:
    """Reduz exposição de PII/credenciais em parâmetros de slow-query."""
    normalized = str(key or "").strip().lower().replace("-", "_")
    if normalized in _SLOW_QUERY_SENSITIVE_KEYS:
        return "[REDACTED]"
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<{len(value)} bytes>"
    try:
        from nucleo.structured_logger import _redact_log_value
    except ImportError:
        # Sem o redutor canônico, falha fechado para texto livre.
        return "[REDACTED]" if isinstance(value, str) else value
    if isinstance(value, str):
        return _redact_log_value(value, key=key)
    return value


def _format_slow_query_params(query: str, params: object) -> str:
    """Formata parâmetros para log, redigindo colunas sensíveis por nome."""
    if params is None:
        return "None"
    if isinstance(params, Mapping):
        safe: dict[str, object] = {
            str(key): _redact_slow_query_value(value, key=str(key))
            for key, value in cast(Mapping[object, object], params).items()
        }
        return repr(safe)
    if isinstance(params, (list, tuple)):
        if params and all(isinstance(item, (list, tuple, dict)) for item in params):
            # executemany: cada linha é formatada e mantida como amostra textual.
            return repr([_format_slow_query_params(query, item) for item in params])
        keys = _slow_query_param_keys(query)
        safe_values: list[object] | tuple[object, ...] = [
            _redact_slow_query_value(
                value, key=keys[index] if index < len(keys) else ""
            )
            for index, value in enumerate(params)
        ]
        if isinstance(params, tuple):
            safe_values = tuple(safe_values)
        return repr(safe_values)
    return repr(params)


class _LoggingConnection(sqlite3.Connection):
    """Conexão que loga queries lentas."""

    _slow_query_threshold: float = 0.5  # default 500ms
    _folha_ponto_closed: bool = False

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._folha_ponto_closed = False
        # Inicializa threshold a partir da variavel de ambiente
        self._slow_query_threshold = _get_slow_query_threshold()

    @property
    def closed(self) -> bool:
        """Indica se a conexao ja foi fechada (o modulo _sqlite3 nao expoe isso)."""
        return self._folha_ponto_closed

    def close(self) -> None:
        if self._folha_ponto_closed:
            return
        try:
            super().close()
        finally:
            self._folha_ponto_closed = True

    def _log_slow_query(
        self,
        query: str,
        params: object,
        duration: float,
        *,
        total: int | None = None,
    ) -> None:
        """Registra query lenta no log, com parâmetros redigidos."""
        if duration >= self._slow_query_threshold:
            # Trunca a query para log
            query_text = query.strip()
            if len(query_text) > 500:
                query_text = query_text[:500] + "... [truncated]"

            # Obtém stack trace resumido. Normaliza o separador para filtrar
            # caminhos Windows (backslashes) e POSIX (barras) da mesma forma.
            stack = traceback.extract_stack()
            relevant_frames: list[str] = []
            for frame in stack[-5:]:
                normalized = str(frame.filename).replace("\\", "/").lower()
                if (
                    "nucleo/database.py" not in normalized
                    and "sqlite3" not in normalized
                ):
                    relevant_frames.append(
                        f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}'
                    )

            stack_text = (
                "\n".join(relevant_frames[-3:])
                if relevant_frames
                else "  (stack trace not available)"
            )

            params_text = _format_slow_query_params(query, params)
            if (
                total is not None
                and total > 3
                and isinstance(params, (list, tuple))
                and total > len(params)
            ):
                params_text += f" ... +{total - len(params)} more"

            _logger.warning(
                "Slow query detected (%.3fs): %s\nParams: %s\nStack:\n%s",
                duration, query_text, params_text, stack_text,
            )

    def execute(self, query: str, params: tuple = ()) -> sqlite3.Cursor:
        start = time.perf_counter()
        try:
            return super().execute(query, params)
        finally:
            duration = time.perf_counter() - start
            self._log_slow_query(query, params, duration)

    def executemany(self, query: str, params_list: list) -> sqlite3.Cursor:
        start = time.perf_counter()
        try:
            return super().executemany(query, params_list)
        finally:
            duration = time.perf_counter() - start
            try:
                total: int | None = len(params_list)
            except TypeError:
                total = None
            sample = (
                params_list[:3]
                if hasattr(params_list, "__getitem__")
                else params_list
            )
            self._log_slow_query(query, sample, duration, total=total)

    def executescript(self, script: str) -> sqlite3.Cursor:
        start = time.perf_counter()
        try:
            return super().executescript(script)
        finally:
            duration = time.perf_counter() - start
            self._log_slow_query(script[:200] + ("..." if len(script) > 200 else ""), (), duration)

    def __enter__(self):
        # In default isolation level, a transaction is started automatically
        # We return self for context manager compatibility
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        # Commit on success, rollback on exception
        if self._folha_ponto_closed:
            return False
        if exc_type is None:
            # Falha de commit propaga: silenciar aqui esconderia perda de dados
            # em transacoes que o chamador acredita gravadas.
            self.commit()
        else:
            with contextlib.suppress(sqlite3.Error):
                self.rollback()
        return False


def _open_connection(db_path: str) -> sqlite3.Connection:
    """Abre e configura uma conexao nova para a thread atual.

    Nunca e chamada dentro de ``_thread_local_lock``: o connect inicial pode
    demorar (I/O, WAL) e nao deve serializar as outras threads.
    """
    conn = sqlite3.connect(
        db_path,
        timeout=20.0,
        factory=_LoggingConnection,
        check_same_thread=False,
    )
    # Evita bloqueio indefinido em locks de escrita concorrente
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA synchronous = NORMAL")
    # WAL melhora concorrência em arquivo; em memória o SQLite só ignora.
    with contextlib.suppress(sqlite3.DatabaseError, sqlite3.OperationalError):
        conn.execute("PRAGMA journal_mode = WAL")
    _apply_security_pragmas(conn, reaffirm=True)
    conn.row_factory = sqlite3.Row
    return conn


def _get_thread_connection(db_path: str) -> sqlite3.Connection:
    """Obtém ou cria a conexão da thread atual para ``db_path``."""
    owner = threading.current_thread()
    stale: sqlite3.Connection | None = None
    with _thread_local_lock:
        entry = _thread_local_connections.get(owner)
        if entry is not None:
            cached_path, conn = entry
            if cached_path == db_path and not conn.closed:
                return conn
            stale = _thread_local_connections.pop(owner)[1]

    if stale is not None:
        with contextlib.suppress(Exception):
            stale.close()

    conn = _open_connection(db_path)
    with _thread_local_lock:
        _thread_local_connections[owner] = (db_path, conn)
    return conn


def _prepare_connection(conn: sqlite3.Connection) -> None:
    """Reafirma PRAGMAs que algum chamador possa ter desligado na conexão.

    Verifica se foreign_keys está OFF antes de ligar (evita PRAGMA write
    desnecessário). Dentro de uma transação o SQLite ignoraria a mudança.
    """
    if conn.in_transaction:
        return
    # Reafirma protecoes que algum chamador possa ter desligado na conexao.
    _apply_security_pragmas(conn, reaffirm=True)
    # PRAGMA foreign_keys (leitura) é barato; só escreve se estiver OFF
    current = conn.execute("PRAGMA foreign_keys").fetchone()[0]
    if current == 0:
        conn.execute("PRAGMA foreign_keys = ON")
    # Garante que row_factory esteja configurado para acessar colunas por nome
    if conn.row_factory != sqlite3.Row:
        conn.row_factory = sqlite3.Row


def _close_thread_connection() -> None:
    """Fecha a conexão da thread atual."""
    owner = threading.current_thread()
    with _thread_local_lock:
        entry = _thread_local_connections.pop(owner, None)
    if entry is not None:
        with contextlib.suppress(Exception):
            entry[1].close()


def get_conn() -> sqlite3.Connection:
    conn = _get_thread_connection(get_current_db_path())
    _prepare_connection(conn)
    return conn


def close_all_connections() -> None:
    """Fecha as conexões da thread atual e de threads já encerradas.

    Fechar a conexão de outra thread viva fazia o módulo ``_sqlite3`` percorrer
    o dicionário de statements enquanto ela executava SQL, o que derrubava o
    processo (SIGSEGV). Conexões de threads vivas permanecem sob sua própria
    responsabilidade. A chave é o objeto Thread para evitar reutilização de
    identificadores reciclados pelo sistema operacional.
    """
    owner = threading.current_thread()
    alive_threads = {t for t in threading.enumerate() if t.ident is not None}
    with _thread_local_lock:
        targets = [
            (t, entry)
            for t, entry in _thread_local_connections.items()
            if t is owner or t not in alive_threads
        ]
        for t, _ in targets:
            _thread_local_connections.pop(t, None)
    for _owner, (_path, conn) in targets:
        with contextlib.suppress(Exception):
            conn.close()


def init_db():
    db_path = get_current_db_path()
    _ensure_parent_dir(db_path)

    with get_conn() as conn:
        # Bases já inicializadas evoluem exclusivamente pelas migrações formais.
        # O bloco legado abaixo permanece apenas como bootstrap de uma instalação
        # vazia; ele não volta a executar DDL ampla em cada reinicialização.
        initialized = conn.execute("""
            SELECT COUNT(*) AS total FROM sqlite_master
            WHERE type='table' AND name IN ('usuarios','funcionarios','schema_migrations')
            """).fetchone()["total"] == 3
        if initialized:
            # Bases existentes tambem precisam receber o schema auxiliar de
            # integridade/lockout antes de qualquer tentativa de login.
            from nucleo.security_integrity import migrate_security_integrity

            migrate_security_integrity(conn)
            from nucleo.migrations import run_migrations

            run_migrations(conn)
            _logger.info("Schema existente validado por migrações versionadas")
            return
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL,
                role TEXT DEFAULT 'padrao',
                funcionario_id INTEGER DEFAULT NULL,
                integridade_hash TEXT DEFAULT '',
                integridade_atualizada_em TEXT DEFAULT '',
                failed_login_count INTEGER DEFAULT 0,
                failed_login_first_at TEXT DEFAULT '',
                locked_until TEXT DEFAULT '',
                last_login_at TEXT DEFAULT '',
                last_failed_login_at TEXT DEFAULT '',
                password_changed_at TEXT DEFAULT '',
                profile_key TEXT NOT NULL DEFAULT '',
                must_change_password INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS usuario_permissoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                permissao TEXT NOT NULL,
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                integridade_hash TEXT DEFAULT '',
                integridade_atualizada_em TEXT DEFAULT '',
                UNIQUE(username, permissao),
                FOREIGN KEY (username) REFERENCES usuarios(username) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS job_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_type TEXT NOT NULL,
                payload_json TEXT DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending',
                priority INTEGER NOT NULL DEFAULT 100,
                created_by TEXT DEFAULT 'system',
                scheduled_for TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                started_at TEXT,
                finished_at TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                last_error TEXT,
                result_json TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS empresa (
                id INTEGER PRIMARY KEY DEFAULT 1,
                nome TEXT DEFAULT 'Minha Empresa',
                cnpj TEXT DEFAULT '',
                cnpj_hash TEXT DEFAULT '',
                endereco TEXT DEFAULT '',
                cidade TEXT DEFAULT '',
                estado TEXT DEFAULT '',
                cep TEXT DEFAULT '',
                telefone TEXT DEFAULT '',
                telefone_hash TEXT DEFAULT '',
                email TEXT DEFAULT '',
                email_hash TEXT DEFAULT '',
                logo_path TEXT DEFAULT '',
                cor_cabecalho TEXT DEFAULT '#1A252F',
                tamanho_fonte INTEGER DEFAULT 11,
                cor_texto_cabecalho TEXT DEFAULT '#FFFFFF',
                tamanho_fonte_cabecalho INTEGER DEFAULT 20,
                cor_fundo_paineis TEXT DEFAULT '#F8F9FA',
                cor_texto_paineis TEXT DEFAULT '#1A252F',
                cor_borda_paineis TEXT DEFAULT '#2C3E50',
                tamanho_fonte_paineis INTEGER DEFAULT 11,
                cor_texto_assinaturas TEXT DEFAULT '#333333',
                cor_linha_assinaturas TEXT DEFAULT '#333333',
                tamanho_fonte_assinaturas INTEGER DEFAULT 11,
                tamanho_fonte_sub_cabecalho INTEGER DEFAULT 11,
                cor_texto_sub_cabecalho TEXT DEFAULT '#FFFFFF',
                cor_texto_periodo TEXT DEFAULT '#F39C12',
                dominio TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS funcionarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                nome_hash TEXT DEFAULT '',
                cpf TEXT DEFAULT '',
                cpf_hash TEXT DEFAULT '',
                cnpj_terceirizado TEXT DEFAULT '',
                cnpj_terceirizado_hash TEXT DEFAULT '',
                pix TEXT DEFAULT '',
                pix_hash TEXT DEFAULT '',
                cargo TEXT NOT NULL,
                valor_hora REAL NOT NULL DEFAULT 0,
                data_admissao TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Ativo',
                tipo_pagamento TEXT DEFAULT 'hora',
                salario_mensal REAL DEFAULT 0,
                carga_horaria REAL DEFAULT 8.0,
                carga_horaria_mensal REAL DEFAULT 220.0,
                departamento TEXT DEFAULT 'Administrativo',
                relogio_id INTEGER DEFAULT NULL,
                assinatura_digital_ativa INTEGER DEFAULT 0,
                banco_horas_ativo INTEGER DEFAULT 0,
                foto_path TEXT DEFAULT '',
                foto_hash TEXT DEFAULT '',
                foto_atualizada_em TEXT DEFAULT '',
                ativo INTEGER DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS registros_ponto (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                entrada1 TEXT DEFAULT '',
                saida1 TEXT DEFAULT '',
                entrada2 TEXT DEFAULT '',
                saida2 TEXT DEFAULT '',
                entrada3 TEXT DEFAULT '',
                saida3 TEXT DEFAULT '',
                total_horas REAL DEFAULT 0,
                status_dia TEXT DEFAULT 'Trabalho',
                horas_extras REAL DEFAULT 0,
                horas_falta REAL DEFAULT 0,
                horas_extras_100 REAL DEFAULT 0,
                mes INTEGER DEFAULT NULL,
                ano INTEGER DEFAULT NULL,
                observacao TEXT DEFAULT '',
                integridade_hash TEXT DEFAULT '',
                integridade_atualizada_em TEXT DEFAULT '',
                UNIQUE(funcionario_id, data),
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ponto_marcacao_origens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                registro_ponto_id INTEGER,
                funcionario_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                campo TEXT NOT NULL,
                horario TEXT DEFAULT '',
                origem TEXT NOT NULL DEFAULT 'desconhecida',
                dispositivo_id INTEGER,
                dispositivo_nome TEXT DEFAULT '',
                obra_local TEXT DEFAULT '',
                referencia_externa TEXT DEFAULT '',
                detalhes_json TEXT DEFAULT '{}',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_por TEXT DEFAULT 'system',
                UNIQUE(funcionario_id, data, campo),
                FOREIGN KEY (registro_ponto_id) REFERENCES registros_ponto(id) ON DELETE CASCADE,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ponto_marcacao_historico (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                registro_ponto_id INTEGER,
                funcionario_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                campo TEXT NOT NULL,
                horario_anterior TEXT DEFAULT '',
                horario_novo TEXT DEFAULT '',
                origem_anterior TEXT DEFAULT '',
                origem_nova TEXT DEFAULT '',
                detalhes_anterior_json TEXT DEFAULT '{}',
                detalhes_novo_json TEXT DEFAULT '{}',
                evento TEXT NOT NULL DEFAULT 'registro',
                justificativa TEXT DEFAULT '',
                usuario TEXT DEFAULT 'system',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (registro_ponto_id) REFERENCES registros_ponto(id) ON DELETE SET NULL,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS vales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                valor TEXT NOT NULL,
                valor_hash TEXT DEFAULT '',
                descricao TEXT DEFAULT '',
                descricao_hash TEXT DEFAULT '',
                mes_desconto INTEGER DEFAULT NULL,
                ano_desconto INTEGER DEFAULT NULL,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS ajustes_financeiros (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                tipo TEXT NOT NULL DEFAULT 'credito',
                valor REAL NOT NULL DEFAULT 0,
                descricao TEXT DEFAULT '',
                origem_fechamento_id INTEGER,
                criado_por TEXT DEFAULT 'system',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS fechamentos_mensais (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                valor_liquido REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'aberto',
                observacao TEXT DEFAULT '',
                aceite_liberado_em TEXT DEFAULT '',
                aceite_liberado_por TEXT DEFAULT '',
                aceite_liberado_observacao TEXT DEFAULT '',
                transferido_para_mes INTEGER,
                transferido_para_ano INTEGER,
                ajuste_gerado_id INTEGER,
                criado_por TEXT DEFAULT 'system',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(funcionario_id, mes, ano),
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE,
                FOREIGN KEY (ajuste_gerado_id) REFERENCES ajustes_financeiros(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS assinaturas_espelho_ponto (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                assinatura_hash TEXT NOT NULL,
                assinado_por TEXT NOT NULL,
                assinado_role TEXT DEFAULT '',
                assinado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                ip_address TEXT DEFAULT '',
                user_agent TEXT DEFAULT '',
                observacao TEXT DEFAULT '',
                autenticacao_metodo TEXT DEFAULT '',
                autenticacao_hash TEXT DEFAULT '',
                foto_hash TEXT DEFAULT '',
                foto_path TEXT DEFAULT '',
                dispositivo_info TEXT DEFAULT '',
                UNIQUE(funcionario_id, mes, ano),
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS assinaturas_espelho_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                evento TEXT NOT NULL DEFAULT 'ACEITE',
                status TEXT NOT NULL DEFAULT 'ok',
                assinado_por TEXT DEFAULT '',
                assinado_em TEXT NOT NULL,
                ip_address TEXT DEFAULT '',
                user_agent TEXT DEFAULT '',
                autenticacao_metodo TEXT DEFAULT '',
                foto_hash TEXT DEFAULT '',
                foto_path TEXT DEFAULT '',
                assinatura_hash TEXT DEFAULT '',
                dispositivo_info TEXT DEFAULT '',
                detalhes TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS backup_eventos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL,
                arquivo TEXT DEFAULT '',
                arquivo_anterior TEXT DEFAULT '',
                tamanho_bytes INTEGER DEFAULT 0,
                criptografado INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ok',
                usuario TEXT DEFAULT 'system',
                origem TEXT DEFAULT 'system',
                detalhes TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS feriados (
                data TEXT PRIMARY KEY,
                descricao TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS notificacao_dispensada (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                chave TEXT NOT NULL,
                titulo TEXT DEFAULT '',
                dispensado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(username, chave)
            );

            CREATE TABLE IF NOT EXISTS contingencia_operacional (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cenario TEXT NOT NULL,
                severidade TEXT NOT NULL DEFAULT 'media',
                status TEXT NOT NULL DEFAULT 'aberta',
                funcionario_id INTEGER DEFAULT NULL,
                data_ocorrencia TEXT NOT NULL,
                hora_ocorrencia TEXT DEFAULT '',
                direcao TEXT DEFAULT '',
                origem TEXT DEFAULT 'painel',
                descricao TEXT NOT NULL,
                acao_tomada TEXT DEFAULT '',
                responsavel TEXT DEFAULT '',
                criado_por TEXT DEFAULT 'system',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                revisado_por TEXT DEFAULT '',
                revisado_em TEXT DEFAULT '',
                parecer_revisao TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS fechamento_mensal_guiado (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'aberto',
                observacao TEXT DEFAULT '',
                fechado_por TEXT DEFAULT '',
                fechado_em TEXT DEFAULT '',
                reaberto_por TEXT DEFAULT '',
                reaberto_em TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(mes, ano)
            );

            CREATE TABLE IF NOT EXISTS fechamento_mensal_etapas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                etapa_key TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pendente',
                comentario TEXT DEFAULT '',
                atualizado_por TEXT DEFAULT 'system',
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(mes, ano, etapa_key)
            );
            """)

        if not conn.execute(
            "SELECT id FROM usuarios WHERE username = 'admin'"
        ).fetchone():
            if is_demo_mode_enabled():
                senha_inicial = os.getenv("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD") or (
                    f"Demo-{secrets.token_urlsafe(24)}-A9!"
                )
            else:
                senha_inicial = (
                    os.getenv("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD") or ""
                ).strip()
                if not senha_inicial:
                    raise RuntimeError(
                        "Primeiro boot bloqueado: defina FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD "
                        "com uma senha forte e remova a variavel apos o primeiro acesso."
                    )
            from nucleo.security_integrity import validate_password_policy

            validate_password_policy(senha_inicial)
            hashed_password = generate_password_hash(senha_inicial)
            conn.execute(
                """
                INSERT INTO usuarios (
                    username, password, role, must_change_password
                ) VALUES (?, ?, ?, 1)
                """,
                ("admin", hashed_password, "admin"),
            )
            if is_demo_mode_enabled():
                _logger.info("Usuario admin tecnico criado na base demo.")
            else:
                _logger.warning(
                    "Primeiro boot concluido. A senha temporaria do admin veio do "
                    "ambiente e deve ser trocada no primeiro acesso."
                )

        if not conn.execute("SELECT id FROM empresa WHERE id = 1").fetchone():
            conn.execute("INSERT INTO empresa (id, nome) VALUES (1, 'Minha Empresa')")

        _ensure_default_permissions(conn)
        _migrate(conn)


def _ensure_default_permissions(conn: sqlite3.Connection) -> None:
    default_permissions = [
        ("admin", "logs.view"),
        ("admin", "logs.export"),
        ("admin", "logs.stats"),
        ("admin", "system.metrics"),
        ("admin", "ponto.view"),
        ("admin", "ponto.import"),
        ("admin", "contingencia.manage"),
        ("admin", "vales.manage"),
        ("admin", "relatorios.view"),
        ("admin", "relatorios.close"),
        ("admin", "fechamento.manage"),
        ("admin", "permissions.manage"),
        ("admin", "jobs.manage"),
    ]
    conn.executemany(
        """
        INSERT OR IGNORE INTO usuario_permissoes (username, permissao)
        VALUES (?, ?)
        """,
        default_permissions,
    )


def _migrate(conn: sqlite3.Connection) -> None:
    cols = [d[1] for d in conn.execute("PRAGMA table_info(registros_ponto)").fetchall()]
    if "entrada" in cols:
        conn.execute("""
            UPDATE registros_ponto
            SET entrada1 = COALESCE(entrada, ''),
                saida1 = COALESCE(saida, '')
            WHERE (entrada1 IS NULL OR entrada1 = '')
              AND entrada IS NOT NULL AND entrada != ''
            """)

    migration_commands = [
        "ALTER TABLE registros_ponto ADD COLUMN observacao TEXT DEFAULT ''",
        "ALTER TABLE registros_ponto ADD COLUMN mes INTEGER DEFAULT NULL",
        "ALTER TABLE registros_ponto ADD COLUMN ano INTEGER DEFAULT NULL",
        "ALTER TABLE registros_ponto ADD COLUMN integridade_hash TEXT DEFAULT ''",
        "ALTER TABLE registros_ponto ADD COLUMN integridade_atualizada_em TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN integridade_hash TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN integridade_atualizada_em TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN failed_login_count INTEGER DEFAULT 0",
        "ALTER TABLE usuarios ADD COLUMN failed_login_first_at TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN locked_until TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN last_login_at TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN last_failed_login_at TEXT DEFAULT ''",
        "ALTER TABLE usuarios ADD COLUMN password_changed_at TEXT DEFAULT ''",
        "ALTER TABLE usuario_permissoes ADD COLUMN integridade_hash TEXT DEFAULT ''",
        "ALTER TABLE usuario_permissoes ADD COLUMN integridade_atualizada_em TEXT DEFAULT ''",
        "ALTER TABLE funcionarios ADD COLUMN departamento TEXT DEFAULT 'Administrativo'",
        "ALTER TABLE funcionarios ADD COLUMN relogio_id INTEGER DEFAULT NULL",
        "ALTER TABLE funcionarios ADD COLUMN assinatura_digital_ativa INTEGER DEFAULT 0",
        "ALTER TABLE funcionarios ADD COLUMN banco_horas_ativo INTEGER DEFAULT 0",
        "ALTER TABLE funcionarios ADD COLUMN foto_path TEXT DEFAULT ''",
        "ALTER TABLE funcionarios ADD COLUMN foto_hash TEXT DEFAULT ''",
        "ALTER TABLE funcionarios ADD COLUMN foto_atualizada_em TEXT DEFAULT ''",
        "ALTER TABLE funcionarios ADD COLUMN ativo INTEGER DEFAULT 1",
        "ALTER TABLE funcionarios ADD COLUMN nome_hash TEXT DEFAULT ''",
        "ALTER TABLE funcionarios ADD COLUMN cpf_hash TEXT DEFAULT ''",
        "ALTER TABLE funcionarios ADD COLUMN cnpj_terceirizado_hash TEXT DEFAULT ''",
        "ALTER TABLE funcionarios ADD COLUMN pix_hash TEXT DEFAULT ''",
        "ALTER TABLE vales ADD COLUMN mes_desconto INTEGER DEFAULT NULL",
        "ALTER TABLE vales ADD COLUMN ano_desconto INTEGER DEFAULT NULL",
        "ALTER TABLE vales ADD COLUMN valor_hash TEXT DEFAULT ''",
        "ALTER TABLE vales ADD COLUMN descricao_hash TEXT DEFAULT ''",
        "ALTER TABLE empresa ADD COLUMN cnpj_hash TEXT DEFAULT ''",
        "ALTER TABLE empresa ADD COLUMN telefone_hash TEXT DEFAULT ''",
        "ALTER TABLE empresa ADD COLUMN email_hash TEXT DEFAULT ''",
        "ALTER TABLE assinaturas_espelho_ponto ADD COLUMN autenticacao_metodo TEXT DEFAULT ''",
        "ALTER TABLE assinaturas_espelho_ponto ADD COLUMN autenticacao_hash TEXT DEFAULT ''",
        "ALTER TABLE assinaturas_espelho_ponto ADD COLUMN foto_hash TEXT DEFAULT ''",
        "ALTER TABLE assinaturas_espelho_ponto ADD COLUMN foto_path TEXT DEFAULT ''",
        "ALTER TABLE assinaturas_espelho_ponto ADD COLUMN dispositivo_info TEXT DEFAULT ''",
        "ALTER TABLE assinaturas_espelho_ponto ADD COLUMN termo_versao TEXT DEFAULT ''",
        "ALTER TABLE assinaturas_espelho_ponto ADD COLUMN termo_aceito_em TEXT DEFAULT ''",
        "ALTER TABLE fechamentos_mensais ADD COLUMN aceite_liberado_em TEXT DEFAULT ''",
        "ALTER TABLE fechamentos_mensais ADD COLUMN aceite_liberado_por TEXT DEFAULT ''",
        "ALTER TABLE fechamentos_mensais ADD COLUMN aceite_liberado_observacao TEXT DEFAULT ''",
    ]
    for sql in migration_commands:
        parts = sql.split()
        table = parts[2]
        column = parts[5]
        safe_table = validate_sql_identifier(table, kind="table")
        existing = {
            str(row[1])
            for row in conn.execute(f"PRAGMA table_info({safe_table})").fetchall()
        }
        if column not in existing:
            conn.execute(sql)

    conn.execute("""
        UPDATE registros_ponto
        SET mes = CAST(strftime('%m', data) AS INTEGER),
            ano = CAST(strftime('%Y', data) AS INTEGER)
        WHERE mes IS NULL OR ano IS NULL
        """)

    conn.execute("""
        UPDATE vales
        SET mes_desconto = CAST(strftime('%m', data) AS INTEGER),
            ano_desconto = CAST(strftime('%Y', data) AS INTEGER)
        WHERE mes_desconto IS NULL OR ano_desconto IS NULL
        """)

    conn.execute("""
        UPDATE funcionarios
        SET ativo = CASE
            WHEN lower(trim(COALESCE(status, 'Ativo'))) IN ('inativo', 'inactive', 'desligado')
                THEN 0
            ELSE 1
        END
        """)

    conn.execute("""
        UPDATE funcionarios
        SET relogio_id = id
        WHERE relogio_id IS NULL OR relogio_id <= 0
        """)

    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS auditoria_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                usuario TEXT NOT NULL,
                acao TEXT NOT NULL,
                tabela TEXT,
                registro_id INTEGER,
                detalhes TEXT,
                data_hora TEXT NOT NULL
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS logs_auditoria (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                event_type TEXT NOT NULL,
                resource TEXT NOT NULL,
                action TEXT NOT NULL,
                details TEXT,
                status TEXT DEFAULT 'success',
                error TEXT,
                ip_address TEXT,
                timestamp TEXT NOT NULL,
                FOREIGN KEY(username) REFERENCES usuarios(username)
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS usuario_permissoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                permissao TEXT NOT NULL,
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                integridade_hash TEXT DEFAULT '',
                integridade_atualizada_em TEXT DEFAULT '',
                UNIQUE(username, permissao),
                FOREIGN KEY (username) REFERENCES usuarios(username) ON DELETE CASCADE
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS job_queue (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_type TEXT NOT NULL,
                payload_json TEXT DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending',
                priority INTEGER NOT NULL DEFAULT 100,
                created_by TEXT DEFAULT 'system',
                scheduled_for TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                started_at TEXT,
                finished_at TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                last_error TEXT,
                result_json TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS ponto_integridade_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                registro_ponto_id INTEGER,
                funcionario_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                acao TEXT NOT NULL,
                usuario TEXT DEFAULT 'system',
                hash_anterior TEXT DEFAULT '',
                hash_novo TEXT DEFAULT '',
                payload_anterior TEXT,
                payload_novo TEXT,
                previous_chain_hash TEXT DEFAULT '',
                chain_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (registro_ponto_id) REFERENCES registros_ponto(id) ON DELETE SET NULL
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS assinaturas_espelho_ponto (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                assinatura_hash TEXT NOT NULL,
                assinado_por TEXT NOT NULL,
                assinado_role TEXT DEFAULT '',
                assinado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                ip_address TEXT DEFAULT '',
                user_agent TEXT DEFAULT '',
                observacao TEXT DEFAULT '',
                autenticacao_metodo TEXT DEFAULT '',
                autenticacao_hash TEXT DEFAULT '',
                foto_hash TEXT DEFAULT '',
                foto_path TEXT DEFAULT '',
                UNIQUE(funcionario_id, mes, ano),
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS backup_eventos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL,
                arquivo TEXT DEFAULT '',
                arquivo_anterior TEXT DEFAULT '',
                tamanho_bytes INTEGER DEFAULT 0,
                criptografado INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'ok',
                usuario TEXT DEFAULT 'system',
                origem TEXT DEFAULT 'system',
                detalhes TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS analytics_regras_trabalhistas (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                limite_diario_horas REAL NOT NULL DEFAULT 10,
                limite_extra_diaria_horas REAL NOT NULL DEFAULT 2,
                limite_semanal_horas REAL NOT NULL DEFAULT 44,
                cenario_semanal_horas REAL NOT NULL DEFAULT 40,
                adicional_extra_50 REAL NOT NULL DEFAULT 1.5,
                adicional_domingo_feriado REAL NOT NULL DEFAULT 2.0,
                intervalo_min_maior_6h INTEGER NOT NULL DEFAULT 60,
                intervalo_min_4h_6h INTEGER NOT NULL DEFAULT 15,
                interjornada_min_horas REAL NOT NULL DEFAULT 11,
                dsr_max_dias_consecutivos INTEGER NOT NULL DEFAULT 6,
                tolerancia_atraso_min INTEGER NOT NULL DEFAULT 5,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_por TEXT DEFAULT 'system'
            )
            """)
        conn.execute("""
            INSERT OR IGNORE INTO analytics_regras_trabalhistas (id)
            VALUES (1)
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS escalas_funcionarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                nome TEXT NOT NULL DEFAULT 'Padrao',
                tipo TEXT NOT NULL DEFAULT 'personalizada',
                hora_entrada TEXT DEFAULT '',
                hora_saida TEXT DEFAULT '',
                intervalo_min INTEGER DEFAULT 60,
                carga_diaria_horas REAL DEFAULT 8,
                carga_semanal_horas REAL DEFAULT 44,
                dias_semana TEXT DEFAULT '0,1,2,3,4',
                ativo INTEGER NOT NULL DEFAULT 1,
                observacao TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(funcionario_id, nome),
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS justificativas_ponto (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                data TEXT NOT NULL,
                tipo TEXT NOT NULL DEFAULT 'justificativa',
                descricao TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pendente',
                anexo_path TEXT DEFAULT '',
                criado_por TEXT DEFAULT 'system',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS documentos_conferencias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                tipo TEXT NOT NULL,
                mes INTEGER NOT NULL DEFAULT 0,
                ano INTEGER NOT NULL DEFAULT 0,
                escopo TEXT NOT NULL DEFAULT 'mensal',
                status TEXT NOT NULL DEFAULT 'conferido',
                detalhe TEXT DEFAULT '',
                referencia TEXT DEFAULT '',
                criado_por TEXT DEFAULT 'system',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(funcionario_id, tipo, mes, ano),
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS alerta_decisoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                alert_key TEXT NOT NULL,
                tipo TEXT NOT NULL DEFAULT 'analytics',
                titulo TEXT DEFAULT '',
                funcionario_id INTEGER,
                periodo TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'visto',
                comentario TEXT DEFAULT '',
                tratado_manualmente INTEGER NOT NULL DEFAULT 0,
                responsavel TEXT NOT NULL DEFAULT '',
                prioridade TEXT NOT NULL DEFAULT 'media',
                vencimento TEXT NOT NULL DEFAULT '',
                sla_horas INTEGER NOT NULL DEFAULT 24,
                impacto_financeiro REAL NOT NULL DEFAULT 0,
                evidencia TEXT NOT NULL DEFAULT '',
                proximo_passo TEXT NOT NULL DEFAULT '',
                concluido_em TEXT NOT NULL DEFAULT '',
                resultado_revisao TEXT NOT NULL DEFAULT '',
                revisado_por TEXT NOT NULL DEFAULT '',
                revisado_em TEXT NOT NULL DEFAULT '',
                criado_por TEXT DEFAULT 'system',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(alert_key, periodo),
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE SET NULL
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS onboarding_itens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chave TEXT NOT NULL UNIQUE,
                titulo TEXT NOT NULL,
                categoria TEXT NOT NULL DEFAULT 'geral',
                status TEXT NOT NULL DEFAULT 'pendente',
                comentario TEXT DEFAULT '',
                atualizado_por TEXT DEFAULT 'system',
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS contingencia_operacional (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cenario TEXT NOT NULL,
                severidade TEXT NOT NULL DEFAULT 'media',
                status TEXT NOT NULL DEFAULT 'aberta',
                funcionario_id INTEGER DEFAULT NULL,
                data_ocorrencia TEXT NOT NULL,
                hora_ocorrencia TEXT DEFAULT '',
                direcao TEXT DEFAULT '',
                origem TEXT DEFAULT 'painel',
                descricao TEXT NOT NULL,
                acao_tomada TEXT DEFAULT '',
                responsavel TEXT DEFAULT '',
                criado_por TEXT DEFAULT 'system',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                revisado_por TEXT DEFAULT '',
                revisado_em TEXT DEFAULT '',
                parecer_revisao TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE SET NULL
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS fechamento_mensal_guiado (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'aberto',
                observacao TEXT DEFAULT '',
                fechado_por TEXT DEFAULT '',
                fechado_em TEXT DEFAULT '',
                reaberto_por TEXT DEFAULT '',
                reaberto_em TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(mes, ano)
            )
            """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS fechamento_mensal_etapas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                etapa_key TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pendente',
                comentario TEXT DEFAULT '',
                atualizado_por TEXT DEFAULT 'system',
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(mes, ano, etapa_key)
            )
            """)

        _ensure_default_permissions(conn)

        # Sessoes multi-dispositivo, contestacao de espelho, push e reaberturas
        # (criar tabelas ANTES dos indices)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessoes_ativas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_token TEXT NOT NULL UNIQUE,
                username TEXT NOT NULL,
                funcionario_id INTEGER,
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                ip TEXT DEFAULT '',
                user_agent TEXT DEFAULT '',
                revoked_at TEXT DEFAULT NULL,
                revoke_reason TEXT DEFAULT '',
                channel TEXT DEFAULT 'web',
                client_name TEXT DEFAULT '',
                access_expires_at TEXT DEFAULT ''
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sessoes_refresh (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                revoked_at TEXT DEFAULT '',
                last_used_at TEXT DEFAULT '',
                replaced_by_id INTEGER,
                FOREIGN KEY (session_id) REFERENCES sessoes_ativas(id) ON DELETE CASCADE
            )
            """)
        for _sql in (
            "ALTER TABLE sessoes_ativas ADD COLUMN channel TEXT DEFAULT 'web'",
            "ALTER TABLE sessoes_ativas ADD COLUMN client_name TEXT DEFAULT ''",
            "ALTER TABLE sessoes_ativas ADD COLUMN access_expires_at TEXT DEFAULT ''",
            "CREATE INDEX IF NOT EXISTS idx_sessoes_refresh_hash ON sessoes_refresh(token_hash)",
            "CREATE INDEX IF NOT EXISTS idx_sessoes_refresh_sess ON sessoes_refresh(session_id)",
        ):
            with contextlib.suppress(Exception):
                conn.execute(_sql)

        # Banco de horas (CLT art. 59): politica empresa + ajustes manuais do RH
        conn.execute("""
            CREATE TABLE IF NOT EXISTS banco_horas_config (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                tipo_acordo TEXT NOT NULL DEFAULT 'individual',
                validade_meses INTEGER NOT NULL DEFAULT 6,
                observacao TEXT DEFAULT '',
                atualizado_em TEXT DEFAULT '',
                atualizado_por TEXT DEFAULT ''
            )
            """)
        if not conn.execute("SELECT id FROM banco_horas_config WHERE id=1").fetchone():
            conn.execute(
                """
                INSERT INTO banco_horas_config (id, tipo_acordo, validade_meses, observacao)
                VALUES (1, ?, ?, ?)
                """,
                (
                    "individual",
                    6,
                    "Padrao CLT art. 59 par.5: acordo individual escrito - compensacao em ate 6 meses. "
                    "Para CCT/ACT use tipo coletivo (par.6 - ate 12 meses).",
                ),
            )
        conn.execute("""
            CREATE TABLE IF NOT EXISTS banco_horas_ajustes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                minutos INTEGER NOT NULL,
                tipo TEXT NOT NULL DEFAULT 'ajuste_rh',
                descricao TEXT DEFAULT '',
                criado_em TEXT NOT NULL,
                criado_por TEXT DEFAULT '',
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            )
            """)
        for _sql in (
            "CREATE INDEX IF NOT EXISTS idx_bh_ajustes_func ON banco_horas_ajustes(funcionario_id, ano, mes)",
        ):
            conn.execute(_sql)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS contestacoes_espelho (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                motivo TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'aberta',
                criado_por TEXT DEFAULT '',
                criado_em TEXT NOT NULL,
                tratado_por TEXT DEFAULT '',
                tratado_em TEXT DEFAULT '',
                parecer_rh TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS fechamento_reaberturas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                motivo TEXT NOT NULL,
                status_anterior TEXT DEFAULT '',
                reaberto_por TEXT DEFAULT '',
                reaberto_em TEXT NOT NULL
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS ciencia_vales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                total_vales REAL DEFAULT 0,
                qtd_vales INTEGER DEFAULT 0,
                assinado_em TEXT NOT NULL,
                assinado_por TEXT DEFAULT '',
                termo_versao TEXT DEFAULT '',
                observacao TEXT DEFAULT '',
                UNIQUE(funcionario_id, mes, ano),
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS push_subscriptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT DEFAULT '',
                funcionario_id INTEGER,
                endpoint TEXT NOT NULL UNIQUE,
                p256dh TEXT NOT NULL,
                auth TEXT NOT NULL,
                user_agent TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notificacoes_portal (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER,
                username TEXT DEFAULT '',
                tipo TEXT NOT NULL DEFAULT 'info',
                titulo TEXT NOT NULL,
                corpo TEXT DEFAULT '',
                url TEXT DEFAULT '/app/funcionario/',
                lida INTEGER NOT NULL DEFAULT 0,
                meta_json TEXT DEFAULT '{}',
                criada_em TEXT NOT NULL
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS portal_onboarding (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                usuario_id INTEGER NOT NULL,
                funcionario_id INTEGER NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('concluido', 'pulado')),
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL,
                UNIQUE(usuario_id, funcionario_id),
                FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            )
            """)
        # Compatibilidade com a versao preliminar por username. O ID da conta
        # sobrevive a renomeacoes e impede que um username reutilizado herde o guia.
        portal_onboarding_cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(portal_onboarding)").fetchall()
        }
        if "usuario_id" not in portal_onboarding_cols:
            conn.execute(
                "ALTER TABLE portal_onboarding RENAME TO portal_onboarding_legacy"
            )
            conn.execute("""
                CREATE TABLE portal_onboarding (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    usuario_id INTEGER NOT NULL,
                    funcionario_id INTEGER NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('concluido', 'pulado')),
                    criado_em TEXT NOT NULL,
                    atualizado_em TEXT NOT NULL,
                    UNIQUE(usuario_id, funcionario_id),
                    FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
                    FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
                )
                """)
            conn.execute("""
                INSERT OR IGNORE INTO portal_onboarding (
                    usuario_id, funcionario_id, status, criado_em, atualizado_em
                )
                SELECT u.id, p.funcionario_id, p.status, p.criado_em, p.atualizado_em
                FROM portal_onboarding_legacy p
                JOIN usuarios u ON u.username = p.username
                """)
            conn.execute("DROP TABLE portal_onboarding_legacy")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS avisos_portal (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                titulo TEXT NOT NULL,
                corpo TEXT NOT NULL,
                ativo INTEGER NOT NULL DEFAULT 1,
                data_inicio TEXT DEFAULT '',
                data_fim TEXT DEFAULT '',
                criado_por TEXT DEFAULT '',
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL,
                funcionario_id INTEGER,
                destinatario TEXT NOT NULL DEFAULT 'todos'
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS system_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL,
                titulo TEXT DEFAULT '',
                payload_json TEXT DEFAULT '{}',
                usuario TEXT DEFAULT '',
                funcionario_id INTEGER,
                origem TEXT DEFAULT 'sistema',
                criado_em TEXT NOT NULL
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS api_legacy_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                route_pattern TEXT NOT NULL,
                endpoint TEXT DEFAULT '',
                method TEXT NOT NULL,
                consumer_fingerprint TEXT NOT NULL,
                consumer_channel TEXT DEFAULT 'web',
                username TEXT DEFAULT 'anonimo',
                user_agent TEXT DEFAULT '',
                replacement TEXT DEFAULT '',
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                request_count INTEGER NOT NULL DEFAULT 1,
                last_status INTEGER NOT NULL DEFAULT 200,
                UNIQUE(route_pattern, method, consumer_fingerprint)
            )
            """)
        for _sql in (
            "ALTER TABLE avisos_portal ADD COLUMN funcionario_id INTEGER",
            "ALTER TABLE avisos_portal ADD COLUMN destinatario TEXT NOT NULL DEFAULT 'todos'",
            "ALTER TABLE assinaturas_espelho_ponto ADD COLUMN dispositivo_info TEXT DEFAULT ''",
            "CREATE INDEX IF NOT EXISTS idx_system_events_tipo ON system_events(tipo)",
            "CREATE INDEX IF NOT EXISTS idx_system_events_criado ON system_events(criado_em)",
            "CREATE INDEX IF NOT EXISTS idx_system_events_func ON system_events(funcionario_id)",
            "CREATE INDEX IF NOT EXISTS idx_api_legacy_usage_last_seen ON api_legacy_usage(last_seen_at)",
            "CREATE INDEX IF NOT EXISTS idx_api_legacy_usage_route ON api_legacy_usage(route_pattern, method)",
            "CREATE INDEX IF NOT EXISTS idx_portal_onboarding_func ON portal_onboarding(funcionario_id)",
        ):
            with contextlib.suppress(Exception):
                conn.execute(_sql)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS assinaturas_espelho_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                ano INTEGER NOT NULL,
                evento TEXT NOT NULL DEFAULT 'ACEITE',
                status TEXT NOT NULL DEFAULT 'ok',
                assinado_por TEXT DEFAULT '',
                assinado_em TEXT NOT NULL,
                ip_address TEXT DEFAULT '',
                user_agent TEXT DEFAULT '',
                autenticacao_metodo TEXT DEFAULT '',
                foto_hash TEXT DEFAULT '',
                foto_path TEXT DEFAULT '',
                assinatura_hash TEXT DEFAULT '',
                dispositivo_info TEXT DEFAULT '',
                detalhes TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            )
            """)

        index_statements = [
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_ponto_fid_data ON registros_ponto(funcionario_id, data)",
            "CREATE INDEX IF NOT EXISTS idx_ponto_func_data ON registros_ponto(funcionario_id, data)",
            "CREATE INDEX IF NOT EXISTS idx_ponto_func_mes_ano ON registros_ponto(funcionario_id, mes, ano)",
            "CREATE INDEX IF NOT EXISTS idx_ponto_origens_func_data ON ponto_marcacao_origens(funcionario_id, data)",
            "CREATE INDEX IF NOT EXISTS idx_ponto_origens_registro ON ponto_marcacao_origens(registro_ponto_id)",
            "CREATE INDEX IF NOT EXISTS idx_ponto_historico_func_data_campo ON ponto_marcacao_historico(funcionario_id, data, campo, criado_em)",
            "CREATE INDEX IF NOT EXISTS idx_ponto_data ON registros_ponto(data)",
            "CREATE INDEX IF NOT EXISTS idx_funcionarios_ativo ON funcionarios(ativo)",
            "CREATE INDEX IF NOT EXISTS idx_funcionarios_relogio_id ON funcionarios(relogio_id)",
            "CREATE INDEX IF NOT EXISTS idx_funcionarios_cpf ON funcionarios(cpf)",
            "CREATE INDEX IF NOT EXISTS idx_funcionarios_cpf_hash ON funcionarios(cpf_hash)",
            "CREATE INDEX IF NOT EXISTS idx_funcionarios_nome_hash ON funcionarios(nome_hash)",
            "CREATE INDEX IF NOT EXISTS idx_vales_func ON vales(funcionario_id)",
            "CREATE INDEX IF NOT EXISTS idx_vales_mes_ano ON vales(mes_desconto, ano_desconto)",
            "CREATE INDEX IF NOT EXISTS idx_ajustes_financeiros_func_mes ON ajustes_financeiros(funcionario_id, mes, ano)",
            "CREATE INDEX IF NOT EXISTS idx_fechamentos_mensais_func_mes ON fechamentos_mensais(funcionario_id, mes, ano)",
            "CREATE INDEX IF NOT EXISTS idx_feriados_data ON feriados(data)",
            "CREATE INDEX IF NOT EXISTS idx_auditoria_data ON auditoria_log(data_hora)",
            "CREATE INDEX IF NOT EXISTS idx_auditoria_usuario ON auditoria_log(usuario)",
            "CREATE INDEX IF NOT EXISTS idx_logs_username ON logs_auditoria(username)",
            "CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON logs_auditoria(timestamp)",
            "CREATE INDEX IF NOT EXISTS idx_logs_event_type ON logs_auditoria(event_type)",
            "CREATE INDEX IF NOT EXISTS idx_logs_resource ON logs_auditoria(resource)",
            "CREATE INDEX IF NOT EXISTS idx_logs_status ON logs_auditoria(status)",
            "CREATE INDEX IF NOT EXISTS idx_usuario_permissoes_username ON usuario_permissoes(username)",
            "CREATE INDEX IF NOT EXISTS idx_usuario_permissoes_perm ON usuario_permissoes(permissao)",
            "CREATE INDEX IF NOT EXISTS idx_job_queue_status_schedule ON job_queue(status, scheduled_for)",
            "CREATE INDEX IF NOT EXISTS idx_job_queue_created_at ON job_queue(created_at)",
            "CREATE INDEX IF NOT EXISTS idx_ponto_integridade_log_registro ON ponto_integridade_log(registro_ponto_id, created_at)",
            "CREATE INDEX IF NOT EXISTS idx_ponto_integridade_log_func_data ON ponto_integridade_log(funcionario_id, data)",
            "CREATE INDEX IF NOT EXISTS idx_notificacao_dispensada_user ON notificacao_dispensada(username, chave)",
            "CREATE INDEX IF NOT EXISTS idx_assinaturas_espelho_func_mes ON assinaturas_espelho_ponto(funcionario_id, mes, ano)",
            "CREATE INDEX IF NOT EXISTS idx_assinaturas_espelho_log_func ON assinaturas_espelho_log(funcionario_id, mes, ano, assinado_em)",
            "CREATE INDEX IF NOT EXISTS idx_assinaturas_espelho_log_criado ON assinaturas_espelho_log(criado_em)",
            "CREATE INDEX IF NOT EXISTS idx_backup_eventos_criado ON backup_eventos(criado_em)",
            "CREATE INDEX IF NOT EXISTS idx_backup_eventos_tipo_status ON backup_eventos(tipo, status)",
            "CREATE INDEX IF NOT EXISTS idx_escalas_funcionarios_func ON escalas_funcionarios(funcionario_id, ativo)",
            "CREATE INDEX IF NOT EXISTS idx_justificativas_ponto_func_data ON justificativas_ponto(funcionario_id, data)",
            "CREATE INDEX IF NOT EXISTS idx_justificativas_ponto_status ON justificativas_ponto(status)",
            "CREATE INDEX IF NOT EXISTS idx_documentos_conferencias_func ON documentos_conferencias(funcionario_id, tipo, mes, ano, status)",
            "CREATE INDEX IF NOT EXISTS idx_alerta_decisoes_key_periodo ON alerta_decisoes(alert_key, periodo)",
            "CREATE INDEX IF NOT EXISTS idx_alerta_decisoes_status ON alerta_decisoes(status, tratado_manualmente)",
            "CREATE INDEX IF NOT EXISTS idx_onboarding_itens_status ON onboarding_itens(status, categoria)",
            "CREATE INDEX IF NOT EXISTS idx_contingencia_status_data ON contingencia_operacional(status, data_ocorrencia)",
            "CREATE INDEX IF NOT EXISTS idx_contingencia_func_data ON contingencia_operacional(funcionario_id, data_ocorrencia)",
            "CREATE INDEX IF NOT EXISTS idx_fechamento_guiado_periodo ON fechamento_mensal_guiado(mes, ano, status)",
            "CREATE INDEX IF NOT EXISTS idx_fechamento_etapas_periodo ON fechamento_mensal_etapas(mes, ano, status)",
            "CREATE INDEX IF NOT EXISTS idx_sessoes_ativas_user ON sessoes_ativas(username, revoked_at)",
            "CREATE INDEX IF NOT EXISTS idx_sessoes_ativas_token ON sessoes_ativas(session_token)",
            "CREATE INDEX IF NOT EXISTS idx_contestacoes_func_periodo ON contestacoes_espelho(funcionario_id, mes, ano, status)",
            "CREATE INDEX IF NOT EXISTS idx_contestacoes_status ON contestacoes_espelho(status, criado_em)",
            "CREATE INDEX IF NOT EXISTS idx_fechamento_reaberturas_periodo ON fechamento_reaberturas(mes, ano, reaberto_em)",
            "CREATE INDEX IF NOT EXISTS idx_push_subs_func ON push_subscriptions(funcionario_id)",
            "CREATE INDEX IF NOT EXISTS idx_notificacoes_portal_func ON notificacoes_portal(funcionario_id, lida, criada_em)",
            "CREATE INDEX IF NOT EXISTS idx_avisos_portal_ativo ON avisos_portal(ativo, data_inicio, data_fim)",
        ]
        for sql in index_statements:
            conn.execute(sql)

        from nucleo.field_crypto import migrate_sensitive_fields
        from nucleo.ponto_integrity import migrate_ponto_integrity
        from nucleo.security_integrity import migrate_security_integrity

        migrate_sensitive_fields(conn)
        migrate_ponto_integrity(conn)
        migrate_security_integrity(conn)

        conn.commit()
        from nucleo.migrations import run_migrations

        run_migrations(conn)
        _logger.info("Tabelas base, auditoria e indices validados com sucesso")
    except sqlite3.DatabaseError as exc:
        _logger.exception("Erro ao inicializar tabelas auxiliares: %s", exc)
        raise


def get_db() -> sqlite3.Connection:
    """Retorna a conexao da unidade de trabalho Flask atual.

    Fora de um contexto Flask, retorna uma conexao independente. Nesse caso o
    chamador deve usar ``with get_db()`` ou chamar ``close()`` explicitamente.
    """
    if not has_app_context():
        return get_conn()

    conn = g.get(_FLASK_DB_KEY)
    if conn is None or conn.closed:
        conn = get_conn()
        setattr(g, _FLASK_DB_KEY, conn)
    return conn


def close_db(_exception: BaseException | None = None) -> None:
    """Fecha a conexao associada ao contexto Flask, se ela foi aberta."""
    if not has_app_context():
        return
    conn = g.pop(_FLASK_DB_KEY, None)
    if conn is None:
        return
    # A conexao de g *e* a conexao registrada nesta thread; remove-la do mapa
    # evita devolver uma conexao fechada na proxima chamada de get_conn().
    _close_thread_connection()
    # Idempotente caso _close_thread_connection ja tenha fechado este objeto.
    conn.close()


def init_app(app: Flask) -> None:
    """Registra uma unica vez o teardown da conexao por contexto Flask."""
    extension_key = "folha_ponto_database_lifecycle"
    if app.extensions.get(extension_key):
        return
    app.teardown_appcontext(close_db)
    app.extensions[extension_key] = True
