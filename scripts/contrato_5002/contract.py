"""Contrato sintético de disponibilidade e prontidão. Sem rede ou dependências."""

import json
from pathlib import Path

EXPECTED = {
    "X-Content-Type-Options": "nosniff",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=(), payment=()",
    "X-Frame-Options": "SAMEORIGIN",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def check(status, mime, payload, headers, *, ready=False):
    errors = [key for key, value in EXPECTED.items() if headers.get(key) != value]
    if status != 200:
        errors.append("HTTP")
    if mime != "application/json":
        errors.append("Content-Type")
    if payload != {"status": "ready" if ready else "ok"}:
        errors.append("JSON")
    return errors


def synthetic():
    good = (200, "application/json", {"status": "ok"})
    cases = [(*good, EXPECTED, [])]
    for key in EXPECTED:
        missing = EXPECTED.copy()
        del missing[key]
        cases.append((*good, missing, [key]))
        cases.append((*good, {**EXPECTED, key: "invalid"}, [key]))
    for index, (value, field) in enumerate(
        [(503, "HTTP"), ("text/html", "Content-Type"), ({"status": "offline"}, "JSON")]
    ):
        args = list(good)
        args[index] = value
        cases.append((*args, EXPECTED, [field]))
    for number, (*args, expected) in enumerate(cases, 1):
        if check(*args) != expected:
            raise AssertionError(f"case {number}")
    readiness = [
        (200, {"status": "ready"}, []),
        (503, {"status": "not_ready"}, ["HTTP", "JSON"]),
        (200, {"status": "ok"}, ["JSON"]),
        (200, {"status": "ready", "extra": 1}, ["JSON"]),
    ]
    for status, payload, expected in readiness:
        if check(status, good[1], payload, EXPECTED, ready=True) != expected:
            raise AssertionError("readiness")
    return {"passed": len(cases) + len(readiness), "failed": 0}


if __name__ == "__main__":
    result = json.dumps(synthetic())
    print(result)
    output = Path("/kaggle/working")
    if output.is_dir():
        (output / "result.json").write_text(result, encoding="utf-8")
