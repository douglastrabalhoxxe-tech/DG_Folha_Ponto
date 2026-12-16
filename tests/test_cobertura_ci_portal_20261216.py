"""Cobertura complementar das rotas/servicos do Portal e kiosque offline."""

import hashlib
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")

import test_portal_offline_provisionamento_s2 as s2
import test_tablet_rotas_cobertura as base


def _assert_no_store(r):
    cache = r.headers["Cache-Control"].lower()
    assert "no-store" in cache
    assert "private" in cache
    assert r.headers["Pragma"] == "no-cache"


def _contexto(c):
    r = c.post("/api/v1/portal/ponto/contexto", json={"contexto_portal": ""})
    assert r.status_code == 200, r.get_data(as_text=True)
    data = r.get_json()
    return data["contexto_portal"], data["dispositivo"]["identificador_unico"]


def _seed_tablet(app, fid):
    from nucleo.database import get_conn
    from nucleo.field_crypto import encrypt_json
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()
    with app.app_context(), get_conn() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            """
            INSERT OR REPLACE INTO tablet_funcionarios (
                funcionario_id_sistema, nome, cargo, departamento, status,
                autorizado_piloto, criado_em, atualizado_em
            ) VALUES (?, 'Portal Cobertura', 'Analista', 'Operacao', 'Ativo', 1,
                      CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (fid,),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO tablet_biometrias (
                funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                foto_cadastro_hash, embedding_criptografado, prova_vida_status,
                prova_vida_motivo, prova_vida_acao, prova_vida_confianca,
                prova_vida_movimento, status, origem_cadastro, atualizado_em, excluido_em
            ) VALUES (?, 'sface-2021dec-v1', 'biometria/s.enc', ?, ?,
                'aprovado', '', '', 0.9, '', 'ativo', 'teste', '2026-01-05T08:00:00', '')
            """,
            (
                fid,
                "a" * 64,
                encrypt_json(
                    {
                        "modelo": "sface-2021dec-v1",
                        "valores": [0.01 * i for i in range(128)],
                    }
                ),
            ),
        )
        conn.commit()


def _configure_models(monkeypatch, tmp_path, *, missing_yunet=False):
    from servicos import kiosk_offline_facial_service as kofs

    yunet_path = tmp_path / "synthetic_yunet.onnx"
    sface_path = tmp_path / "synthetic_sface.onnx"
    yunet_bytes = b"yunet-sintetico-2026"
    sface_bytes = b"sface-sintetico-2026"
    if not missing_yunet:
        yunet_path.write_bytes(yunet_bytes)
    sface_path.write_bytes(sface_bytes)
    monkeypatch.setattr(
        kofs,
        "EXPECTED_MODELS",
        {
            "yunet": {
                "filename": "synthetic_yunet.onnx",
                "path": str(yunet_path),
                "sha256": hashlib.sha256(yunet_bytes).hexdigest(),
            },
            "sface": {
                "filename": "synthetic_sface.onnx",
                "path": str(sface_path),
                "sha256": hashlib.sha256(sface_bytes).hexdigest(),
            },
        },
    )
    monkeypatch.setattr(
        kofs,
        "status_motor_facial",
        lambda force=True: {"disponivel": True},
    )
    return yunet_bytes, sface_bytes


def test_portal_contexto_recuperado_por_prova_sem_sessao(monkeypatch):
    import rotas.portal_ponto_rotas as modulo

    app = base._nova_app()
    fid = base._funcionario(app)
    c = base._portal_web(app, fid, com_permissao=True)
    proof, identificador = _contexto(c)

    monkeypatch.setattr(modulo, "is_portal_employee", lambda: False)
    monkeypatch.setattr(modulo, "get_validated_portal_funcionario_id", lambda: None)
    r = c.post("/api/v1/portal/ponto/contexto", json={"contexto_portal": proof})
    assert r.status_code == 200, r.get_data(as_text=True)
    body = r.get_json()
    assert body["ok"] is True
    assert body["dispositivo"]["identificador_unico"] == identificador
    from servicos.tablet_piloto_db import get_tablet_conn

    with get_tablet_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tablet_dispositivos").fetchone()[0] == 1

    r = c.post(
        "/api/v1/portal/ponto/contexto",
        json={"contexto_portal": proof + "corrompido"},
    )
    assert r.status_code == 401
    assert r.get_json()["code"] == "sessao_portal_invalida"
    with get_tablet_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tablet_dispositivos").fetchone()[0] == 1


