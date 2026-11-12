"""ECDSA real: autoridade histórica, relógio, GPS e nonce em base sintética."""

import base64
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from servicos import kiosk_offline_facial_service as offline
from servicos.tablet_piloto_db import get_tablet_conn
from tests.test_cob_offline_validacao import (
    _ctx,
    _dispositivo_dict,
    _jwk_e_privada,
    _payload_prova,
    _provisionar,
)


@pytest.fixture
def provisionado(monkeypatch):
    from app import create_app

    # Helper existente semeia funcionários/biometria sintéticos e banco temporário.
    _ctx()
    app = create_app({"TESTING": True})
    provision, private, credential = _provisionar(app)
    emitted = datetime.fromisoformat(provision["emitido_em"])
    clock = [emitted]
    monkeypatch.setattr(offline, "_now", lambda: clock[0])
    with app.app_context():
        yield app, provision, private, credential, emitted, clock


def signed_payload(state, capture=None, anchor=None, **updates):
    app, provision, private, _credential, emitted, _clock = state
    capture = capture or emitted
    anchor = anchor or capture
    return _payload_prova(app, provision, private,
                          data_hora_local=capture.isoformat(timespec="seconds"),
                          ultima_hora_servidor_conhecida=anchor.isoformat(timespec="seconds"), **updates)[0]


def audit(device, action, at, details=None):
    # Auditoria SQLite é UTC; captura/provisionamento usam horário local.
    timestamp = at.astimezone(UTC).isoformat(timespec="seconds") if isinstance(at, datetime) else at
    with get_tablet_conn() as conn:
        conn.execute("INSERT INTO tablet_auditoria(entidade, entidade_id, acao, detalhes_json, criado_em) VALUES ('dispositivo', ?, ?, ?, ?)",
                     (str(device["id"]), action, json.dumps(details) if not isinstance(details, str) else details, timestamp))


def mutation_counts():
    with get_tablet_conn() as conn:
        return tuple(conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                     for table in ("registros_ponto", "tablet_batidas", "tablet_offline_nonces"))


def test_entrega_tardia_respeita_expiracao_da_captura_nao_da_entrega(provisionado):
    app, provision, _private, _credential, emitted, clock = provisionado
    device = _dispositivo_dict(app)
    expires = datetime.fromisoformat(provision["expira_em"])
    clock[0] = expires + timedelta(days=30)
    payload = signed_payload(provisionado, capture=emitted + timedelta(hours=1))
    before = mutation_counts()
    result = offline.validar_batida_kiosk_offline(payload, device)
    assert result["provision_id"] == provision["provision_id"]
    assert result["prova_evidencia"]["identidade_assinada_quiosque"] is True
    assert result["capturado_antes_corte_autorizacao"] is False
    assert mutation_counts() == before  # Validação não reserva nonce nem grava ponto.


@pytest.mark.parametrize("case", ["captura_expirada", "captura_anterior", "captura_futura", "ancora_futura", "ancora_antiga", "ancora_apos_captura"])
def test_limites_temporais_rejeitam_prova_assinada_sem_escrita(provisionado, case):
    app, provision, _private, _credential, emitted, clock = provisionado
    expires = datetime.fromisoformat(provision["expira_em"])
    clock[0] = emitted + timedelta(hours=1)
    capture = emitted
    anchor = emitted
    error = ValueError
    message = "Ancora de tempo incoerente"
    if case == "captura_expirada":
        capture = anchor = expires + timedelta(seconds=1)
        clock[0] = expires + timedelta(hours=1)
        error, message = PermissionError, "expirado"
    elif case == "captura_anterior":
        capture = anchor = emitted - timedelta(minutes=5, seconds=1)
        error, message = PermissionError, "expirado"
    elif case == "captura_futura":
        capture = emitted + timedelta(hours=2)
        message = "Horario futuro"
    elif case == "ancora_futura":
        clock[0] = emitted
        capture = emitted + timedelta(minutes=3)
        anchor = emitted + timedelta(minutes=6)
        message = "Ancora de tempo do quiosque"
    elif case == "ancora_antiga":
        anchor = emitted - timedelta(minutes=6)
    else:
        anchor = capture + timedelta(minutes=6)
    payload = signed_payload(provisionado, capture=capture, anchor=anchor)
    before = mutation_counts()
    with pytest.raises(error, match=message):
        offline.validar_batida_kiosk_offline(payload, _dispositivo_dict(app))
    assert mutation_counts() == before


