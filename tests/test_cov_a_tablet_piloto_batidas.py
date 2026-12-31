"""Cobertura do registro de batidas (individual, lote e idempotencia) do piloto."""

import contextlib
import os
import sqlite3
import sys
import tempfile
import uuid
from datetime import datetime, timedelta

from tests._partes import trocar_nas_partes

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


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


def _preparar(app, nome="dev-batidas", gps_modo="sempre", modo_kiosk=False):
    from servicos.tablet_piloto_service import (
        autorizar_funcionario,
        criar_dispositivo,
        parear_dispositivo,
    )

    with app.app_context():
        for fid in (1, 2):
            with contextlib.suppress(ValueError):
                autorizar_funcionario(fid)
        dispositivo_criado = criar_dispositivo(
            {
                "nome": "Tablet Batidas",
                "identificador_unico": nome,
                "gps_modo": gps_modo,
                "modo_kiosk": modo_kiosk,
            }
        )
        codigo_pareamento = dispositivo_criado["codigo_pareamento"]
        cred = parear_dispositivo(
            {"identificador_unico": nome, "codigo": codigo_pareamento},
            ip_origem="10.0.0.10",
        )
    return cred["credencial_dispositivo"]


def _payload(chave, nome, **extra):
    dados = {
        "identificador_unico": nome,
        "chave": chave,
        "uuid_batida": str(uuid.uuid4()),
        "funcionario_id_sistema": 1,
        "data_hora_local": datetime.now().isoformat(timespec="seconds"),
        "latitude": -23.5505,
        "longitude": -46.6333,
        "precisao_metros": 10,
    }
    dados.update(extra)
    return dados


def test_registrar_batida_validacoes_basicas():
    import pytest

    from servicos.tablet_piloto_service import registrar_batida

    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        with pytest.raises(ValueError, match="Dispositivo"):
            registrar_batida({})
        base = _payload(chave, "dev-batidas")
        with pytest.raises(ValueError, match="UUID"):
            registrar_batida({k: v for k, v in base.items() if k != "uuid_batida"})
        with pytest.raises(ValueError, match="Data/hora"):
            registrar_batida({k: v for k, v in base.items() if k != "data_hora_local"})
        with pytest.raises(PermissionError, match="nao autorizado"):
            registrar_batida(_payload("senha-errada", "dev-batidas"))
        with pytest.raises(ValueError, match="nao autorizado no piloto"):
            registrar_batida(_payload(chave, "dev-batidas", funcionario_id_sistema=99))
        with pytest.raises(PermissionError, match="proprio ponto"):
            registrar_batida(
                _payload(chave, "dev-batidas", funcionario_id_sistema=2),
                funcionario_id_permitido=1,
            )
        # funcionario_id_permitido preenche o funcionario quando ausente.
        sem_func = _payload(chave, "dev-batidas")
        sem_func["funcionario_id_sistema"] = None
        salva = registrar_batida(
            dict(sem_func, obra_local="Obra"), funcionario_id_permitido=1
        )
        assert salva["funcionario_id_sistema"] == 1
        assert salva["status_revisao"] == "pendente"


def test_registrar_batida_pendente_e_obra_local():
    import pytest

    from servicos.tablet_piloto_service import BatidaRecenteError, registrar_batida

    app = _ctx()
    chave = _preparar(app)
    with app.app_context():
        dados = _payload(chave, "dev-batidas")
        with pytest.raises(ValueError, match="obra/local"):
            registrar_batida(dados)
        salva = registrar_batida(_payload(chave, "dev-batidas", obra_local="Obra Norte"))
        assert salva["obra_local"] == "Obra Norte"
        assert "Obra/local: Obra Norte" in salva["observacao"]
        assert salva["localizacao_status"] == "obtida"
        with pytest.raises(BatidaRecenteError):
            registrar_batida(_payload(chave, "dev-batidas", obra_local="Obra Norte"))


def test_registrar_batida_idempotente():
    from servicos.tablet_piloto_service import registrar_batida

    app = _ctx()
    chave = _preparar(app)
    payload = _payload(chave, "dev-batidas", obra_local="Obra")
    with app.app_context():
        primeira = registrar_batida(payload)
        segunda = registrar_batida(payload)
        assert segunda["id"] == primeira["id"]
        assert segunda["uuid_batida"] == primeira["uuid_batida"]


def _token(app, chave, nome, uuid_batida, quando, fid=1):
    import servicos.tablet_piloto_service as svc

    return svc._emitir_token_reconhecimento(
        nome,
        fid,
        uuid_batida=uuid_batida,
        data_hora_local=quando,
    )