def test_portal_offline_provisionar_e_baixar_modelos(monkeypatch, tmp_path):
    from servicos import kiosk_offline_facial_service as kofs
    from servicos.kiosk_offline_facial_service import (
        _canonical_json,
        _normalize_public_jwk,
        _sha256_text,
    )
    from servicos.tablet_piloto_db import get_tablet_conn

    app = base._nova_app(str(tmp_path))
    fid = base._funcionario(app)
    _seed_tablet(app, fid)
    yunet_bytes, sface_bytes = _configure_models(monkeypatch, tmp_path)
    c = base._portal_web(app, fid, com_permissao=True)
    proof, identificador = _contexto(c)
    jwk = s2._public_jwk_p256()
    body = {
        "identificador_unico": identificador,
        "chave": proof,
        "chave_publica_jwk": jwk,
    }

    r = c.post("/api/v1/portal/ponto/offline/provisionar", json=body)
    assert r.status_code == 200, r.get_data(as_text=True)
    _assert_no_store(r)
    payload = r.get_json()
    assert payload["ok"] is True
    prov = payload["provisionamento"]
    assert prov["gps_fixo_hash"] == ""
    assert prov["provision_id"]
    assert prov["provision_token"]
    assert prov["referencias"][0]["funcionario_id_sistema"] == fid
    assert {"cosseno", "margem_ambiguidade"} <= set(prov["limiares"])
    assert all(
        item["download_url"].startswith("/api/v1/portal/ponto/offline/modelos/")
        for item in prov["modelos"]
    )
    fingerprint = _sha256_text(_canonical_json(_normalize_public_jwk(jwk)))
    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT * FROM tablet_offline_provisionamentos WHERE dispositivo_id=?",
            (int(prov.get("dispositivo_id") or _device_id(conn, identificador)),),
        ).fetchone()
        assert row is not None
        assert row["provision_id"] == prov["provision_id"]
        assert row["gps_fixo_hash"] == ""
        assert row["chave_publica_fingerprint"] == fingerprint
        device = conn.execute(
            "SELECT * FROM tablet_dispositivos WHERE identificador_unico=?",
            (identificador,),
        ).fetchone()
        assert device["offline_chave_publica_fingerprint"] == fingerprint
        audit = conn.execute(
            "SELECT * FROM tablet_auditoria WHERE acao='provisionar_facial_offline_portal'"
        ).fetchall()
        assert len(audit) == 1
        assert audit[0]["entidade_id"] == str(device["id"])
        snapshot = conn.execute(
            "SELECT * FROM tablet_offline_referencias_snapshot WHERE provision_id=?",
            (prov["provision_id"],),
        ).fetchone()
        assert snapshot is not None
        before = {
            "prov": conn.execute(
                "SELECT COUNT(*) FROM tablet_offline_provisionamentos"
            ).fetchone()[0],
            "aud": conn.execute("SELECT COUNT(*) FROM tablet_auditoria").fetchone()[0],
            "ref": conn.execute(
                "SELECT COUNT(*) FROM tablet_offline_referencias_snapshot"
            ).fetchone()[0],
        }

    r = c.post(
        "/api/v1/portal/ponto/offline/modelos/yunet",
        json={"identificador_unico": identificador, "chave": proof},
    )
    assert r.status_code == 200
    assert r.data == yunet_bytes
    assert r.headers["Content-Type"].startswith("application/octet-stream")
    _assert_no_store(r)
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Model-SHA256"] == hashlib.sha256(yunet_bytes).hexdigest()
    assert r.headers["X-Model-Version"] == "synthetic_yunet.onnx"
    assert "attachment" not in r.headers.get("Content-Disposition", "")
    with get_tablet_conn() as conn:
        assert before == {
            "prov": conn.execute(
                "SELECT COUNT(*) FROM tablet_offline_provisionamentos"
            ).fetchone()[0],
            "aud": conn.execute("SELECT COUNT(*) FROM tablet_auditoria").fetchone()[0],
            "ref": conn.execute(
                "SELECT COUNT(*) FROM tablet_offline_referencias_snapshot"
            ).fetchone()[0],
        }

    r = c.post(
        "/api/v1/portal/ponto/offline/modelos/desconhecido",
        json={"identificador_unico": identificador, "chave": proof},
    )
    assert r.status_code == 400
    assert r.get_json()["code"] == "modelo_invalido"
    _assert_no_store(r)

    missing = kofs.EXPECTED_MODELS["yunet"].copy()
    missing["path"] = str(tmp_path / "modelo_ausente.onnx")
    monkeypatch.setitem(kofs.EXPECTED_MODELS, "yunet", missing)
    r = c.post(
        "/api/v1/portal/ponto/offline/modelos/yunet",
        json={"identificador_unico": identificador, "chave": proof},
    )
    assert r.status_code == 503
    assert r.get_json()["code"] == "modelo_indisponivel"
    assert r.headers["Retry-After"] == "3"


