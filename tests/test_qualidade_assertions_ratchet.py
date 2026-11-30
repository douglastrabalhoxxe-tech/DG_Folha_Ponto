"""Catraca de qualidade: o número de assertions fracas só pode DIMINUIR.

- Gere/atualize o baseline com:  python tools/audit_weak_asserts.py --json tests/_weak_asserts_baseline.json
- Ao converter testes, rode de novo o comando acima e commite o baseline menor.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "tools"))
from audit_weak_asserts import scan_file  # noqa: E402

BASELINE = ROOT / "_weak_asserts_baseline.json"
KINDS = ("status_ne_500", "bool_tautology")


def _current() -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for path in sorted(ROOT.rglob("test_*.py")):
        if path.name == Path(__file__).name:
            continue
        counts = {k: 0 for k in KINDS}
        for hit in scan_file(path):
            if hit["kind"] in counts:
                counts[hit["kind"]] += 1
        if any(counts.values()):
            out[path.relative_to(ROOT).as_posix()] = counts
    return out


def test_assertions_fracas_nao_aumentam():
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))["by_file"] if BASELINE.exists() else {}
    current = _current()
    regress = []
    for file, counts in current.items():
        for kind, n in counts.items():
            allowed = baseline.get(file, {}).get(kind, 0)
            if n > allowed:
                regress.append(f"{file}: {kind} {allowed} -> {n}")
    assert not regress, "Novas assertions fracas (use código esperado + asserção de efeito):\n" + "\n".join(regress)