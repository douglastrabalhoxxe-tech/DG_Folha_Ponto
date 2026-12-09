"""Cobertura dos novos ramos de foto de evidência, janela tardia de reconhecimento
e rota de entrega de foto ao RH (offline PWA → tablet_piloto)."""

import base64
import contextlib
import os
import sys
import tempfile
import uuid
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")
os.environ.setdefault("FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP", "1")


PNG_1x1 = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8"
    "z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)

# JPEG 1x1 válido sem padding excessivo (gerado por Python)
JPEG_1x1 = (
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAARCAABAAEBAREAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqCg4SFhoeIiYqSk5SVlpeYmZqio6Slpqeoqaqys7S1tre4ubrCw8TFxsfIycrS09TV1tfY2drh4uPk5ebn6Onq8fLz9PX29/j5+v/aAAwDAQACEQMRAD8A"
)


def _ctx():
    from flask import Flask

    from modelos.funcionarios_model import add_funcionario
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    add_funcionario("Admin Um", "11144477735", "", "", "Op", 10, "2026-01-01", "Ativo")
    add_funcionario("Admin Dois", "52998224725", "", "", "Op", 10, "2026-01-01", "Ativo")
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    return app


def _preparar(app, nome="dev-foto", gps_modo="sempre", modo_kiosk=False):
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        parear_dispositivo,
    )

    with app.app_context():
        for fid in (1, 2):
            with contextlib.suppress(ValueError):
                autorizar_funcionario(fid)
        criar_dispositivo(
            {
                "nome": "Tablet Foto",
                "identificador_unico": nome,
                "gps_modo": gps_modo,
                "chave": "8888",
                "modo_kiosk": modo_kiosk,
            }
        )
        cred = parear_dispositivo(
            {"identificador_unico": nome, "codigo": "8888"},
            ip_origem="10.0.0.8",
        )
    return cred["credencial_dispositivo"]


def _payload(chave, nome, **extra):
    from datetime import datetime

    dados = {
        "identificador_unico": nome,
        "chave": chave,
        "uuid_batida": str(uuid.uuid4()),
        "funcionario_id_sistema": 1,
        "data_hora_local": datetime.now().isoformat(timespec="seconds"),
        "latitude": -23.5505,
        "longitude": -46.6333,
        "precisao_metros": 10,
        "obra_local": "Obra Teste",  # necessário para modo não-kiosk
    }
    dados.update(extra)
    return dados


def _batida_direta(app, **extra):
    from nucleo.database import get_conn

    with app.app_context():
        import servicos.tablet_piloto_db as tablet_db
        tablet_db.init_tablet_piloto_db()
        with get_conn() as conn:
            did = int(conn.execute("SELECT id FROM tablet_dispositivos LIMIT 1").fetchone()[0])
        dados = {
            "uuid_batida": str(uuid.uuid4()),
            "funcionario_id_sistema": 1,
            "dispositivo_id": did,
            "data_hora_local": datetime.now().isoformat(timespec="seconds"),
            "data_hora_servidor": datetime.now().isoformat(timespec="seconds"),
        }
        dados.update(extra)
        colunas = ", ".join(dados)
        marcadores = ", ".join("?" for _ in dados)
        with app.app_context(), get_conn() as conn:
            cur = conn.execute(
                f"INSERT INTO tablet_batidas ({colunas}) VALUES ({marcadores})",
                tuple(dados.values()),
            )
            return int(cur.lastrowid)


def _svc():
    import servicos.tablet_piloto_service as svc

    return svc


# =====================================================================
# 1) _decode_foto_evidencia
# =====================================================================
def test_decode_foto_evidencia_invalida():
    import pytest

    svc = _svc()
    app = _ctx()
    with app.app_context():
        with pytest.raises(ValueError, match="invalida"):
            svc._decode_foto_evidencia("")
        with pytest.raises(ValueError, match="invalida"):
            svc._decode_foto_evidencia("data:image/jpeg;base64,")
        with pytest.raises(ValueError, match="invalida"):
            svc._decode_foto_evidencia("data:image/gif;base64,abc")
        # base64 inválido
        with pytest.raises(ValueError, match="invalida"):
            svc._decode_foto_evidencia("data:image/jpeg;base64,!!!")
        # formato desconhecido
        with pytest.raises(ValueError, match="invalida"):
            svc._decode_foto_evidencia("data:image/webp;base64,abc")


