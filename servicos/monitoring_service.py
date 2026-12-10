"""
Monitoramento de runtime, dependencias externas e latencia por rota.
"""

import configparser
import copy
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any, TypedDict, cast

from modelos.backup_model import ultimo_backup_evento
from nucleo import paths
from nucleo.database import get_conn, get_current_backup_dir, get_current_db_path
from nucleo.structured_logger import get_logs_recent
from servicos.android_apk_service import android_apk_info
from servicos.backup_service import backup_encryption_configured, list_backups
from servicos.cache_service import cache
from servicos.jobs_service import jobs_service
from servicos.tablet_piloto_db import tablet_db_path


class DatabaseReadinessSnapshot(TypedDict):
    database_ok: bool
    migrations: dict[str, object]


Sample = tuple[float, float, int]


class RouteBucket(TypedDict):
    route: str
    count: int
    errors: int
    client_errors: int
    server_errors: int
    total_ms: float
    max_ms: float
    last_ms: float
    last_status: int | None
    methods: set[str]
    recent_samples: deque[Sample]


class RouteMetric(TypedDict):
    route: str
    count: int
    lifetime_count: int
    errors: int
    client_errors: int
    server_errors: int
    avg_ms: float
    p95_ms: float
    max_ms: float
    last_ms: float
    last_status: int | None
    methods: list[str]
    window_seconds: int
    sample_qualified: bool


class RetiredAttempt(TypedDict):
    method: str
    path: str
    count: int
    last_seen: str


class ExternalTarget(TypedDict):
    name: str
    url: str


class ExternalTargetStatus(TypedDict):
    name: str
    ok: bool
    http_status: int | None


class ExternalSnapshot(TypedDict):
    configured: bool
    healthy: bool
    checked_at: str | None
    targets: list[ExternalTargetStatus]


class CheckSnapshot(TypedDict):
    status: str
    detail: str
    meta: dict[str, object]


class RestoreSnapshot(TypedDict):
    registered: bool
    event: dict[str, object] | None
    detail: str


class OperationalSnapshot(TypedDict):
    status: str
    timestamp: str
    checks: list[dict[str, object]]
    checks_by_id: dict[str, dict[str, object]]
    database: dict[str, object]
    tablet_database: dict[str, object]
    backups: dict[str, object]
    android: dict[str, object]


