"""Registro imutavel de handlers compartilhados pela UI e pela API publica.

O registro e criado uma unica vez durante o bootstrap. Assim, contratos v1 nao
procuram nem executam endpoints retirados por nome durante uma requisicao.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from types import MappingProxyType
from typing import cast

from flask import Flask
from flask.typing import ResponseReturnValue


ApplicationHandler = Callable[..., ResponseReturnValue]


def freeze_application_handlers(app: Flask) -> None:
    handlers = {
        name: handler
        for name, handler in app.view_functions.items()
        if not name.startswith("api_v1_") and name != "static"
    }
    app.extensions["application_handlers"] = MappingProxyType(handlers)


def application_handler(app: Flask, name: str) -> ApplicationHandler:
    handlers = cast(
        Mapping[str, ApplicationHandler],
        app.extensions.get("application_handlers") or {},
    )
    try:
        return handlers[name]
    except KeyError as exc:
        raise RuntimeError(f"Handler de aplicacao nao registrado: {name}") from exc
