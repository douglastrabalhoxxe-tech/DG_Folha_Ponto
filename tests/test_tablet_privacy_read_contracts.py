"""Eliminação/leitura sintética e consultas sem alterações no ponto oficial."""

import base64
import io
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from PIL import Image

from modelos.auditoria_model import verify_audit_chain
from nucleo.database import init_db, set_db_path_for_testing
from nucleo.field_crypto import encrypt_json
from servicos import tablet_piloto_service as tablet
from tests._partes import trocar_nas_partes
from tests.test_tablet_sensitive_protection_contracts import legacy_db as legacy_db
from tests.test_tablet_sensitive_protection_contracts import official, rows
from tests.test_tablet_sensitive_protection_contracts import protection_seed as protection_seed


def image_bytes(fmt="PNG"):
    with io.BytesIO() as stream:
        Image.new("RGB", (2, 2), color=(10, 20, 30)).save(stream, format=fmt)
        return stream.getvalue()


@pytest.fixture
def active_db(legacy_db):
    set_db_path_for_testing(str(legacy_db.path))
    init_db()
    return legacy_db


@contextmanager
def biometrics(active_db, tmp_path, monkeypatch, *, separate=False, photo="present"):
    path = active_db.path
    if separate:
        path = tmp_path / "separate-tablet.db"
        with closing(sqlite3.connect(path)) as dst:
            active_db.conn.backup(dst)
        monkeypatch.setenv("FOLHA_PONTO_TABLET_DB", str(path))
    bio = tmp_path / "synthetic-biometrics"
    bio.mkdir()
    trocar_nas_partes(monkeypatch, tablet, "BIOMETRIA_DIR", bio)
    photo_path = (tmp_path / "outside.png") if photo == "outside" else bio / "synthetic.png"
    content = image_bytes()
    if photo in ("present", "outside"):
        photo_path.write_bytes(content)
    stored_path = "" if photo == "empty" else str(photo_path)
    with closing(sqlite3.connect(path)) as conn:
        conn.row_factory = sqlite3.Row
        for fid in (1, 2):
            conn.execute("INSERT INTO tablet_biometrias(funcionario_id_sistema,foto_cadastro_path,"
                         "foto_cadastro_hash,embedding_criptografado,prova_vida_status,prova_vida_motivo,prova_vida_acao,"
                         "prova_vida_confianca,prova_vida_movimento) VALUES(?,?,?,?,?,?,?,?,?)",
                         (fid, stored_path if fid == 1 else "", "synthetic-photo-hash", encrypt_json({"valores": [0.0, 1.0]}),
                          "aprovada", "synthetic-reason", "synthetic-action", 0.99, 0.8))
        conn.commit()
        yield SimpleNamespace(conn=conn, path=path, photo=photo_path, content=content, directory=bio)


@pytest.mark.parametrize("separate", [False, True])
@pytest.mark.parametrize("photo", ["present", "missing", "empty"])
def test_exclusao_scrub_auditoria_e_arquivo_apenas_do_titular(active_db, tmp_path, monkeypatch, separate, photo):
    with biometrics(active_db, tmp_path, monkeypatch, separate=separate, photo=photo) as case:
        before = rows(case.conn, "tablet_biometrias")
        original_official = official(active_db.conn)
        assert tablet.excluir_biometria(1) is True
        after = rows(case.conn, "tablet_biometrias")
        assert after[1] == before[1]
        target = after[0]
        assert target["status"] == "excluido" and target["prova_vida_status"] == "eliminada"
        assert all(target[field] == "" for field in ("foto_cadastro_path", "foto_cadastro_hash", "embedding_criptografado",
                                                     "prova_vida_motivo", "prova_vida_acao"))
        assert target["prova_vida_confianca"] is None and target["prova_vida_movimento"] is None
        assert target["excluido_em"] and target["atualizado_em"]
        assert not case.photo.exists() and list(case.directory.glob(".*.delete-*")) == []
        with closing(sqlite3.connect(active_db.path)) as conn:
            conn.row_factory = sqlite3.Row
            audit = dict(conn.execute("SELECT * FROM auditoria_log WHERE acao='DELETE_BIOMETRIC_DATA'").fetchone())
            assert audit["tabela"] == "tablet_biometrias" and str(audit["registro_id"]) == str(before[0]["id"])
            after_official = official(conn)
        assert len(after_official["auditoria_log"]) == len(original_official["auditoria_log"]) + 1
        assert {k: v for k, v in after_official.items() if k != "auditoria_log"} == {
            k: v for k, v in original_official.items() if k != "auditoria_log"}
        assert verify_audit_chain()["ok"] is True
        assert len(rows(case.conn, "tablet_auditoria")) == 1


