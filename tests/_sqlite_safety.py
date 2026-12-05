"""Auditoria do Python bloqueia SQLite fora de temporários pertencentes à suíte.

Não instala hooks na aplicação em produção. A instalação ocorre só em conftest.
"""

import os
import tempfile
import threading
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


class SQLiteTestBoundary:
    def __init__(self, bootstrap_root, project_root, coverage_file=None):
        self.temporary_base = Path(tempfile.gettempdir()).resolve()
        self.project_root = Path(project_root).resolve()
        self.operational_roots = tuple(self.project_root / name for name in ("dados", "backup", "backups", "documentação"))
        self.roots = {Path(bootstrap_root).resolve()}
        self.files = set()
        self.lock = threading.RLock()
        self.coverage_file = Path(coverage_file or self.project_root / ".coverage").resolve()

    def approve_directory(self, path):
        candidate = Path(path).resolve()
        if candidate == self.project_root or self._operational(candidate):
            raise ValueError("Raiz operacional nao pode ser aprovada para testes.")
        with self.lock:
            self.roots.add(candidate)

    def _operational(self, path):
        return any(path.is_relative_to(root) for root in self.operational_roots)

    def _owned(self, path):
        with self.lock:
            # Equivalente a is_relative_to para caminhos já resolvidos, mas o
            # custo depende da profundidade do caminho, não do nº de fixtures.
            return path in self.files or path in self.roots or any(parent in self.roots for parent in path.parents)

    def _coverage_artifact(self, path):
        base = self.coverage_file
        safe_parent = base.parent.is_relative_to(self.temporary_base) or (base.parent == self.project_root and base.name == ".coverage")
        if not safe_parent or self._operational(base):
            return False
        if path.parent != base.parent:
            return False
        if path.name == base.name or path.name.startswith(base.name + "."):
            return True
        # xdist/coverage criam artefatos paralelos no mesmo diretorio seguro do
        # COVERAGE_FILE (ex.: coverage-master-gw0.data.<host>.pid...). So libera
        # sufixos de worker (-gwN), nunca nomes arbitrarios como coverage.data-x.
        name = path.name
        return name.startswith(base.stem + "-") and "-gw" in name and ".data" in name

    def permits_database(self, database):
        try:
            value = os.fsdecode(os.fspath(database))
        except TypeError:
            return True  # O SQLite rejeita tipos inválidos antes de abrir arquivo.
        if value in {"", ":memory:"}:
            return True
        memory_mode = False
        if value.startswith("file:"):
            uri = urlsplit(value)
            if uri.netloc not in {"", "localhost"}:
                return False
            value = unquote(uri.path)
            # Windows: file:///C:/... produz /C:/...; remove a barra inicial.
            if len(value) >= 3 and value[0] == "/" and value[2] == ":":
                value = value[1:]
            if value == ":memory:":
                return True
            memory_mode = parse_qs(uri.query).get("mode") == ["memory"]
        path = Path(value).resolve()
        if self._operational(path):
            return False
        # No Windows, links simulados pelo conftest sao mapeado -> destino fora
        # da raiz; qualquer descendente tambem deve ser recusado.
        simulados = globals().get("_WINDOWS_SYMLINK_MAP", {})
        if any(str(par) in simulados for par in path.parents) or str(path) in simulados:
            return False
        return memory_mode or self._owned(path) or self._coverage_artifact(path)

    def audit(self, event, args):
        if event in {"tempfile.mkdtemp", "tempfile.mkstemp"}:
            path = Path(os.fsdecode(args[0])).resolve()
            if self._operational(path):
                import pytest

                pytest.fail(f"Temporario em area operacional proibido: {path}", pytrace=False)
            if (path.is_relative_to(self.temporary_base) or self._owned(path.parent)) and not path.exists():
                with self.lock:
                    if event == "tempfile.mkdtemp":
                        self.roots.add(path)
                    else:
                        self.files.add(path)
        elif event == "sqlite3.connect" and not self.permits_database(args[0]):
            import pytest

            # Failed deriva de BaseException: varreduras com except Exception não
            # podem ocultar a tentativa de leitura de um banco não autorizado.
            pytest.fail(f"SQLite fora das areas sinteticas da suite: {args[0]}", pytrace=False)