def _device_id(conn, identificador):
    row = conn.execute(
        "SELECT id FROM tablet_dispositivos WHERE identificador_unico=?",
        (identificador,),
    ).fetchone()
    return int(row["id"])


def test_portal_offline_provisionar_contexto_divergente_sem_efeito(monkeypatch, tmp_path):
    from servicos.tablet_piloto_db import get_tablet_conn

    app = base._nova_app(str(tmp_path))
    fid = base._funcionario(app)
    _seed_tablet(app, fid)
    _configure_models(monkeypatch, tmp_path)
    c = base._portal_web(app, fid, com_permissao=True)
    proof, identificador = _contexto(c)
    with get_tablet_conn() as conn:
        before = conn.execute("SELECT COUNT(*) FROM tablet_offline_provisionamentos").fetchone()[0]
    r = c.post(
        "/api/v1/portal/ponto/offline/provisionar",
        json={
            "identificador_unico": "portal-web-outro",
            "chave": proof,
            "chave_publica_jwk": s2._public_jwk_p256(),
        },
    )
    assert r.status_code == 403
    assert r.get_json()["code"] == "portal_contexto_invalido"
    with get_tablet_conn() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM tablet_offline_provisionamentos"
        ).fetchone()[0] == before == 0
        device = conn.execute(
            "SELECT * FROM tablet_dispositivos WHERE identificador_unico=?",
            (identificador,),
        ).fetchone()
        assert str(device["offline_chave_publica_fingerprint"] or "") == ""


def test_portal_obter_dispositivo_portal_valido_e_divergente():
    from servicos import portal_ponto_service as portal
    from servicos.tablet_piloto_db import get_tablet_conn

    app = base._nova_app()
    with app.app_context():
        ctx = portal.criar_contexto_portal({})
        proof = ctx["contexto_portal"]
        identifier = ctx["dispositivo"]["identificador_unico"]
        assert portal.obter_dispositivo_portal(
            {"chave": proof, "identificador_unico": identifier}
        ) == ctx["dispositivo"]
        with get_tablet_conn() as conn:
            before = conn.execute("SELECT COUNT(*) FROM tablet_dispositivos").fetchone()[0]
        with pytest.raises(PermissionError, match="nao corresponde ao contexto"):
            portal.obter_dispositivo_portal(
                {"chave": proof, "identificador_unico": "portal-web-divergente"}
            )
        with pytest.raises(PermissionError):
            portal.obter_dispositivo_portal(
                {"chave": "invalido", "identificador_unico": identifier}
            )
        with get_tablet_conn() as conn:
            assert conn.execute("SELECT COUNT(*) FROM tablet_dispositivos").fetchone()[0] == before


@pytest.mark.parametrize("latitude", [None, "abc"])
def test_portal_offline_gps_nao_numerico_e_rejeitado(monkeypatch, latitude):
    from servicos import kiosk_offline_facial_service as kofs

    monkeypatch.setattr(kofs, "_portal_offline_facial_enabled", lambda: True)
    payload = {
        "origem": "portal",
        "validacao_status": "aprovado_offline",
        "modo": "offline",
        "localizacao_status": "obtida",
        "latitude": latitude,
        "longitude": -46.6,
    }
    with pytest.raises(ValueError, match="Coordenadas GPS"):
        kofs.validar_batida_kiosk_offline(payload, {"id": 1, "modo_kiosk": 0, "gps_modo": "sempre"})


