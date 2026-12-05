"""Medicao de fases e contadores de funcoes da suite (somente instrumentacao).

Uso: PYTHONPATH=<esta pasta> pytest -p perf_phase_plugin ...
Destino: variavel de ambiente PERF_REPORT (JSON com fases por teste + contadores).

Nao altera comportamento: apenas envolve funcoes contando chamadas e delega a
implementacao original. Nao instala shims de aplicacao.
"""

from __future__ import annotations

import json
import os

_REPORTS: dict[str, dict[str, float | str]] = {}
_COUNTS: dict[str, int] = {}


def pytest_runtest_logreport(report):
    if report.when in ("setup", "call", "teardown"):
        entry = _REPORTS.setdefault(
            report.nodeid, {"setup": 0.0, "call": 0.0, "teardown": 0.0}
        )
        entry[report.when] += float(report.duration)
        if report.when != "teardown":
            entry["outcome"] = report.outcome
        else:
            entry.setdefault("outcome", "passed")


def _wrap(module_name: str, attr: str, label: str) -> None:
    try:
        module = __import__(module_name, fromlist=[attr])
        original = getattr(module, attr)
    except Exception:
        return
    if getattr(original, "_perf_counted", False):
        return

    def wrapper(*args, **kwargs):
        _COUNTS[label] = _COUNTS.get(label, 0) + 1
        return original(*args, **kwargs)

    wrapper._perf_counted = True  # type: ignore[attr-defined]
    wrapper.__wrapped__ = original  # type: ignore[attr-defined]
    wrapper.__name__ = getattr(original, "__name__", attr)
    wrapper.__doc__ = getattr(original, "__doc__", None)
    setattr(module, attr, wrapper)


def pytest_sessionstart(session):
    # Importar os modulos aqui (antes da coleta) garante que os nomes
    # importados pelos arquivos de teste durante a coleta ja sejam os wrappers.
    _wrap("nucleo.database", "init_db", "init_db")
    _wrap("app", "create_app", "create_app")
    _wrap("nucleo.migrations", "run_migrations", "run_migrations")
    _wrap("modelos.sessoes_model", "create_session", "create_session")
    _wrap("modelos.usuarios_model", "generate_password_hash", "hash_password")
    _wrap("modelos.usuarios_model", "check_password_hash", "check_password")
    _wrap("nucleo.database", "generate_password_hash", "hash_password")


def pytest_sessionfinish(session, exitstatus):
    destino = os.environ.get("PERF_REPORT")
    if not destino:
        return
    payload = {
        "exitstatus": int(exitstatus),
        "counts": dict(sorted(_COUNTS.items())),
        "tests": {
            nodeid: {
                "setup": round(float(d["setup"]), 4),
                "call": round(float(d["call"]), 4),
                "teardown": round(float(d["teardown"]), 4),
                "total": round(
                    float(d["setup"]) + float(d["call"]) + float(d["teardown"]), 4
                ),
                "outcome": d.get("outcome", "?"),
            }
            for nodeid, d in sorted(_REPORTS.items())
        },
    }
    with open(destino, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=True, indent=2)
