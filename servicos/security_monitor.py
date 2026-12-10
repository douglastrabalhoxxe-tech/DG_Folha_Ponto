from __future__ import annotations

import json
import logging
import math
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Mapping, MutableMapping
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:  # Flask só é necessário para anotações, não em runtime
    from flask import Flask

from nucleo import ponto_integrity, security_integrity
from nucleo.database import get_conn, get_current_db_path

logger = logging.getLogger(__name__)

IntegrityResult = dict[str, object]
Violation = dict[str, object]
_verify_ponto = cast(
    Callable[[sqlite3.Row], IntegrityResult],
    ponto_integrity.verify_ponto_integrity,
)
_verify_permission = cast(
    Callable[[sqlite3.Row], IntegrityResult],
    security_integrity.verify_permission_integrity,
)
_verify_user = cast(
    Callable[[sqlite3.Row], IntegrityResult],
    security_integrity.verify_user_integrity,
)

# Status de verificacao que geram violacao de integridade (inalterado).
_VIOLATION_STATUSES = frozenset({"tampered", "invalid", "unsigned"})
# Tabelas verificadas (nomes internos fixos; nunca construidos a partir de input).
_TABLES = ("registros_ponto", "usuarios", "usuario_permissoes")
_DEFAULT_SCAN_INTERVAL_SECONDS = 120.0
_DEFAULT_FULL_SCAN_EVERY_SCANS = 20
_DEFAULT_FULL_SCAN_INTERVAL_SECONDS = 900.0
_ID_CHUNK_SIZE = 500

_MODE_FULL = "full"
_MODE_INCREMENTAL = "incremental"


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _clamp_sample_rate(value: object) -> float:
    """sample_rate em (0.0, 1.0]; valores invalidos caem em 1.0 (falha fechada).

    sample_rate so limita o re-teste da regiao ja varrida no modo incremental;
    linhas novas/alteradas, o full periodico e o fallback full sempre verificam.
    """
    try:
        rate = float(cast(float, value))
    except (TypeError, ValueError):
        return 1.0
    if math.isnan(rate) or math.isinf(rate):
        return 1.0
    if rate < 0.0:
        return 0.0
    if rate > 1.0:
        return 1.0
    return rate


def _deterministic_sample(sorted_ids: list[int], rate: float, rotation: int) -> list[int]:
    """Amostra deterministica: mesmo estado -> mesma selecao; rodizio por scan.

    Sem randomness. `rotation` (contador de scans persistido no checkpoint)
    avanca o inicio da selecao para que, ao longo de scans sucessivos, todas as
    linhas ja verificadas sejam re-testadas, sem garantir cobertura em 1 scan.
    """
    n = len(sorted_ids)
    if n == 0 or rate >= 1.0:
        return list(sorted_ids)
    if rate <= 0.0:
        return []
    k = min(n, max(1, math.ceil(n * rate)))
    start = rotation % n
    rotated = sorted_ids[start:] + sorted_ids[:start]
    return rotated[:k]