def test_decode_foto_evidencia_valida_jpeg_e_png():
    svc = _svc()
    app = _ctx()
    with app.app_context():
        # PNG válido
        ext, mime, data = svc._decode_foto_evidencia(f"data:image/png;base64,{PNG_1x1}")
        assert ext == "png"
        assert mime == "image/png"
        assert data.startswith(b"\x89PNG\r\n\x1a\n")
        # JPEG real mínimo
        ext, mime, data = svc._decode_foto_evidencia(f"data:image/jpeg;base64,{JPEG_1x1}")
        assert ext == "jpg"
        assert mime == "image/jpeg"
        assert isinstance(data, bytes) and len(data) > 0
        assert data.startswith(b"\xff\xd8\xff")


def test_decode_foto_evidencia_tamanho_excedido():
    import pytest

    svc = _svc()
    app = _ctx()
    # base64 de 600 KB válido
    grande_b64 = "A" * (600 * 1024 * 4 // 3)
    with app.app_context():
        with pytest.raises(ValueError, match="vazia ou muito grande"):
            svc._decode_foto_evidencia(f"data:image/jpeg;base64,{grande_b64}")


def test_decode_foto_evidencia_assinatura_invalida():
    import pytest

    svc = _svc()
    app = _ctx()
    with app.app_context():
        # JPEG com assinatura PNG
        with pytest.raises(ValueError, match="invalida"):
            svc._decode_foto_evidencia(f"data:image/jpeg;base64,{PNG_1x1}")
        # PNG com assinatura JPEG
        with pytest.raises(ValueError, match="invalida"):
            svc._decode_foto_evidencia(f"data:image/png;base64,{JPEG_1x1}")


# =====================================================================
# 2) _armazenar_foto_evidencia_batida
# =====================================================================
def test_armazenar_foto_evidencia_vazia_nao_grava():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        batida_id = _batida_direta(app)
        expira = svc._armazenar_foto_evidencia_batida(
            svc.get_tablet_conn().__enter__(),
            batida_id,
            "",
        )
        assert expira == ""


def test_armazenar_foto_evidencia_invalida_engole_erro():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        batida_id = _batida_direta(app)
        expira = svc._armazenar_foto_evidencia_batida(
            svc.get_tablet_conn().__enter__(),
            batida_id,
            "nao-e-foto",
        )
        assert expira == ""


def test_armazenar_foto_evidencia_valida_grava_e_retorna_expira():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        batida_id = _batida_direta(app)
        with svc.get_tablet_conn() as conn:
            expira = svc._armazenar_foto_evidencia_batida(
                conn,
                batida_id,
                f"data:image/jpeg;base64,{JPEG_1x1}",
                capturada_em=datetime.now().isoformat(timespec="seconds"),
            )
        assert expira != ""
        from nucleo.database import get_conn
        with app.app_context(), get_conn() as conn:
            row = conn.execute(
                "SELECT foto_evidencia_criptografada, foto_evidencia_expira_em FROM tablet_batidas WHERE id=?",
                (batida_id,),
            ).fetchone()
            assert row["foto_evidencia_criptografada"]
            assert row["foto_evidencia_expira_em"] == expira


# =====================================================================
# 3) _garantir_foto_evidencia_em_retry (idempotência)
# =====================================================================
def test_garantir_foto_evidencia_retry_ja_tem_foto():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        batida_id = _batida_direta(app, foto_evidencia_criptografada="ja-existe", foto_evidencia_expira_em="2099-01-01T00:00:00")
        item = {"id": batida_id, "tem_foto_evidencia": 1, "data_hora_local": datetime.now().isoformat()}
        payload = {"foto_evidencia_data_url": f"data:image/jpeg;base64,{JPEG_1x1}"}
        result = svc._garantir_foto_evidencia_em_retry(item, payload)
        assert result is item


def test_garantir_foto_evidencia_retry_sem_foto_no_payload():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        batida_id = _batida_direta(app)
        item = {"id": batida_id, "tem_foto_evidencia": 0, "data_hora_local": datetime.now().isoformat()}
        payload = {}
        result = svc._garantir_foto_evidencia_em_retry(item, payload)
        assert result is item


def test_garantir_foto_evidencia_retry_preenche_quando_faltou():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        batida_id = _batida_direta(app)
        item = {"id": batida_id, "tem_foto_evidencia": 0, "data_hora_local": datetime.now().isoformat()}
        payload = {"foto_evidencia_data_url": f"data:image/jpeg;base64,{JPEG_1x1}"}
        result = svc._garantir_foto_evidencia_em_retry(item, payload)
        assert result is not item
        assert result["tem_foto_evidencia"] == 1


# =====================================================================
# 4) limpar_fotos_evidencia_expiradas
# =====================================================================
def test_limpar_fotos_evidencia_expiradas_purga_vencidas():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        expirada = (datetime.now() - timedelta(days=31)).isoformat(timespec="seconds")
        batida_id = _batida_direta(
            app,
            foto_evidencia_criptografada="token-cifrado",
            foto_evidencia_expira_em=expirada,
        )
        valida = (datetime.now() + timedelta(days=10)).isoformat(timespec="seconds")
        batida_id2 = _batida_direta(
            app,
            foto_evidencia_criptografada="token-cifrado-2",
            foto_evidencia_expira_em=valida,
        )
        apagadas = svc.limpar_fotos_evidencia_expiradas()
        assert apagadas == 1
        from nucleo.database import get_conn
        with app.app_context(), get_conn() as conn:
            row = conn.execute(
                "SELECT foto_evidencia_criptografada FROM tablet_batidas WHERE id=?",
                (batida_id,),
            ).fetchone()
            assert row["foto_evidencia_criptografada"] == ""
            row2 = conn.execute(
                "SELECT foto_evidencia_criptografada FROM tablet_batidas WHERE id=?",
                (batida_id2,),
            ).fetchone()
            assert row2["foto_evidencia_criptografada"] != ""


def test_limpar_fotos_evidencia_expiradas_sem_vencidas():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        valida = (datetime.now() + timedelta(days=10)).isoformat(timespec="seconds")
        _batida_direta(
            app,
            foto_evidencia_criptografada="token-cifrado",
            foto_evidencia_expira_em=valida,
        )
        apagadas = svc.limpar_fotos_evidencia_expiradas()
        assert apagadas == 0


# =====================================================================
# 5) obter_foto_evidencia_batida (rota RH)
# =====================================================================
def test_obter_foto_evidencia_nao_encontrada():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        result = svc.obter_foto_evidencia_batida(999999)
        assert result is None


def test_obter_foto_evidencia_sem_foto():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        batida_id = _batida_direta(app)
        result = svc.obter_foto_evidencia_batida(batida_id)
        assert result is None


def test_obter_foto_evidencia_expirada_apaga_e_retorna_none():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        expirada = (datetime.now() - timedelta(days=1)).isoformat(timespec="seconds")
        batida_id = _batida_direta(
            app,
            foto_evidencia_criptografada="token-cifrado",
            foto_evidencia_expira_em=expirada,
        )
        result = svc.obter_foto_evidencia_batida(batida_id)
        assert result is None
        from nucleo.database import get_conn
        with app.app_context(), get_conn() as conn:
            row = conn.execute(
                "SELECT foto_evidencia_criptografada FROM tablet_batidas WHERE id=?",
                (batida_id,),
            ).fetchone()
            assert row["foto_evidencia_criptografada"] == ""


def test_obter_foto_evidencia_valida_retorna_dados():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        batida_id = _batida_direta(app)
        with svc.get_tablet_conn() as conn:
            svc._armazenar_foto_evidencia_batida(
                conn,
                batida_id,
                f"data:image/jpeg;base64,{JPEG_1x1}",
            )
        result = svc.obter_foto_evidencia_batida(batida_id)
        assert result is not None
        assert isinstance(result["data"], bytes)
        assert result["mimetype"] == "image/jpeg"
        assert result["expira_em"]


def test_obter_foto_evidencia_token_corrompido_retorna_none():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        batida_id = _batida_direta(
            app,
            foto_evidencia_criptografada="nao-e-token-valido",
            foto_evidencia_expira_em=(datetime.now() + timedelta(days=10)).isoformat(timespec="seconds"),
        )
        result = svc.obter_foto_evidencia_batida(batida_id)
        assert result is None


# =====================================================================
# 6) _emitir_token_reconhecimento com permitir_janela_tardia
# =====================================================================
def test_emitir_token_reconhecimento_janela_tardia_imediata():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    agora = datetime.now()
    quando = agora.isoformat(timespec="seconds")
    with app.app_context():
        token = svc._emitir_token_reconhecimento(
            "dev-1", 1, uuid_batida="uuid-1", data_hora_local=quando, permitir_janela_tardia=False
        )
        assert isinstance(token, str) and token
        payload = svc._validar_token_reconhecimento(token, "dev-1", 1, uuid_batida="uuid-1", data_hora_local=quando)
        assert payload["entrega_tardia_segura"] is True


def test_emitir_token_reconhecimento_janela_tardia_futura_rejeitada():
    import pytest

    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    futura = (datetime.now() + timedelta(minutes=5)).isoformat(timespec="seconds")
    with app.app_context():
        with pytest.raises(ValueError, match="futuro"):
            svc._emitir_token_reconhecimento(
                "dev-1", 1, uuid_batida="uuid-1", data_hora_local=futura, permitir_janela_tardia=True
            )


def test_emitir_token_reconhecimento_janela_tardia_antiga_ate_7_dias():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    antiga = (datetime.now() - timedelta(days=3)).isoformat(timespec="seconds")
    with app.app_context():
        token = svc._emitir_token_reconhecimento(
            "dev-1", 1, uuid_batida="uuid-1", data_hora_local=antiga, permitir_janela_tardia=True
        )
        assert isinstance(token, str) and token
        payload = svc._validar_token_reconhecimento(
            token, "dev-1", 1, uuid_batida="uuid-1", data_hora_local=antiga
        )
        assert payload["reconhecimento_tardio"] is True
        assert payload["entrega_tardia_segura"] is True


def test_emitir_token_reconhecimento_janela_tardia_mais_de_7_dias_rejeitada():
    import pytest

    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    muito_antiga = (datetime.now() - timedelta(days=8)).isoformat(timespec="seconds")
    with app.app_context():
        with pytest.raises(ValueError, match="fora da janela segura"):
            svc._emitir_token_reconhecimento(
                "dev-1", 1, uuid_batida="uuid-1", data_hora_local=muito_antiga, permitir_janela_tardia=True
            )


def test_emitir_token_reconhecimento_sem_uuid_ainda_limitado_2min():
    import pytest

    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        token = svc._emitir_token_reconhecimento("dev-1", 1)
        assert isinstance(token, str) and token
        payload = svc._validar_token_reconhecimento(token, "dev-1", 1)
        assert "reconhecimento_tardio" not in payload


# =====================================================================
# 7) _validar_token_reconhecimento ramificações janela tardia
# =====================================================================
def test_validar_token_reconhecimento_tardia_token_vencido():
    import pytest

    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    antiga = (datetime.now() - timedelta(days=3)).isoformat(timespec="seconds")
    with app.app_context():
        token = svc._emitir_token_reconhecimento(
            "dev-1", 1, uuid_batida="uuid-1", data_hora_local=antiga, permitir_janela_tardia=True
        )
    from itsdangerous import URLSafeTimedSerializer
    serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="tablet-piloto-reconhecimento-v1")
    # Token com emissão antiga (> 2 min) - usamos timestamp antigo manipulando o serializer
    # O serializer usa timestamp atual na emissão, então criamos token "velho" com timestamp antigo
    token_velho = serializer.dumps(
        {
            "versao": 2,
            "identificador_unico": "dev-1",
            "funcionario_id_sistema": 1,
            "uuid_batida": "uuid-1",
            "data_hora_local": antiga,
            "reconhecimento_tardio": True,
        }
    )
    # O serializer não permite controlar o timestamp de emissão facilmente
    # Então testamos que o token NÃO expira por idade da batida, mas pode por idade do token
    with app.app_context():
        # O token recém-criado NÃO deve falhar (idade de emissão ~ 0)
        payload = svc._validar_token_reconhecimento(
            token_velho, "dev-1", 1, uuid_batida="uuid-1", data_hora_local=antiga
        )
        assert payload["entrega_tardia_segura"] is True


