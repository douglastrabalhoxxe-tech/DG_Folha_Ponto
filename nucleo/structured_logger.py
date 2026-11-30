"""
nucleo/structured_logger.py — Sistema de Logging Estruturado para Auditoria

Grava eventos estruturados em banco de dados para auditoria detalhada.
Apenas para visualização admin, com suporte a filtros e export.
"""

import logging
import re
from collections.abc import Mapping
from datetime import datetime
from typing import Any, cast

from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_json, encrypt_json

logger = logging.getLogger(__name__)


_SENSITIVE_DETAIL_KEYS = {
    "token",
    "access_token",
    "refresh_token",
    "authorization",
    "cookie",
    "password",
    "senha",
    "secret",
    "chave",
    "private_key",
    "foto",
    "foto_data_url",
    "biometria",
    "embedding",
    "embedding_criptografado",
    "latitude",
    "longitude",
    "gps",
    "geolocalizacao",
    "localizacao",
    "precisao_metros",
    "obra_local",
    "geolocalizacao_justificativa",
    "local_instalacao",
    "nome",
    "cargo",
    "departamento",
    "ip_origem",
    # PII de identidade/auditoria: nunca persistir em texto livre.
    "username",
    "user",
    "usuario",
    "login",
    "funcionario",
    "funcionario_id",
    "fid",
    "detalhes",
    "detalhes_json",
    "cpf",
    "cnpj",
    "pix",
    "email",
}
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+")
_TOKEN_RE = re.compile(r"(?i)\b(?:access|refresh|idempotency)[_-]?token\s*[:=]\s*[^\s,;]+")
_SENSITIVE_ASSIGNMENT_KEYS = tuple(
    sorted(
        (
            "username",
            "user",
            "usuario",
            "login",
            "funcionario",
            "funcionario_id",
            "password",
            "senha",
            "detalhes",
            "detalhes_json",
            "token",
            "access_token",
            "refresh_token",
            "authorization",
            "cookie",
            "secret",
            "private_key",
            "cpf",
            "cnpj",
            "pix",
            "email",
        ),
        key=len,
        reverse=True,
    )
)
_SENSITIVE_ASSIGNMENT_RE = re.compile(
    r"(?i)\b(" + "|".join(re.escape(key) for key in _SENSITIVE_ASSIGNMENT_KEYS)
    + r")\s*[:=]\s*[^\s,;]+"
)


def _redact_sensitive_assignment(text: str) -> str:
    """Redige ``chave=valor``/``chave:valor`` para chaves sensíveis em texto."""
    return _SENSITIVE_ASSIGNMENT_RE.sub(
        lambda match: f"{match.group(1)}=[REDACTED]", text
    )


def _redact_log_value(value: Any, *, key: str = "") -> Any:
    """Remove dados sensíveis antes da criptografia/persistência do log."""
    normalized_key = str(key or "").strip().lower().replace("-", "_")
    if normalized_key in _SENSITIVE_DETAIL_KEYS:
        return None
    if isinstance(value, Mapping):
        result: dict[str, Any] = {}
        for child_key, child_value in cast(Mapping[Any, Any], value).items():
            clean = _redact_log_value(child_value, key=str(child_key))
            if clean is not None:
                result[str(child_key)] = clean
        return result
    if isinstance(value, (list, tuple, set)):
        return [
            clean
            for item in cast(list[Any] | tuple[Any, ...] | set[Any], value)
            if (clean := _redact_log_value(item)) not in (None, {})
        ]
    if isinstance(value, str):
        text = _BEARER_RE.sub("Bearer [REDACTED]", value)
        text = _TOKEN_RE.sub(lambda match: match.group(0).split("=")[0] + "=[REDACTED]", text)
        text = _redact_sensitive_assignment(text)
        return text[:2000]
    return value


