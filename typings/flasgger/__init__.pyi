"""Local types for the Flasgger 0.9.7.1 constructor used by this project."""

from collections.abc import Mapping

from flask import Flask

class Swagger:
    def __init__(
        self,
        app: Flask | None = None,
        *,
        config: Mapping[str, object] | None = None,
        template: Mapping[str, object] | None = None,
    ) -> None: ...

Flasgger = Swagger