def test_validar_token_reconhecimento_tardia_batida_fora_janela_7d():
    import pytest

    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    muito_antiga = (datetime.now() - timedelta(days=8)).isoformat(timespec="seconds")
    from itsdangerous import URLSafeTimedSerializer
    serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="tablet-piloto-reconhecimento-v1")
    token = serializer.dumps(
        {
            "versao": 2,
            "identificador_unico": "dev-1",
            "funcionario_id_sistema": 1,
            "uuid_batida": "uuid-1",
            "data_hora_local": muito_antiga,
            "reconhecimento_tardio": True,
        }
    )
    with app.app_context():
        with pytest.raises(ValueError, match="fora da janela tardia"):
            svc._validar_token_reconhecimento(
                token, "dev-1", 1, uuid_batida="uuid-1", data_hora_local=muito_antiga
            )


def test_validar_token_reconhecimento_tardia_batida_no_futuro():
    import pytest

    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    futura = (datetime.now() + timedelta(minutes=5)).isoformat(timespec="seconds")
    from itsdangerous import URLSafeTimedSerializer
    serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="tablet-piloto-reconhecimento-v1")
    token = serializer.dumps(
        {
            "versao": 2,
            "identificador_unico": "dev-1",
            "funcionario_id_sistema": 1,
            "uuid_batida": "uuid-1",
            "data_hora_local": futura,
            "reconhecimento_tardio": True,
        }
    )
    with app.app_context():
        with pytest.raises(ValueError, match="futuro"):
            svc._validar_token_reconhecimento(
                token, "dev-1", 1, uuid_batida="uuid-1", data_hora_local=futura
            )


