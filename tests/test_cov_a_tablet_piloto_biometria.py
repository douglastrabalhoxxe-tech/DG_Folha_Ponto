"""Cobertura de biometria facial, fotos e migracao para o cadastro principal.

Todos os arquivos sao gravados em tmp_path; nenhum diretorio operacional e
utilizado.
"""

import base64
import os
import sys
import tempfile
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

PNG_1x1 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
    "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _ctx():
    from flask import Flask
    from nucleo.database import init_db, set_db_path_for_testing
    from modelos.funcionarios_model import add_funcionario

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    add_funcionario("Bio Um", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _dirs(tmp_path, monkeypatch):
    import modelos.funcionarios_model as fm
    import servicos.tablet_piloto_service as svc

    base = tmp_path
    monkeypatch.setattr(fm, "BASE_DIR", base)
    monkeypatch.setattr(fm, "FUNCIONARIO_FOTO_DIR", base / "fotos")
    monkeypatch.setattr(svc, "BASE_DIR", base)
    monkeypatch.setattr(svc, "BIOMETRIA_DIR", base / "biometria")
    return base


def _fake_embedding(data):
    return [0.01, 0.02, 0.03]


def test_cadastro_biometria_ciclo_completo(tmp_path, monkeypatch):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    _dirs(tmp_path, monkeypatch)
    monkeypatch.setattr(svc, "validar_foto_cadastro", _fake_embedding)
    data_url = f"data:image/png;base64,{PNG_1x1}"

    with app.app_context():
        with pytest.raises(ValueError, match="autorizado"):
            svc.cadastrar_biometria_facial(1, data_url)

        svc.autorizar_funcionario(1)
        cadastro = svc.cadastrar_biometria_facial(1, data_url, origem="teste")
        assert cadastro["status"] == "ativo"
        assert cadastro["origem_cadastro"] == "teste"
        assert cadastro["foto_url"].endswith("/foto")

        itens = svc.listar_biometrias()
        assert itens and itens[0]["status"] == "ativo"
        assert itens[0]["foto_url"].endswith("/foto")

        referencias = svc.obter_referencias_biometria_funcionario(1)
        assert referencias and referencias[0]["embedding"] == [0.01, 0.02, 0.03]

        caminho = svc.caminho_foto_biometria(1)
        assert caminho is not None and caminho.exists()
        foto = svc.ler_foto_biometria(1)
        assert foto and foto["mimetype"] == "image/png"
        assert base64.b64decode(PNG_1x1) == foto["data"]

        svc.cadastrar_biometria_facial(1, data_url)
        assert len(svc.listar_biometrias()) == 1

        migracao = svc.migrar_fotos_biometricas_para_cadastro_principal()
        assert migracao["ja_existentes"] == 1

        assert svc.excluir_biometria(1) is True
        assert svc.excluir_biometria(999999) is False
        # A linha permanece (status excluido) e uma nova chamada apenas reforca
        # a eliminacao dos campos sensiveis.
        assert svc.excluir_biometria(1) is True
        assert svc.caminho_foto_biometria(1) is None
        assert svc.ler_foto_biometria(1) is None

        itens = svc.listar_biometrias()
        assert itens[0]["status"] == "excluido"
        assert itens[0]["foto_url"] == ""


def test_sincronizar_biometria_com_foto_funcionario(tmp_path, monkeypatch):
    import servicos.tablet_piloto_service as svc

    app = _ctx()
    _dirs(tmp_path, monkeypatch)
    monkeypatch.setattr(svc, "validar_foto_cadastro", _fake_embedding)
    data_url = f"data:image/png;base64,{PNG_1x1}"

    with app.app_context():
        assert svc.sincronizar_biometria_com_foto_funcionario(1) is False

        svc.autorizar_funcionario(1)
        # Autorizacao sem foto de cadastro: no-op.
        assert svc.sincronizar_biometria_com_foto_funcionario(999) is False
        assert svc.sincronizar_biometria_com_foto_funcionario(1) is False

        svc.salvar_foto_funcionario(1, data_url)
        assert svc.sincronizar_biometria_com_foto_funcionario(1) is True
        assert svc.listar_biometrias()[0]["status"] == "ativo"

        # Foto informada diretamente tambem e aceita.
        assert svc.sincronizar_biometria_com_foto_funcionario(1, data_url) is True


def test_migrar_fotos_biometricas_ramos(tmp_path, monkeypatch):
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    app = _ctx()
    base = _dirs(tmp_path, monkeypatch)
    bio_dir = base / "biometria"
    bio_dir.mkdir(parents=True, exist_ok=True)
    data = base64.b64decode(PNG_1x1)
    payload = svc.encrypt_json(
        {"mime": "image/png", "ext": "png", "data_b64": PNG_1x1}
    )
    arquivo = bio_dir / "funcionario_1_abc.png.enc"
    arquivo.write_text(payload, encoding="utf-8")
    relativo = str(arquivo.relative_to(base)).replace("\\", "/")

    with app.app_context():
        from modelos.funcionarios_model import add_funcionario

        fid2 = add_funcionario(
            "Bio Dois", "52998224725", "", "", "Op", 10, "2026-01-01", "Ativo"
        )
        fid3 = add_funcionario(
            "Bio Tres", "16899535009", "", "", "Op", 10, "2026-01-01", "Ativo"
        )
        svc.init_tablet_piloto_db()
        with get_conn() as conn:
            for fid in (1, fid2, fid3):
                conn.execute(
                    "INSERT OR IGNORE INTO tablet_funcionarios "
                    "(funcionario_id_sistema, nome, autorizado_piloto) "
                    "VALUES (?, 'Bio', 1)",
                    (fid,),
                )
            for fid, path in ((1, relativo), (fid2, ""), (fid3, "")):
                conn.execute(
                    """
                    INSERT INTO tablet_biometrias (
                        funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                        foto_cadastro_hash, embedding_criptografado,
                        prova_vida_status, status, atualizado_em
                    ) VALUES (?, 'sface-2021dec-v1', ?, 'h', '', 'desativada',
                              'ativo', '2026-01-01T00:00:00')
                    """,
                    (fid, path),
                )
        resultado = svc.migrar_fotos_biometricas_para_cadastro_principal()
        assert resultado["migradas"] == 1
        assert resultado["sem_arquivo"] == 2

        # Conteudo cifrado valido, porem base64 invalido, vira "sem_arquivo".
        arquivo.write_text(
            svc.encrypt_json({"data_b64": "!!!!", "mime": "image/png"}),
            encoding="utf-8",
        )
        assert svc.ler_foto_biometria(1) is None
        assert svc.obter_referencias_biometria_funcionario(1) == []

        # Caminho fora do diretorio permitido e recusado.
        with get_conn() as conn:
            conn.execute(
                "UPDATE tablet_biometrias SET foto_cadastro_path='../fora.png' "
                "WHERE funcionario_id_sistema=?",
                (1,),
            )
        assert svc.caminho_foto_biometria(1) is None


def test_obter_referencias_usa_foto_quando_sem_embedding(tmp_path, monkeypatch):
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    app = _ctx()
    base = _dirs(tmp_path, monkeypatch)
    bio_dir = base / "biometria"
    bio_dir.mkdir(parents=True, exist_ok=True)
    arquivo = bio_dir / "funcionario_1_foto.png.enc"
    arquivo.write_text(
        svc.encrypt_json(
            {"mime": "image/png", "ext": "png", "data_b64": PNG_1x1}
        ),
        encoding="utf-8",
    )
    relativo = str(arquivo.relative_to(base)).replace("\\", "/")

    with app.app_context():
        svc.init_tablet_piloto_db()
        with get_conn() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO tablet_funcionarios "
                "(funcionario_id_sistema, nome, autorizado_piloto) "
                "VALUES (1, 'Bio', 1)"
            )
            conn.execute(
                """
                INSERT INTO tablet_biometrias (
                    funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                    foto_cadastro_hash, embedding_criptografado,
                    prova_vida_status, status, atualizado_em
                ) VALUES (1, 'sface-2021dec-v1', ?, 'h', '', 'desativada',
                          'ativo', '2026-01-01T00:00:00')
                """,
                (relativo,),
            )
        referencias = svc.obter_referencias_biometria_funcionario(1)
        assert referencias and isinstance(referencias[0]["foto_data"], bytes)


