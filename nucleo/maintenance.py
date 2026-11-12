"""Janela coordenada para operações que exigem exclusividade operacional."""

from __future__ import annotations

import threading
import time
from collections.abc import Generator
from contextlib import contextmanager

_condition = threading.Condition(threading.RLock())
_active_requests = 0
_maintenance = False
_reason = ""


def register_request() -> bool:
    global _active_requests
    with _condition:
        if _maintenance:
            return False
        _active_requests += 1
        return True


def unregister_request() -> None:
    global _active_requests
    with _condition:
        _active_requests = max(0, _active_requests - 1)
        _condition.notify_all()


def status() -> dict[str, bool | int | str]:
    with _condition:
        return {
            "active": _maintenance,
            "reason": _reason,
            "active_requests": _active_requests,
        }


@contextmanager
def maintenance_window(
    reason: str,
    *,
    current_request_registered: bool = True,
    timeout: float = 30.0,
) -> Generator[None]:
    global _maintenance, _reason
    deadline = time.monotonic() + max(1.0, float(timeout))
    with _condition:
        if _maintenance:
            raise RuntimeError("Outra operacao de manutencao ja esta em andamento.")
        _maintenance = True
        _reason = str(reason or "manutencao")
        allowed_active = 1 if current_request_registered else 0
        while _active_requests > allowed_active:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                _maintenance = False
                _reason = ""
                _condition.notify_all()
                raise TimeoutError("Nao foi possivel esvaziar as requisicoes ativas.")
            _condition.wait(timeout=min(0.5, remaining))
    try:
        yield
    finally:
        with _condition:
            _maintenance = False
            _reason = ""
            _condition.notify_all()