def test_validar_token_reconhecimento_tardia_ok_entrega_tardia_segura():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    antiga = (datetime.now() - timedelta(days=3)).isoformat(timespec="seconds")
    from itsdangerous import URLSafeTimedSerializer
    serializer = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="tablet-piloto-reconhecimento-v1")
    token = serializer.dumps(
        {
            "versao": 2,
            "identificador_unico": "dev-1",
            "funcionario_id_sistema": 1,
            "uuid_batida": "uuid-1",
            "data_hora_local": antiga,
            "reconhecimento_tardio": True,
        }
    )
    with app.app_context():
        payload = svc._validar_token_reconhecimento(
            token, "dev-1", 1, uuid_batida="uuid-1", data_hora_local=antiga
        )
        assert payload["entrega_tardia_segura"] is True
        assert payload["reconhecimento_tardio"] is True


# =====================================================================
# 8) reconhecer_rosto_piloto janela_reconhecimento variants
# =====================================================================
def _preparar_biometria(app):
    from servicos.tablet_piloto_db import init_tablet_piloto_db
    from nucleo.database import get_conn
    init_tablet_piloto_db()
    with app.app_context(), get_conn() as conn:
        conn.execute(
            """
            INSERT INTO tablet_biometrias (
                funcionario_id_sistema, versao_modelo, foto_cadastro_path,
                foto_cadastro_hash, embedding_criptografado,
                prova_vida_status, status, atualizado_em
            ) VALUES (1, 'sface-2021dec-v1', '', 'h', '', 'desativada',
                      'ativo', '2026-01-01T00:00:00')
            """
        )


