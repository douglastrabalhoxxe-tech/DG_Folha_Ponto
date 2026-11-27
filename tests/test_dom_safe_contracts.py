"""Guarda estática do helper central de DOM seguro (unidade 11, §4.15)."""

from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PAGINAS = ["auditoria", "usuarios", "batidas"]


def test_helper_sem_dependencia_externa():
    js = (RAIZ / "static/js/core/dom-safe.js").read_text(encoding="utf-8")
    for simbolo in ("FolhaDomSafe", "htmlEscape", "safeHtml", "setText", "trust"):
        assert simbolo in js
    for proibido in ("http://", "https://", "cdn", "import ", "fetch("):
        assert proibido not in js


def test_paginas_adotam_helper_e_preservam_despacho():
    acoes = {
        "carregarLogs",
        "revogarSessao",
        "abrirModalUsuarioPorId",
        "abrirModalPermissoes",
        "excluirUsuarioPorId",
    }
    vistas = set()
    for nome in PAGINAS:
        js = (RAIZ / f"static/js/pages/{nome}.js").read_text(encoding="utf-8")
        assert "FolhaDomSafe" in js and "safeHtml`" in js and "trust(" in js
        vistas.update(nome_acao for nome_acao in acoes if nome_acao in js)
    assert {"carregarLogs"} <= vistas


def test_base_carrega_helper_canonical():
    base = (RAIZ / "templates/base.html").read_text(encoding="utf-8")
    assert "js/core/dom-safe.js" in base
