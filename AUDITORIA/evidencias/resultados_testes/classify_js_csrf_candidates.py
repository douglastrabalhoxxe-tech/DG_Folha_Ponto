"""Classifica os 29 candidatos 'sem CSRF' da Fase 4: são fetch() (protegidos pelo patch
global de window.fetch) ou nativeFetch/XHR/guardados? Imprimi contexto real."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REPORT = ROOT / "AUDITORIA" / "evidencias" / "resultados_testes" / "js_csrf_verificacao.json"
data = json.loads(REPORT.read_text(encoding="utf-8"))

# Endpoints de dispositivo/credencial usam token próprio (não CSRF de sessão web).
DEVICE_HINTS = re.compile(
    r"Authorization|X-Device|x-device|credencial|credential|device[-_]token|Bearer|api[-_]key",
    re.IGNORECASE,
)

summary = {}
for entry in data["unprotected_detail"]:
    path = ROOT / entry["file"]
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    idx = entry["line"] - 1
    ctx_start = max(0, idx - 10)
    ctx = "\n".join(lines[ctx_start: idx + 3])
    uses_native = "nativeFetch" in ctx
    uses_xhr = "XMLHttpRequest" in ctx
    has_auth = bool(DEVICE_HINTS.search(ctx))
    fetch_kind = "xhr" if uses_xhr else ("nativeFetch" if uses_native else "fetch")
    key = f"{entry['file']}|{fetch_kind}|{'auth-own' if has_auth else 'no-auth-own'}"
    summary.setdefault(key, []).append(entry["line"])

print("=== CLASSIFICACAO DOS 29 CANDIDATOS ===")
for key in sorted(summary):
    file, kind, auth = key.split("|")
    lines_list = summary[key]
    print(f"{file}\n  chamada={kind} auth_proprio={auth} n={len(lines_list)} linhas={lines_list}")

print()
print("=== CONTEXTO DETALHADO (5 amostras) ===")
for entry in data["unprotected_detail"][:5]:
    path = ROOT / entry["file"]
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    idx = entry["line"] - 1
    print(f"--- {entry['file']}:{entry['line']} ({entry['method']}) ---")
    for n in range(max(0, idx - 8), min(len(lines), idx + 3)):
        print(f"  {n + 1}: {lines[n].rstrip()}")
    print()
