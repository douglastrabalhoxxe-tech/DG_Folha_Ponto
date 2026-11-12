"""Limite de tentativas de pareamento compartilhado e com expiracao (R-04).

O limite anterior vivia em um dicionario por processo: cada instancia do
servidor contava as falhas separadamente e uma distribuicao de requisicoes
contornava a protecao. Aqui o contador vive em armazenamento compartilhado
(Redis quando configurado), com expiracao e limite de tamanho das chaves.

Degradacao: se o armazenamento compartilhado falhar, o limite volta a ser
contado localmente. O pareamento legitimo nunca e bloqueado por
indisponibilidade do mecanismo de limite, e a fila e as credenciais do
Kiosque nao dependem deste modulo.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)

MAX_FAILURES = 5
WINDOW_SECONDS = 60
MAX_IDENTIFICADOR_LENGTH = 200
MAX_CHAVE_LENGTH = 32
_CHAVE_PREFIX = "folha_ponto:pareamento:"
_local_lock = threading.Lock()
_local_attempts: dict[str, list[float]] = {}
_redis_client: Any = None
_redis_checked = False
_redis_lock = threading.Lock()


class LimitePareamentoExcedido(PermissionError):
    """Sinaliza que o limite de tentativas de pareamento foi atingido."""


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on", "sim"}


def normalizar_identificador(valor: Any) -> str:
    """Normaliza e limita o tamanho do identificador usado na chave."""
    texto = str(valor or "").strip()
    if len(texto) > MAX_IDENTIFICADOR_LENGTH:
        # Identificador enorme nao pode crescer o estado do limite; o digest
        # mantem a distincao entre dispositivos diferentes.
        texto = texto[:MAX_IDENTIFICADOR_LENGTH]
    return texto


def _digest(valor: Any) -> str:
    bruto = normalizar_identificador(valor)
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()[:MAX_CHAVE_LENGTH]


def attempt_keys(identificador: Any, ip_origem: Any) -> tuple[str, str, str]:
    """Chaves de controle: IP, dispositivo e par."""
    ip = str(ip_origem or "sem-ip").strip()[:64]
    dispositivo = _digest(identificador)
    ip_hash = _digest(ip)
    return (
        f"ip:{ip_hash}",
        f"device:{dispositivo}",
        f"pair:{ip_hash}|{dispositivo}",
    )


def _redis() -> Any:
    """Cliente Redis compartilhado, ou None quando indisponivel."""
    global _redis_client, _redis_checked
    if _redis_checked:
        return _redis_client
    with _redis_lock:
        if _redis_checked:
            return _redis_client
        url = os.getenv("REDIS_URL", "").strip()
        if url and not _env_bool("FOLHA_PONTO_DISABLE_SHARED_RATE_LIMIT", False):
            try:
                import redis

                cliente = redis.Redis.from_url(
                    url,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                )
                cliente.ping()
                _redis_client = cliente
                logger.info("Limite de pareamento usando armazenamento compartilhado.")
            except Exception as exc:  # pragma: no cover - depende do ambiente
                logger.warning(
                    "Armazenamento compartilhado indisponivel para o limite de "
                    "pareamento; usando contador local: %s",
                    exc,
                )
                _redis_client = None
        _redis_checked = True
    return _redis_client


def reset_redis_cache() -> None:
    """Reinicia a deteccao do cliente Redis (uso em testes)."""
    global _redis_client, _redis_checked
    with _redis_lock:
        _redis_client = None
        _redis_checked = False


def _local_count(chave: str, now: float) -> int:
    with _local_lock:
        valores = [
            valor
            for valor in _local_attempts.get(chave, [])
            if now - valor < WINDOW_SECONDS
        ]
        _local_attempts[chave] = valores
        return len(valores)


def _local_register(chave: str, now: float) -> None:
    with _local_lock:
        valores = [
            valor
            for valor in _local_attempts.get(chave, [])
            if now - valor < WINDOW_SECONDS
        ]
        valores.append(now)
        _local_attempts[chave] = valores


def _local_clear(chave: str) -> None:
    with _local_lock:
        _local_attempts.pop(chave, None)


def _shared_count(cliente: Any, chave: str) -> int | None:
    """Contagem atomica no armazenamento compartilhado (None se indisponivel)."""
    try:
        valor = cliente.incr(_CHAVE_PREFIX + chave)
        cliente.expire(_CHAVE_PREFIX + chave, WINDOW_SECONDS)
        return int(valor)
    except Exception as exc:  # pragma: no cover - depende do ambiente
        logger.warning("Falha no limite compartilhado de pareamento: %s", exc)
        return None


def _shared_clear(cliente: Any, chave: str) -> None:
    try:
        cliente.delete(_CHAVE_PREFIX + chave)
    except Exception as exc:  # pragma: no cover - depende do ambiente
        logger.warning("Falha ao limpar limite de pareamento: %s", exc)


def registrar_falha(identificador: Any, ip_origem: Any) -> None:
    """Conta uma falha de pareamento."""
    now = time.monotonic()
    cliente = _redis()
    for chave in attempt_keys(identificador, ip_origem):
        if cliente is not None:
            if _shared_count(cliente, chave) is None:
                _local_register(chave, now)
            continue
        _local_register(chave, now)


def registrar_sucesso(identificador: Any, ip_origem: Any) -> None:
    """Limpa o contador apos um pareamento valido."""
    cliente = _redis()
    for chave in attempt_keys(identificador, ip_origem):
        if cliente is not None:
            _shared_clear(cliente, chave)
        _local_clear(chave)


def verificar(identificador: Any, ip_origem: Any) -> None:
    """Levanta LimitePareamentoExcedido quando o limite foi atingido."""
    now = time.monotonic()
    cliente = _redis()
    for chave in attempt_keys(identificador, ip_origem):
        if cliente is not None:
            total = _shared_count(cliente, chave)
            if total is None:
                total = _local_count(chave, now)
        else:
            total = _local_count(chave, now)
        if total >= MAX_FAILURES:
            raise LimitePareamentoExcedido(
                "Muitas tentativas de pareamento. Aguarde um minuto e tente novamente."
            )


def estado_local() -> dict[str, list[float]]:
    """Estado do contador local (diagnostico e testes)."""
    with _local_lock:
        return {chave: list(valores) for chave, valores in _local_attempts.items()}