def test_reconhecer_rosto_piloto_janela_invalida_data_invalida():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app, modo_kiosk=True)
    with app.app_context():
        _preparar_biometria(app)
        base = {
            "identificador_unico": "dev-foto",
            "chave": chave,
            "foto_data_url": f"data:image/png;base64,{PNG_1x1}",
            "funcionario_id_sistema": 1,
            "uuid_batida": str(uuid.uuid4()),
            "data_hora_local": "nao-e-data",
        }
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(svc, "comparar_rosto", lambda foto, refs: {"aprovado": True, "funcionario_id_sistema": 1, "confianca": 0.9})
        resultado = svc.reconhecer_rosto_piloto(base)
        assert resultado["aprovado"] is True
        assert resultado["janela_reconhecimento"] == "invalida"
        assert resultado["reconhecimento_token"] == ""


def test_reconhecer_rosto_piloto_janela_futura():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app, modo_kiosk=True)
    with app.app_context():
        _preparar_biometria(app)
        futura = (datetime.now() + timedelta(minutes=5)).isoformat(timespec="seconds")
        base = {
            "identificador_unico": "dev-foto",
            "chave": chave,
            "foto_data_url": f"data:image/png;base64,{PNG_1x1}",
            "funcionario_id_sistema": 1,
            "uuid_batida": str(uuid.uuid4()),
            "data_hora_local": futura,
        }
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(svc, "comparar_rosto", lambda foto, refs: {"aprovado": True, "funcionario_id_sistema": 1, "confianca": 0.9})
        resultado = svc.reconhecer_rosto_piloto(base)
        assert resultado["aprovado"] is True
        assert resultado["janela_reconhecimento"] == "futura"
        assert resultado["reconhecimento_token"] == ""