def test_portal_provisionar_offline_rejeicoes_sem_efeito(monkeypatch):
    from servicos.tablet_piloto_db import get_tablet_conn

    app, device, kofs = s2._setup(monkeypatch)
    jwk = s2._public_jwk_p256()
    with app.app_context():
        with pytest.raises(PermissionError, match="Contexto do Portal invalido"):
            kofs.provisionar_portal_offline({}, {"chave_publica_jwk": jwk})
        with pytest.raises(PermissionError, match="nao deve ser um quiosque"):
            kofs.provisionar_portal_offline(
                {**device, "modo_kiosk": 1}, {"chave_publica_jwk": jwk}
            )
        with get_tablet_conn() as conn:
            assert conn.execute(
                "SELECT COUNT(*) FROM tablet_offline_provisionamentos"
            ).fetchone()[0] == 0
            assert conn.execute(
                "SELECT COUNT(*) FROM tablet_auditoria WHERE acao='provisionar_facial_offline_portal'"
            ).fetchone()[0] == 0
            conn.execute(
                "UPDATE tablet_dispositivos SET offline_chave_publica_fingerprint=? WHERE id=?",
                ("b" * 64, device["id"]),
            )
            conn.commit()
        with pytest.raises(PermissionError, match="Chave forte do navegador divergente"):
            kofs.provisionar_portal_offline(
                {**device, "offline_chave_publica_fingerprint": "b" * 64},
                {"chave_publica_jwk": jwk},
            )
        with get_tablet_conn() as conn:
            assert conn.execute(
                "SELECT COUNT(*) FROM tablet_offline_provisionamentos"
            ).fetchone()[0] == 0
            assert conn.execute(
                "SELECT offline_chave_publica_fingerprint FROM tablet_dispositivos WHERE id=?",
                (device["id"],),
            ).fetchone()[0] == "b" * 64
            conn.execute(
                "UPDATE tablet_dispositivos SET offline_chave_publica_fingerprint=? WHERE id=?",
                ("c" * 64, device["id"]),
            )
            conn.commit()
        with pytest.raises(PermissionError, match="Chave forte do navegador nao autorizada"):
            kofs.provisionar_portal_offline(
                {**device, "offline_chave_publica_fingerprint": ""},
                {"chave_publica_jwk": jwk},
            )
        with get_tablet_conn() as conn:
            assert conn.execute(
                "SELECT offline_chave_publica_fingerprint FROM tablet_dispositivos WHERE id=?",
                (device["id"],),
            ).fetchone()[0] == "c" * 64
            assert conn.execute(
                "SELECT COUNT(*) FROM tablet_offline_provisionamentos"
            ).fetchone()[0] == 0
            assert conn.execute(
                "SELECT COUNT(*) FROM tablet_auditoria WHERE acao='provisionar_facial_offline_portal'"
            ).fetchone()[0] == 0


def test_obter_modelo_portal_offline_normaliza_e_rejeita(monkeypatch, tmp_path):
    from servicos import kiosk_offline_facial_service as kofs

    yunet_bytes, _ = _configure_models(monkeypatch, tmp_path)
    path, metadata = kofs.obter_modelo_portal_offline(" YuNeT ")
    assert path == tmp_path / "synthetic_yunet.onnx"
    assert metadata["id"] == "yunet"
    assert metadata["filename"] == "synthetic_yunet.onnx"
    assert metadata["sha256"] == hashlib.sha256(yunet_bytes).hexdigest()
    assert metadata["size"] == len(yunet_bytes)
    for invalid in ("desconhecido", "", None):
        with pytest.raises(ValueError, match="Modelo facial offline invalido"):
            kofs.obter_modelo_portal_offline(invalid)


def test_validar_batida_portal_offline_prova_ecdsa_real(monkeypatch):
    from test_cob_offline_validacao import _jwk_e_privada, _payload_prova

    from servicos import kiosk_offline_facial_service as kofs
    from servicos.tablet_piloto_db import get_tablet_conn

    app, device, _ = s2._setup(monkeypatch)
    jwk, privada = _jwk_e_privada()
    with app.app_context():
        provision = kofs.provisionar_portal_offline(
            device, {"chave_publica_jwk": jwk}
        )
        with get_tablet_conn() as conn:
            row = dict(
                conn.execute(
                    "SELECT * FROM tablet_dispositivos WHERE id=?",
                    (device["id"],),
                ).fetchone()
            )
            before = {
                table: conn.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
                for table in (
                    "tablet_batidas",
                    "tablet_offline_nonces",
                    "tablet_offline_provisionamentos",
                )
            }
        expected_fp = kofs._sha256_text(
            kofs._canonical_json(kofs._normalize_public_jwk(jwk))
        )
        assert row["offline_chave_publica_fingerprint"] == expected_fp
        payload, proof = _payload_prova(
            app,
            provision,
            privada,
            origem="portal",
            localizacao_status="obtida",
            latitude=-23.5,
            longitude=-46.6,
        )
        monkeypatch.setattr(kofs, "_portal_offline_facial_enabled", lambda: True)
        resultado = kofs.validar_batida_kiosk_offline(payload, row)
        assert resultado["provision_id"] == provision["provision_id"]
        assert resultado["nonce"] == proof["nonce"]
        assert resultado["confianca_servidor"] == 0.9
        assert resultado["gps_provisionamento_historico"] is False
        assert resultado["gps_localizacao_atual_recuperada"] is False
        assert resultado["gps_redefinido_em"] == ""
        assert resultado["capturado_antes_corte_autorizacao"] is False
        assert resultado["corte_autorizacao_em"] == ""
        assert resultado["prova_evidencia"]["identidade_assinada_quiosque"] is True
        assert resultado["pacote_hash"] == kofs.hash_pacote_offline(payload)
        with get_tablet_conn() as conn:
            after = {
                table: conn.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
                for table in before
            }
            status = conn.execute(
                "SELECT status FROM tablet_offline_provisionamentos WHERE provision_id=?",
                (provision["provision_id"],),
            ).fetchone()[0]
        assert after == before
        assert status == "ativo"
