"""Regularizacao manual da fila offline via prova ECDSA sintetica."""

import base64
import os
import sys
import tempfile
import uuid
from datetime import date, datetime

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
    add_funcionario(
        "Kiosque Offline", "11144477735", "", "", "Op", 10, "2023-01-01", "Ativo"
    )
    with get_conn() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            """
            INSERT OR REPLACE INTO tablet_funcionarios (
                funcionario_id_sistema, nome, cargo, departamento, status,
                autorizado_piloto, criado_em, atualizado_em
            ) VALUES (1, 'Kiosque Offline', 'Op', 'Adm', 'Ativo', 1,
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
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _preparar(app):
    from servicos.tablet_piloto_db import get_tablet_conn
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        listar_dispositivos,
        parear_dispositivo,
    )

    with app.app_context():
        autorizar_funcionario(1)
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Kiosque Regularizacao",
                "identificador_unico": "dev-reg",
                "local_instalacao": "Obra Reg",
                "gps_modo": "fixo",
                "modo_kiosk": True,
            }
        )
        with get_tablet_conn() as conn:
            conn.execute(
                """
                UPDATE tablet_dispositivos
                SET gps_latitude_fixa=?, gps_longitude_fixa=?,
                    gps_precisao_fixa=?, gps_localizacao_fixa_em=?
                WHERE identificador_unico=?
                """,
                (-23.5, -46.6, 10, "2026-01-05T08:00:00", "dev-reg"),
            )
            conn.commit()
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        cred = parear_dispositivo(
            {"identificador_unico": "dev-reg", "codigo": codigo_pareamento},
            ip_origem="10.0.0.33",
        )
        chave = cred.get("credencial_dispositivo") or ""
        did = listar_dispositivos()[0]["id"]
    return chave, did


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


def _provisionar(app, chave_cred):
    from servicos.kiosk_offline_facial_service import provisionar_kiosk_offline

    jwk, privada = _jwk_e_privada()
    with app.app_context():
        return (
            provisionar_kiosk_offline(
                {
                    "identificador_unico": "dev-reg",
                    "chave": chave_cred,
                    "chave_publica_jwk": jwk,
                }
            ),
            privada,
        )


def _dispositivo_dict(app):
    from servicos.tablet_piloto_db import get_tablet_conn

    with get_tablet_conn() as conn:
        row = conn.execute(
            "SELECT * FROM tablet_dispositivos WHERE identificador_unico='dev-reg'"
        ).fetchone()
    return dict(row)


def _payload(app, provision, privada, uuid_batida):
    import servicos.kiosk_offline_facial_service as ko

    agora = datetime.now().replace(microsecond=0)
    agora_iso = agora.isoformat(timespec="seconds")
    foto_b64 = base64.b64encode(FOTO).decode("ascii")
    foto_hash = ko._sha256_bytes(FOTO)
    nonce_bytes = os.urandom(32)
    nonce = base64.urlsafe_b64encode(nonce_bytes).rstrip(b"=").decode("ascii")

    payload = {
        "identificador_unico": "dev-reg",
        "chave": None,
        "validacao_status": "aprovado_offline",
        "modo": "offline",
        "funcionario_id_sistema": 1,
        "uuid_batida": uuid_batida,
        "data_hora_local": agora_iso,
        "timezone_dispositivo": "America/Sao_Paulo",
        "ultima_hora_servidor_conhecida": agora_iso,
        "confianca": 0.9,
        "foto_data_url": "data:image/jpeg;base64," + foto_b64,
    }
    proof = {
        "versao": 1,
        "modelo": "yunet-2023mar+sface-2021dec-v1",
        "confianca_ppm": int(round(0.9 * 1_000_000)),
        "data_hora_local": agora_iso,
        "timezone_dispositivo": "America/Sao_Paulo",
        "ultima_hora_servidor_conhecida": agora_iso,
        "foto_hash": foto_hash,
        "funcionario_id_sistema": 1,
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

    payload["offline_pacote"] = {
        "algoritmo": "ECDSA-P256-SHA256",
        "dados": proof,
        "assinatura": assinatura_b64,
    }
    return payload


def test_regularizacao_manual_da_fila():
    app = _ctx()
    chave, did = _preparar(app)
    provision, privada = _provisionar(app, chave)

    from nucleo.database import get_conn
    from servicos.tablet_piloto_db import get_tablet_conn
    from servicos.tablet_piloto_service import registrar_batida

    agora = datetime.now().replace(microsecond=0)
    agora_iso = agora.isoformat(timespec="seconds")
    horario = agora.strftime("%H:%M:%S")
    uuid_batida = str(uuid.uuid4())

    with app.app_context():
        with get_conn() as conn:
            row = conn.execute(
                "INSERT INTO registros_ponto (funcionario_id, data, entrada1, status_dia) VALUES (?, ?, ?, 'Trabalho')",
                (1, date.today().isoformat(), horario),
            )
            conn.commit()
            registro_id = int(row.lastrowid)

        with get_tablet_conn() as conn:
            conn.execute(
                """
                INSERT INTO tablet_batidas (
                    uuid_batida, funcionario_id_sistema, dispositivo_id,
                    data_hora_local, timezone_dispositivo, tipo_sugerido,
                    validacao_status, confianca, modo, status_sync,
                    status_revisao, revisao_tipo, origem,
                    campo_ponto, registro_ponto_id, status_aplicacao,
                    criado_em
                ) VALUES (?, ?, ?, ?, 'America/Sao_Paulo', 'entrada1',
                          'aprovado_offline', 0.9, 'offline', 'pendente',
                          'regularizacao_manual_fila', 'regularizacao_manual_fila',
                          'sistema:regularizacao_manual', 'entrada1', ?, 'aplicado',
                          CURRENT_TIMESTAMP)
                """,
                (uuid_batida, 1, did, agora_iso, registro_id),
            )
            conn.commit()

        payload = _payload(app, provision, privada, uuid_batida)
        payload["chave"] = chave
        resultado = registrar_batida(payload)
        assert resultado is not None