def test_registrar_batida_facial_aplica_no_ponto_oficial():
    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import registrar_batida

    app = _ctx()
    chave = _preparar(app, modo_kiosk=True)
    quando = datetime.now().isoformat(timespec="seconds")
    uid = str(uuid.uuid4())
    with app.app_context():
        payload = _payload(
            chave,
            "dev-batidas",
            uuid_batida=uid,
            data_hora_local=quando,
            validacao_status="aprovado",
            reconhecimento_token=_token(app, chave, "dev-batidas", uid, quando),
            confianca=0.95,
            modo="online",
        )
        item = registrar_batida(payload)
        assert item["validacao_status"] == "aprovado"
        assert item["status_revisao"] == "aprovada"
        assert item["status_aplicacao"] == "aplicado"
        assert item["registro_ponto_id"]
        assert item["campo_ponto"] in {
            "entrada1",
            "saida1",
            "entrada2",
            "saida2",
            "entrada3",
            "saida3",
        }
        with get_conn() as conn:
            registro = conn.execute(
                "SELECT * FROM registros_ponto WHERE id=?",
                (item["registro_ponto_id"],),
            ).fetchone()
        assert registro
        assert registro["funcionario_id"] == 1

        # Reenvio do recibo nao duplica o ponto oficial.
        recibo = registrar_batida(payload)
        assert recibo["registro_ponto_id"] == item["registro_ponto_id"]


def test_registrar_batida_facial_exige_gps_e_token():
    import pytest

    from servicos.tablet_piloto_service import registrar_batida

    app = _ctx()
    chave = _preparar(app, modo_kiosk=True)
    quando = datetime.now().isoformat(timespec="seconds")
    with app.app_context():
        uid = str(uuid.uuid4())
        payload = _payload(
            chave,
            "dev-batidas",
            uuid_batida=uid,
            data_hora_local=quando,
            validacao_status="aprovado",
            reconhecimento_token=_token(app, chave, "dev-batidas", uid, quando),
        )
        payload.pop("latitude")
        payload.pop("longitude")
        with pytest.raises(ValueError, match="GPS obrigatoria"):
            registrar_batida(payload)
        with pytest.raises(ValueError, match="Validacao facial ausente"):
            registrar_batida(
                _payload(
                    chave,
                    "dev-batidas",
                    uuid_batida=str(uuid.uuid4()),
                    validacao_status="aprovado",
                )
            )


def test_registrar_batida_gps_fixo_captura_e_reutiliza():
    from servicos.tablet_piloto_service import registrar_batida

    app = _ctx()
    chave = _preparar(app, nome="dev-fixo", gps_modo="fixo", modo_kiosk=True)
    quando = datetime.now().isoformat(timespec="seconds")
    with app.app_context():
        uid = str(uuid.uuid4())
        primeira = registrar_batida(
            _payload(
                chave,
                "dev-fixo",
                uuid_batida=uid,
                data_hora_local=quando,
                validacao_status="aprovado",
                reconhecimento_token=_token(app, chave, "dev-fixo", uid, quando),
            )
        )
        assert primeira["localizacao_status"] == "obtida"

        quando2 = datetime.now().isoformat(timespec="seconds")
        uid2 = str(uuid.uuid4())
        segunda = registrar_batida(
            _payload(
                chave,
                "dev-fixo",
                uuid_batida=uid2,
                funcionario_id_sistema=2,
                data_hora_local=quando2,
                validacao_status="aprovado",
                reconhecimento_token=_token(app, chave, "dev-fixo", uid2, quando2, fid=2),
                latitude=None,
                longitude=None,
            )
        )
        assert segunda["latitude"] == primeira["latitude"]
        assert "reutilizada" in segunda["geolocalizacao_justificativa"]


def test_registrar_batida_gps_fixo_sem_localizacao():
    import pytest

    from servicos.tablet_piloto_service import registrar_batida

    app = _ctx()
    chave = _preparar(app, nome="dev-fixo2", gps_modo="fixo", modo_kiosk=True)
    quando = datetime.now().isoformat(timespec="seconds")
    uid = str(uuid.uuid4())
    with app.app_context():
        payload = _payload(
            chave,
            "dev-fixo2",
            uuid_batida=uid,
            data_hora_local=quando,
            validacao_status="aprovado",
            reconhecimento_token=_token(app, chave, "dev-fixo2", uid, quando),
        )
        payload.pop("latitude")
        payload.pop("longitude")
        with pytest.raises(ValueError, match="localizacao fixa"):
            registrar_batida(payload)


