"""O ícone aprovado do aplicativo não pode mudar quando o logo da empresa muda."""

import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

import servicos.branding_service as bs

RAIZ = Path(__file__).resolve().parent.parent


def _logo(root, nome, cor):
    destino = root / "static" / "logo" / nome
    destino.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (40, 40), cor).save(destino)
    return f"/static/logo/{nome}"


def _conteudo(pasta):
    return {p.name: p.read_bytes() for p in pasta.iterdir()}


@pytest.fixture
def app_root(tmp_path, monkeypatch):
    """Cópia dos ícones publicados no repositório, como na instalação real."""
    monkeypatch.delenv("FOLHA_PONTO_BRANDING_DIR", raising=False)
    root = tmp_path / "root"
    shutil.copytree(RAIZ / "static" / "branding", root / "static" / "branding")
    return root


def test_trocar_logo_preserva_icone_aprovado(app_root):
    pasta = app_root / "static" / "branding"
    antes = _conteudo(pasta)
    assert set(bs.ICON_FILENAMES) <= set(antes)

    logos = [
        _logo(app_root, "a.png", (200, 30, 30, 255)),
        _logo(app_root, "b.png", (30, 30, 200, 255)),
        "",
    ]
    for logo in logos:
        icones = bs.ensure_branding_icons(app_root, logo)
        assert icones == {nome: pasta / nome for nome in bs.ICON_FILENAMES}
        assert _conteudo(pasta) == antes


def test_icone_aprovado_que_sumiu_e_refeito_sem_tocar_nos_outros(app_root):
    pasta = app_root / "static" / "branding"
    antes = _conteudo(pasta)
    (pasta / "icon-192.png").unlink()

    bs.ensure_branding_icons(app_root, _logo(app_root, "a.png", (200, 30, 30, 255)))

    depois = _conteudo(pasta)
    with Image.open(pasta / "icon-192.png") as refeito:
        assert refeito.size == (192, 192)
    antes.pop("icon-192.png")
    depois.pop("icon-192.png")
    assert depois == antes


def test_icone_sem_aprovacao_continua_seguindo_o_logo(app_root):
    pasta = app_root / "static" / "branding"
    manifesto = pasta / "manifest.json"
    dados = json.loads(manifesto.read_text(encoding="utf-8"))
    del dados["approved"]
    manifesto.write_text(json.dumps(dados), encoding="utf-8")
    antes = _conteudo(pasta)

    bs.ensure_branding_icons(app_root, _logo(app_root, "a.png", (200, 30, 30, 255)))

    depois = _conteudo(pasta)
    assert all(depois[nome] != antes[nome] for nome in bs.ICON_FILENAMES)
