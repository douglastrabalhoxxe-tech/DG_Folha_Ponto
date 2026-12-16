"""Erros de validacao offline com provisionamento e prova sinteticos."""

import base64
import os
import sys
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
FOTO = b"\xff\xd8\xff" + b"\x00" * 64


def _ctx(database_path):
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.field_crypto import encrypt_json
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    set_db_path_for_testing(str(database_path))
    init_db()
    init_tablet_piloto_db()
    add_funcionario("Kiosque", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento, status, autorizado_piloto) VALUES (1, 'Kiosque', 'Op', 'Adm', 'Ativo', 1)"
        )
        conn.execute(
            "INSERT OR REPLACE INTO tablet_biometrias (funcionario_id_sistema, versao_modelo, foto_cadastro_path, foto_cadastro_hash, embedding_criptografado, prova_vida_status, prova_vida_motivo, prova_vida_acao, prova_vida_confianca, prova_vida_movimento, status, origem_cadastro, atualizado_em, excluido_em) VALUES (1, 'sface-2021dec-v1', 'biometria/s.enc', ?, ?, 'aprovado', '', '', 0.9, '', 'ativo', 'teste', '2026-01-05T08:00:00', '')",
            ("a" * 64, encrypt_json({"modelo": "sface-2021dec-v1", "valores": [0.01 * i for i in range(128)]})),
        )
        conn.commit()
    return app


def _criar_dispositivo(app):
    from servicos.tablet_piloto_db import get_tablet_conn
    from servicos.tablet_piloto_service import criar_dispositivo, parear_dispositivo

    with app.app_context():
        criado = criar_dispositivo({
            "nome": "Kiosque Offline",
            "identificador_unico": "dev-off-errors",
            "gps_modo": "fixo",
            "modo_kiosk": True,
        })
        codigo_pareamento = criado["codigo_pareamento"]
        with get_tablet_conn() as conn:
            conn.execute(
                "UPDATE tablet_dispositivos SET gps_latitude_fixa=?, gps_longitude_fixa=?, gps_precisao_fixa=?, gps_localizacao_fixa_em=? WHERE identificador_unico=?",
                (-23.5, -46.6, 10, "2026-01-05T08:00:00", "dev-off-errors"),
            )
            conn.commit()
        return parear_dispositivo({"identificador_unico": "dev-off-errors", "codigo": codigo_pareamento}, ip_origem="10.0.0.30")


def _jwk_e_privada():
    import base64 as _fb

    from cryptography.hazmat.primitives.asymmetric import ec

    chave = ec.generate_private_key(ec.SECP256R1())
    numero = chave.public_key().public_numbers()

    def b64u(n):
        return _fb.urlsafe_b64encode(n.to_bytes(32, "big")).rstrip(b"=").decode()

    return {"kty": "EC", "crv": "P-256", "x": b64u(numero.x), "y": b64u(numero.y)}, chave


def _provisionar(app):
    from servicos.kiosk_offline_facial_service import provisionar_kiosk_offline

    cred = _criar_dispositivo(app)
    jwk, privada = _jwk_e_privada()
    with app.app_context():
        res = provisionar_kiosk_offline({
            "identificador_unico": "dev-off-errors",
            "chave": cred.get("credencial_dispositivo") or "",
            "chave_publica_jwk": jwk,
        })
    return res, privada, cred.get("credencial_dispositivo") or ""


def _dispositivo(app):
    from servicos.tablet_piloto_db import get_tablet_conn

    with get_tablet_conn() as conn:
        row = conn.execute("SELECT * FROM tablet_dispositivos WHERE identificador_unico='dev-off-errors'").fetchone()
    return dict(row)


