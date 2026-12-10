"""Log DETALHADO de erros do sistema (a mensagem ao usuário continua genérica).

Grava, em ``logs/erros.jsonl`` (JSON Lines, rotação por tamanho), o que ajuda a
corrigir: tipo, mensagem, stack com último frame (arquivo:linha:função) e
contexto de requisição sanitizado. **Nunca** grava segredos/dados pessoais/
biometria — chaves proibidas são removidas e valores longos truncados.

Diretório: ``FOLHA_PONTO_LOG_DIR`` (ou ``<raiz>/logs``). Nunca versionado.
"""
from __future__ import annotations

import json
import logging
import os
import traceback
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

FORBIDDEN_KEYS = frozenset(
    {
        "senha", "password", "passwd", "token", "chave", "jwt", "cookie",
        "sid", "authorization", "secret", "credencial", "credencial_forte",
        "chave_publica_jwk", "foto_data_url", "embedding", "offline_pacote",
        "prova", "csrf_token", "contexto_portal", "biometria",
    }
)
_MAX_VALUE_CHARS = 2000
_MAX_BYTES = 5 * 1024 * 1024
_BACKUP_COUNT = 5

_loggers: dict[str, logging.Logger] = {}


def default_log_dir() -> str:
    env = os.environ.get("FOLHA_PONTO_LOG_DIR")
    if env:
        return env
    return str(Path(__file__).resolve().parents[1] / "logs")


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        clean: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in FORBIDDEN_KEYS:
                continue
            clean[str(key)] = _sanitize(item)
        return clean
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    text = value if isinstance(value, str) else repr(value)
    if len(text) > _MAX_VALUE_CHARS:
        text = text[:_MAX_VALUE_CHARS] + "...[truncado]"
    return text


def _logger_for(log_dir: str) -> logging.Logger:
    key = str(log_dir)
    existing = _loggers.get(key)
    if existing is not None:
        return existing
    try:
        os.makedirs(log_dir, exist_ok=True)
        handler = RotatingFileHandler(
            os.path.join(log_dir, "erros.jsonl"),
            maxBytes=_MAX_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
    except OSError:
        # Sem acesso a disco: nunca derruba a aplicação por causa do log.
        fallback = logging.getLogger("folha_ponto.erros")
        fallback.setLevel(logging.ERROR)
        _loggers[key] = fallback
        return fallback
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = logging.getLogger(f"folha_ponto.erros.{abs(hash(key))}")
    logger.setLevel(logging.ERROR)
    logger.propagate = False
    logger.addHandler(handler)
    _loggers[key] = logger
    return logger


def _where(exc: BaseException) -> str:
    tb = exc.__traceback__
    if tb is None:
        return ""
    frames = traceback.extract_tb(tb)
    if not frames:
        return ""
    last = frames[-1]
    return f"{last.filename}:{last.lineno}:{last.name}"


def log_exception(exc: BaseException, contexto: dict[str, Any] | None = None) -> None:
    """Grava uma linha JSON detalhada do erro (sanitizada). Nunca levanta."""
    try:
        tb_text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        record = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "level": "error",
            "exc_type": type(exc).__name__,
            "message": str(exc)[:1000],
            "where": _where(exc),
            "stack": tb_text[-8000:],
        }
        if contexto:
            record["contexto"] = _sanitize(dict(contexto))
        _logger_for(default_log_dir()).error(json.dumps(record, ensure_ascii=False))
    except Exception:  # pragma: no cover - o log nunca pode quebrar o fluxo
        print("falha ao gravar log de erro", flush=True)