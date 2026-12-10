"""Tabela "Batidas de hoje" (tablet_piloto_admin): responsiva, sem barra de
rolagem horizontal grande — a tabela ocupa 100% da largura da tela e as
colunas longas quebram linha em vez de forcar min-width fixo."""


def test_css_batidas_fluido_sem_min_width_fixo(app):
    client = app.test_client()
    resp = client.get("/static/css/pages/tablet_piloto_admin.css")
    assert resp.status_code == 200
    css = resp.get_data(as_text=True)
    # min-width fixo de 1080px removido: a tabela encolhe com a tela
    assert "min-width: 1080px" not in css
    assert "min-width: 0;" in css
    # colunas longas quebram linha em vez de nowrap geral
    assert "overflow-wrap: anywhere" in css
    # limite de largura do GPS no data-label realmente usado pelo JS ("GPS")
    assert 'td[data-label="GPS"]' in css
    assert "max-width: 320px" in css
    # modo card continua abaixo de 1100px como rede de seguranca
    assert "@media (max-width: 1100px)" in css
