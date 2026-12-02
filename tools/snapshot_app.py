"""Caracterização estrutural de ``create_app``.

Gerar o golden antes de refatorar:
    python tools/snapshot_app.py app:create_app tests/_app_snapshot.json
Conferir depois:
    pytest tests/test_app_snapshot.py
"""

from __future__ import annotations

import importlib
import json
import os
import re
import sys


def _normalize_func_repr(repr_str: str) -> str:
    """Normaliza endereços de memória em representações de funções/objetos."""

    return re.sub(r"0x[0-9a-fA-F]+", "0xMEMORY", repr_str)


def snapshot(app) -> dict:
    """Fotografa rotas, hooks, extensões e chaves de config, nunca valores."""

    def names(funcs):
        # A ordem importa (ex.: segurança antes de autenticação).
        return [
            _normalize_func_repr(
                f"{func.__module__}.{getattr(func, '__qualname__', repr(func))}"
            )
            for func in funcs
        ]

    return {
        "rules": sorted(
            f"{rule.rule} [{','.join(sorted((rule.methods or set()) - {'HEAD', 'OPTIONS'}))}]"
            f" -> {rule.endpoint}"
            for rule in app.url_map.iter_rules()
        ),
        "blueprints": sorted(app.blueprints),
        "before_request": {
            str(key): names(funcs)
            for key, funcs in sorted(
                app.before_request_funcs.items(), key=lambda item: str(item[0])
            )
        },
        "after_request": {
            str(key): names(funcs)
            for key, funcs in sorted(
                app.after_request_funcs.items(), key=lambda item: str(item[0])
            )
        },
        "teardown": {
            str(key): names(funcs)
            for key, funcs in sorted(
                app.teardown_request_funcs.items(), key=lambda item: str(item[0])
            )
        },
        "error_handlers": sorted(
            f"{key}:{sorted(map(str, values))}"
            for key, values in app.error_handler_spec.get(None, {}).items()
        ),
        "extensions": sorted(app.extensions),
        "context_processors": {
            str(key): names(funcs)
            for key, funcs in sorted(
                app.template_context_processors.items(), key=lambda item: str(item[0])
            )
        },
        "config_keys": sorted(app.config),
    }


def load_app(spec: str):
    sys.path.insert(0, os.getcwd())
    module, _, attr = spec.partition(":")
    return getattr(importlib.import_module(module), attr)({"TESTING": True})


if __name__ == "__main__":
    spec, output = sys.argv[1], sys.argv[2]
    with open(output, "w", encoding="utf-8") as handle:
        json.dump(
            snapshot(load_app(spec)),
            handle,
            indent=1,
            ensure_ascii=False,
            sort_keys=True,
        )
    print("snapshot gravado em", output)
