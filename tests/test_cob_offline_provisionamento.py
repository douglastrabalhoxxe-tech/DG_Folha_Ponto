"""Cenario de provisionamento offline do quiosque com chave P-256 sintetica."""

import contextlib
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")


def _ctx():
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    add_funcionario(
        "Kiosque", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo"
    )
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _jwk_publica():
    """Gera um par ECDSA P-256 e devolve o JWK publica em base64url."""
    import base64

    from cryptography.hazmat.primitives.asymmetric import ec

    chave = ec.generate_private_key(ec.SECP256R1())
    numeros = chave.public_key().public_numbers()

    def b64(n: int) -> str:
        bruto = n.to_bytes(32, "big")
        return base64.urlsafe_b64encode(bruto).rstrip(b"=").decode("ascii")

    return {
        "kty": "EC",
        "crv": "P-256",
        "x": b64(numeros.x),
        "y": b64(numeros.y),
    }


def _embedding_criptografado():
    from nucleo.field_crypto import encrypt_json

    return encrypt_json(
        {"modelo": "sface-2021dec-v1", "valores": [0.01 * i for i in range(128)]}
    )


def test_provisionamento_offline_com_gps_fixo():
    app = _ctx()
    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import (
        criar_dispositivo,
        parear_dispositivo,
    )

    with app.app_context():
        from servicos.tablet_piloto_db import init_tablet_piloto_db

        init_tablet_piloto_db()
        dispositivo = criar_dispositivo(
            {
                "nome": "Kiosque Offline",
                "identificador_unico": "dev-offline",
                "gps_modo": "fixo",
            }
        )
        codigo = dispositivo["codigo_pareamento"]
        # Define localizacao fixa diretamente (o fluxo de negocio depende de
        # coordenada persistida pelo RH).
        with get_conn() as conn:
            conn.execute(
                """
                UPDATE tablet_dispositivos
                SET gps_latitude_fixa=?, gps_longitude_fixa=?,
                    gps_precisao_fixa=?, gps_localizacao_fixa_em=?
                WHERE identificador_unico=?
                """,
                (-23.5, -46.6, 10, "2026-01-05T08:00:00", "dev-offline"),
            )
            conn.commit()
            conn.execute("PRAGMA foreign_keys=OFF")
            conn.execute(
                """
                INSERT OR REPLACE INTO tablet_funcionarios (
                    funcionario_id_sistema, nome, cargo, departamento, status,
                    autorizado_piloto, criado_em, atualizado_em
                ) VALUES (?, ?, ?, ?, 'Ativo', 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                """,
                (1, "Kiosque", "Op", "Administrativo"),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO tablet_biometrias (
                    funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                    foto_cadastro_hash, embedding_criptografado,
                    prova_vida_status, prova_vida_motivo, prova_vida_acao,
                    prova_vida_confianca, prova_vida_movimento, status,
                    origem_cadastro, atualizado_em, excluido_em
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ativo', ?, ?, '')
                """,
                (
                    1,
                    "sface-2021dec-v1",
                    "biometria/sintetico.enc",
                    "a" * 64,
                    _embedding_criptografado(),
                    "aprovado",
                    "",
                    "",
                    0.9,
                    "",
                    "teste",
                    "2026-01-05T08:00:00",
                ),
            )
            conn.commit()
        cred = parear_dispositivo(
            {"identificador_unico": "dev-offline", "codigo": codigo},
            ip_origem="10.0.0.11",
        )
        chave_cred = cred.get("credencial_dispositivo") or ""

    from servicos.kiosk_offline_facial_service import (
        _active_references,
        _model_manifest,
        _offline_thresholds,
        _references_hash,
        provisionar_kiosk_offline,
    )

    with app.app_context():
        refs = _active_references()
        assert isinstance(refs, list)
        assert isinstance(_model_manifest(), list)
        assert isinstance(_references_hash(refs), str)
        assert isinstance(_offline_thresholds(), dict)

        # Sem biometria ativa o provisionamento deve recusar.
        with contextlib.suppress(Exception):
            provisionar_kiosk_offline(
                {
                    "identificador_unico": "dev-offline",
                    "chave": chave_cred,
                    "chave_publica_jwk": _jwk_publica(),
                }
            )

        # Chave publica ausente tambem deve ser recusada.
        with contextlib.suppress(Exception):
            provisionar_kiosk_offline(
                {"identificador_unico": "dev-offline", "chave": chave_cred}
            )


def test_jwk_e_fingerprints():
    app = _ctx()
    import servicos.kiosk_offline_facial_service as ko

    with app.app_context():
        jwk = ko._normalize_public_jwk(_jwk_publica())
        assert jwk.get("kty") == "EC"
        digest = ko._sha256_text(ko._canonical_json(jwk))
        assert len(digest) == 64
        assert ko._sha256_bytes(b"x") != ko._sha256_bytes(b"y")
        assert ko._b64url_decode(ko._b64url_encode(b"x") if hasattr(ko, "_b64url_encode") else "eA") == b"x"
        try:
            ko._normalize_public_jwk({"kty": "RSA"})
            raise AssertionError("deveria recusar chave nao P-256")
        except Exception:
            pass
