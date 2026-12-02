"""Detecta assertions fracas em tests/ (T-01 e T-02). Somente leitura.

Uso:
    python tools/audit_weak_asserts.py                 # lista tudo
    python tools/audit_weak_asserts.py --json out.json # salva
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

BOOLS = {True, False}


def _is_status_code_attr(node: ast.AST) -> bool:
    return isinstance(node, ast.Attribute) and node.attr in {"status_code", "status"}


def _const_values(node: ast.AST):
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        vals = []
        for elt in node.elts:
            if not isinstance(elt, ast.Constant):
                return None
            vals.append(elt.value)
        return vals
    return None


def scan_file(path: Path) -> list[dict]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError as exc:  # arquivo quebrado não deve derrubar a varredura
        return [{"kind": "syntax_error", "line": exc.lineno or 0, "detail": str(exc)}]

    # mapeia cada linha -> função de teste que a contém
    enclosing: dict[int, str] = {}
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for ln in range(fn.lineno, (fn.end_lineno or fn.lineno) + 1):
                enclosing[ln] = fn.name

    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert) or not isinstance(node.test, ast.Compare):
            continue
        cmp_ = node.test
        if len(cmp_.ops) != 1 or len(cmp_.comparators) != 1:
            continue
        op, right = cmp_.ops[0], cmp_.comparators[0]
        left = cmp_.left

        # T-01: assert x.status_code != 500   /   not in (500,)
        if _is_status_code_attr(left):
            if isinstance(op, ast.NotEq) and isinstance(right, ast.Constant) and right.value == 500:
                found.append({"kind": "status_ne_500", "line": node.lineno,
                              "test": enclosing.get(node.lineno, "?")})
            elif isinstance(op, ast.NotIn):
                vals = _const_values(right)
                if vals == [500]:
                    found.append({"kind": "status_ne_500", "line": node.lineno,
                                  "test": enclosing.get(node.lineno, "?")})

        # T-02: assert f() in (True, False)  (também lista/conjunto)
        if isinstance(op, ast.In):
            vals = _const_values(right)
            if vals is not None and set(vals) == BOOLS and len(vals) == 2:
                found.append({"kind": "bool_tautology", "line": node.lineno,
                              "test": enclosing.get(node.lineno, "?")})
    return found


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="tests")
    ap.add_argument("--json")
    args = ap.parse_args()

    report: dict[str, list[dict]] = {}
    for path in sorted(Path(args.root).rglob("test_*.py")):
        hits = scan_file(path)
        if hits:
            report[path.as_posix()] = hits

    totals = {"status_ne_500": 0, "bool_tautology": 0}
    for hits in report.values():
        for h in hits:
            if h["kind"] in totals:
                totals[h["kind"]] += 1
    print(f"status != 500 : {totals['status_ne_500']}  em {sum(any(h['kind']=='status_ne_500' for h in v) for v in report.values())} arquivos")
    print(f"tautologias   : {totals['bool_tautology']}  em {sum(any(h['kind']=='bool_tautology' for h in v) for v in report.values())} arquivos")
    if args.json:
        root = Path(args.root)
        by_file = {}
        for fname, hits in report.items():
            counts = {k: sum(1 for h in hits if h["kind"] == k) for k in totals}
            if any(counts.values()):
                by_file[Path(fname).relative_to(root).as_posix()] = counts
        Path(args.json).write_text(
            json.dumps({"totals": totals, "by_file": by_file, "files": report}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())