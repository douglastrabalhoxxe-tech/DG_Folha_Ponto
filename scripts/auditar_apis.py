"""Gera um inventario reproduzivel das rotas HTTP de API da aplicacao."""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("FOLHA_PONTO_EAGER_APP", "0")
os.environ.setdefault("FOLHA_PONTO_SECRET", "api-audit-local-only")


def _build_app():
    import app as app_module

    return app_module.create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SECRET_KEY": "api-audit-local-only",
            "SKIP_DB_BOOTSTRAP": True,
        }
    )


def _is_versioned(path: str) -> bool:
    return bool(re.match(r"^/api/v\d+(?:/|$)", path))


def _is_documentation(path: str) -> bool:
    return path == "/api/docs" or path.startswith("/api/docs/")


def _module_name(path: str) -> str:
    normalized = re.sub(r"^/api/v\d+/", "/api/", path)
    parts = normalized.strip("/").split("/")
    return parts[1] if len(parts) > 1 else "root"


def _openapi_path(path: str) -> str:
    return re.sub(r"<(?:[^:>]+:)?([^>]+)>", r"{\1}", path)


def _normalize_catalog_for_check(content: str) -> str:
    normalized = str(content or "").replace("\r\n", "\n").rstrip()
    return re.sub(
        r"Gerado automaticamente em \d{4}-\d{2}-\d{2}",
        "Gerado automaticamente em <data>",
        normalized,
    )


