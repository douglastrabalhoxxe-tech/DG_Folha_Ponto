"""E5 — JS-09: a listagem de auditoria valida HTTP antes de ler o corpo."""

from pathlib import Path


def test_auditoria_usa_app_read_json_para_validar_http():
    source = (
        Path(__file__).resolve().parents[1] / "static" / "js" / "pages" / "auditoria.js"
    ).read_text(encoding="utf-8")
    assert "const payload = await appReadJson(r);" in source
    assert "const payload = await r.json();" not in source
    # O catch existente apresenta a mensagem HTTP normalizada pelo helper.
    assert "showToast('Erro ao carregar logs: ' + e.message, 'error');" in source
