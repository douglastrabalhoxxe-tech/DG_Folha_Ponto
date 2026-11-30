import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]   # raiz do projeto
DECL = re.compile(r"(?:function\s+(escHtml\w*)\s*\(|(?:const|let|var)\s+(escHtml\w*)\s*=)")
PERMITIDOS = {"static/js/core/dom-safe.js"}   # após a unificação: só aqui (e shims de 1 linha delegando)


def declaracoes():
    out = {}
    for p in sorted((ROOT / "static/js").rglob("*.js")):
        if "vendor" in p.parts:
            continue
        n = len(DECL.findall(p.read_text(encoding="utf-8", errors="replace")))
        if n:
            out[p.relative_to(ROOT).as_posix()] = n
    return out


def test_escape_html_nao_e_redeclarado():
    extras = {f: n for f, n in declaracoes().items() if f not in PERMITIDOS}
    assert not extras, f"escHtml redeclarado fora de {PERMITIDOS}: {extras}"