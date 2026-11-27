"""A9 — meu_ponto_mobile.html sem |safe e com 'h' escapado."""

from __future__ import annotations

import re
from pathlib import Path

from jinja2 import Environment

_TEMPLATE = (
    Path(__file__).resolve().parents[1] / "templates" / "meu_ponto_mobile.html"
)
_MACRO_RE = re.compile(
    r"\{%\s*macro\s+total_formatado\b.*?\{%-?\s*endmacro\s*%\}", re.S
)


def _fonte() -> str:
    return _TEMPLATE.read_text(encoding="utf-8")


def _render_macro(valor: str | None) -> str:
    match = _MACRO_RE.search(_fonte())
    assert match, "macro total_formatado ausente"
    ambiente = Environment(autoescape=True)
    template = ambiente.from_string(
        match.group(0) + "\n{{ total_formatado(valor) }}"
    )
    return template.render(valor=valor)


def test_template_nao_usa_safe():
    fonte = _fonte()
    assert "|safe" not in fonte
    assert "replace(':', 'h<br>')" not in fonte
    assert fonte.count("total_formatado(dia.total)") == 2


def test_macro_formata_horas_com_h_e_quebra():
    assert _render_macro("08:30").strip() == "08h<br>30"


def test_macro_escapa_payload_html():
    saida = _render_macro("08:30<script>alert(1)</script>")
    assert "<script>" not in saida
    assert "&lt;script&gt;" in saida
    assert "08h<br>30" in saida


def test_macro_sem_dois_pontos_e_none():
    assert _render_macro("8").strip() == "8"
    assert _render_macro(None).strip() == ""
