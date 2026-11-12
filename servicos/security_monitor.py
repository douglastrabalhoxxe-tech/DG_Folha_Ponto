import json
import sqlite3
from datetime import datetime, timedelta
from collections.abc import Callable, Mapping, MutableMapping
from typing import cast

from flask import Flask
from nucleo.database import get_conn
from nucleo import ponto_integrity, security_integrity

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


class SecurityMonitor:
    ALERT_TIPO = "violacao_integridade"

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
        if cur.lastrowid is None:
            raise RuntimeError("O alerta de integridade foi inserido sem identificador.")
        return int(cur.lastrowid)

    @staticmethod
    def scan_integrity_violations() -> list[int]:
        alerts: list[int] = []
        with get_conn() as conn:
            try:
                point_rows = conn.execute("SELECT * FROM registros_ponto").fetchall()
                user_rows = conn.execute("SELECT * FROM usuarios").fetchall()
                permission_rows = conn.execute("SELECT * FROM usuario_permissoes").fetchall()
            except Exception:
                return []

            point_violations: list[Violation] = []
            for row in point_rows:
                status = str(_verify_ponto(row).get("status") or "")
                if status in {"tampered", "invalid", "unsigned"}:
                    point_violations.append(
                        {
                            "id": row["id"],
                            "funcionario_id": row["funcionario_id"],
                            "data": row["data"],
                            "status": status,
                        }
                    )

            user_violations: list[Violation] = []
            for row in user_rows:
                status = str(_verify_user(row).get("status") or "")
                if status in {"tampered", "invalid", "unsigned"}:
                    user_violations.append(
                        {
                            "id": row["id"],
                            "username": row["username"],
                            "status": status,
                        }
                    )

            permission_violations: list[Violation] = []
            for row in permission_rows:
                status = str(_verify_permission(row).get("status") or "")
                if status in {"tampered", "invalid", "unsigned"}:
                    permission_violations.append(
                        {
                            "id": row["id"],
                            "username": row["username"],
                            "permissao": row["permissao"],
                            "status": status,
                        }
                    )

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

    @staticmethod
    def maybe_scan(app: Flask, interval_seconds: int = 120) -> list[int]:
        now = datetime.now()
        config = cast(
            MutableMapping[str, object],
            getattr(app, "config"),
        )
        last = config.get("SECURITY_MONITOR_LAST_SCAN")
        if isinstance(last, datetime) and now - last < timedelta(seconds=interval_seconds):
            return []
        config["SECURITY_MONITOR_LAST_SCAN"] = now
        return SecurityMonitor.scan_integrity_violations()