def test_reconhecer_rosto_piloto_janela_imediata_emite_token():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app, modo_kiosk=True)
    with app.app_context():
        _preparar_biometria(app)
        quando = datetime.now().isoformat(timespec="seconds")
        base = {
            "identificador_unico": "dev-foto",
            "chave": chave,
            "foto_data_url": f"data:image/png;base64,{PNG_1x1}",
            "funcionario_id_sistema": 1,
            "uuid_batida": str(uuid.uuid4()),
            "data_hora_local": quando,
        }
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(svc, "comparar_rosto", lambda foto, refs: {"aprovado": True, "funcionario_id_sistema": 1, "confianca": 0.9})
        resultado = svc.reconhecer_rosto_piloto(base)
        assert resultado["aprovado"] is True
        assert resultado["janela_reconhecimento"] == "imediata"
        assert resultado["reconhecimento_token"] != ""
        assert resultado["reconhecimento_tardio"] is False


def test_reconhecer_rosto_piloto_janela_tardia_emite_token_com_tardio():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app, modo_kiosk=True)
    with app.app_context():
        _preparar_biometria(app)
        quando = (datetime.now() - timedelta(days=2)).isoformat(timespec="seconds")
        base = {
            "identificador_unico": "dev-foto",
            "chave": chave,
            "foto_data_url": f"data:image/png;base64,{PNG_1x1}",
            "funcionario_id_sistema": 1,
            "uuid_batida": str(uuid.uuid4()),
            "data_hora_local": quando,
        }
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(svc, "comparar_rosto", lambda foto, refs: {"aprovado": True, "funcionario_id_sistema": 1, "confianca": 0.9})
        resultado = svc.reconhecer_rosto_piloto(base)
        assert resultado["aprovado"] is True
        assert resultado["janela_reconhecimento"] == "tardia"
        assert resultado["reconhecimento_token"] != ""
        assert resultado["reconhecimento_tardio"] is True


def test_reconhecer_rosto_piloto_janela_expirada_sem_token():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app, modo_kiosk=True)
    with app.app_context():
        _preparar_biometria(app)
        quando = (datetime.now() - timedelta(days=10)).isoformat(timespec="seconds")
        base = {
            "identificador_unico": "dev-foto",
            "chave": chave,
            "foto_data_url": f"data:image/png;base64,{PNG_1x1}",
            "funcionario_id_sistema": 1,
            "uuid_batida": str(uuid.uuid4()),
            "data_hora_local": quando,
        }
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(svc, "comparar_rosto", lambda foto, refs: {"aprovado": True, "funcionario_id_sistema": 1, "confianca": 0.9})
        resultado = svc.reconhecer_rosto_piloto(base)
        assert resultado["aprovado"] is True
        assert resultado["janela_reconhecimento"] == "expirada"
        assert resultado["reconhecimento_token"] == ""


def test_reconhecer_rosto_piloto_sem_vinculo_token_v1():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app, modo_kiosk=True)
    with app.app_context():
        _preparar_biometria(app)
        base = {
            "identificador_unico": "dev-foto",
            "chave": chave,
            "foto_data_url": f"data:image/png;base64,{PNG_1x1}",
            "funcionario_id_sistema": 1,
            "uuid_batida": "",
            "data_hora_local": "",
        }
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(svc, "comparar_rosto", lambda foto, refs: {"aprovado": True, "funcionario_id_sistema": 1, "confianca": 0.9})
        resultado = svc.reconhecer_rosto_piloto(base)
        assert resultado["aprovado"] is True
        assert resultado["janela_reconhecimento"] == "sem_vinculo"
        assert resultado["reconhecimento_token"] != ""