def test_decode_data_url_limites_e_formatos():
    import pytest

    from servicos.tablet_piloto_service import _decode_data_url_image

    with pytest.raises(ValueError):
        _decode_data_url_image("data:image/gif;base64,AAAA")
    with pytest.raises(ValueError):
        _decode_data_url_image("data:image/png;base64,!!!!")
    with pytest.raises(ValueError):
        _decode_data_url_image("data:image/png;base64," + "A" * 3_400_000)

    ext, mime, data = _decode_data_url_image(f"data:image/jpeg;base64,{PNG_1x1}")
    assert (ext, mime) == ("jpg", "image/jpeg")
    assert data


def test_cadastro_biometria_motor_indisponivel(tmp_path, monkeypatch):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    _dirs(tmp_path, monkeypatch)

    def indisponivel(data):
        raise svc.MotorFacialIndisponivel("motor fora do ar")

    monkeypatch.setattr(svc, "validar_foto_cadastro", indisponivel)
    with app.app_context():
        svc.autorizar_funcionario(1)
        with pytest.raises(ValueError, match="motor fora do ar"):
            svc.cadastrar_biometria_facial(
                1, f"data:image/png;base64,{PNG_1x1}"
            )


def test_excluir_biometria_exige_audit_key(monkeypatch):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    monkeypatch.setattr("modelos.auditoria_model.audit_key_configured", lambda: False)
    with app.app_context():
        with pytest.raises(RuntimeError, match="FOLHA_PONTO_AUDIT_KEY"):
            svc.excluir_biometria(1)
