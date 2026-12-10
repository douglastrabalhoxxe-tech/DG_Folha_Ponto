"""Célula de GPS da tabela de batidas: texto longo colapsado em "Detalhes".

Visível direto fica só Abrir mapa + precisão + Obra/local; a justificativa
longa (validade/captura/origem do GPS) vai para um <details> expansível.
"""

JS = "/static/js/pages/tablet_piloto_admin__context1.js"
CSS = "/static/css/pages/tablet_piloto_admin.css"


def test_js_justificativa_colapsada_em_detalhes(app):
    client = app.test_client()
    resp = client.get(JS)
    assert resp.status_code == 200
    js = resp.get_data(as_text=True)
    assert "piloto-gps-detalhes" in js
    assert "Detalhes da localização" in js
    assert "<details" in js and "<summary>" in js
    # a precisao e a obra/local continuam visiveis fora do details
    assert "Precisão ±" in js
    assert "Obra/local:" in js


def test_css_classe_detalhes_existe(app):
    client = app.test_client()
    resp = client.get(CSS)
    assert resp.status_code == 200
    css = resp.get_data(as_text=True)
    assert ".piloto-gps-detalhes summary" in css
    assert "cursor: pointer" in css
