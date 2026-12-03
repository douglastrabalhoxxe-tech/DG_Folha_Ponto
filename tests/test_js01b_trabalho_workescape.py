"""JS-01b (Lote E): `trabalho.js` nunca devolve valor sem escape.

A versao antiga caia para `String(...)` cru quando `escHtml` nao tinha
carregado. Agora `workEscape` sempre escapa `& < > " '`, usando o `escHtml`
canonico, depois `FolhaDomSafe.htmlEscape`, e por fim um fallback minimo
identico. Executa a funcao real em Node (sem jsdom), com `document` stub.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRABALHO = ROOT / "static/js/pages/trabalho.js"

PAYLOAD = '" autofocus onfocus="alert(1)" x="'


def _node_eval_workescape(arg_json: str, prelude: str = "") -> str:
    script = (
        "const fs=require('fs');const vm=require('vm');"
        f"const code=fs.readFileSync({json.dumps(str(TRABALHO))},'utf8');"
        "const sandbox={document:{addEventListener(){},getElementById(){return null},"
        "querySelectorAll(){return [];}},fetch:async()=>({}),"
        "appReadJson:async()=>({}),showToast(){},bootstrap:{Modal:{getOrCreateInstance(){return{show(){}}}}}};"
        + prelude
        + "vm.createContext(sandbox);vm.runInContext(code,sandbox);"
        "if(typeof sandbox.workEscape!=='function'){throw new Error('workEscape ausente');}"
        f"process.stdout.write(JSON.stringify(sandbox.workEscape({arg_json})));"
    )
    resultado = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True
    )
    return json.loads(resultado.stdout)


def test_workescape_escapa_aspas_mesmo_sem_eschtml_global():
    saida = _node_eval_workescape(json.dumps(PAYLOAD))
    assert '"' not in saida
    assert "'" not in saida
    assert "&quot;" in saida
    assert "&lt;" in saida or "<" not in saida


def test_workescape_fallback_nao_devolve_cru_sem_eschtml_nem_folhadomsafe():
    # Sem `escHtml` e sem `FolhaDomSafe` no sandbox: fallback minimo escapa.
    saida = _node_eval_workescape(json.dumps("<img src=x onerror=alert(1)>\"'&"))
    assert saida == "&lt;img src=x onerror=alert(1)&gt;&quot;&#39;&amp;"


def test_workescape_usa_eschtml_canonico_quando_disponivel():
    # `escHtml` global presente: delega a ele e nunca retorna o cru.
    prelude = (
        "sandbox.escHtml=function(v){return 'X['+String(v)+']X';};"
    )
    saida = _node_eval_workescape(json.dumps(PAYLOAD), prelude=prelude)
    assert saida == "X[" + PAYLOAD + "]X"


def test_workescape_null_undefined_viram_string_vazia():
    assert _node_eval_workescape("null") == ""
    assert _node_eval_workescape("undefined") == ""


def test_workescape_nao_redeclara_eschtml():
    fonte = TRABALHO.read_text(encoding="utf-8")
    assert "function escHtml(" not in fonte
    assert "const escHtml" not in fonte
    assert "var escHtml" not in fonte
    assert "let escHtml" not in fonte