def test_registrar_batida_janela_gps_portal():
    import pytest

    from servicos.tablet_piloto_service import registrar_batida

    app = _ctx()
    chave = _preparar(app)
    agora = datetime.now()
    capturada = agora.isoformat(timespec="seconds")
    expira = (agora + timedelta(minutes=5)).isoformat(timespec="seconds")
    base = _payload(
        chave,
        "dev-batidas",
        origem="portal",
        obra_local="Obra Centro",
        localizacao_origem="portal_compartilhada_10m",
        localizacao_lease_expira_em=expira,
    )
    base["localizacao_capturada_em"] = capturada
    with app.app_context():
        valida = registrar_batida(dict(base), origem_confiavel="portal")
        assert "GPS temporario do portal" in valida["geolocalizacao_justificativa"]

        with pytest.raises(ValueError, match="exclusivo do portal"):
            registrar_batida(
                dict(base, uuid_batida=str(uuid.uuid4())), origem_confiavel="tablet"
            )
        with pytest.raises(ValueError, match="Janela temporaria de GPS invalida"):
            sem_captura = dict(base, uuid_batida=str(uuid.uuid4()))
            sem_captura.pop("localizacao_capturada_em")
            registrar_batida(sem_captura, origem_confiavel="portal")
        with pytest.raises(ValueError, match="excede 10 minutos"):
            registrar_batida(
                dict(
                    base,
                    uuid_batida=str(uuid.uuid4()),
                    localizacao_lease_expira_em=(
                        agora + timedelta(minutes=30)
                    ).isoformat(timespec="seconds"),
                ),
                origem_confiavel="portal",
            )
        with pytest.raises(ValueError, match="expirada ou futura"):
            expirada = dict(
                base,
                uuid_batida=str(uuid.uuid4()),
                localizacao_capturada_em=(
                    agora - timedelta(minutes=10)
                ).isoformat(timespec="seconds"),
                localizacao_lease_expira_em=(
                    agora - timedelta(minutes=1)
                ).isoformat(timespec="seconds"),
            )
            registrar_batida(expirada, origem_confiavel="portal")
        with pytest.raises(ValueError, match="Origem da janela"):
            registrar_batida(
                _payload(
                    chave,
                    "dev-batidas",
                    localizacao_lease_expira_em=expira,
                ),
                origem_confiavel="portal",
            )


def test_registrar_batida_observacao_e_origem_movel():
    from modelos.ponto_model import upsert_registro
    from nucleo.database import get_conn
    from servicos.tablet_piloto_service import registrar_batida

    app = _ctx()
    chave = _preparar(app)
    agora = datetime.now()
    dia = agora.date().isoformat()
    hora = agora.strftime("%H:%M:%S")
    with app.app_context():
        upsert_registro(
            1,
            dia,
            hora,
            "",
            "",
            "",
            "",
            "",
            status_dia="Trabalho",
            observacao="Ponto por facial anterior | observacao antiga",
            usuario="teste",
        )
        uid = str(uuid.uuid4())
        item = registrar_batida(
            _payload(
                chave,
                "dev-batidas",
                origen="portal",
                uuid_batida=uid,
                data_hora_local=f"{dia}T{hora}",
                validacao_status="aprovado",
                reconhecimento_token=_token(
                    app, chave, "dev-batidas", uid, f"{dia}T{hora}"
                ),
                obra_local="Obra Centro",
                observacao="Minha observacao",
            ),
            origem_confiavel="portal",
        )
        assert item["status_aplicacao"] == "aplicado"
        with get_conn() as conn:
            registro = conn.execute(
                "SELECT observacao FROM registros_ponto WHERE funcionario_id=1 AND data=?",
                (dia,),
            ).fetchone()
        from nucleo.field_crypto import decrypt_text

        observacao = decrypt_text(registro["observacao"])
        # O ponto oficial preserva a observacao existente e agrega a origem movel.
        assert "observacao antiga" in observacao
        assert "Ponto por facial" not in observacao
        assert "Ponto móvel" in observacao


def test_lote_batidas_payload_e_itens_invalidos():
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    chave = _preparar(app)
    base = {"identificador_unico": "dev-batidas", "chave": chave}
    with app.app_context():
        with pytest.raises(ValueError, match="Dispositivo"):
            svc.registrar_lote_batidas({})
        with pytest.raises(ValueError, match="ao menos uma"):
            svc.registrar_lote_batidas(dict(base, batidas=[]))
        with pytest.raises(ValueError, match="10 batidas"):
            svc.registrar_lote_batidas(
                dict(
                    base,
                    batidas=[_payload(chave, "dev-batidas") for _ in range(11)],
                )
            )
        with pytest.raises(PermissionError):
            svc.registrar_lote_batidas(
                dict(base, chave="errada", batidas=[_payload(chave, "dev-batidas")])
            )

        lote = svc.registrar_lote_batidas(
            dict(
                base,
                batidas=[
                    "item-invalido",
                    _payload(chave, "outro-device"),
                    _payload(chave, "dev-batidas", funcionario_id_sistema=99),
                    _payload(chave, "dev-batidas", obra_local="Obra"),
                    _payload(chave, "dev-batidas", obra_local="Obra"),
                ],
            )
        )
        assert lote["total_enviado"] == 5
        assert lote["total_rejeitado"] == 4
        assert lote["total_aceito"] == 1
        codigos = [item.get("erro", {}).get("code") for item in lote["resultados"]]
        assert codigos[0] == "payload_invalido"
        assert codigos[1] == "credencial_incoerente"
        assert codigos[2] == "batida_invalida"
        assert lote["resultados"][3]["ok"] is True
        assert codigos[4] == "batida_recente"