def _object_mapping(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    mapping = cast(Mapping[object, object], value)
    return {str(key): item for key, item in mapping.items()}

BASE_DIR = Path(__file__).resolve().parent.parent
ANDROID_KEY_PATH = (
    BASE_DIR / "runtime" / "keys" / "android" / "folha-ponto-internal.jks"
)
ANDROID_KEY_PROPERTIES_PATH = (
    BASE_DIR / "runtime" / "keys" / "android" / "folha-ponto-internal.properties"
)
ANDROID_KEY_FINGERPRINT_PATH = (
    BASE_DIR
    / "runtime"
    / "keys"
    / "android"
    / "folha-ponto-internal-fingerprint-sha256.txt"
)
CONFIG_PATH = paths.config_file()
PLACEHOLDER_SECRET_VALUES = {
    "",
    "sua_chave_secreta_aqui",
    "troque-esta-chave-antes-de-subir",
}
_OPERATIONS_CACHE_LOCK = threading.RLock()
_OPERATIONS_CACHE: dict[str, Any] = {
    "key": None,
    "expires_at": 0.0,
    "value": None,
}
_SYSTEM_HEALTH_CACHE_LOCK = threading.RLock()
_SYSTEM_HEALTH_CACHE: dict[str, Any] = {
    "key": None,
    "expires_at": 0.0,
    "value": None,
}
_READINESS_MIGRATIONS_CACHE_LOCK = threading.RLock()
_READINESS_MIGRATIONS_CACHE: dict[str, Any] = {
    "key": None,
    "expires_at": 0.0,
    "value": None,
}
SENSITIVE_TEXT_MARKERS = (
    "senha",
    "password",
    "secret",
    "token",
    "chave",
    "key",
    "authorization",
    "cookie",
)


class RuntimeMonitor:
    def __init__(
        self,
        window_seconds: object = None,
        alert_min_samples: object = None,
    ) -> None:
        self.started_at = datetime.now()
        self._lock = threading.Lock()
        self._routes: dict[str, RouteBucket] = {}
        self._retired_api_attempts: dict[tuple[str, str], RetiredAttempt] = {}
        self._external_cache: ExternalSnapshot | None = None
        self._external_cache_checked_at: datetime | None = None
        self.window_seconds = self._positive_number(
            (
                window_seconds
                if window_seconds is not None
                else os.getenv("FOLHA_PONTO_METRICS_WINDOW_SECONDS", "900")
            ),
            900,
            minimum=60.0,
        )
        self.alert_min_samples = int(
            self._positive_number(
                (
                    alert_min_samples
                    if alert_min_samples is not None
                    else os.getenv("FOLHA_PONTO_METRICS_MIN_SAMPLES", "5")
                ),
                5,
                minimum=2.0,
            )
        )

    @staticmethod
    def _positive_number(value: object, fallback: float, minimum: float) -> float:
        try:
            parsed = float(str(value))
        except (TypeError, ValueError):
            parsed = float(fallback)
        return max(float(minimum), parsed)

    @staticmethod
    def _now() -> datetime:
        return datetime.now()

    @staticmethod
    def _iso_now() -> str:
        return datetime.now().isoformat(timespec="seconds")

    def uptime_seconds(self) -> int:
        return int((self._now() - self.started_at).total_seconds())

    def record_request(
        self,
        route: str,
        method: str,
        status_code: int,
        duration_ms: float,
    ) -> None:
        route_key = route or "unknown"
        captured_at = time.monotonic()
        with self._lock:
            bucket = self._routes.setdefault(
                route_key,
                {
                    "route": route_key,
                    "count": 0,
                    "errors": 0,
                    "client_errors": 0,
                    "server_errors": 0,
                    "total_ms": 0.0,
                    "max_ms": 0.0,
                    "last_ms": 0.0,
                    "last_status": None,
                    "methods": set(),
                    "recent_samples": deque(maxlen=500),
                },
            )
            bucket["count"] += 1
            bucket["errors"] += 1 if int(status_code) >= 400 else 0
            bucket["client_errors"] += 1 if 400 <= int(status_code) < 500 else 0
            bucket["server_errors"] += 1 if int(status_code) >= 500 else 0
            bucket["total_ms"] += float(duration_ms)
            bucket["max_ms"] = max(bucket["max_ms"], float(duration_ms))
            bucket["last_ms"] = round(float(duration_ms), 2)
            bucket["last_status"] = int(status_code)
            bucket["methods"].add(method)
            bucket["recent_samples"].append(
                (captured_at, float(duration_ms), int(status_code))
            )

    def _recent_samples(
        self,
        item: RouteBucket,
        now: float,
    ) -> list[Sample]:
        cutoff = now - self.window_seconds
        samples = item["recent_samples"]
        # Use list comprehension for O(n) filtering instead of O(n^2) popleft loop
        # Since we're holding the lock, it's safe to create a new deque
        filtered = [s for s in samples if s[0] >= cutoff]
        # Update the deque in place to avoid keeping old samples
        samples.clear()
        samples.extend(filtered)
        return filtered

    @staticmethod
    def _percentile(values: list[float], percentile: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        index = max(
            0, min(len(ordered) - 1, int(round((len(ordered) - 1) * percentile)))
        )
        return round(ordered[index], 2)

    def get_route_metrics(
        self,
        limit: int = 15,
        prefix: str = "",
    ) -> list[RouteMetric]:
        now = time.monotonic()
        with self._lock:
            rows: list[RouteMetric] = []
            for item in self._routes.values():
                if prefix and not item["route"].startswith(prefix):
                    continue
                samples = self._recent_samples(item, now)
                if not samples:
                    continue
                durations = [sample[1] for sample in samples]
                statuses = [sample[2] for sample in samples]
                avg_ms = sum(durations) / len(durations)
                rows.append(
                    {
                        "route": item["route"],
                        "count": len(samples),
                        "lifetime_count": item["count"],
                        "errors": sum(1 for status in statuses if status >= 400),
                        "client_errors": sum(
                            1 for status in statuses if 400 <= status < 500
                        ),
                        "server_errors": sum(1 for status in statuses if status >= 500),
                        "avg_ms": round(avg_ms, 2),
                        "p95_ms": self._percentile(durations, 0.95),
                        "max_ms": round(max(durations), 2),
                        "last_ms": round(item["last_ms"], 2),
                        "last_status": item["last_status"],
                        "methods": sorted(item["methods"]),
                        "window_seconds": int(self.window_seconds),
                        "sample_qualified": len(samples) >= self.alert_min_samples,
                    }
                )
        rows.sort(
            key=lambda row: (row["p95_ms"], row["avg_ms"], row["count"]),
            reverse=True,
        )
        return rows[: max(1, min(int(limit), 50))]

    def get_request_summary(self, prefix: str = "") -> dict[str, int | float]:
        now = time.monotonic()
        with self._lock:
            items = [
                item
                for item in self._routes.values()
                if not prefix or item["route"].startswith(prefix)
            ]
            active_samples = [
                sample for item in items for sample in self._recent_samples(item, now)
            ]
            statuses = [sample[2] for sample in active_samples]
            recent_ms = [sample[1] for sample in active_samples]
            total_requests = len(active_samples)
            total_errors = sum(1 for status in statuses if status >= 400)
            client_errors = sum(1 for status in statuses if 400 <= status < 500)
            server_errors = sum(1 for status in statuses if status >= 500)
            active_routes = sum(
                1
                for item in items
                if any(
                    sample[0] >= now - self.window_seconds
                    for sample in item["recent_samples"]
                )
            )
        return {
            "total_requests": total_requests,
            "total_errors": total_errors,
            "client_errors": client_errors,
            "server_errors": server_errors,
            "error_rate": (
                round(total_errors / total_requests * 100, 2) if total_requests else 0.0
            ),
            "p95_ms": self._percentile(recent_ms, 0.95),
            "tracked_routes": active_routes,
            "window_seconds": int(self.window_seconds),
            "window_minutes": round(self.window_seconds / 60, 1),
            "lifetime_requests": sum(item["count"] for item in items),
            "lifetime_routes": len(items),
        }

    def get_latency_assessment(
        self,
        prefix: str = "",
        threshold_ms: float = 2000.0,
    ) -> dict[str, object]:
        routes = self.get_route_metrics(limit=50, prefix=prefix)
        breaches = [
            route
            for route in routes
            if route["sample_qualified"] and route["p95_ms"] >= threshold_ms
        ]
        insufficient = [
            route
            for route in routes
            if not route["sample_qualified"] and route["p95_ms"] >= threshold_ms
        ]
        if breaches:
            route = breaches[0]
            detail = (
                f"{route['route']}: P95 {route['p95_ms']}ms em "
                f"{route['count']} amostras recentes"
            )
            status = "warning"
        elif insufficient:
            route = insufficient[0]
            detail = (
                f"Sem gargalo confirmado: {route['route']} teve P95 "
                f"{route['p95_ms']}ms, mas apenas {route['count']}/"
                f"{self.alert_min_samples} amostras"
            )
            status = "ok"
        else:
            route = None
            detail = (
                f"Sem gargalo confirmado na janela recente de "
                f"{round(self.window_seconds / 60)} min"
            )
            status = "ok"
        return {
            "status": status,
            "detail": detail,
            "route": route,
            "threshold_ms": float(threshold_ms),
            "min_samples": self.alert_min_samples,
            "window_seconds": int(self.window_seconds),
        }

    def record_retired_api_attempt(self, path: str, method: str) -> None:
        path = str(path or "unknown")[:240]
        method = str(method or "GET").upper()[:12]
        key = (method, path)
        with self._lock:
            bucket = self._retired_api_attempts.setdefault(
                key,
                {
                    "method": method,
                    "path": path,
                    "count": 0,
                    "last_seen": "",
                },
            )
            bucket["count"] += 1
            bucket["last_seen"] = self._iso_now()

    def get_retired_api_attempts(self, limit: int = 20) -> dict[str, object]:
        with self._lock:
            items = [
                RetiredAttempt(
                    method=item["method"],
                    path=item["path"],
                    count=item["count"],
                    last_seen=item["last_seen"],
                )
                for item in self._retired_api_attempts.values()
            ]
        items.sort(key=lambda item: (item["count"], item["last_seen"]), reverse=True)
        return {
            "total": sum(item["count"] for item in items),
            "unique_paths": len({item["path"] for item in items}),
            "items": items[: max(1, min(int(limit), 50))],
        }

    @staticmethod
    def _parse_external_targets() -> list[ExternalTarget]:
        raw = os.getenv("EXTERNAL_HEALTHCHECK_URLS", "").strip()
        if not raw:
            return []
        targets: list[ExternalTarget] = []
        for index, chunk in enumerate(raw.split(","), start=1):
            item = chunk.strip()
            if not item:
                continue
            if "=" in item:
                name, url = item.split("=", 1)
            else:
                name, url = f"external_{index}", item
            targets.append({"name": name.strip(), "url": url.strip()})
        return targets

    def get_external_dependencies_status(
        self,
        force: bool = False,
    ) -> ExternalSnapshot:
        targets = self._parse_external_targets()
        if not targets:
            return {
                "configured": False,
                "healthy": True,
                "checked_at": None,
                "targets": [],
            }

        ttl_seconds = int(os.getenv("EXTERNAL_HEALTHCHECK_CACHE_SECONDS", "15"))
        if (
            not force
            and self._external_cache is not None
            and self._external_cache_checked_at is not None
            and (self._now() - self._external_cache_checked_at).total_seconds()
            < ttl_seconds
        ):
            return self._external_cache

        timeout_seconds = float(os.getenv("EXTERNAL_HEALTHCHECK_TIMEOUT_SECONDS", "2"))
        results: list[ExternalTargetStatus] = []
        for target in targets:
            status = ExternalTargetStatus(
                name=target["name"],
                ok=False,
                http_status=None,
            )
            try:
                request = urllib.request.Request(
                    target["url"],
                    headers={"User-Agent": "Folha_Ponto/healthcheck"},
                )
                with urllib.request.urlopen(
                    request, timeout=timeout_seconds
                ) as response:
                    status["http_status"] = response.status
                    status["ok"] = 200 <= response.status < 400
            except (urllib.error.URLError, ValueError):
                status["ok"] = False
            results.append(status)

        snapshot = ExternalSnapshot(
            configured=True,
            healthy=all(item["ok"] for item in results),
            checked_at=self._iso_now(),
            targets=results,
        )
        self._external_cache = snapshot
        self._external_cache_checked_at = self._now()
        return snapshot


runtime_monitor = RuntimeMonitor()


def _file_snapshot(path: str | Path) -> dict[str, object]:
    path = Path(path)
    path_text = str(path)
    if path_text == ":memory:":
        return {
            "path": path_text,
            "exists": True,
            "is_file": False,
            "is_dir": False,
            "size_bytes": 0,
            "size_mb": 0.0,
            "modified_at": "",
        }

    exists = path.exists()
    data: dict[str, object] = {
        "path": path_text,
        "exists": exists,
        "is_file": path.is_file() if exists else False,
        "is_dir": path.is_dir() if exists else False,
        "size_bytes": 0,
        "size_mb": 0.0,
        "modified_at": "",
    }
    if exists and path.is_file():
        stat = path.stat()
        data["size_bytes"] = stat.st_size
        data["size_mb"] = round(stat.st_size / (1024 * 1024), 2)
        data["modified_at"] = datetime.fromtimestamp(stat.st_mtime).isoformat(
            timespec="seconds"
        )
    return data


def _sqlite_file_accessible(path: str | Path) -> bool:
    path = Path(path)
    if str(path) == ":memory:":
        return True
    if not path.exists():
        return False
    try:
        with sqlite3.connect(str(path)) as conn:
            conn.execute("SELECT 1").fetchone()
        return True
    except sqlite3.Error:
        return False


def _add_check(
    checks: list[dict[str, object]],
    check_id: str,
    title: str,
    status: str,
    detail: str,
    meta: Mapping[str, object] | None = None,
) -> None:
    checks.append(
        {
            "id": check_id,
            "title": title,
            "status": status,
            "detail": detail,
            "meta": dict(meta) if meta else {},
        }
    )


def _backup_max_age_hours() -> float:
    try:
        return max(1.0, float(os.getenv("FOLHA_PONTO_BACKUP_MAX_AGE_HOURS", "24")))
    except ValueError:
        return 24.0


def _backup_age_hours(latest_backup: dict[str, object] | None) -> float | None:
    if not latest_backup or not latest_backup.get("mtime"):
        return None
    try:
        return round(
            (time.time() - float(str(latest_backup["mtime"]))) / 3600.0,
            2,
        )
    except (TypeError, ValueError):
        return None


def _safe_text(value: object, limit: int = 220) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    lowered = text.lower()
    if any(marker in lowered for marker in SENSITIVE_TEXT_MARKERS):
        return "[redigido]"
    return text[:limit]


def _safe_details_keys(details: object) -> list[str]:
    if not isinstance(details, dict):
        return []
    details_mapping = _object_mapping(cast(object, details))
    keys: list[str] = []
    for key in details_mapping:
        lowered = str(key).lower()
        if any(marker in lowered for marker in SENSITIVE_TEXT_MARKERS):
            continue
        keys.append(str(key))
    return sorted(keys)


def _recent_relevant_errors(limit: int = 8) -> list[dict[str, object]]:
    logs: list[dict[str, object]] = []
    for status in ("failure", "warning"):
        logs.extend(get_logs_recent(limit=limit, status=status))
    logs.sort(key=lambda item: str(item.get("timestamp") or ""), reverse=True)
    sanitized: list[dict[str, object]] = []
    for item in logs[: max(1, min(int(limit or 8), 20))]:
        sanitized.append(
            {
                "timestamp": item.get("timestamp") or "",
                "username": _safe_text(item.get("username"), 80),
                "event_type": _safe_text(item.get("event_type"), 40),
                "resource": _safe_text(item.get("resource"), 80),
                "action": _safe_text(item.get("action"), 80),
                "status": _safe_text(item.get("status"), 30),
                "error": _safe_text(item.get("error"), 180),
                "details_keys": _safe_details_keys(item.get("details")),
            }
        )
    return sanitized


def _last_restore_test_snapshot() -> RestoreSnapshot:
    latest: dict[str, object] | None = None
    for tipo in ("restore.test", "restore_teste", "restore"):
        latest = ultimo_backup_evento(tipo=tipo, status="ok")
        if latest:
            break
    return {
        "registered": bool(latest),
        "event": latest,
        "detail": (
            f"Ultimo restore/teste registrado em {latest.get('criado_em')}"
            if latest
            else "Nenhum restore testado registrado"
        ),
    }


def _overall_status(checks: list[dict[str, object]]) -> str:
    statuses = {item["status"] for item in checks}
    if "error" in statuses:
        return "error"
    if "warning" in statuses:
        return "warning"
    return "ok"


def _android_apk_snapshots() -> list[dict[str, object]]:
    apks: list[dict[str, object]] = []
    for apk_type in ("portal", "ponto"):
        apk = android_apk_info(apk_type)
        info: dict[str, object] = {
            "id": apk["id"],
            "label": apk["label"],
            "version": apk["version"],
            "path": apk["path_text"],
            "exists": apk["exists"],
            "is_file": apk["is_file"],
            "is_dir": False,
            "size_bytes": apk["size_bytes"],
            "size_mb": apk["size_mb"],
            "modified_at": apk["modified_at"],
            "sha256": apk["sha256"],
            "package_id": apk["package_id"],
            "responsavel": apk["responsavel"],
        }
        apks.append(info)
    return apks


def _load_local_config() -> configparser.ConfigParser:
    cfg = configparser.ConfigParser()
    if CONFIG_PATH.exists():
        cfg.read(CONFIG_PATH, encoding="utf-8")
    return cfg


def _config_or_env_secret(
    cfg: configparser.ConfigParser,
    env_name: str,
    config_key: str,
) -> tuple[str, str]:
    value = os.getenv(env_name, "").strip()
    source = "env" if value else ""
    if not value:
        value = cfg.get("server", config_key, fallback="").strip()
        source = "config.ini" if value else ""
    return value, source


def _secret_is_configured(value: str) -> bool:
    return (value or "").strip() not in PLACEHOLDER_SECRET_VALUES


def _security_secret_snapshot() -> CheckSnapshot:
    cfg = _load_local_config()
    app_secret, app_source = _config_or_env_secret(
        cfg, "FOLHA_PONTO_SECRET", "secret_key"
    )
    field_key, field_source = _config_or_env_secret(
        cfg, "FOLHA_PONTO_FIELD_KEY", "field_key"
    )
    backup_key, backup_source = _config_or_env_secret(
        cfg, "FOLHA_PONTO_BACKUP_KEY", "backup_key"
    )

    app_secret_ok = _secret_is_configured(app_secret)
    explicit_field_key = _secret_is_configured(field_key)
    backup_key_ok = _secret_is_configured(backup_key)
    app_secret_short = app_secret_ok and len(app_secret) < 24

    status = "ok"
    detail = "Segredos principais configurados sem expor valores"
    if not app_secret_ok:
        status = "error"
        detail = "FOLHA_PONTO_SECRET ou server.secret_key nao configurado"
    elif app_secret_short or not explicit_field_key:
        status = "warning"
        detalhes: list[str] = []
        if app_secret_short:
            detalhes.append("secret_key curta")
        if not explicit_field_key:
            detalhes.append("field_key explicita ausente")
        detail = "; ".join(detalhes)

    return {
        "status": status,
        "detail": detail,
        "meta": {
            "app_secret_configured": app_secret_ok,
            "app_secret_source": app_source or "ausente",
            "field_key_configured": explicit_field_key,
            "field_key_source": field_source or "fallback",
            "backup_key_configured": backup_key_ok,
            "backup_key_source": backup_source or "ausente",
        },
    }


def _operations_cache_ttl_seconds() -> float:
    try:
        return max(0.0, float(os.getenv("FOLHA_PONTO_OPERATIONS_CACHE_SECONDS", "10")))
    except ValueError:
        return 10.0


def _operations_cache_key() -> tuple[str, ...]:
    return (
        get_current_db_path(),
        str(tablet_db_path()),
        str(get_current_backup_dir() or ""),
        os.getenv("FOLHA_PONTO_ANDROID_APK_PATH", ""),
        os.getenv("FOLHA_PONTO_ANDROID_APK_PATH_PONTO", ""),
        os.getenv("FOLHA_PONTO_ANDROID_APK_VERSION", ""),
        os.getenv("FOLHA_PONTO_ANDROID_APK_VERSION_PONTO", ""),
    )


def build_operational_readiness_snapshot(force: bool = False) -> OperationalSnapshot:
    ttl_seconds = _operations_cache_ttl_seconds()
    cache_key = _operations_cache_key()
    now = time.monotonic()
    if not force and ttl_seconds > 0:
        with _OPERATIONS_CACHE_LOCK:
            if (
                _OPERATIONS_CACHE["key"] == cache_key
                and _OPERATIONS_CACHE["value"] is not None
                and _OPERATIONS_CACHE["expires_at"] > now
            ):
                cached_snapshot = _object_mapping(
                    copy.deepcopy(_OPERATIONS_CACHE["value"])
                )
                return cast(OperationalSnapshot, cached_snapshot)

    checks: list[dict[str, object]] = []

    db_path_value = get_current_db_path()
    if not db_path_value:
        raise RuntimeError("Caminho do banco principal nao configurado.")
    db_path = Path(db_path_value)
    database = _file_snapshot(db_path)
    try:
        with get_conn() as conn:
            conn.execute("SELECT COUNT(1) FROM sqlite_master").fetchone()
        db_accessible = True
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "monitoring", "etapa": "probe_banco"})
        db_accessible = False
    database["accessible"] = db_accessible
    _add_check(
        checks,
        "database",
        "Banco principal",
        "ok" if database["exists"] and db_accessible else "error",
        (
            "SQLite acessivel"
            if db_accessible
            else "Banco principal indisponivel ou inacessivel"
        ),
        database,
    )

    tablet_path = tablet_db_path()
    tablet_database = _file_snapshot(tablet_path)
    tablet_database["accessible"] = _sqlite_file_accessible(tablet_path)
    _add_check(
        checks,
        "tablet_database",
        "Banco tablet/mobile",
        (
            "ok"
            if tablet_database["exists"] and tablet_database["accessible"]
            else "warning"
        ),
        (
            "Base do tablet acessivel"
            if tablet_database["accessible"]
            else "Base do tablet ainda nao foi criada ou nao esta acessivel"
        ),
        tablet_database,
    )

    backup_dir_value = get_current_backup_dir()
    if not backup_dir_value:
        raise RuntimeError("Diretorio de backup nao configurado.")
    backup_dir = Path(backup_dir_value)
    try:
        backups = list_backups()
        backups_error = ""
    except Exception as exc:
        # L3: log detalhado do erro (mensagem ao usuario preservada).
        from nucleo.error_logger import log_exception
        log_exception(exc, {"origem": "monitoring", "etapa": "probe_backup"})
        backups = []
        backups_error = str(exc)
    backup_directory = _file_snapshot(backup_dir)
    latest_backup = backups[0] if backups else None
    backup_encrypted = bool(latest_backup and latest_backup.get("encrypted"))
    encryption_configured = backup_encryption_configured()
    backup_age_hours = _backup_age_hours(latest_backup)
    backup_max_age_hours = _backup_max_age_hours()
    backup_stale = (
        backup_age_hours is not None and backup_age_hours > backup_max_age_hours
    )
    backup_status = "ok"
    backup_detail = "Backups localizados"
    if backups_error:
        backup_status = "error"
        backup_detail = "Erro ao listar backups"
    elif not backups:
        backup_status = "warning"
        backup_detail = "Nenhum backup encontrado"
    elif backup_stale:
        backup_status = "warning"
        backup_detail = f"Ultimo backup com {backup_age_hours:.1f}h; limite operacional {backup_max_age_hours:.0f}h"
    elif not encryption_configured or not backup_encrypted:
        backup_status = "warning"
        backup_detail = "Ultimo backup nao esta criptografado"
    _add_check(
        checks,
        "backup",
        "Backup e recuperacao",
        backup_status,
        backup_detail,
        {
            "directory": backup_directory,
            "count": len(backups),
            "latest": latest_backup,
            "age_hours": backup_age_hours,
            "max_age_hours": backup_max_age_hours,
            "stale": backup_stale,
            "encryption_configured": encryption_configured,
            "error": backups_error,
        },
    )

    restore_test = _last_restore_test_snapshot()
    _add_check(
        checks,
        "restore_test",
        "Restore testado",
        "ok" if restore_test["registered"] else "warning",
        restore_test["detail"],
        restore_test,
    )

    secrets_snapshot = _security_secret_snapshot()
    _add_check(
        checks,
        "app_secrets",
        "Segredos da aplicacao",
        secrets_snapshot["status"],
        secrets_snapshot["detail"],
        secrets_snapshot["meta"],
    )

    apks = _android_apk_snapshots()
    missing_apks = [str(apk["label"]) for apk in apks if not apk["exists"]]
    _add_check(
        checks,
        "android_apks",
        "APKs internos",
        "ok" if not missing_apks else "warning",
        (
            "Portal do Funcionario e Kiosque Fixo disponiveis"
            if not missing_apks
            else "APK ausente: " + ", ".join(missing_apks)
        ),
        {"apks": apks},
    )

    signing_key = _file_snapshot(ANDROID_KEY_PATH)
    key_properties = _file_snapshot(ANDROID_KEY_PROPERTIES_PATH)
    key_fingerprint = _file_snapshot(ANDROID_KEY_FINGERPRINT_PATH)
    _add_check(
        checks,
        "android_signing_key",
        "Chave APK",
        "ok" if signing_key["exists"] else "error",
        (
            "Chave interna presente fora do Git"
            if signing_key["exists"]
            else "Chave interna do APK nao encontrada"
        ),
        {
            "key": signing_key,
            "properties": key_properties,
            "fingerprint": key_fingerprint,
        },
    )

    jobs_stats = _object_mapping(jobs_service.get_stats())
    jobs_counts = _object_mapping(jobs_stats.get("counts"))
    jobs_degraded = bool(
        jobs_stats.get("enabled")
        and int(str(jobs_counts.get("pending", 0))) > 0
        and not jobs_stats.get("worker_alive")
    )
    _add_check(
        checks,
        "jobs",
        "Jobs em background",
        "warning" if jobs_degraded else "ok",
        (
            "Worker parado com jobs pendentes"
            if jobs_degraded
            else "Fila operacional sem bloqueio critico"
        ),
        jobs_stats,
    )

    slow_routes = runtime_monitor.get_route_metrics(limit=5)
    latency_assessment = runtime_monitor.get_latency_assessment()
    _add_check(
        checks,
        "route_latency",
        "Desempenho",
        str(latency_assessment["status"]),
        str(latency_assessment["detail"]),
        {
            "summary": runtime_monitor.get_request_summary(),
            "top_slowest": slow_routes,
            "assessment": latency_assessment,
        },
    )

    recent_errors = _recent_relevant_errors()
    _add_check(
        checks,
        "recent_errors",
        "Erros recentes",
        "warning" if recent_errors else "ok",
        (
            f"{len(recent_errors)} erro(s)/aviso(s) recentes relevantes"
            if recent_errors
            else "Sem erros estruturados recentes"
        ),
        {"items": recent_errors},
    )

    snapshot: OperationalSnapshot = {
        "status": _overall_status(checks),
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "checks": checks,
        "checks_by_id": {str(item["id"]): item for item in checks},
        "database": database,
        "tablet_database": tablet_database,
        "backups": {
            "directory": backup_directory,
            "count": len(backups),
            "latest": latest_backup,
            "age_hours": backup_age_hours,
            "max_age_hours": backup_max_age_hours,
            "stale": backup_stale,
            "encryption_configured": encryption_configured,
            "error": backups_error,
            "last_restore_test": restore_test,
        },
        "android": {
            "apks": apks,
            "signing_key": signing_key,
            "properties_file": key_properties,
            "fingerprint_file": key_fingerprint,
        },
    }
    if ttl_seconds > 0:
        with _OPERATIONS_CACHE_LOCK:
            _OPERATIONS_CACHE.update(
                {
                    "key": cache_key,
                    "expires_at": time.monotonic() + ttl_seconds,
                    "value": copy.deepcopy(snapshot),
                }
            )
    return snapshot