@pytest.mark.parametrize("separate", [False, True])
@pytest.mark.parametrize("photo", ["present", "missing", "empty"])
def test_falha_real_da_auditoria_restaura_arquivo_e_ambas_as_bases(active_db, tmp_path, monkeypatch, separate, photo):
    with biometrics(active_db, tmp_path, monkeypatch, separate=separate, photo=photo) as case:
        active_db.conn.execute("CREATE TRIGGER synthetic_deny_erasure BEFORE INSERT ON auditoria_log "
                               "BEGIN SELECT RAISE(ABORT,'synthetic audit refusal'); END")
        active_db.conn.commit()
        before = rows(case.conn, "tablet_biometrias")
        original_official = official(active_db.conn)
        original_tablet_audit = rows(case.conn, "tablet_auditoria")
        with pytest.raises(sqlite3.IntegrityError, match="synthetic audit refusal"):
            tablet.excluir_biometria(1)
        assert rows(case.conn, "tablet_biometrias") == before
        assert rows(case.conn, "tablet_auditoria") == original_tablet_audit
        assert official(active_db.conn) == original_official
        assert case.photo.exists() is (photo == "present")
        if photo == "present":
            assert case.photo.read_bytes() == case.content
        assert list(case.directory.glob(".*.delete-*")) == []


def test_exclusao_caminho_externo_recusa_antes_de_mover_arquivo(active_db, tmp_path, monkeypatch):
    with biometrics(active_db, tmp_path, monkeypatch, photo="outside") as case:
        before = rows(case.conn, "tablet_biometrias")
        original_official = official(active_db.conn)
        with pytest.raises(RuntimeError, match="fora do diretorio permitido"):
            tablet.excluir_biometria(1)
        assert case.photo.read_bytes() == case.content and rows(case.conn, "tablet_biometrias") == before
        assert official(active_db.conn) == original_official


def test_exclusao_sem_chave_e_sem_registro_nao_cria_efeitos(active_db, monkeypatch):
    before = official(active_db.conn)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("FOLHA_PONTO_AUDIT_KEY", "")
        with pytest.raises(RuntimeError, match="Exclusao bloqueada"):
            tablet.excluir_biometria(1)
    assert tablet.excluir_biometria(999) is False
    assert official(active_db.conn) == before and rows(active_db.conn, "tablet_biometrias") == []


@pytest.mark.parametrize("suffix,fmt,mime", [("png", "PNG", "image/png"), ("jpg", "JPEG", "image/jpeg")])
def test_leitura_plaintext_legada_so_de_arquivo_sintetico(active_db, tmp_path, monkeypatch, suffix, fmt, mime):
    with biometrics(active_db, tmp_path, monkeypatch) as case:
        path = case.directory / f"plain.{suffix}"
        content = image_bytes(fmt)
        path.write_bytes(content)
        case.conn.execute("UPDATE tablet_biometrias SET foto_cadastro_path=? WHERE funcionario_id_sistema=1", (str(path),))
        case.conn.commit()
        before = rows(case.conn, "tablet_biometrias")
        original_official = official(active_db.conn)
        assert tablet.ler_foto_biometria(1) == {"data": content, "mimetype": mime, "download_name": path.name}
        assert rows(case.conn, "tablet_biometrias") == before and official(active_db.conn) == original_official


def test_leitura_envelope_com_base64_corrompido_nao_retorna_plaintext(active_db, tmp_path, monkeypatch):
    with biometrics(active_db, tmp_path, monkeypatch) as case:
        path = case.directory / "synthetic.png.enc"
        path.write_text(encrypt_json({"data_b64": "%%%", "mime": "image/png"}), encoding="utf-8")
        case.conn.execute("UPDATE tablet_biometrias SET foto_cadastro_path=? WHERE funcionario_id_sistema=1", (str(path),))
        case.conn.commit()
        before = rows(case.conn, "tablet_biometrias")
        assert tablet.ler_foto_biometria(1) is None
        assert rows(case.conn, "tablet_biometrias") == before


