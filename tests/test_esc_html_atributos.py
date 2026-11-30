"""N-01/JS-01: escHtml precisa escapar aspas (uso em atributos HTML).

A variante `textContent -> innerHTML` nao escapa aspas e, portanto, era
insegura quando o valor ia para dentro de um atributo (`title="${...}"`).
Estes testes executam a implementacao canonica em Node e verificam o
resultado para o payload usado no relatorio de auditoria.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOM_SAFE = ROOT / "static/js/core/dom-safe.js"
APP_CORE = ROOT / "static/js/app-core.js"
LAYOUT_MAIN = ROOT / "static/js/pages/layout__main.js"

PAYLOAD = '" autofocus onfocus="alert(1)" x="'


def _node(script: str) -> str:
    resultado = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True
    )
    return resultado.stdout


def _esc_html_canonico(payload: str) -> str:
    script = (
        "const fs=require('fs');const vm=require('vm');"
        f"const code=fs.readFileSync({json.dumps(str(DOM_SAFE))},'utf8');"
        "const sandbox={};vm.createContext(sandbox);vm.runInContext(code,sandbox);"
        "if(typeof sandbox.escHtml!=='function'){throw new Error('escHtml global ausente');}"
        f"process.stdout.write(JSON.stringify(sandbox.escHtml({json.dumps(payload)})));"
    )
    return json.loads(_node(script))


def test_esc_html_canonico_neutraliza_injetacao_de_atributo():
    """O payload do relatorio nao pode mais fechar o atributo e criar outros."""
    saida = _esc_html_canonico(PAYLOAD)
    assert '"' not in saida, saida
    assert "'" not in saida, saida
    assert "&quot;" in saida
    assert "onfocus" in saida  # o texto permanece, mas inerte (escapado)
    # E os demais caracteres perigosos continuam escapados
    assert _esc_html_canonico("<img src=x onerror=alert(1)>") == (
        "&lt;img src=x onerror=alert(1)&gt;"
    )
    assert _esc_html_canonico("a & b") == "a &amp; b"
    assert _esc_html_canonico(None) == ""


def test_escape_text_do_app_core_tambem_escapa_aspas():
    fonte = APP_CORE.read_text(encoding="utf-8")
    corpo = re.search(
        r"function escapeText\(value\) \{(?P<body>.*?)\n    \}", fonte, re.DOTALL
    )
    assert corpo, "escapeText nao encontrado em app-core.js"
    # Ignora comentarios: a verificacao e' sobre o codigo executavel.
    codigo = re.sub(r"//[^\n]*", "", corpo.group("body"))
    assert "innerHTML" not in codigo, (
        "escapeText voltou a usar textContent -> innerHTML (inseguro em atributo)"
    )
    assert '&quot;' in codigo
    assert '&#39;' in codigo


def test_canonico_nao_usa_variante_insegura_e_layout_nao_redeclara():
    dom = DOM_SAFE.read_text(encoding="utf-8")
    funcao = re.search(
        r"function htmlEscape\(value\) \{(?P<body>.*?)\n    \}", dom, re.DOTALL
    )
    assert funcao, "htmlEscape nao encontrado em dom-safe.js"
    assert "innerHTML" not in re.sub(r"//[^\n]*", "", funcao.group("body"))
    assert "global.escHtml = htmlEscape;" in dom, (
        "a global canonica escHtml precisa existir para as paginas legadas"
    )
    layout = LAYOUT_MAIN.read_text(encoding="utf-8")
    assert "function escHtml(" not in layout, (
        "layout__main.js voltou a redeclarar escHtml"
    )


@pytest.mark.parametrize("valor,esperado", [
    ('title="x" onclick="alert(1)"', None),
    ("normal", "normal"),
])
def test_esc_html_saida_e_inerte_como_texto(valor, esperado):
    saida = _esc_html_canonico(valor)
    if esperado is not None:
        assert saida == esperado
    else:
        assert '"' not in saida and "'" not in saida
        assert "<" not in saida and ">" not in saida
