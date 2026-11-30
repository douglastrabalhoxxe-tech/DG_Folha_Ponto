"""Verificação estática da Fase 4 (JavaScript): cobertura de CSRF em fetchs de escrita.

Somente leitura de static/js/**. Nenhum acesso a rede, dados ou serviços.
"""

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
JS_DIR = ROOT / "static" / "js"

WRITE_METHODS = {"POST", "PUT", "DELETE", "PATCH"}
METHOD_RE = re.compile(r"method\s*:\s*['\"](POST|PUT|DELETE|PATCH)['\"]", re.IGNORECASE)
CSRF_RE = re.compile(r"X-CSRFToken|csrfToken|csrf_token", re.IGNORECASE)
ROBUST_RE = re.compile(r"robustFetch|window\.fetch\s*=|__dgFetch|fetchWith")


def analyze(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    findings = []
    for match in METHOD_RE.finditer(text):
        method = match.group(1).upper()
        line_no = text.count("\n", 0, match.start()) + 1
        # janela: 12 linhas antes e 12 depois do method decl
        start = max(0, line_no - 13)
        end = min(len(lines), line_no + 12)
        window = "\n".join(lines[start:end])
        has_csrf = bool(CSRF_RE.search(window))
        has_robust = bool(ROBUST_RE.search(window))
        findings.append(
            {
                "file": str(path.relative_to(ROOT)).replace("\\", "/"),
                "line": line_no,
                "method": method,
                "has_csrf_header_nearby": has_csrf,
                "uses_robust_fetch_nearby": has_robust,
                "snippet": lines[line_no - 1].strip()[:120],
            }
        )
    return {"file": str(path.relative_to(ROOT)).replace("\\", "/"), "entries": findings}


def main() -> None:
    results = []
    for path in sorted(JS_DIR.rglob("*.js")):
        if "vendor" in path.parts:
            continue
        results.append(analyze(path))

    all_entries = [e for r in results for e in r["entries"]]
    total = len(all_entries)
    protected = [
        e for e in all_entries if e["has_csrf_header_nearby"] or e["uses_robust_fetch_nearby"]
    ]
    unprotected = [e for e in all_entries if e not in protected]

    report = {
        "scope": "static/js/** (exclui vendor/)",
        "total_write_method_declarations": total,
        "protected_by_csrf_header_or_robust_fetch": len(protected),
        "unprotected_candidates": len(unprotected),
        "unprotected_detail": unprotected,
        "per_file": [
            {
                "file": r["file"],
                "write_methods": len(r["entries"]),
                "unprotected": len([e for e in r["entries"] if e not in protected]),
            }
            for r in results
            if r["entries"]
        ],
    }
    out = ROOT / "AUDITORIA" / "evidencias" / "resultados_testes" / "js_csrf_verificacao.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"TOTAL_METODOS_ESCRITA={total}")
    print(f"PROTEGIDOS={len(protected)}")
    print(f"NAO_PROTEGIDOS_CANDIDATOS={len(unprotected)}")
    print("--- por arquivo (nao protegidos) ---")
    for r in report["per_file"]:
        if r["unprotected"]:
            print(f"  {r['file']}: {r['unprotected']}/{r['write_methods']}")
    print("--- detalhe primeiros 25 nao protegidos ---")
    for e in unprotected[:25]:
        print(f"  {e['file']}:{e['line']} {e['method']} :: {e['snippet']}")
    print(f"ARTEFATO={out}")


if __name__ == "__main__":
    main()
