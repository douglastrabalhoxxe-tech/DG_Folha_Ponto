"""Provisionamento facial offline do PORTAL (Stage 2 servidor).

Espelha o do quiosque (chave P-256 vinculada, manifesto hash, snapshot de
referencias do roster autorizado, limiares), mas sem GPS fixo: o Portal e mobile
e o GPS e validado por batida. Testa o servico (nao a rota) de forma sintetica:
biometria stubada em banco temporario e `_model_manifest` monkeypatched (sem
depender dos modelos ONNX neste ambiente).
"""
import base64
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _b64url(value: int, length: int) -> str:
    return base64.urlsafe_b64encode(value.to_bytes(length, "big")).rstrip(b"=").decode()


def _public_jwk_p256():
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    numbers = key.public_key().public_numbers()
    return {"kty": "EC", "crv": "P-256", "x": _b64url(numbers.x, 32), "y": _b64url(numbers.y, 32)}


def _setup(monkeypatch):
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.field_crypto import encrypt_json
    from servicos import kiosk_offline_facial_service as kofs
    from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db

    monkeypatch.setattr(
        kofs,
        "_model_manifest",
        lambda: [
            {"id": "yunet", "sha256": "0" * 64, "size": 1, "filename": "y.onnx", "download_url": "/x"},
            {"id": "sface", "sha256": "1" * 64, "size": 1, "filename": "s.onnx", "download_url": "/y"},
        ],
    )
    tmp = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(tmp, "t.db"))
    init_db()
    init_tablet_piloto_db()
    add_funcionario("Kiosque", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    with get_conn() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            """
            INSERT OR REPLACE INTO tablet_funcionarios (
                funcionario_id_sistema, nome, cargo, departamento, status,
                autorizado_piloto, criado_em, atualizado_em
            ) VALUES (1, 'Kiosque', 'Op', 'Adm', 'Ativo', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO tablet_biometrias (
                funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                foto_cadastro_hash, embedding_criptografado, prova_vida_status,
                prova_vida_motivo, prova_vida_acao, prova_vida_confianca,
                prova_vida_movimento, status, origem_cadastro, atualizado_em, excluido_em
            ) VALUES (1, 'sface-2021dec-v1', 'biometria/s.enc', ?, ?,
                'aprovado', '', '', 0.9, '', 'ativo', 'teste', '2026-01-05T08:00:00', '')
            """,
            ("a" * 64, encrypt_json({"modelo": "sface-2021dec-v1", "valores": [0.01 * i for i in range(128)]})),
        )
        # Dispositivo do Portal: modo_kiosk=0, gps movel ('sempre').
        conn.execute(
            """
            INSERT INTO tablet_dispositivos (
                nome, identificador_unico, chave_hash, credencial_forte_hash,
                credencial_forte_emitida_em, gps_modo, modo_kiosk, codigo_pareamento, status
            ) VALUES ('Portal do Funcionario', 'portal-web-test', 'hh', 'hh', ?, 'sempre', 0, '', 'ativo')
            """,
            ("2026-01-01T00:00:00",),
        )
        conn.commit()
    with get_tablet_conn() as tc:
        row = tc.execute(
            "SELECT id FROM tablet_dispositivos WHERE identificador_unico='portal-web-test'"
        ).fetchone()
    device = {"id": int(row["id"]), "modo_kiosk": 0, "gps_modo": "sempre",
              "identificador_unico": "portal-web-test",
              "offline_chave_publica_fingerprint": ""}
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app, device, kofs


def test_provisionar_portal_offline_entrega_bundle_movel(monkeypatch):
    app, device, kofs = _setup(monkeypatch)
    jwk = _public_jwk_p256()
    with app.app_context():
        result = kofs.provisionar_portal_offline(device, {"chave_publica_jwk": jwk})
    assert result["gps_fixo_hash"] == ""
    assert result["provision_id"]
    assert result["provision_token"]
    assert len(result["referencias"]) == 1
    assert result["referencias"][0]["funcionario_id_sistema"] == 1
    assert "cosseno" in result["limiares"] and "margem_ambiguidade" in result["limiares"]


def test_provisionar_portal_grava_linha_e_auditoria(monkeypatch):
    app, device, kofs = _setup(monkeypatch)
    from servicos.tablet_piloto_db import get_tablet_conn

    jwk = _public_jwk_p256()
    with app.app_context():
        kofs.provisionar_portal_offline(device, {"chave_publica_jwk": jwk})
    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT * FROM tablet_offline_provisionamentos WHERE dispositivo_id=?",
            (device["id"],),
        ).fetchone()
    assert row is not None
    assert str(row["gps_fixo_hash"] or "") == ""   # portal => sem localizacao fixa
    with get_tablet_conn() as conn:
        aud = conn.execute(
            "SELECT acao FROM tablet_auditoria WHERE acao='provisionar_facial_offline_portal'"
        ).fetchone()
    assert aud is not None


def test_provisionar_portal_usa_urls_de_modelo_do_portal(monkeypatch):
    app, device, kofs = _setup(monkeypatch)
    jwk = _public_jwk_p256()
    with app.app_context():
        result = kofs.provisionar_portal_offline(device, {"chave_publica_jwk": jwk})
    urls = [m["download_url"] for m in result["modelos"]]
    assert urls, "provisionamento deve devolver os modelos"
    for url in urls:
        assert url.startswith("/api/v1/portal/ponto/offline/modelos/")


def test_provisionar_portal_e_idempotente(monkeypatch):
    app, device, kofs = _setup(monkeypatch)
    from servicos.tablet_piloto_db import get_tablet_conn

    jwk = _public_jwk_p256()
    with app.app_context():
        first = kofs.provisionar_portal_offline(device, {"chave_publica_jwk": jwk})
        second = kofs.provisionar_portal_offline(device, {"chave_publica_jwk": jwk})
    assert first["manifesto_hash"] == second["manifesto_hash"]
    with get_tablet_conn() as conn:
        total = conn.execute(
            "SELECT COUNT(*) c FROM tablet_offline_provisionamentos WHERE dispositivo_id=? AND status='ativo'",
            (device["id"],),
        ).fetchone()["c"]
    assert total == 1