def test_confianca_nao_finita_e_metrica_derivada_nao_sao_aceitas(provisionado):
    app = provisionado[0]
    device = _dispositivo_dict(app)
    before = mutation_counts()
    for value in ("nao-numero", "nan", "inf", "-inf", "0.4499", "1.0001"):
        payload = signed_payload(provisionado)
        payload["confianca"] = value
        with pytest.raises(ValueError, match="Confianca facial offline invalida"):
            offline.validar_batida_kiosk_offline(payload, device)
    for value in ("nao-inteiro", 899999):
        payload = signed_payload(provisionado)
        payload["offline_pacote"]["dados"]["confianca_ppm"] = value
        with pytest.raises(ValueError, match="Metrica facial offline invalida|corresponde a confianca"):
            offline.validar_batida_kiosk_offline(payload, device)
    payload = signed_payload(provisionado)
    payload["offline_pacote"]["dados"]["status_revisao_derivado"] = "aprovado"
    with pytest.raises(ValueError, match="Status derivado"):
        offline.validar_batida_kiosk_offline(payload, device)
    assert mutation_counts() == before


def test_chave_revogada_aceita_so_captura_anterior_ao_corte(provisionado):
    app, provision, _private, _credential, emitted, clock = provisionado
    clock[0] = emitted + timedelta(hours=2)
    device = _dispositivo_dict(app)
    cut = emitted + timedelta(hours=1)
    audit(device, "revogar", cut)
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_offline_provisionamentos SET status='revogado' WHERE provision_id=?", (provision["provision_id"],))
        conn.execute("UPDATE tablet_dispositivos SET offline_chave_publica_fingerprint=? WHERE id=?", ("f" * 64, device["id"]))
    device = _dispositivo_dict(app)
    old = signed_payload(provisionado, capture=cut - timedelta(seconds=1))
    result = offline.validar_batida_kiosk_offline(old, device)
    assert result["capturado_antes_corte_autorizacao"] is True
    assert result["corte_autorizacao_motivo"] == "revogar"
    assert result["corte_autorizacao_em"] == cut.isoformat(timespec="seconds")
    with pytest.raises(PermissionError, match="depois do corte"):
        offline.validar_batida_kiosk_offline(signed_payload(provisionado, capture=cut + timedelta(seconds=1)), device)
    assert mutation_counts() == (0, 0, 0)


def test_revogacao_sem_corte_historico_nao_permite_contornar_chave(provisionado):
    app, provision, _private, _credential, _emitted, _clock = provisionado
    device = _dispositivo_dict(app)
    device["offline_chave_publica_fingerprint"] = "f" * 64
    with pytest.raises(PermissionError, match="Chave forte.*revogada"):
        offline.validar_batida_kiosk_offline(signed_payload(provisionado), device)
    device = _dispositivo_dict(app)
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_offline_provisionamentos SET status='revogado' WHERE provision_id=?", (provision["provision_id"],))
    with pytest.raises(PermissionError, match="inexistente ou revogado"):
        offline.validar_batida_kiosk_offline(signed_payload(provisionado), device)


def test_reserva_nonce_pertence_a_transacao_e_replay_e_bloqueado(provisionado):
    app = provisionado[0]
    device = _dispositivo_dict(app)
    payload = signed_payload(provisionado)
    validation = offline.validar_batida_kiosk_offline(payload, device)
    with pytest.raises(RuntimeError, match="falha apos reserva"), get_tablet_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        offline.reservar_nonce_offline(conn, device["id"], payload["uuid_batida"], validation)
        raise RuntimeError("falha apos reserva")
    assert mutation_counts() == (0, 0, 0)
    with get_tablet_conn() as conn:
        offline.reservar_nonce_offline(conn, device["id"], payload["uuid_batida"], validation)
    assert mutation_counts() == (0, 0, 1)
    with get_tablet_conn() as conn, pytest.raises(ValueError, match="Replay"):
        offline.reservar_nonce_offline(conn, device["id"], payload["uuid_batida"], validation)
    assert mutation_counts() == (0, 0, 1)