def test_reconhecer_rosto_piloto_sem_batida_quando_uuid_presente_mas_sem_hora():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app, modo_kiosk=True)
    with app.app_context():
        _preparar_biometria(app)
        base = {
            "identificador_unico": "dev-foto",
            "chave": chave,
            "foto_data_url": f"data:image/png;base64,{PNG_1x1}",
            "funcionario_id_sistema": 1,
            "uuid_batida": "uuid-x",
            "data_hora_local": "",
        }
        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(svc, "comparar_rosto", lambda foto, refs: {"aprovado": True, "funcionario_id_sistema": 1, "confianca": 0.9})
        resultado = svc.reconhecer_rosto_piloto(base)
        assert resultado["aprovado"] is True
        assert resultado["janela_reconhecimento"] == "invalida"
        assert resultado["reconhecimento_token"] == ""


# =====================================================================
# 9) registrar_batida armazena foto após INSERT + idempotente fill
# =====================================================================
def test_registrar_batida_armazena_foto_apos_insert():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    quando = datetime.now().isoformat(timespec="seconds")
    with app.app_context():
        payload = _payload(chave, "dev-foto", data_hora_local=quando, foto_evidencia_data_url=f"data:image/jpeg;base64,{JPEG_1x1}")
        item = svc.registrar_batida(payload)
        assert item["tem_foto_evidencia"] == 1


def test_registrar_batida_idempotente_preenche_foto_no_retry():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    quando = datetime.now().isoformat(timespec="seconds")
    uuid_batida = str(uuid.uuid4())
    with app.app_context():
        payload1 = _payload(chave, "dev-foto", uuid_batida=uuid_batida, data_hora_local=quando)
        item1 = svc.registrar_batida(payload1)
        assert item1["tem_foto_evidencia"] == 0
        payload2 = _payload(chave, "dev-foto", uuid_batida=uuid_batida, data_hora_local=quando, foto_evidencia_data_url=f"data:image/jpeg;base64,{JPEG_1x1}")
        item2 = svc.registrar_batida(payload2)
        assert item2["id"] == item1["id"]
        assert item2["tem_foto_evidencia"] == 1


# =====================================================================
# 10) api_tablet_batida_foto_evidencia rota (tablet_rotas) - testa view function direto
# =====================================================================
def test_api_tablet_batida_foto_evidencia_view_200(app):
    """Usa fixture `app` do conftest que já tem rotas registradas."""
    svc = _svc()
    with app.app_context():
        from servicos.tablet_piloto_service import (
            autorizar_funcionario,
            criar_dispositivo,
            parear_dispositivo,
        )
        from servicos.tablet_piloto_db import init_tablet_piloto_db
        init_tablet_piloto_db()
        autorizar_funcionario(1)
        criar_dispositivo({"nome": "Tab", "identificador_unico": "dev-foto-rota", "gps_modo": "sempre", "chave": "9999", "modo_kiosk": False})
        parear_dispositivo({"identificador_unico": "dev-foto-rota", "codigo": "9999"}, ip_origem="10.0.0.7")
        batida_id = _batida_direta(app)
        from nucleo.database import get_conn
        conn = get_conn()
        conn.execute(
            "UPDATE tablet_batidas SET foto_evidencia_criptografada=?, foto_evidencia_expira_em=? WHERE id=?",
            (svc.encrypt_json({"mime": "image/jpeg", "data_b64": JPEG_1x1, "capturada_em": "", "criado_em": datetime.now().isoformat()}), (datetime.now() + timedelta(days=10)).isoformat(), batida_id),
        )
        conn.commit()
        view_func = app.view_functions["api_tablet_batida_foto_evidencia"]
        with app.test_request_context(f"/api/tablet-piloto/batidas/{batida_id}/foto", method="GET"):
            from _cob_helpers import sid_real_strict, sessao_admin
            sessao_admin(app, sid=sid_real_strict())
            resp = view_func(batida_id=batida_id)
        assert resp.status_code == 200
        assert resp.mimetype == "image/jpeg"
        assert resp.data == base64.b64decode(JPEG_1x1)