def redact_log_details(details: dict[str, Any] | None) -> dict[str, Any]:
    """Retorna cópia segura, sem alterar o payload recebido pelo chamador."""
    clean = _redact_log_value(details or {})
    return cast(dict[str, Any], clean) if isinstance(clean, dict) else {}


class StructuredLogger:
    """Logger estruturado que grava eventos em tabela de auditoria."""

    # Tipos de evento válidos
    EVENT_TYPES = {
        'AUTH': 'Autenticação',
        'CREATE': 'Criação',
        'READ': 'Leitura',
        'UPDATE': 'Atualização',
        'DELETE': 'Exclusão',
        'ERROR': 'Erro',
        'EXPORT': 'Exportação',
        'CONFIG': 'Configuração',
    }

    # Status possíveis
    STATUSES = {
        'success': 'Sucesso',
        'failure': 'Falha',
        'warning': 'Aviso',
    }

    def __init__(self):
        self.logger = logging.getLogger(__name__)

    def log_event(
        self,
        username: str,
        event_type: str,
        resource: str,
        action: str,
        details: dict[str, Any] | None = None,
        status: str = 'success',
        error: str | None = None,
        ip_address: str | None = None,
    ) -> bool:
        """
        Gravar evento estruturado em banco de dados.

        Args:
            username: Usuário que realizou a ação
            event_type: Tipo de evento (AUTH, UPDATE, DELETE, etc)
            resource: Recurso afetado (ponto, funcionario, etc)
            action: Ação específica (login, update_ponto, etc)
            details: Dicionário com contexto adicional
            status: 'success', 'failure', 'warning'
            error: Mensagem de erro (se houver)
            ip_address: IP do cliente (para segurança)

        Returns:
            True se gravado com sucesso, False caso contrário
        """
        # Validar tipo de evento
        if event_type not in self.EVENT_TYPES:
            self.logger.warning(f"Tipo de evento inválido: {event_type}")
            event_type = 'ERROR'

        # Validar status
        if status not in self.STATUSES:
            status = 'warning'

        try:
            with get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO logs_auditoria (
                        username, event_type, resource, action,
                        details, status, error, ip_address, timestamp
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        username or 'unknown',
                        event_type,
                        resource,
                        action,
                        encrypt_json(redact_log_details(details)),
                        status,
                        _redact_log_value(error, key="error"),
                        ip_address,
                        datetime.now().isoformat(),
                    ),
                )
                conn.commit()
            return True
        except Exception as e:
            self.logger.error(f"Erro ao gravar log estruturado: {e}", exc_info=True)
            return False

    def log_auth(
        self, username: str, success: bool, ip_address: str | None = None
    ) -> None:
        """Log de autenticação."""
        self.log_event(
            username=username,
            event_type='AUTH',
            resource='usuario',
            action='login',
            status='success' if success else 'failure',
            error=None if success else 'Credenciais inválidas',
            ip_address=ip_address,
        )

    def log_ponto_update(
        self,
        username: str,
        funcionario_id: int,
        data: str,
        details: dict[str, Any] | None = None,
        status: str = 'success',
        error: str | None = None,
    ) -> None:
        """Log de atualização de ponto."""
        self.log_event(
            username=username,
            event_type='UPDATE',
            resource='ponto',
            action='registrar_ponto',
            details=details or {
                'funcionario_id': funcionario_id,
                'data': data,
            },
            status=status,
            error=error,
        )

    def log_funcionario_update(
        self,
        username: str,
        funcionario_id: int,
        details: dict[str, Any] | None = None,
        status: str = 'success',
    ) -> None:
        """Log de atualização de funcionário."""
        self.log_event(
            username=username,
            event_type='UPDATE',
            resource='funcionario',
            action='atualizar_funcionario',
            details=details or {'funcionario_id': funcionario_id},
            status=status,
        )

    def log_relatorio_export(
        self,
        username: str,
        tipo_relatorio: str,
        formato: str,
        filtros: dict[str, Any] | None = None,
    ) -> None:
        """Log de exportação de relatório."""
        self.log_event(
            username=username,
            event_type='EXPORT',
            resource='relatorio',
            action=f'export_{tipo_relatorio}',
            details={
                'tipo': tipo_relatorio,
                'formato': formato,
                'filtros': filtros or {},
            },
        )

    def log_config_change(
        self, username: str, config_key: str, old_value: Any, new_value: Any
    ) -> None:
        """Log de mudança de configuração."""
        self.log_event(
            username=username,
            event_type='CONFIG',
            resource='configuracao',
            action='alterar_config',
            details={
                'config_key': config_key,
                'old_value': str(old_value),
                'new_value': str(new_value),
            },
        )

    def log_error(
        self,
        username: str,
        resource: str,
        action: str,
        error: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Log de erro."""
        self.log_event(
            username=username,
            event_type='ERROR',
            resource=resource,
            action=action,
            details=details,
            status='failure',
            error=error,
        )


# Instância global
structured_logger = StructuredLogger()


def get_logs_recent(
    limit: int = 100,
    username: str | None = None,
    event_type: str | None = None,
    resource: str | None = None,
    status: str | None = None,
    offset: int = 0,
) -> list[dict[str, object]]:
    """
    Recuperar logs recentes com filtros opcionais.

    Args:
        limit: Número máximo de registros
        username: Filtrar por usuário
        event_type: Filtrar por tipo de evento
        resource: Filtrar por recurso
        status: Filtrar por status
        offset: Para paginação

    Returns:
        Lista de logs (dicts)
    """
    try:
        with get_conn() as conn:
            query = "SELECT * FROM logs_auditoria WHERE 1=1"
            params: list[object] = []

            if username:
                query += " AND username LIKE ?"
                params.append(f"%{username}%")

            if event_type:
                query += " AND event_type = ?"
                params.append(event_type)

            if resource:
                query += " AND resource = ?"
                params.append(resource)

            if status:
                query += " AND status = ?"
                params.append(status)

            query += " ORDER BY timestamp DESC LIMIT ? OFFSET ?"
            params.extend([limit, offset])

            cursor = conn.execute(query, params)
            cols = [str(description[0]) for description in (cursor.description or ())]
            rows = cursor.fetchall()

            logs: list[dict[str, object]] = []
            for row in rows:
                log_dict = dict(zip(cols, row, strict=False))
                # Tentar desserializar details. Uma linha legada cifrada com
                # chave antiga nao pode derrubar a listagem inteira: cai para
                # detalhes vazios e mantem os demais registros visiveis.
                try:
                    log_dict['details'] = decrypt_json(log_dict.get('details'), default={})
                except Exception as exc:
                    logger.warning(
                        "Falha ao descriptografar details do log %s: %s",
                        log_dict.get('id'),
                        exc,
                    )
                    log_dict['details'] = {}
                logs.append(log_dict)

            return logs
    except Exception as e:
        logger.error(f"Erro ao recuperar logs: {e}")
        return []


def get_logs_count(
    username: str | None = None,
    event_type: str | None = None,
    resource: str | None = None,
    status: str | None = None,
) -> int:
    """Contar total de logs com filtros."""
    try:
        with get_conn() as conn:
            query = "SELECT COUNT(*) FROM logs_auditoria WHERE 1=1"
            params: list[object] = []

            if username:
                query += " AND username LIKE ?"
                params.append(f"%{username}%")

            if event_type:
                query += " AND event_type = ?"
                params.append(event_type)

            if resource:
                query += " AND resource = ?"
                params.append(resource)

            if status:
                query += " AND status = ?"
                params.append(status)

            cursor = conn.execute(query, params)
            row = cursor.fetchone()
            return int(row[0]) if row else 0
    except Exception as e:
        logger.error(f"Erro ao contar logs: {e}")
        return 0