def _chunks(items: list[int], size: int) -> list[list[int]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


class _ScanUnavailable(Exception):
    """Tabela de integridade inacessivel; nenhuma verificacao possivel."""


class _IncrementalFallback(Exception):
    """Falha na camada incremental; refazer como full scan."""


def _ponto_violation(row: sqlite3.Row, status: str) -> Violation:
    return {
        "id": row["id"],
        "funcionario_id": row["funcionario_id"],
        "data": row["data"],
        "status": status,
    }


def _user_violation(row: sqlite3.Row, status: str) -> Violation:
    return {
        "id": row["id"],
        "username": row["username"],
        "status": status,
    }


def _permission_violation(row: sqlite3.Row, status: str) -> Violation:
    return {
        "id": row["id"],
        "username": row["username"],
        "permissao": row["permissao"],
        "status": status,
    }


def _verify_rows(
    rows: list[sqlite3.Row],
    verify_fn: Callable[[sqlite3.Row], IntegrityResult],
    build: Callable[[sqlite3.Row, str], Violation],
) -> list[Violation]:
    """Recomputa a verificacao (HMAC etc.) de cada linha selecionada.

    Nenhuma verificacao e removida: toda linha selecionada e verificada por
    completo pelas funcoes `nucleo.*_integrity` originais.
    """
    violations: list[Violation] = []
    for row in rows:
        status = str(verify_fn(row).get("status") or "")
        if status in _VIOLATION_STATUSES:
            violations.append(build(row, status))
    return violations


class SecurityMonitor:
    ALERT_TIPO = "violacao_integridade"

    # Cadencia do full periodico no modo incremental (configuravel).
    FULL_SCAN_EVERY_SCANS = _env_int(
        "FOLHA_PONTO_SECURITY_FULL_SCAN_EVERY", _DEFAULT_FULL_SCAN_EVERY_SCANS
    )
    FULL_SCAN_INTERVAL_SECONDS = _env_float(
        "FOLHA_PONTO_SECURITY_FULL_SCAN_SECONDS", _DEFAULT_FULL_SCAN_INTERVAL_SECONDS
    )
    # Throttle padrao do maybe_scan (segundos), sobrescrevivel por chamada/config.
    DEFAULT_SCAN_INTERVAL_SECONDS = _DEFAULT_SCAN_INTERVAL_SECONDS
    # Modo padrao de `maybe_scan`. `scan_integrity_violations` usa mode="full".
    DEFAULT_SCAN_MODE = _MODE_INCREMENTAL
    # Chaves de configuracao (app.config) para o throttle.
    INTERVAL_CONFIG_KEYS = (
        "SECURITY_MONITOR_INTERVAL_SECONDS",
        "SECURITY_SCAN_INTERVAL_SECONDS",
    )
    LAST_SCAN_CONFIG_KEY = "SECURITY_MONITOR_LAST_SCAN"
    INTERVAL_ENV_VAR = "FOLHA_PONTO_SECURITY_SCAN_INTERVAL_SECONDS"
    # Nome da thread de scan em background.
    BACKGROUND_THREAD_NAME = "security-monitor-scan"

    _scan_lock = threading.Lock()
    # Checkpoints por base de dados: {db_key: {tabela: checkpoint}}. In-memory;
    # ausencia/alteracao de checkpoint cai em full scan (nunca remove verificacao).
    _scan_state: dict[str, dict[str, dict[str, object]]] = {}
    _scan_thread: threading.Thread | None = None

    # ---------------------------- alertas ----------------------------

    @staticmethod
    def _create_alert(
        conn: sqlite3.Connection,
        titulo: str,
        descricao: str,
        dados: Mapping[str, object],
    ) -> int:
        existing = conn.execute(
            """
            SELECT id
            FROM alertas_analytics
            WHERE tipo_alerta=? AND titulo=? AND resolvido=0
            LIMIT 1
            """,
            (SecurityMonitor.ALERT_TIPO, titulo),
        ).fetchone()
        if existing:
            return int(existing["id"])

        cur = conn.execute(
            """
            INSERT INTO alertas_analytics (
                tipo_alerta, severidade, titulo, descricao, dados_alerta,
                resolvido, data_criacao
            )
            VALUES (?, 'critical', ?, ?, ?, 0, ?)
            """,
            (
                SecurityMonitor.ALERT_TIPO,
                titulo,
                descricao,
                json.dumps(dados, ensure_ascii=False, sort_keys=True),
                datetime.now().isoformat(),
            ),
        )
        return int(cur.lastrowid)

    # ---------------------------- checkpoints ----------------------------

    @staticmethod
    def _current_db_key() -> str:
        try:
            return str(get_current_db_path() or "")
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "security_monitor", "etapa": "db_key"})
            return ""

    @classmethod
    def _get_checkpoint(cls, db_key: str, table: str) -> dict[str, object] | None:
        return cls._scan_state.get(db_key, {}).get(table)

    @classmethod
    def _set_checkpoints(cls, db_key: str, states: dict[str, dict[str, object]]) -> None:
        cls._scan_state.setdefault(db_key, {}).update(states)

    @classmethod
    def reset_scan_state(cls, db_key: str | None = None) -> None:
        """Limpa checkpoints em memoria (testes / troca de base)."""
        with cls._scan_lock:
            if db_key is None:
                cls._scan_state.clear()
            else:
                cls._scan_state.pop(db_key, None)

    # ---------------------------- probes ----------------------------

    @staticmethod
    def _table_probe(conn: sqlite3.Connection, table: str) -> tuple[int, int]:
        row = conn.execute(
            f"SELECT COUNT(*) AS n, COALESCE(MAX(id),0) AS max_id FROM {table}"
        ).fetchone()
        return int(row["n"] or 0), int(row["max_id"] or 0)

    @staticmethod
    def _region_fingerprint(conn: sqlite3.Connection, table: str, last_id: int) -> str:
        """Fingerprint barato da regiao ja verificada (id <= last_id).

        count + max(id) + max(integridade_atualizada_em). Detecta exclusao,
        re-assinatura/alteracao de integridade aplicada pelo app e rollback na
        regiao verificada. Adulteracao direta de colunas assinadas sem tocar
        `integridade_atualizada_em`/`integridade_hash` so e vista pela amostra
        deterministica, pelo full periodico ou pelo fallback full.
        """
        row = conn.execute(
            f"SELECT COUNT(*) AS n, COALESCE(MAX(id),0) AS max_id, "
            f"COALESCE(MAX(integridade_atualizada_em),'') AS max_updated "
            f"FROM {table} WHERE id <= ?",
            (last_id,),
        ).fetchone()
        n = int(row["n"] or 0)
        max_id = int(row["max_id"] or 0)
        max_updated = str(row["max_updated"] or "")
        return f"{n}:{max_id}:{max_updated}"

    @staticmethod
    def _fetch_by_ids(
        conn: sqlite3.Connection, table: str, ids: list[int]
    ) -> list[sqlite3.Row]:
        rows: list[sqlite3.Row] = []
        for chunk in _chunks(ids, _ID_CHUNK_SIZE):
            placeholders = ",".join("?" for _ in chunk)
            rows.extend(
                conn.execute(
                    f"SELECT * FROM {table} WHERE id IN ({placeholders})", chunk
                ).fetchall()
            )
        return rows

    # ---------------------------- scanning ----------------------------

    @classmethod
    def _periodic_full(cls, scans_since_full: int, last_full_scan: float, now: float) -> bool:
        every = cls.FULL_SCAN_EVERY_SCANS
        interval = cls.FULL_SCAN_INTERVAL_SECONDS
        return bool(
            (every and every > 0 and scans_since_full + 1 >= every)
            or (interval and interval > 0 and (now - last_full_scan) >= interval)
        )

    @classmethod
    def _scan_table(
        cls,
        conn: sqlite3.Connection,
        table: str,
        verify_fn: Callable[[sqlite3.Row], IntegrityResult],
        build: Callable[[sqlite3.Row, str], Violation],
        *,
        checkpoint: dict[str, object] | None,
        full: bool,
        rate: float,
        now: float,
    ) -> tuple[list[Violation], dict[str, object]]:
        try:
            n_total, max_id = cls._table_probe(conn, table)
        except sqlite3.Error as exc:
            if full:
                raise _ScanUnavailable(table) from exc
            raise _IncrementalFallback(table) from exc

        table_full = bool(full)
        last_id = 0
        stored_count = n_total
        scans_since_full = 0
        scan_count = 0
        rotation = 0
        last_full_scan = now
        stored_fingerprint = ""

        if not table_full:
            if checkpoint is None:
                # Sem checkpoint confiavel -> full scan (fallback full).
                table_full = True
            else:
                try:
                    last_id = int(cast(int, checkpoint.get("last_id", 0)) or 0)
                    stored_count = int(cast(int, checkpoint.get("count", n_total)) or 0)
                    stored_max_id = int(cast(int, checkpoint.get("max_id", max_id)) or 0)
                    scans_since_full = int(cast(int, checkpoint.get("scans_since_full", 0)) or 0)
                    scan_count = int(cast(int, checkpoint.get("scan_count", 0)) or 0)
                    rotation = int(cast(int, checkpoint.get("rotation", 0)) or 0)
                    last_full_scan = float(cast(float, checkpoint.get("last_full_scan", now)) or now)
                    stored_fingerprint = str(checkpoint.get("fingerprint", ""))
                except (TypeError, ValueError) as exc:
                    raise _IncrementalFallback(table) from exc
                # Inconsistencia do checkpoint -> fallback full.
                if max_id < last_id or n_total < stored_count or max_id < stored_max_id:
                    table_full = True
                # Full periodico.
                if not table_full and cls._periodic_full(scans_since_full, last_full_scan, now):
                    table_full = True

        violations: list[Violation] = []
        try:
            if table_full:
                rows = conn.execute(f"SELECT * FROM {table}").fetchall()
                violations = _verify_rows(rows, verify_fn, build)
                boundary = max_id
            else:
                # ---- modo incremental ----
                # 1) fingerprint da regiao ja verificada; mudanca -> fallback full
                current_region_fp = cls._region_fingerprint(conn, table, last_id)
                if stored_fingerprint and current_region_fp != stored_fingerprint:
                    return cls._scan_table(
                        conn,
                        table,
                        verify_fn,
                        build,
                        checkpoint=checkpoint,
                        full=True,
                        rate=1.0,
                        now=now,
                    )
                # 2) linhas novas: checkpoint `id > last_id`; sempre verificadas
                new_rows = conn.execute(
                    f"SELECT * FROM {table} WHERE id > ? ORDER BY id", (last_id,)
                ).fetchall()
                violations = _verify_rows(new_rows, verify_fn, build)
                # 3) amostra deterministica da regiao ja verificada (id <= last_id)
                scanned_ids = [
                    int(cast(int, r[0]))
                    for r in conn.execute(
                        f"SELECT id FROM {table} WHERE id <= ? ORDER BY id", (last_id,)
                    ).fetchall()
                ]
                sampled = _deterministic_sample(scanned_ids, rate, rotation)
                if sampled:
                    violations = violations + _verify_rows(
                        cls._fetch_by_ids(conn, table, sampled), verify_fn, build
                    )
                # avanca o checkpoint `id > last_id` incluindo linhas novas
                boundary = max_id
                for new_row in new_rows:
                    boundary = max(boundary, int(cast(int, new_row["id"])))
        except sqlite3.Error as exc:
            if table_full:
                raise _ScanUnavailable(table) from exc
            raise _IncrementalFallback(table) from exc

        # fingerprint da regiao verificada apos o scan (id <= boundary)
        try:
            fingerprint = cls._region_fingerprint(conn, table, boundary)
        except sqlite3.Error as exc:
            if table_full:
                raise _ScanUnavailable(table) from exc
            raise _IncrementalFallback(table) from exc

        new_state: dict[str, object] = {
            "last_id": boundary,               # checkpoint `id > last_id`
            "count": n_total,
            "max_id": boundary,
            "fingerprint": fingerprint,
            "scans_since_full": 0 if table_full else scans_since_full + 1,
            "scan_count": scan_count + 1,
            "rotation": rotation + 1,
            "last_full_scan": now if table_full else last_full_scan,
            "last_scan": now,
        }
        return violations, new_state

    @classmethod
    def _scan_once(
        cls, conn: sqlite3.Connection, db_key: str, *, full: bool, rate: float
    ) -> dict[str, list[Violation]]:
        now = time.time()
        violations_by_table: dict[str, list[Violation]] = {table: [] for table in _TABLES}
        new_states: dict[str, dict[str, object]] = {}
        for table, verify_fn, build in (
            ("registros_ponto", _verify_ponto, _ponto_violation),
            ("usuarios", _verify_user, _user_violation),
            ("usuario_permissoes", _verify_permission, _permission_violation),
        ):
            checkpoint = None if full else cls._get_checkpoint(db_key, table)
            violations, new_state = cls._scan_table(
                conn,
                table,
                verify_fn,
                build,
                checkpoint=checkpoint,
                full=full,
                rate=rate,
                now=now,
            )
            violations_by_table[table].extend(violations)
            new_states[table] = new_state
        cls._set_checkpoints(db_key, new_states)
        return violations_by_table

    # ---------------------------- API publica ----------------------------

    @staticmethod
    def scan_integrity_violations(
        mode: str = _MODE_FULL,
        sample_rate: float = 1.0,
        force_full_scan: bool = False,
    ) -> list[int]:
        """Varre integridade de ponto/usuario/permissao e gera alertas.

        mode="full" (padrao): verifica todas as linhas de `registros_ponto`,
            `usuarios` e `usuario_permissoes`. `sample_rate` e ignorado em full;
            toda linha e re-verificada (HMAC recomputado). Nada e removido.
        mode="incremental": verifica sempre linhas novas (checkpoint
            `id > last_id`); usa fingerprint barato da regiao ja verificada;
            `sample_rate` em (0.0, 1.0] controla uma amostra deterministica
            (rodizio) da regiao ja verificada; full periodico
            (`FULL_SCAN_EVERY_SCANS` / `FULL_SCAN_INTERVAL_SECONDS`); e qualquer
            erro/inconsistencia cai em **fallback full**.
        force_full_scan: ignora checkpoints/amostra e roda full; recompoe estado.
        Modo desconhecido: **fallback full**.
        sample_rate invalido (NaN/inf/str) -> 1.0 (falha fechada).

        Retorna lista de ids de alertas criados/ativos (semantica inalterada).
        """
        normalized_mode = str(mode or _MODE_FULL).strip().lower()
        rate = _clamp_sample_rate(sample_rate)
        if bool(force_full_scan) or normalized_mode == _MODE_FULL:
            full = True
        elif normalized_mode == _MODE_INCREMENTAL:
            full = False
        else:
            full = True  # fallback full para modo desconhecido

        db_key = SecurityMonitor._current_db_key()
        alerts: list[int] = []

        with SecurityMonitor._scan_lock, get_conn() as conn:
            try:
                try:
                    violations = SecurityMonitor._scan_once(
                        conn, db_key, full=full, rate=rate
                    )
                except _IncrementalFallback:
                    logger.warning(
                        "SecurityMonitor: fallback full scan (estado incremental inconsistente)"
                    )
                    violations = SecurityMonitor._scan_once(
                        conn, db_key, full=True, rate=1.0
                    )
            except _ScanUnavailable:
                return []

            point_violations = violations["registros_ponto"]
            user_violations = violations["usuarios"]
            permission_violations = violations["usuario_permissoes"]

            if point_violations:
                alerts.append(
                    SecurityMonitor._create_alert(
                        conn,
                        "Integridade de ponto violada",
                        f"{len(point_violations)} registro(s) de ponto com assinatura inválida ou ausente.",
                        {"total": len(point_violations), "amostras": point_violations[:5]},
                    )
                )

            if user_violations:
                alerts.append(
                    SecurityMonitor._create_alert(
                        conn,
                        "Integridade de usuário violada",
                        f"{len(user_violations)} usuário(s) com assinatura inválida ou ausente.",
                        {"total": len(user_violations), "amostras": user_violations[:5]},
                    )
                )

            if permission_violations:
                alerts.append(
                    SecurityMonitor._create_alert(
                        conn,
                        "Integridade de permissão violada",
                        f"{len(permission_violations)} permissão(ões) com assinatura inválida ou ausente.",
                        {"total": len(permission_violations), "amostras": permission_violations[:5]},
                    )
                )

            conn.commit()
        return alerts

    # ---------------------------- throttled trigger ----------------------------

    @staticmethod
    def _scan_interval_seconds(app: Flask, interval_seconds: float | int | None) -> float:
        if interval_seconds is not None:
            try:
                return max(0.0, float(interval_seconds))
            except (TypeError, ValueError):
                return SecurityMonitor.DEFAULT_SCAN_INTERVAL_SECONDS
        config = cast(MutableMapping[str, object], app.config)
        for key in SecurityMonitor.INTERVAL_CONFIG_KEYS:
            value = config.get(key)
            if value is not None and value != "":
                try:
                    return max(0.0, float(cast(float, value)))
                except (TypeError, ValueError):
                    continue
        env_raw = os.getenv(SecurityMonitor.INTERVAL_ENV_VAR)
        if env_raw:
            try:
                return max(0.0, float(env_raw))
            except (TypeError, ValueError):
                pass
        return SecurityMonitor.DEFAULT_SCAN_INTERVAL_SECONDS

    @staticmethod
    def maybe_scan(
        app: Flask,
        interval_seconds: int | float | None = None,
        *,
        background: bool = False,
        mode: str = _MODE_INCREMENTAL,
        sample_rate: float = 1.0,
        force_full_scan: bool = False,
    ) -> list[int]:
        """Dispara scan com throttle configuravel; nao bloqueia quando background.

        Throttle: `interval_seconds` (arg) > app.config
            [SECURITY_MONITOR_INTERVAL_SECONDS|SECURITY_SCAN_INTERVAL_SECONDS]
            > env FOLHA_PONTO_SECURITY_SCAN_INTERVAL_SECONDS > 120s padrao.
            interval_seconds=0 -> sempre varre. Timestamp guardado em
            app.config[SECURITY_MONITOR_LAST_SCAN] (inalterado).
        background=True: roda em thread daemon; retorna [] imediatamente;
            erros sao logados e engolidos; nunca no request path. Quando
            background=False (padrao), preserva o contrato sincrono atual
            (retorna list[int] de alertas).
        """
        now = datetime.now()
        interval = SecurityMonitor._scan_interval_seconds(app, interval_seconds)
        config = cast(MutableMapping[str, object], app.config)
        last = config.get(SecurityMonitor.LAST_SCAN_CONFIG_KEY)
        if interval > 0 and isinstance(last, datetime) and now - last < timedelta(seconds=interval):
            return []
        config[SecurityMonitor.LAST_SCAN_CONFIG_KEY] = now

        def _invoke() -> list[int]:
            return SecurityMonitor.scan_integrity_violations(
                mode=mode,
                sample_rate=sample_rate,
                force_full_scan=force_full_scan,
            )

        if background:
            def _run_background() -> None:
                try:
                    _invoke()
                except Exception as exc:
                    # L3: log detalhado do erro (mensagem ao usuario preservada).
                    from nucleo.error_logger import log_exception
                    log_exception(exc, {"origem": "security_monitor", "etapa": "scan_background"})
                    logger.exception("SecurityMonitor.maybe_scan(background=True) falhou")

            thread = threading.Thread(
                target=_run_background,
                name=SecurityMonitor.BACKGROUND_THREAD_NAME,
                daemon=True,
            )
            SecurityMonitor._scan_thread = thread
            thread.start()
            return []

        return _invoke()