def build_technical_audit_summary() -> dict[str, object]:
    health = build_system_health_snapshot()
    operations = build_operational_readiness_snapshot(force=True)
    checks = operations["checks"]
    non_ok_checks = [
        {
            "id": item["id"],
            "title": item["title"],
            "status": item["status"],
            "detail": item["detail"],
        }
        for item in checks
        if item.get("status") != "ok"
    ]
    backups = operations["backups"]
    last_restore = _object_mapping(backups.get("last_restore_test"))
    recent_check = operations["checks_by_id"].get("recent_errors", {})
    recent_meta = _object_mapping(recent_check.get("meta"))
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "status": operations["status"] or health.get("status"),
        "health_status": health.get("status"),
        "operational_status": operations["status"],
        "summary": {
            "total_checks": len(checks),
            "checks_with_action": len(non_ok_checks),
            "backup_count": backups.get("count", 0),
            "backup_stale": backups.get("stale", False),
            "last_restore_test_registered": last_restore.get(
                "registered", False
            ),
            "tracked_routes": runtime_monitor.get_request_summary().get(
                "tracked_routes", 0
            ),
        },
        "action_items": non_ok_checks,
        "checks": checks,
        "recent_errors": recent_meta.get("items", []),
        "route_latency": runtime_monitor.get_route_metrics(limit=10),
        "request_summary": runtime_monitor.get_request_summary(),
        "v1_request_summary": runtime_monitor.get_request_summary(prefix="/api/v1/"),
        "retired_api_attempts": runtime_monitor.get_retired_api_attempts(),
    }