def _prova(app, provision, privada, **changes):
    import servicos.kiosk_offline_facial_service as kio

    agora = datetime.now().replace(microsecond=0)
    agora_iso = agora.isoformat(timespec="seconds")
    base = {
        "validacao_status": "aprovado_offline",
        "modo": "offline",
        "funcionario_id_sistema": 1,
        "uuid_batida": str(uuid.uuid4()),
        "data_hora_local": agora_iso,
        "timezone_dispositivo": "America/Sao_Paulo",
        "ultima_hora_servidor_conhecida": agora_iso,
        "confianca": 0.9,
        "foto_data_url": "data:image/jpeg;base64," + base64.b64encode(FOTO).decode(),
    }
    base.update(changes)
    foto_hash = kio._sha256_bytes(FOTO)
    proof = {
        "versao": 1,
        "modelo": "yunet-2023mar+sface-2021dec-v1",
        "confianca_ppm": int(round(float(base["confianca"]) * 1_000_000)),
        "data_hora_local": base["data_hora_local"],
        "timezone_dispositivo": base["timezone_dispositivo"],
        "ultima_hora_servidor_conhecida": base["ultima_hora_servidor_conhecida"],
        "foto_hash": foto_hash,
        "funcionario_id_sistema": int(base["funcionario_id_sistema"]),
        "gps_fixo_hash": provision["gps_fixo_hash"],
        "nonce": base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode(),
        "provision_id": provision["provision_id"],
        "provision_token": provision["provision_token"],
        "referencia_hash": "a" * 64,
        "status_revisao_derivado": "horario_suspeito",
        "uuid_batida": base["uuid_batida"],
    }
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    der = privada.sign(kio._canonical_json(proof).encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    raw = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    base["offline_pacote"] = {
        "algoritmo": "ECDSA-P256-SHA256",
        "dados": proof,
        "assinatura": base64.urlsafe_b64encode(raw).rstrip(b"=").decode(),
    }
    return base


def test_early_rejection_offline():
    from servicos.kiosk_offline_facial_service import validar_batida_kiosk_offline

    base = {
        "validacao_status": "aprovado_offline",
        "modo": "offline",
        "funcionario_id_sistema": 1,
        "uuid_batida": str(uuid.uuid4()),
        "data_hora_local": "2026-01-05T08:00:00",
        "timezone_dispositivo": "America/Sao_Paulo",
        "ultima_hora_servidor_conhecida": "2026-01-05T08:00:00",
        "confianca": 0.9,
    }
    with __import__("pytest").raises(PermissionError):
        validar_batida_kiosk_offline(base, {"modo_kiosk": 0, "gps_modo": "fixo"})
    with __import__("pytest").raises(ValueError):
        validar_batida_kiosk_offline({**base, "validacao_status": "pendente"}, {"modo_kiosk": 1, "gps_modo": "fixo", "gps_latitude_fixa": -23.0, "gps_longitude_fixa": -46.0})


def test_authenticated_offline_errors(tmp_path, request):
    from nucleo.database import get_current_db_path, set_db_path_for_testing

    original_db_path = get_current_db_path()
    request.addfinalizer(lambda: set_db_path_for_testing(original_db_path))
    app = _ctx(tmp_path / "t.db")
    provision, privada, _cred = _provisionar(app)
    device = _dispositivo(app)

    from servicos.kiosk_offline_facial_service import validar_batida_kiosk_offline

    with app.app_context():
        boa = _prova(app, provision, privada)
        for cand in (
            {**boa, "modo": "online"},
            {**boa, "offline_pacote": {**boa["offline_pacote"], "algoritmo": "RSA-SHA256"}},
            {**boa, "offline_pacote": {**boa["offline_pacote"], "dados": {**boa["offline_pacote"]["dados"], "versao": 2}}},
            {**boa, "offline_pacote": {**boa["offline_pacote"], "dados": {**boa["offline_pacote"]["dados"], "modelo": "x"}}},
            {**boa, "uuid_batida": "uuid-invalido"},
            {**boa, "offline_pacote": {**boa["offline_pacote"], "dados": {**boa["offline_pacote"]["dados"], "nonce": "curto"}}},
        ):
            with __import__("pytest").raises((ValueError, PermissionError)):
                validar_batida_kiosk_offline(cand, device)

        wrong_photo = dict(boa)
        wrong_photo["foto_data_url"] = "data:image/jpeg;base64,AA=="
        try:
            validar_batida_kiosk_offline(wrong_photo, device)
            raise AssertionError("foto invalida deveria falhar")
        except ValueError:
            pass

        wrong_gps = dict(boa)
        wrong_gps["offline_pacote"] = {
            **wrong_gps["offline_pacote"],
            "dados": {**wrong_gps["offline_pacote"]["dados"], "gps_fixo_hash": "f" * 64},
        }
        try:
            validar_batida_kiosk_offline(wrong_gps, device)
            raise AssertionError("gps divergente deveria falhar")
        except PermissionError:
            pass

        # UUID v4 fraudulento dentro da prova assinada.
        wrong_version = dict(boa)
        wrong_version["uuid_batida"] = "00000000-0000-1000-8000-000000000000"
        bad_payload = {**wrong_version, "offline_pacote": {**wrong_version["offline_pacote"], "dados": {**wrong_version["offline_pacote"]["dados"], "uuid_batida": wrong_version["uuid_batida"]}}}
        with __import__("pytest").raises(ValueError):
            validar_batida_kiosk_offline(bad_payload, device)
