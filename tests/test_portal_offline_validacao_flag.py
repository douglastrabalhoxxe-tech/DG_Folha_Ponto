"""Incremento 4 — validação da prova facial offline do PORTAL atrás da flag.

`FOLHA_PONTO_PORTAL_OFFLINE_FACIAL` (padrão desligado). Quando ligada e a prova
é de origem `portal` (device móvel, sem GPS fixo), o validador passa a aceitar
o caminho do Portal (GPS por batida) preservando todos os controles cripto.
Com a flag desligada, segue exigindo quiosque fixo (comportamento inalterado).

Prova só o PORTÃO do Portal (GPS móvel + status + chega na verificação da
prova). A prova ECDSA completa/1:N é validada no celular real (não aqui).
"""
import pytest


def _dto(**kw):
    base = {
        "origem": "portal",
        "validacao_status": "aprovado_offline",
        "modo": "offline",
    }
    base.update(kw)
    return base


DEVICE_PORTAL = {"id": 1, "modo_kiosk": 0, "gps_modo": "sempre"}


def test_flag_off_continua_exigindo_quiosque(monkeypatch):
    from servicos import kiosk_offline_facial_service as k

    monkeypatch.setattr(k, "_portal_offline_facial_enabled", lambda: False)
    with pytest.raises(PermissionError):
        k.validar_batida_kiosk_offline(_dto(), DEVICE_PORTAL)


def test_flag_on_exige_gps_movel(monkeypatch):
    from servicos import kiosk_offline_facial_service as k

    monkeypatch.setattr(k, "_portal_offline_facial_enabled", lambda: True)
    with pytest.raises(ValueError) as exc:
        k.validar_batida_kiosk_offline(_dto(localizacao_status="indisponivel"), DEVICE_PORTAL)
    assert "GPS" in str(exc.value)


def test_flag_on_gps_fora_de_faixa(monkeypatch):
    from servicos import kiosk_offline_facial_service as k

    monkeypatch.setattr(k, "_portal_offline_facial_enabled", lambda: True)
    with pytest.raises(ValueError) as exc:
        k.validar_batida_kiosk_offline(
            _dto(localizacao_status="obtida", latitude=999.0, longitude=0.0),
            DEVICE_PORTAL,
        )
    assert "faixa" in str(exc.value)


def test_flag_on_chega_na_verificacao_da_prova(monkeypatch):
    from servicos import kiosk_offline_facial_service as k

    monkeypatch.setattr(k, "_portal_offline_facial_enabled", lambda: True)
    # Passa pelos gates do Portal (GPS móvel válido) e chega na prova ECDSA,
    # que aqui está ausente => erro de "pacote de prova obrigatorio".
    with pytest.raises(ValueError) as exc:
        k.validar_batida_kiosk_offline(
            _dto(localizacao_status="obtida", latitude=-3.1, longitude=-60.0),
            DEVICE_PORTAL,
        )
    assert "prova facial offline" in str(exc.value).lower()