def test_lote_batidas_erros_de_infraestrutura(monkeypatch):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    chave = _preparar(app)
    base = {"identificador_unico": "dev-batidas", "chave": chave}
    item = _payload(chave, "dev-batidas")

    def _locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    with app.app_context():
        trocar_nas_partes(monkeypatch, svc, "init_tablet_piloto_db", _locked)
        with pytest.raises(svc.SincronizacaoTemporariamenteIndisponivelError):
            svc.registrar_lote_batidas(dict(base, batidas=[item]))
        trocar_nas_partes(
            monkeypatch, svc, "init_tablet_piloto_db", lambda: (_ for _ in ()).throw(
                sqlite3.OperationalError("boom")
            )
        )
        with pytest.raises(sqlite3.OperationalError):
            svc.registrar_lote_batidas(dict(base, batidas=[item]))
        from nucleo import database

        trocar_nas_partes(monkeypatch, svc, "init_tablet_piloto_db", lambda: None)
        trocar_nas_partes(
            monkeypatch, svc, "_buscar_dispositivo_autorizado", lambda *a, **k: _locked()
        )
        with pytest.raises(svc.SincronizacaoTemporariamenteIndisponivelError):
            svc.registrar_lote_batidas(dict(base, batidas=[item]))

        trocar_nas_partes(monkeypatch, svc, "_buscar_dispositivo_autorizado", lambda *a, **k: None)
        with pytest.raises(PermissionError):
            svc.registrar_lote_batidas(dict(base, batidas=[item]))
        assert database is not None


def test_lote_batidas_ramos_de_erro_do_item(monkeypatch):
    import pytest

    import servicos.tablet_piloto_service as svc

    app = _ctx()
    chave = _preparar(app)
    base = {"identificador_unico": "dev-batidas", "chave": chave}
    item = _payload(chave, "dev-batidas")

    with app.app_context():
        def _raise(exc):
            def _inner(*a, **k):
                raise exc
            return _inner

        casos = [
            (svc.AplicacaoPontoPrincipalError("sem ponto"), 503),
            (svc.BatidaFilaBloqueadaError(("campo",)), 409),
            (PermissionError("negado"), 403),
            (sqlite3.IntegrityError("tablet_batidas.uuid_batida"), None),
            (sqlite3.OperationalError("database is locked"), 503),
            (RuntimeError("boom"), 500),
        ]
        for exc, status in casos:
            trocar_nas_partes(monkeypatch, svc, "registrar_batida", _raise(exc))
            if isinstance(exc, sqlite3.IntegrityError):
                trocar_nas_partes(
                    monkeypatch, svc, "_resolver_batida_idempotente", lambda *a, **k: None
                )
                with pytest.raises(sqlite3.IntegrityError):
                    svc.registrar_lote_batidas(dict(base, batidas=[item]))
                continue
            lote = svc.registrar_lote_batidas(dict(base, batidas=[item]))
            assert lote["resultados"][0]["status"] == status

        # IntegrityError resolvido como recibo idempotente.
        trocar_nas_partes(
            monkeypatch, svc, "registrar_batida", _raise(sqlite3.IntegrityError(
                "tablet_batidas.uuid_batida"
            ))
        )
        trocar_nas_partes(
            monkeypatch, svc, "_resolver_batida_idempotente", lambda *a, **k: {"id": 1}
        )
        lote = svc.registrar_lote_batidas(dict(base, batidas=[item]))
        assert lote["resultados"][0]["ok"] is True
        assert lote["resultados"][0]["batida"] == {"id": 1}

        # IntegrityError com recibo em erro / conflito.
        trocar_nas_partes(
            monkeypatch, svc, "_resolver_batida_idempotente", lambda *a, **k: _raise(
                svc.AplicacaoPontoPrincipalError("sem ponto")
            )()
        )
        lote = svc.registrar_lote_batidas(dict(base, batidas=[item]))
        assert lote["resultados"][0]["status"] == 503

        trocar_nas_partes(
            monkeypatch, svc, "_resolver_batida_idempotente", lambda *a, **k: _raise(
                svc.BatidaIdempotenciaConflitoError("conflito")
            )()
        )
        lote = svc.registrar_lote_batidas(dict(base, batidas=[item]))
        assert lote["resultados"][0]["status"] == 409