def _bounded_cache_ttl(env_name: str, default: float = 45.0) -> float:
    """Mantem probes compartilhados dentro da janela operacional aprovada."""
    try:
        configured = float(os.getenv(env_name, str(default)))
    except (TypeError, ValueError):
        configured = float(default)
    return min(60.0, max(30.0, configured))


def invalidate_system_health_cache() -> None:
    """Invalida o diagnostico sem expor a referencia mutavel em cache."""
    with _SYSTEM_HEALTH_CACHE_LOCK:
        _SYSTEM_HEALTH_CACHE.update(
            {
                "key": None,
                "expires_at": 0.0,
                "value": None,
            }
        )


def _collect_system_health_snapshot() -> dict[str, object]:
    db_ok = True
    migrations: dict[str, object] = {
        "current": 0,
        "target": 0,
        "pending": 0,
        "pending_versions": list[int](),
        "applied": list[dict[str, object]](),
    }
    audit_chain: dict[str, object] = {
        "ok": False,
        "invalid_id": None,
        "checked": 0,
    }
    try:
        with get_conn() as conn:
            conn.execute("SELECT 1").fetchone()
            from modelos.auditoria_model import verify_audit_chain
            from nucleo.migrations import migration_status

            migrations = dict(migration_status(conn))
            audit_chain = _object_mapping(verify_audit_chain(conn))
    except Exception:  # pragma: no cover - defensivo
        db_ok = False

    cache_stats = _object_mapping(cache.get_stats())
    jobs_stats = _object_mapping(jobs_service.get_stats())
    jobs_counts = _object_mapping(jobs_stats.get("counts"))
    external = runtime_monitor.get_external_dependencies_status()

    alerts: list[str] = []
    if not db_ok:
        alerts.append("database_unavailable")
    if cache_stats.get("configured") and cache_stats.get("fallback_active"):
        alerts.append("redis_fallback_active")
    if external.get("configured") and not external.get("healthy"):
        alerts.append("external_dependency_unavailable")
    if (
        jobs_stats.get("enabled")
        and int(str(jobs_counts.get("pending", 0))) > 0
        and not jobs_stats.get("worker_alive")
    ):
        alerts.append("jobs_worker_not_running")
    if migrations.get("pending"):
        alerts.append("database_migrations_pending")
    if not audit_chain.get("ok"):
        alerts.append("audit_chain_invalid")

    return {
        "status": "ok" if not alerts else "degraded",
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "uptime_seconds": runtime_monitor.uptime_seconds(),
        "services": {
            "database": {
                "ok": db_ok,
            },
            "cache": {
                "ok": bool(cache_stats.get("enabled"))
                or not cache_stats.get("configured"),
                "stats": cache_stats,
            },
            "jobs": {
                "ok": not (
                    jobs_stats.get("enabled")
                    and int(str(jobs_counts.get("pending", 0))) > 0
                    and not jobs_stats.get("worker_alive")
                ),
                "stats": jobs_stats,
            },
            "external_dependencies": external,
            "integrity": {
                "ok": not migrations.get("pending") and audit_chain.get("ok"),
                "migrations": migrations,
                "audit_chain": audit_chain,
            },
        },
        "alerts": alerts,
    }