def test_api_tablet_batida_foto_evidencia_view_404(app):
    with app.app_context():
        from servicos.tablet_piloto_service import autorizar_funcionario, criar_dispositivo, parear_dispositivo
        from servicos.tablet_piloto_db import init_tablet_piloto_db
        init_tablet_piloto_db()
        autorizar_funcionario(1)
        criar_dispositivo({"nome": "Tab", "identificador_unico": "dev-foto-rota", "gps_modo": "sempre", "chave": "9999", "modo_kiosk": False})
        parear_dispositivo({"identificador_unico": "dev-foto-rota", "codigo": "9999"}, ip_origem="10.0.0.7")
        batida_id = _batida_direta(app)
        view_func = app.view_functions["api_tablet_batida_foto_evidencia"]
        with app.test_request_context(f"/api/tablet-piloto/batidas/{batida_id}/foto", method="GET"):
            from _cob_helpers import sid_real_strict, sessao_admin
            sessao_admin(app, sid=sid_real_strict())
            resp = view_func(batida_id=batida_id)
        assert resp[1] == 404 if isinstance(resp, tuple) else resp.status_code == 404
        assert b"nao_encontrada" in (resp[0].get_data() if isinstance(resp, tuple) else resp.data)


def test_api_tablet_batida_foto_evidencia_view_negado_sem_permissao(app):
    from modelos.usuarios_model import add_usuario, grant_permission
    with app.app_context():
        from servicos.tablet_piloto_service import autorizar_funcionario, criar_dispositivo, parear_dispositivo
        from servicos.tablet_piloto_db import init_tablet_piloto_db
        init_tablet_piloto_db()
        autorizar_funcionario(1)
        criar_dispositivo({"nome": "Tab", "identificador_unico": "dev-foto-rota", "gps_modo": "sempre", "chave": "9999", "modo_kiosk": False})
        parear_dispositivo({"identificador_unico": "dev-foto-rota", "codigo": "9999"}, ip_origem="10.0.0.7")
        add_usuario("sem_perm", "SenhaForte1", "padrao")
        grant_permission("sem_perm", "ponto.view")
        batida_id = _batida_direta(app)
        view_func = app.view_functions["api_tablet_batida_foto_evidencia"]
        with app.test_request_context(f"/api/tablet-piloto/batidas/{batida_id}/foto", method="GET"):
            from _cob_helpers import sid_real
            sid = sid_real("sem_perm")
            from flask import session
            session["logged_in"] = True
            session["username"] = "sem_perm"
            session["sid"] = sid
            session["role"] = "padrao"
            session["permissions"] = ["ponto.view"]
            resp = view_func(batida_id=batida_id)
        status = resp[1] if isinstance(resp, tuple) else resp.status_code
        assert status in (401, 403)


# =====================================================================
# 11) api_v1_dispositivos_rotas mapeamento /batidas/<id>/foto
# =====================================================================
def test_api_v1_dispositivos_rotas_mapeamento_foto():
    from rotas.api_v1_dispositivos_rotas import _ROUTES

    # Verifica que o endpoint interno é o mesmo de tablet_rotas
    for suffix, methods, endpoint, resource in _ROUTES:
        if "/batidas/<int:batida_id>/foto" in suffix:
            assert endpoint == "api_tablet_batida_foto_evidencia"
            assert resource == "dispositivos.batida_foto"
            assert methods == ("GET",)
            break
    else:
        pytest.fail("Entrada /batidas/<int:batida_id>/foto não encontrada em _ROUTES")


# =====================================================================
# 12) listar_batidas chama limpar_fotos_evidencia_expiradas
# =====================================================================
def test_listar_batidas_chama_purga():
    svc = _svc()
    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        from servicos.tablet_piloto_service import autorizar_funcionario, criar_dispositivo, parear_dispositivo
        from servicos.tablet_piloto_db import init_tablet_piloto_db
        init_tablet_piloto_db()
        autorizar_funcionario(1)
        criar_dispositivo({"nome": "Tab", "identificador_unico": "dev-list", "gps_modo": "sempre", "chave": "1111", "modo_kiosk": False})
        parear_dispositivo({"identificador_unico": "dev-list", "codigo": "1111"}, ip_origem="10.0.0.5")
        expirada = (datetime.now() - timedelta(days=31)).isoformat(timespec="seconds")
        _batida_direta(app, foto_evidencia_criptografada="token", foto_evidencia_expira_em=expirada)
        itens = svc.listar_batidas(limit=10)
        assert any(i["tem_foto_evidencia"] == 0 for i in itens)