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
# Espelho local das gravacoes feitas no armazenamento compartilhado. So e
# consultado como degradacao quando o cliente nao oferece GET; verificar()
# continua sendo estritamente somente leitura.
_shared_attempts: dict[str, list[float]] = {}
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


def reset_state_for_testing() -> None:
    """Reinicia cache Redis e contadores em memoria sem tocar no Redis remoto."""
    reset_redis_cache()
    with _local_lock:
        _local_attempts.clear()
        _shared_attempts.clear()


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


def _shared_register(cliente: Any, chave: str, now: float) -> int | None:
    """Conta uma falha no armazenamento compartilhado (INCR + expiracao).

    So e chamado no registro de falhas. Nunca e usado por verificar(), que nao
    pode incrementar o contador como efeito colateral de uma consulta.
    """
    try:
        valor = cliente.incr(_CHAVE_PREFIX + chave)
        cliente.expire(_CHAVE_PREFIX + chave, WINDOW_SECONDS)
        with _local_lock:
            valores = [
                v
                for v in _shared_attempts.get(chave, [])
                if now - v < WINDOW_SECONDS
            ]
            valores.append(now)
            _shared_attempts[chave] = valores
        return int(valor)
    except Exception as exc:  # pragma: no cover - depende do ambiente
        logger.warning("Falha no limite compartilhado de pareamento: %s", exc)
        return None


def _shared_get(cliente: Any, chave: str) -> int | None:
    """Le o contador compartilhado sem altera-lo (None se nao houver GET)."""
    getter = getattr(cliente, "get", None)
    if getter is None:
        return None
    try:
        valor = getter(_CHAVE_PREFIX + chave)
        if valor is None:
            return 0
        return int(valor)
    except Exception as exc:
        logger.warning("Falha na leitura do limite de pareamento: %s", exc)
        return None


def _shared_local_count(chave: str, now: float) -> int:
    """Espelho local das gravacoes compartilhadas dentro da janela."""
    with _local_lock:
        return len(
            [v for v in _shared_attempts.get(chave, []) if now - v < WINDOW_SECONDS]
        )


def _shared_clear(cliente: Any, chave: str) -> None:
    try:
        cliente.delete(_CHAVE_PREFIX + chave)
    except Exception as exc:  # pragma: no cover - depende do ambiente
        logger.warning("Falha ao limpar limite de pareamento: %s", exc)


def registrar_falha(identificador: Any, ip_origem: Any) -> None:
    """Conta uma falha localmente e, quando possivel, no armazenamento compartilhado."""
    now = time.monotonic()
    cliente = _redis()
    for chave in attempt_keys(identificador, ip_origem):
        # O contador local sempre e gravado: a degradacao nunca desativa o limite.
        _local_register(chave, now)
        if cliente is not None:
            _shared_register(cliente, chave, now)


def registrar_sucesso(identificador: Any, ip_origem: Any) -> None:
    """Limpa o contador apos um pareamento valido."""
    cliente = _redis()
    for chave in attempt_keys(identificador, ip_origem):
        if cliente is not None:
            _shared_clear(cliente, chave)
        _local_clear(chave)
        with _local_lock:
            _shared_attempts.pop(chave, None)


def verificar(identificador: Any, ip_origem: Any) -> None:
    """Consulta o limite sem gravar; apenas le os contadores ja existentes."""
    now = time.monotonic()
    cliente = _redis()
    for chave in attempt_keys(identificador, ip_origem):
        total = 0
        if cliente is not None:
            compartilhado = _shared_get(cliente, chave)
            if compartilhado is None:
                # Cliente sem GET: usa o espelho das gravacoes compartilhadas.
                total = _shared_local_count(chave, now)
            else:
                total = max(compartilhado, _shared_local_count(chave, now))
        if total < MAX_FAILURES:
            total = max(total, _local_count(chave, now))
        if total >= MAX_FAILURES:
            raise LimitePareamentoExcedido(
                "Muitas tentativas de pareamento. Aguarde um minuto e tente novamente."
            )


def estado_local() -> dict[str, list[float]]:
    """Estado do contador local (diagnostico e testes)."""
    with _local_lock:
        return {chave: list(valores) for chave, valores in _local_attempts.items()}
