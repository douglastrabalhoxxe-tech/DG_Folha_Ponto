"""Lote E1 — JS-12 (superfície de bypass) e JS-02 (foco em overlays).

JS-05 / JS-06 / JS-08 foram **medidos** no Chromium real contra `/tablet/ponto`
com banco sintético: 4 timers, 54 listeners e 1 observer, **estáveis** em 5
ciclos offline↔online e após reload. Não há reexecução de init na mesma página,
portanto não há vazamento a corrigir (o app é multi-página). Ver
`docs/EVIDENCIAS_E1_2026-12-01.md`.

JS-07 também foi medido: `console.log/debug/info/trace` = 0 em `static/js`.
"""

from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
JS = RAIZ / "static" / "js"


def _js_files() -> list[Path]:
    return sorted(
        arquivo
        for arquivo in JS.rglob("*.js")
        if "vendor" not in arquivo.parts
    )


# --- JS-12: nenhum fetch cru exposto ----------------------------------------


def test_nenhum_arquivo_expoe_native_fetch():
    achados: list[str] = []
    for arquivo in _js_files():
        texto = arquivo.read_text(encoding="utf-8", errors="replace")
        for numero, linha in enumerate(texto.splitlines(), start=1):
            # `__nativeFetch` só pode aparecer em comentário; nunca como atribuição.
            if "__nativeFetch" not in linha:
                continue
            sem_comentario = linha.split("//", 1)[0]
            if "__nativeFetch" in sem_comentario:
                achados.append(f"{arquivo.relative_to(RAIZ).as_posix()}:{numero}")
    assert achados == [], f"__nativeFetch exposto em: {achados}"


def test_app_core_mantem_native_fetch_apenas_local():
    texto = (JS / "app-core.js").read_text(encoding="utf-8")
    assert "const nativeFetch = window.fetch.bind(window);" in texto
    # O binding local continua sendo a base do robustFetch.
    assert "nativeFetch(resource" in texto
    # E continua sem expor nada equivalente em window.
    assert "window.nativeFetch" not in texto
    assert "window.__nativeFetch =" not in texto


# --- JS-02: foco devolvido só quando o elemento ainda está no DOM -----------


def test_overlays_guardam_o_foco_com_document_contains():
    texto = (JS / "app-core.js").read_text(encoding="utf-8")
    ocorrencias = texto.count(
        "if (previousFocus && document.contains(previousFocus) && previousFocus.focus)"
    )
    assert ocorrencias == 2, (
        "showConfirm e showPrompt devem guardar a devolução de foco com "
        f"document.contains; encontrado {ocorrencias}"
    )
    # Nenhum retorno de foco sem a guarda.
    assert "previousFocus && previousFocus.focus" not in texto


def test_show_confirm_e_show_prompt_existem():
    texto = (JS / "app-core.js").read_text(encoding="utf-8")
    assert "window.showConfirm = function showConfirm" in texto
    assert "window.showPrompt = function showPrompt" in texto


# --- JS-07: nada de console.log com payload ---------------------------------


def test_nenhum_console_log_em_static_js():
    padrao = re.compile(r"console\.(log|debug|info|trace)\s*\(")
    achados: list[str] = []
    for arquivo in _js_files():
        for numero, linha in enumerate(
            arquivo.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
        ):
            if padrao.search(linha):
                achados.append(f"{arquivo.relative_to(RAIZ).as_posix()}:{numero}")
    assert achados == [], f"console.log/debug/info/trace em: {achados}"


def test_console_warn_e_error_continuam_permitidos():
    """A regra é contra log com payload; warn/error seguem legítimos."""
    total = 0
    for arquivo in _js_files():
        texto = arquivo.read_text(encoding="utf-8", errors="replace")
        total += len(re.findall(r"console\.(warn|error)\s*\(", texto))
    assert total > 0, "esperado pelo menos um console.warn/error no frontend"