def build_system_health_snapshot(force: bool = False) -> dict[str, object]:
    """Retorna o diagnostico completo com cache curto e copia defensiva.

    A coleta inclui integridade da auditoria e pode percorrer muitas linhas. O
    lock evita que varias threads Waitress repitam esse trabalho ao mesmo tempo.
    """
    ttl_seconds = _bounded_cache_ttl(
        "FOLHA_PONTO_SYSTEM_HEALTH_CACHE_SECONDS",
        default=45.0,
    )
    cache_key = get_current_db_path()
    now = time.monotonic()
    with _SYSTEM_HEALTH_CACHE_LOCK:
        cached = _SYSTEM_HEALTH_CACHE.get("value")
        if (
            not force
            and cached is not None
            and _SYSTEM_HEALTH_CACHE.get("key") == cache_key
            and float(_SYSTEM_HEALTH_CACHE.get("expires_at") or 0.0) > now
        ):
            return _object_mapping(copy.deepcopy(cached))

        snapshot = _collect_system_health_snapshot()
        _SYSTEM_HEALTH_CACHE.update(
            {
                "key": cache_key,
                "expires_at": time.monotonic() + ttl_seconds,
                "value": copy.deepcopy(snapshot),
            }
        )
        return copy.deepcopy(snapshot)