def generate_inventory() -> str:
    flask_app = _build_app()
    rules: list[dict[str, Any]] = []
    for rule in flask_app.url_map.iter_rules():
        if not rule.rule.startswith("/api/"):
            continue
        methods = sorted(set(rule.methods or ()) - {"HEAD", "OPTIONS"})
        rules.append(
            {
                "path": rule.rule,
                "methods": ", ".join(methods),
                "endpoint": rule.endpoint,
                "module": _module_name(rule.rule),
                "versioned": _is_versioned(rule.rule),
                "documentation": _is_documentation(rule.rule),
            }
        )
    rules.sort(key=lambda item: (item["module"], item["path"], item["methods"]))

    documented_paths = 0
    documented_operations = 0
    documented_v1_paths: set[str] = set()
    documented_v1_operations: set[tuple[str, str]] = set()
    portal_contract_rows: list[tuple[str, str, str, str]] = []
    with flask_app.test_client() as client:
        with client.session_transaction() as session:
            session["logged_in"] = True
            session["username"] = "admin"
            session["role"] = "admin"
        response = client.get("/apispec.json")
        if response.is_json:
            response_payload = cast(dict[str, Any], response.get_json() or {})
            paths = cast(dict[str, dict[str, Any]], response_payload.get("paths", {}))
            documented_paths = sum(1 for path in paths if path.startswith("/api/"))
            documented_operations = sum(
                1
                for path, operations in paths.items()
                if path.startswith("/api/")
                for method in operations
                if method.lower() in {"get", "post", "put", "patch", "delete"}
            )
            documented_v1_paths = {
                path for path in paths if path.startswith("/api/v1/")
            }
            documented_v1_operations = {
                (path, method.upper())
                for path, operations in paths.items()
                if path.startswith("/api/v1/")
                for method in operations
                if method.lower() in {"get", "post", "put", "patch", "delete"}
            }
            for path, operations in sorted(paths.items()):
                if not path.startswith("/api/v1/portal/ponto/"):
                    continue
                for method, contract in sorted(operations.items()):
                    if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                        continue
                    if not isinstance(contract, dict):
                        continue
                    security = contract.get("security", response_payload.get("security", []))
                    schemes = sorted(
                        str(name)
                        for requirement in security
                        if isinstance(requirement, dict)
                        for name in requirement
                    )
                    responses = contract.get("responses", {})
                    status_codes = sorted(str(code) for code in responses)
                    portal_contract_rows.append(
                        (method.upper(), path, ", ".join(schemes) or "nao declarada",
                         ", ".join(status_codes) or "nao declaradas")
                    )

    module_counts: Counter[str] = Counter(str(item["module"]) for item in rules)
    versioned = sum(1 for item in rules if item["versioned"])
    documentation = sum(1 for item in rules if item["documentation"])
    unversioned = len(rules) - versioned - documentation
    method_operations = sum(len(item["methods"].split(", ")) for item in rules)
    v1_paths = {_openapi_path(item["path"]) for item in rules if item["versioned"]}
    v1_operations = {
        (_openapi_path(item["path"]), method)
        for item in rules
        if item["versioned"]
        for method in item["methods"].split(", ")
    }
    covered_v1_paths = v1_paths.intersection(documented_v1_paths)
    covered_v1_operations = v1_operations.intersection(documented_v1_operations)
    missing_v1_paths = sorted(v1_paths - documented_v1_paths)
    missing_v1_operations = sorted(v1_operations - documented_v1_operations)

    output: list[str] = [
        "# Catalogo atual das APIs",
        "",
        f"> Gerado automaticamente em {date.today().isoformat()} por `scripts/auditar_apis.py`.",
        "> Nao edite a tabela manualmente.",
        "",
        "## Resumo",
        "",
        f"- regras sob `/api/`: {len(rules)};",
        f"- operacoes HTTP: {method_operations};",
        f"- regras versionadas: {versioned};",
        f"- regras de documentacao: {documentation};",
        f"- regras sem versao: {unversioned};",
        f"- caminhos documentados no Swagger: {documented_paths};",
        f"- operacoes documentadas no Swagger: {documented_operations};",
        f"- caminhos v1 reais: {len(v1_paths)};",
        f"- operacoes v1 reais: {len(v1_operations)};",
        "- cobertura OpenAPI v1 por caminho: "
        f"{len(covered_v1_paths)}/{len(v1_paths)}; faltantes: {len(missing_v1_paths)};",
        "- cobertura OpenAPI v1 por operacao: "
        f"{len(covered_v1_operations)}/{len(v1_operations)}; "
        f"faltantes: {len(missing_v1_operations)}.",
        "",
        "Este inventario foi gerado pela aplicacao em modo de teste, sem validar",
        "autenticacao, respostas HTTP ou fluxos funcionais em producao.",
        "Autenticacao e respostas abaixo sao declaracoes do OpenAPI, nao resultados de teste.",
        "",
        "## Contratos declarados do ponto do Portal",
        "",
        "| Metodo | Caminho | Seguranca OpenAPI | Respostas HTTP declaradas |",
        "|---|---|---|---|",
        *(f"| `{method}` | `{path}` | {security} | {statuses} |"
          for method, path, security, statuses in portal_contract_rows),
        "",
        "## Modulos",
        "",
        "| Modulo | Regras |",
        "|---|---:|",
    ]
    output.extend(
        f"| `{module}` | {count} |" for module, count in sorted(module_counts.items())
    )
    output.extend(
        [
            "",
            "## Rotas",
            "",
            "| Modulo | Metodos | Caminho | Endpoint Flask | Versao |",
            "|---|---|---|---|---|",
        ]
    )
    for item in rules:
        output.append(
            f"| `{item['module']}` | `{item['methods']}` | `{item['path']}` | "
            f"`{item['endpoint']}` | "
            f"{'v1+' if item['versioned'] else 'documentacao' if item['documentation'] else 'sem versao'} |"
        )
    output.append("")
    return "\n".join(output)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        default=str(ROOT / "docs" / "API_CATALOGO_ATUAL.md"),
        help="Arquivo Markdown de destino.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Nao grava; falha se o catalogo estiver desatualizado ou a v1 incompleta.",
    )
    args = parser.parse_args()
    destination = Path(str(args.output)).resolve()
    generated = generate_inventory()
    if args.check:
        current = (
            destination.read_text(encoding="utf-8") if destination.exists() else ""
        )
        if _normalize_catalog_for_check(current) != _normalize_catalog_for_check(
            generated
        ):
            print(f"Catalogo desatualizado: {destination}")
            return 1
        missing = [
            int(value)
            for value in re.findall(
                r"cobertura OpenAPI v1.*?faltantes: (\d+)", generated
            )
        ]
        if not missing or any(missing):
            print("Cobertura OpenAPI v1 incompleta.")
            return 1
        print(f"Catalogo e cobertura OpenAPI v1 atualizados: {destination}")
        return 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(generated, encoding="utf-8")
    print(destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
