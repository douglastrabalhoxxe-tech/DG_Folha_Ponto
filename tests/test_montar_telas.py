"""As telas servidas precisam ser iguais à soma das partes em ``telas/``."""

from scripts import montar_telas


def test_arquivos_servidos_estao_montados():
    assert montar_telas.main(["--conferir"]) == 0, (
        "Edite a parte em telas/ e rode: python scripts/montar_telas.py"
    )


def test_conferir_avisa_e_montar_corrige(tmp_path):
    for origem, destino in montar_telas.TELAS.items():
        pasta = tmp_path / origem
        pasta.mkdir(parents=True)
        (pasta / "020-fim.txt").write_bytes(b"fim\n")
        (pasta / "010-inicio.txt").write_bytes(b"inicio\n")
        (tmp_path / destino).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / destino).write_bytes(b"antigo\n")

    assert montar_telas.main(["--conferir"], tmp_path) == 1
    assert montar_telas.main([], tmp_path) == 0
    assert montar_telas.main(["--conferir"], tmp_path) == 0
    for destino in montar_telas.TELAS.values():
        assert (tmp_path / destino).read_bytes() == b"inicio\nfim\n"