def invalidate_database_readiness_cache() -> None:
    with _READINESS_MIGRATIONS_CACHE_LOCK:
        _READINESS_MIGRATIONS_CACHE.update(
            {
                "key": None,
                "expires_at": 0.0,
                "value": None,
            }
        )


def _cached_migration_status(
    conn: sqlite3.Connection,
    force: bool = False,
) -> dict[str, object]:
    from nucleo.migrations import migration_status

    ttl_seconds = _bounded_cache_ttl(
        "FOLHA_PONTO_READY_MIGRATIONS_CACHE_SECONDS",
        default=60.0,
    )
    cache_key = get_current_db_path()
    now = time.monotonic()
    with _READINESS_MIGRATIONS_CACHE_LOCK:
        cached = _READINESS_MIGRATIONS_CACHE.get("value")
        if (
            not force
            and cached is not None
            and _READINESS_MIGRATIONS_CACHE.get("key") == cache_key
            and float(_READINESS_MIGRATIONS_CACHE.get("expires_at") or 0.0) > now
        ):
            return _object_mapping(copy.deepcopy(cached))

        status = dict(migration_status(conn))
        _READINESS_MIGRATIONS_CACHE.update(
            {
                "key": cache_key,
                "expires_at": time.monotonic() + ttl_seconds,
                "value": copy.deepcopy(status),
            }
        )
        return _object_mapping(copy.deepcopy(status))


def build_database_readiness_snapshot(
    force_migrations: bool = False,
) -> DatabaseReadinessSnapshot:
    """Executa somente SELECT 1; o inventario de migracoes usa cache curto."""
    default_migrations: dict[str, object] = {
        "current": 0,
        "target": 0,
        "pending": 0,
        "pending_versions": list[int](),
        "applied": list[dict[str, object]](),
    }
    try:
        with get_conn() as conn:
            conn.execute("SELECT 1").fetchone()
            migrations = _cached_migration_status(
                conn,
                force=force_migrations,
            )
    except Exception:  # pragma: no cover - degradacao previsivel da probe
        return {
            "database_ok": False,
            "migrations": default_migrations,
        }
    return {
        "database_ok": True,
        "migrations": migrations,
    }
