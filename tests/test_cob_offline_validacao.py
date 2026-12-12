"""Provisionamento + prova ECDSA P-256 + validacao da batida offline."""

import base64
import os
import sys
import tempfile
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")

FOTO = b"\xff\xd8\xff" + b"\x00" * 64


def _ctx():
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import get_conn, init_db, set_db_path_for_testing
    from nucleo.field_crypto import encrypt_json
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    init_tablet_piloto_db()
    add_funcionario("Kiosque", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with get_conn() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            """
            INSERT OR REPLACE INTO tablet_funcionarios (
                funcionario_id_sistema, nome, cargo, departamento, status,
                autorizado_piloto, criado_em, atualizado_em
            ) VALUES (1, 'Kiosque', 'Op', 'Adm', 'Ativo', 1,
                      CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO tablet_biometrias (
                funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                foto_cadastro_hash, embedding_criptografado,
                prova_vida_status, prova_vida_motivo, prova_vida_acao,
                prova_vida_confianca, prova_vida_movimento, status,
                origem_cadastro, atualizado_em, excluido_em
            ) VALUES (1, 'sface-2021dec-v1', 'biometria/s.enc', ?, ?,
                      'aprovado', '', '', 0.9, '', 'ativo',
                      'teste', '2026-01-05T08:00:00', '')
            """,
            (
                "a" * 64,
                encrypt_json(
                    {"modelo": "sface-2021dec-v1",
                     "valores": [0.01 * i for i in range(128)]}
                ),
            ),
        )
        conn.commit()
    return app


def _criar_dispositivo(app, modo="fixo"):
    from servicos.tablet_piloto_db import get_tablet_conn
    from servicos.tablet_piloto_service import criar_dispositivo, parear_dispositivo

    with app.app_context():
        dispositivo = criar_dispositivo(
            {
                "nome": "Kiosque Offline",
                "identificador_unico": "dev-off",
                "gps_modo": modo,
                "modo_kiosk": True,
            }
        )
        codigo = dispositivo["codigo_pareamento"]
        with get_tablet_conn() as conn:
            conn.execute(
                """
                UPDATE tablet_dispositivos
                SET gps_latitude_fixa=?, gps_longitude_fixa=?,
                    gps_precisao_fixa=?, gps_localizacao_fixa_em=?
                WHERE identificador_unico=?
                """,
                (-23.5, -46.6, 10, "2026-01-05T08:00:00", "dev-off"),
            )
            conn.commit()
        cred = parear_dispositivo(
            {"identificador_unico": "dev-off", "codigo": codigo},
            ip_origem="10.0.0.11",
        )
    return cred.get("credencial_dispositivo") or ""


def _jwk_e_privada():
    import base64 as _b64

    from cryptography.hazmat.primitives.asymmetric import ec

    chave = ec.generate_private_key(ec.SECP256R1())
    numeros = chave.public_key().public_numbers()

    def b64u(n: int) -> str:
        return (
            _b64.urlsafe_b64encode(n.to_bytes(32, "big"))
            .rstrip(b"=")
            .decode("ascii")
        )

    jwk = {"kty": "EC", "crv": "P-256", "x": b64u(numeros.x), "y": b64u(numeros.y)}
    return jwk, chave


def _provisionar(app):
    from servicos.kiosk_offline_facial_service import provisionar_kiosk_offline

    chave_cred = _criar_dispositivo(app)
    jwk, privada = _jwk_e_privada()
    with app.app_context():
        return (
            provisionar_kiosk_offline(
                {
                    "identificador_unico": "dev-off",
                    "chave": chave_cred,
                    "chave_publica_jwk": jwk,
                }
            ),
            privada,
            chave_cred,
        )


def _dispositivo_dict(app):
    from servicos.tablet_piloto_db import get_tablet_conn

    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT * FROM tablet_dispositivos WHERE identificador_unico='dev-off'"
        ).fetchone()
    return dict(row)


