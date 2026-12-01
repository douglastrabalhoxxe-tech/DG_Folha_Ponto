"""E8 — contratos das correções medidas pelo axe-core em 20 telas."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_axe_core_fica_pinned_e_o_layout_atualiza_o_contador_no_nome():
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert package["devDependencies"]["axe-core"] == "4.14.1"
    layout = (ROOT / "templates" / "layout.html").read_text(encoding="utf-8")
    assert 'aria-label="Abrir notificações, 0 não lidas"' in layout
    assert 'id="notif-badge"' in layout and 'aria-hidden="true"' in layout
    script = (ROOT / "static" / "js" / "pages" / "layout__main.js").read_text(encoding="utf-8")
    assert "button.setAttribute('aria-label', `Abrir notificações, ${notifs.length} não lidas`)" in script


def test_conteudo_visivel_nao_e_substituído_por_rotulo_resumido():
    dashboard = (ROOT / "static" / "js" / "pages" / "dashboard.js").read_text(encoding="utf-8")
    bloco = dashboard.split("function climaKpiLink", 1)[1].split("function renderDashClimaMes", 1)[0]
    assert "aria-label=" not in bloco
    assert '<span class="lbl">' in bloco and '<span class="val">' in bloco

    drilldown = (ROOT / "static" / "js" / "pages" / "analytics_drilldown.js").read_text(encoding="utf-8")
    assert "card.setAttribute('aria-label'" not in drilldown
    assert "card.setAttribute('role', 'link')" in drilldown
    assert "card.setAttribute('tabindex', '0')" in drilldown


def test_controles_somente_icone_tem_nome_contextual():
    funcionarios = (ROOT / "static" / "js" / "pages" / "funcionarios.js").read_text(encoding="utf-8")
    assert 'aria-label="Editar funcionário ${escHtml(f.nome)}"' in funcionarios
    fechamento = (ROOT / "static" / "js" / "pages" / "fechamento_guiado__context1.js").read_text(encoding="utf-8")
    assert 'aria-label="Abrir etapa ${escHtml(etapa.titulo)}"' in fechamento
    configuracoes = (ROOT / "templates" / "configuracoes.html").read_text(encoding="utf-8")
    assert 'id="btn-buscar-cnpj" aria-label="Buscar CNPJ"' in configuracoes
    assert 'id="btn-buscar-cep" aria-label="Buscar CEP"' in configuracoes


def test_tokens_de_contraste_e_botoes_outline_permanecem_no_tema():
    style = (ROOT / "static" / "style.css").read_text(encoding="utf-8")
    assert "--success:         #146c2e;" in style
    assert "--warning:         #6b4f00;" in style
    for name in ("primary", "success", "danger"):
        assert f".btn-outline-{name}" in style
    dashboard = (ROOT / "static" / "css" / "pages" / "dashboard.css").read_text(encoding="utf-8")
    assert ".dash-clima-kpi.is-ok .val { color: var(--success); }" in dashboard
    assert ".dash-clima-kpi.is-warn .val { color: var(--warning); }" in dashboard
    assert ".dash-clima-kpi.is-danger .val { color: var(--danger); }" in dashboard