def add_next_provision(provision, emitted, *, fingerprint, gps_hash=None):
    """Semeia só metadados de autoridade; a prova validada segue sendo a original."""
    with get_tablet_conn() as conn:
        row = dict(conn.execute("SELECT * FROM tablet_offline_provisionamentos WHERE provision_id=?", (provision["provision_id"],)).fetchone())
        row.update(provision_id=str(uuid4()), emitido_em=emitted, chave_publica_fingerprint=fingerprint,
                   gps_fixo_hash=gps_hash or row["gps_fixo_hash"], status="ativo")
        keys = [key for key in row if key != "id"]
        cursor = conn.execute(f"INSERT INTO tablet_offline_provisionamentos ({','.join(keys)}) VALUES ({','.join('?' for _ in keys)})", [row[key] for key in keys])
        row["id"] = cursor.lastrowid
    return row


def test_corte_escolhe_primeiro_evento_valido_ou_nova_chave(provisionado):
    app, provision, _private, _credential, emitted, _clock = provisionado
    device = _dispositivo_dict(app)
    with get_tablet_conn() as conn:
        row = dict(conn.execute("SELECT * FROM tablet_offline_provisionamentos WHERE provision_id=?", (provision["provision_id"],)).fetchone())
    audit(device, "revogar", "data-invalida")
    audit(device, "salvar", emitted - timedelta(minutes=1))
    assert offline._capture_authority_cut(device, row) == (None, "")
    jwk, _new_private = _jwk_e_privada()
    fingerprint = offline._sha256_text(offline._canonical_json(jwk))
    add_next_provision(provision, "data-invalida", fingerprint=fingerprint)
    assert offline._capture_authority_cut(device, row) == (None, "")
    # Mesmo registro novo, agora com timestamp válido, precede a revogação.
    cut = emitted + timedelta(minutes=30)
    with get_tablet_conn() as conn:
        conn.execute("UPDATE tablet_offline_provisionamentos SET emitido_em=? WHERE chave_publica_fingerprint=?", (cut.isoformat(), fingerprint))
    audit(device, "revogar", emitted + timedelta(hours=1))
    assert offline._capture_authority_cut(device, row) == (cut, "provisionar_nova_chave_offline")