def _payload_prova(app, provision, privada, **mudancas):
    import servicos.kiosk_offline_facial_service as ko

    agora = datetime.now().replace(microsecond=0)
    agora_iso = agora.isoformat(timespec="seconds")
    foto_b64 = base64.b64encode(FOTO).decode("ascii")
    foto_hash = ko._sha256_bytes(FOTO)
    uuid_batida = str(uuid.uuid4())
    nonce_bytes = os.urandom(32)
    nonce = base64.urlsafe_b64encode(nonce_bytes).rstrip(b"=").decode("ascii")
    assinatura_timezone = "America/Sao_Paulo"

    base = {
        "validacao_status": "aprovado_offline",
        "modo": "offline",
        "funcionario_id_sistema": 1,
        "uuid_batida": uuid_batida,
        "data_hora_local": agora_iso,
        "timezone_dispositivo": assinatura_timezone,
        "ultima_hora_servidor_conhecida": agora_iso,
        "confianca": 0.9,
        "foto_data_url": "data:image/jpeg;base64," + foto_b64,
    }
    base.update(mudancas)
    confianca = float(base["confianca"])

    proof = {
        "versao": 1,
        "modelo": "yunet-2023mar+sface-2021dec-v1",
        "confianca_ppm": int(round(confianca * 1_000_000)),
        "data_hora_local": base["data_hora_local"],
        "timezone_dispositivo": base["timezone_dispositivo"],
        "ultima_hora_servidor_conhecida": base[
            "ultima_hora_servidor_conhecida"
        ],
        "foto_hash": foto_hash,
        "funcionario_id_sistema": int(base["funcionario_id_sistema"]),
        "gps_fixo_hash": provision["gps_fixo_hash"],
        "nonce": nonce,
        "provision_id": provision["provision_id"],
        "provision_token": provision["provision_token"],
        "referencia_hash": "a" * 64,
        "status_revisao_derivado": "horario_suspeito",
        "uuid_batida": uuid_batida,
    }
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import (
        decode_dss_signature,
    )

    canonico = ko._canonical_json(proof).encode("utf-8")
    der = privada.sign(canonico, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    assinatura_raw = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    assinatura_b64 = (
        base64.urlsafe_b64encode(assinatura_raw).rstrip(b"=").decode("ascii")
    )

    base["offline_pacote"] = {
        "algoritmo": "ECDSA-P256-SHA256",
        "dados": proof,
        "assinatura": assinatura_b64,
    }
    return base, proof


def test_validacao_offline_sucesso_e_replay():
    app = _ctx()
    provision, privada, _chave_cred = _provisionar(app)
    dispositivo = _dispositivo_dict(app)
    payload, proof = _payload_prova(app, provision, privada)

    from servicos.kiosk_offline_facial_service import (
        reservar_nonce_offline,
        validar_batida_kiosk_offline,
    )
    from servicos.tablet_piloto_db import get_tablet_conn

    with app.app_context():
        resultado = validar_batida_kiosk_offline(payload, dispositivo)
        assert resultado["nonce"] == proof["nonce"]
        assert resultado["provision_id"] == provision["provision_id"]
        assert resultado["confianca_servidor"] == 0.9

        with get_tablet_conn() as conn:
            reservar_nonce_offline(conn, dispositivo["id"], payload["uuid_batida"], resultado)
            try:
                reservar_nonce_offline(
                    conn, dispositivo["id"], payload["uuid_batida"], resultado
                )
            except ValueError:
                pass
            else:
                raise AssertionError("replay do nonce deveria ser bloqueado")


def test_validacao_offline_erros():
    app = _ctx()
    provision, privada, _chave_cred = _provisionar(app)
    dispositivo = _dispositivo_dict(app)

    from servicos.kiosk_offline_facial_service import validar_batida_kiosk_offline

    with app.app_context():
        # Dispositivo sem quiosque fixo.
        try:
            validar_batida_kiosk_offline({}, {})
            raise AssertionError("dispositivo invalido deveria falhar")
        except PermissionError:
            pass

        # Status facial incorreto.
        payload, _proof = _payload_prova(
            app, provision, privada, validacao_status="outro"
        )
        try:
            validar_batida_kiosk_offline(payload, dispositivo)
            raise AssertionError("status invalido deveria falhar")
        except ValueError:
            pass

        # Pacote ausente.
        payload, _proof = _payload_prova(app, provision, privada)
        payload.pop("offline_pacote")
        try:
            validar_batida_kiosk_offline(payload, dispositivo)
            raise AssertionError("pacote ausente deveria falhar")
        except ValueError:
            pass

        # GPS fixo do provisionamento divergente do proof.
        payload, proof = _payload_prova(app, provision, privada)
        proof["gps_fixo_hash"] = "b" * 64
        # Reassina com prova alterada para passar pela checagem de assinatura.
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import (
            decode_dss_signature,
        )

        import servicos.kiosk_offline_facial_service as ko

        canonico = ko._canonical_json(proof).encode("utf-8")
        der = privada.sign(canonico, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        raw = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        payload["offline_pacote"]["assinatura"] = (
            base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
        )
        try:
            validar_batida_kiosk_offline(payload, dispositivo)
            raise AssertionError("gps divergente deveria falhar")
        except PermissionError:
            pass

        # Assinatura corrompida.
        payload, _proof = _payload_prova(app, provision, privada)
        ass = bytearray(base64.urlsafe_b64decode(payload["offline_pacote"]["assinatura"] + "=="))
        ass[0] ^= 0x01
        payload["offline_pacote"]["assinatura"] = (
            base64.urlsafe_b64encode(bytes(ass)).rstrip(b"=").decode("ascii")
        )
        try:
            validar_batida_kiosk_offline(payload, dispositivo)
            raise AssertionError("assinatura invalida deveria falhar")
        except PermissionError:
            pass

        # Referencia que nao pertence ao snapshot.
        payload, proof = _payload_prova(app, provision, privada)
        proof["referencia_hash"] = "b" * 64
        canonico = ko._canonical_json(proof).encode("utf-8")
        der = privada.sign(canonico, ec.ECDSA(hashes.SHA256()))
        r, s = decode_dss_signature(der)
        raw = r.to_bytes(32, "big") + s.to_bytes(32, "big")
        payload["offline_pacote"]["assinatura"] = (
            base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
        )
        try:
            validar_batida_kiosk_offline(payload, dispositivo)
            raise AssertionError("referencia estranha deveria falhar")
        except PermissionError:
            pass