@pytest.mark.parametrize("value", [True, False, -1, 2147483648, "not-an-int", [], {"bad": 1}])
def test_total_comando_rejeita_tipo_ou_intervalo_invalido(value):
    with pytest.raises(ValueError, match="enviados invalido"):
        tablet._total_comando({"enviados": value}, "enviados")


@pytest.mark.parametrize("value,expected", [(None, 0), ("", 0), (0, 0), ("2147483647", 2147483647)])
def test_total_comando_limites_validos(value, expected):
    assert tablet._total_comando({"enviados": value}, "enviados") == expected


@pytest.mark.parametrize("kind", ["oversized", "invalid_image"])
def test_decode_image_rejeita_conteudo_real_invalido_ou_excessivo(kind):
    data = b"x" * 2500001 if kind == "oversized" else b"not-an-image"
    url = "data:image/png;base64," + base64.b64encode(data).decode()
    with pytest.raises(ValueError, match="grande"):
        tablet._decode_data_url_image(url)


@pytest.mark.parametrize("suffix,fmt,mime", [("png", "PNG", "image/png"), ("jpg", "JPEG", "image/jpeg")])
def test_decode_image_preserva_bytes_sinteticos(suffix, fmt, mime):
    content = image_bytes(fmt)
    url = f"data:image/{suffix};base64," + base64.b64encode(content).decode()
    assert tablet._decode_data_url_image(url) == (suffix, mime, content)


def insert_punch(conn, stamp, *, fid=1, device=1, work="", valid="aprovado", review="pendente"):
    import uuid

    conn.execute("INSERT INTO tablet_batidas(uuid_batida,funcionario_id_sistema,dispositivo_id,data_hora_local,"
                 "obra_local,validacao_status,status_revisao) VALUES(?,?,?,?,?,?,?)",
                 (str(uuid.uuid4()), fid, device, stamp, work, valid, review))


def test_origem_movel_agrupa_deduplica_e_ignora_registros_nao_correspondentes(active_db):
    conn = active_db.conn
    conn.execute("UPDATE tablet_dispositivos SET nome='  Tablet | Sintetico  ' WHERE id=1")
    for stamp in ("2026-01-06T08:00:00", "2026-01-06T12:00:00", "2026-01-06T08:00:00"):
        insert_punch(conn, stamp, work="  Obra   sintetica ")
    insert_punch(conn, "2026-01-06T09:00:00")
    insert_punch(conn, "2026-01-06Tinvalid")
    insert_punch(conn, "2026-01-06T08:00:00", review="rejeitada")
    insert_punch(conn, "2026-01-06T08:00:00", valid="rejeitado")
    conn.commit()
    before = rows(conn, "tablet_batidas")
    original_official = official(conn)
    assert tablet._mobile_origin_notes(1, "2026-01-06", ["08:00:00", "12:00:00"]) == [
        "Entrada 1 e Saída 1: Ponto móvel - Dispositivo: Tablet / Sintetico - Obra/local: Obra sintetica"]
    assert rows(conn, "tablet_batidas") == before and official(conn) == original_official


def test_origem_sem_obra_e_mapa_hoje_agregado_nao_gravam_ponto(active_db):
    conn = active_db.conn
    today = datetime.now().date()
    stamp = today.isoformat()
    insert_punch(conn, f"{stamp}T08:00:00")
    insert_punch(conn, f"{stamp}T12:00:00")
    insert_punch(conn, f"{stamp}T09:00:00", fid=2, device=2)
    insert_punch(conn, f"{stamp}T10:00:00", fid=None)
    insert_punch(conn, f"{(today + timedelta(days=1)).isoformat()}T08:00:00")
    conn.commit()
    original_official = official(conn)
    assert tablet._mobile_origin_notes(1, stamp, ["08:00:00"]) == [
        "Entrada 1: Ponto móvel - Dispositivo: Tablet sintetico 1"]
    result = tablet.listar_quem_bateu_hoje()
    assert result["data"] == stamp and result["total_pessoas"] == 3 and result["total_batidas"] == 4
    first = next(p for p in result["pessoas"] if p["funcionario_id_sistema"] == 1)
    assert first["qtd_batidas"] == 2 and first["horarios_batidas"] == [f"{stamp}T08:00:00", f"{stamp}T12:00:00"]
    assert first["ultima_data_hora_local"] == f"{stamp}T12:00:00"
    assert official(conn) == original_official