def test_gps_historico_e_recuperacao_atual_terminam_no_novo_provisionamento(provisionado):
    app, provision, _private, _credential, emitted, clock = provisionado
    old_device = _dispositivo_dict(app)
    cut = emitted + timedelta(hours=1)
    clock[0] = emitted + timedelta(hours=4)
    with get_tablet_conn() as conn:
        fingerprint = conn.execute("SELECT chave_publica_fingerprint FROM tablet_offline_provisionamentos WHERE provision_id=?", (provision["provision_id"],)).fetchone()[0]
        conn.execute("UPDATE tablet_dispositivos SET gps_latitude_fixa=-22.0, gps_longitude_fixa=-45.0, gps_localizacao_fixa_em=? WHERE id=?", (cut.isoformat(), old_device["id"]))
        conn.execute("UPDATE tablet_offline_provisionamentos SET status='revogado' WHERE provision_id=?", (provision["provision_id"],))
    device = _dispositivo_dict(app)
    audit(device, "configurar_gps", cut, {"localizacao_redefinida": True, "gps_modo": "fixo"})
    # Entradas mais novas inválidas não autorizam nem bloqueiam sozinhas o histórico.
    for at, details in [(cut, "{invalido"), (cut, []), (cut, {"gps_modo": "sempre"}),
                        ("invalido", {"localizacao_redefinida": True, "gps_modo": "fixo"}),
                        (emitted - timedelta(minutes=6), {"localizacao_redefinida": True, "gps_modo": "fixo"})]:
        audit(device, "configurar_gps", at, details)
    old_gps = {"localizacao_status": "obtida", "latitude": old_device["gps_latitude_fixa"],
               "longitude": old_device["gps_longitude_fixa"], "localizacao_capturada_em": old_device["gps_localizacao_fixa_em"]}
    current_gps = {"localizacao_status": "obtida", "latitude": -22.0, "longitude": -45.0, "localizacao_capturada_em": cut.isoformat()}
    old_payload = signed_payload(provisionado, capture=cut - timedelta(minutes=10), **old_gps)
    historical = offline.validar_batida_kiosk_offline(old_payload, device)
    assert historical["gps_provisionamento_historico"] is True
    assert historical["gps_localizacao_atual_recuperada"] is False
    assert historical["gps_redefinido_em"] == cut.isoformat(timespec="seconds")
    current_payload = signed_payload(provisionado, capture=cut + timedelta(minutes=10), **current_gps)
    recovered = offline.validar_batida_kiosk_offline(current_payload, device)
    assert recovered["gps_provisionamento_historico"] is False
    assert recovered["gps_localizacao_atual_recuperada"] is True
    # Provisionamento em GPS alheio é ignorado; o atual ainda futuro não vale para captura anterior.
    add_next_provision(provision, (cut + timedelta(minutes=20)).isoformat(), fingerprint=fingerprint, gps_hash="b" * 64)
    add_next_provision(provision, (cut + timedelta(hours=1)).isoformat(), fingerprint=fingerprint, gps_hash=offline._gps_fixed_hash(device))
    assert offline.validar_batida_kiosk_offline(current_payload, device)["gps_localizacao_atual_recuperada"] is True
    with pytest.raises(PermissionError, match="Localizacao fixa do quiosque mudou"):
        offline.validar_batida_kiosk_offline(signed_payload(provisionado, capture=cut + timedelta(minutes=61), **current_gps), device)
    with pytest.raises(PermissionError, match="Localizacao fixa do quiosque mudou"):
        offline.validar_batida_kiosk_offline(signed_payload(provisionado, capture=cut + timedelta(minutes=10), **{**current_gps, "latitude": -10.0}), device)
    assert mutation_counts() == (0, 0, 0)


def resign(payload, private):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    proof = payload["offline_pacote"]["dados"]
    signature = private.sign(offline._canonical_json(proof).encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(signature)
    payload["offline_pacote"]["assinatura"] = base64.urlsafe_b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")).rstrip(b"=").decode()


def test_vinculos_da_prova_e_token_sao_verificados_sem_gravar(provisionado):
    app, _provision, private, _credential, _emitted, _clock = provisionado
    device = _dispositivo_dict(app)
    cases = [
        ("timezone_dispositivo", "timezone-divergente", ValueError, "corresponde aos dados"),
        ("foto_hash", "f" * 64, ValueError, "Integridade da foto"),
        ("provision_id", str(uuid4()), PermissionError, "inexistente ou revogado"),
        ("provision_token", "token-invalido", PermissionError, "Token.*invalido"),
        ("provision_token", offline._serializer().dumps({"nao": "corresponde"}), PermissionError, "Token.*divergente"),
        ("nonce", "YQ", ValueError, "Nonce da batida"),
        ("campo_desconhecido", True, ValueError, "Campos da prova"),
    ]
    for field, invalid, error, message in cases:
        payload = signed_payload(provisionado)
        payload["offline_pacote"]["dados"][field] = invalid
        resign(payload, private)
        with pytest.raises(error, match=message):
            offline.validar_batida_kiosk_offline(payload, device)
    payload = signed_payload(provisionado)
    payload["offline_pacote"]["assinatura"] = base64.urlsafe_b64encode(b"a" * 32).rstrip(b"=").decode()
    with pytest.raises(ValueError, match="Assinatura da prova"):
        offline.validar_batida_kiosk_offline(payload, device)
    payload = signed_payload(provisionado)
    payload["offline_pacote"]["dados"] = []
    with pytest.raises(ValueError, match="Dados da prova"):
        offline.validar_batida_kiosk_offline(payload, device)
    for invalid_device in ({**device, "gps_modo": "sempre"}, {**device, "gps_latitude_fixa": None}):
        with pytest.raises(PermissionError, match="localizacao fixa"):
            offline.validar_batida_kiosk_offline(signed_payload(provisionado), invalid_device)
    assert mutation_counts() == (0, 0, 0)
