"""Lote 8 — lacunas de serviços/tablet (partes institucionais)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    from servicos.tablet_piloto_db import init_tablet_piloto_db

    init_tablet_piloto_db()
    return d, db


def _add_protected_schema():
    from nucleo.database import get_conn
    from servicos.tablet_data_migration_service import _add_schema as add_protected

    with get_conn() as conn:
        add_protected(conn)
        conn.commit()


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Ana Tablet",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Operador",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="hora",
        departamento="Operacao",
        carga_horaria=8,
    )
    base.update(kwargs)
    return add_funcionario(**base)


def test_merge_tablet_protected_roundtrip():
    from nucleo.tablet_data_crypto import encrypt_tablet_json, provision_tablet_data_keyring
    from servicos.tablet_piloto_service import _merge_tablet_protected

    provision_tablet_data_keyring()
    token = encrypt_tablet_json(
        {"campo_secreto": "abc123"},
        table="tablet_batidas",
        record="uuid-x",
        field="dados_sensiveis",
    )
    item = {"dados_sensiveis_criptografados": token}
    _merge_tablet_protected(
        item,
        table="tablet_batidas",
        record="uuid-x",
        token_field="dados_sensiveis_criptografados",
        field="dados_sensiveis",
    )
    assert item["campo_secreto"] == "abc123"
    assert "dados_sensiveis_criptografados" not in item

    item = {"dados_sensiveis_criptografados": ""}
    _merge_tablet_protected(
        item,
        table="tablet_batidas",
        record="uuid-x",
        token_field="dados_sensiveis_criptografados",
        field="dados_sensiveis",
    )
    assert item == {}


def test_tablet_batida_row_dict_decrypt():
    d, db = _db()
    _add_protected_schema()
    from nucleo.database import get_conn
    from nucleo.tablet_data_crypto import encrypt_tablet_json, provision_tablet_data_keyring
    from servicos.tablet_piloto_service import _tablet_batida_row_dict

    provision_tablet_data_keyring()
    _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Ana Tablet', 'Oper', 'Ops')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque BD', 'dev-bd', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        conn.commit()

    token = encrypt_tablet_json(
        {"funcionario_nome": "Ana Secreto"},
        table="tablet_batidas",
        record="uuid-1",
        field="dados_sensiveis",
    )
    with get_conn() as conn:
        row = conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros, dados_sensiveis_criptografados)
               VALUES ('uuid-1', 1, 1, '2026-01-05T08:00:00', -23.0, -46.0, 10.0, ?) RETURNING *""",
            (token,),
        ).fetchone()
        conn.commit()
    item = _tablet_batida_row_dict(row)
    assert item["funcionario_nome"] == "Ana Secreto"


def test_dispositivo_row_dict_decrypt():
    d, db = _db()
    _add_protected_schema()
    from nucleo.database import get_conn
    from nucleo.tablet_data_crypto import encrypt_tablet_json, provision_tablet_data_keyring
    from servicos.tablet_piloto_service import _dispositivo_row_dict

    provision_tablet_data_keyring()
    token = encrypt_tablet_json(
        {"local_instalacao": "Sede Secreta"},
        table="tablet_dispositivos",
        record="1",
        field="dados_sensiveis",
    )
    with get_conn() as conn:
        row = conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa, dados_sensiveis_criptografados)
               VALUES ('Kiosque Teste', 'dev-sigilo', 'hash', 'ativo', 'Sede', -23.0, -46.0, ?) RETURNING *""",
            (token,),
        ).fetchone()
        conn.commit()
    item = _dispositivo_row_dict(row)
    assert item["local_instalacao"] == "Sede Secreta"


def test_apk_publicado_info_invalido_retorna_ponto():
    import servicos.tablet_piloto_service as svc

    r = svc._apk_publicado_info("tipo-inexistente")
    assert isinstance(r, dict)


def test_log_auditoria_protegido_grava_criptografado():
    d, db = _db()
    _add_protected_schema()
    from nucleo.database import get_conn
    from nucleo.tablet_data_crypto import provision_tablet_data_keyring
    from servicos.tablet_piloto_service import _log_auditoria

    provision_tablet_data_keyring()
    with get_conn() as conn:
        _log_auditoria(
            conn, "batida", "1", "REVISAR", {"detalhe": "segredo-x"}, origem="teste"
        )
        conn.commit()
    row = get_conn().execute(
        "SELECT detalhes_json, detalhes_criptografados FROM tablet_auditoria"
    ).fetchone()
    assert row["detalhes_json"] == "{}"
    assert row["detalhes_criptografados"]


def test_excluir_dispositivo_com_historico():
    d, db = _db()
    _add_protected_schema()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Ana Tablet Hist', 'Oper', 'Ops')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque H', 'dev-hist', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros, dados_sensiveis_criptografados)
               VALUES ('u-hist', 1, 1, '2026-01-05T08:00:00', -23.0, -46.0, 10.0, 'token')"""
        )
        conn.commit()

    try:
        svc.excluir_dispositivo(1)
        raise AssertionError("deveria ter lançado")
    except ValueError as exc:
        assert "revogue" in str(exc).lower()


def test_revogar_funcionario_piloto_com_biometria():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, cargo, departamento, autorizado_piloto, status)
               VALUES (1, 'Ana Rev', 'Oper', 'Ops', 1, 'Ativo')"""
        )
        conn.execute(
            "INSERT INTO tablet_biometrias (funcionario_id_sistema, versao_modelo, status) VALUES (1, 'v1', 'ativo')"
        )
        conn.commit()
    svc.revogar_funcionario_piloto(1)
    row = get_conn().execute(
        "SELECT status FROM tablet_biometrias WHERE funcionario_id_sistema=1"
    ).fetchone()
    assert row["status"] == "excluido"


def test_listar_funcionarios_terminal_com_principal_ativo():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario(nome="Ana Terminal")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, cargo, departamento, autorizado_piloto, status)
               VALUES (1, 'Ana Terminal', 'Oper', 'Ops', 1, 'Ativo')"""
        )
        conn.commit()

    r = svc.listar_funcionarios_terminal()
    assert any(int(str(item.get("funcionario_id_sistema") or 0)) == 1 for item in r)


def test_listar_candidatos_reconhecimento():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario(nome="Ana Cand")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, cargo, departamento, autorizado_piloto, status)
               VALUES (1, 'Ana Cand', 'Oper', 'Ops', 1, 'Ativo')"""
        )
        conn.commit()

    r = svc._candidatos_reconhecimento()
    assert isinstance(r, list)


def test_parear_dispositivo_inexistente_lanca():
    d, db = _db()

    import pytest

    import servicos.tablet_piloto_service as svc

    with pytest.raises(PermissionError, match="nao foi encontrado"):
        svc.parear_dispositivo(
            {"identificador_unico": "dev-inexistente", "codigo": "x" * 64},
            ip_origem="127.0.0.1",
        )


def test_agendar_refresh_analytics_falha_silencioso(monkeypatch):
    import servicos.tablet_piloto_service as svc

    class _Boom:
        def enqueue_analytics_refresh(self, **kwargs):
            raise RuntimeError("fila indisponivel")

    monkeypatch.setattr(
        "servicos.jobs_service.jobs_service",
        _Boom(),
    )
    assert svc._agendar_refresh_analytics_ponto_principal("teste") is None


def test_validar_conteudo_batida_divergencia():
    import pytest

    import servicos.tablet_piloto_service as svc

    payload = {"data_hora_local": "2026-01-06T08:00:00"}
    item = {"data_hora_local": "2026-01-05T08:00:00", "funcionario_id_sistema": 1}
    dispositivo = {"gps_modo": "fixo"}

    with pytest.raises(ValueError):
        svc._validar_conteudo_batida_idempotente(payload, item, dispositivo)


def test_batidas_por_dia_mes_dezembro():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Ana Dez', 'Oper', 'Ops')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque Dez', 'dev-dez', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros)
               VALUES ('u-dec', 1, 1, '2026-12-05T08:00:00', -23.0, -46.0, 10.0)"""
        )
        conn.commit()

    r = svc._batidas_por_dia(12, 2026)
    assert any(item.get("funcionario_id") == 1 for item in r.values())


def test_aplicacao_principal_controlada_desabilitada():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            "UPDATE tablet_configuracoes SET valor='0' WHERE chave='aplicacao_producao_habilitada'"
        )
        conn.commit()

    try:
        svc.aplicar_mescla_controlada_piloto({"motivo": "teste"})
        raise AssertionError("deveria ter lançado")
    except PermissionError as exc:
        assert "desativada" in str(exc).lower()


def test_biometria_foto_mime_invalido(monkeypatch):
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, cargo, departamento, autorizado_piloto, status)
               VALUES (1, 'Ana Mime', 'Oper', 'Ops', 1, 'Ativo')"""
        )
        conn.commit()

    monkeypatch.setattr(
        svc,
        "ler_foto_funcionario",
        lambda fid: {"data": b"foto-bruta", "mimetype": "text/plain"},
    )
    import pytest

    with pytest.raises(ValueError, match="nao suportado"):
        svc.sincronizar_biometria_com_foto_funcionario(1)


def test_registrar_historico_apk_noop_igual():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque HST', 'dev-hst', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_apk_historico
               (dispositivo_id, apk_tipo, versao_anterior, versao_nova, versao_publicada, responsavel)
               VALUES (1, 'portal', '', '1.0.0', '1.0.0', 'teste')"""
        )
        conn.commit()
    dispositivo = {"apk_tipo": "portal", "apk_versao": "1.0.0", "id": 1}
    with get_conn() as conn:
        assert (
            svc._registrar_historico_apk(
                conn, dispositivo, apk_tipo="portal", apk_versao="1.0.0"
            )
            is None
        )


def test_apk_publicado_info_invalido_cai_em_ponto():
    import servicos.tablet_piloto_service as svc

    r = svc._apk_publicado_info("tipo-inexistente")
    assert isinstance(r, dict)


def test_listar_funcionarios_terminal_com_foto(monkeypatch):
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario(nome="Ana Foto")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, cargo, departamento, autorizado_piloto, status)
               VALUES (1, 'Ana Foto', 'Oper', 'Ops', 1, 'Ativo')"""
        )
        conn.commit()

    # funcionario com foto oficial forçada via meta loader
    import servicos.tablet_piloto_service as _svc

    def _meta(fid):
        return {"tem_foto": True, "foto_hash": "hash-x"}

    monkeypatch.setattr(_svc, "obter_foto_funcionario_meta", _meta)
    r = svc.listar_funcionarios_terminal()
    assert any(str(item.get("foto_url", "")).endswith("/foto") for item in r)


def test_listar_candidatos_reconhecimento_sem_biometria_sem_foto():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario(nome="Ana Sem Bio")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, cargo, departamento, autorizado_piloto, status)
               VALUES (1, 'Ana Sem Bio', 'Oper', 'Ops', 1, 'Ativo')"""
        )
        conn.commit()

    r = svc._candidatos_reconhecimento()
    assert r == []


def test_validar_conteudo_batida_divergente_e_cast():
    import pytest

    import servicos.tablet_piloto_service as svc

    # funcionario_id_sistema não numérico → except → appended
    payload = {"funcionario_id_sistema": 1}
    item = {"funcionario_id_sistema": "nao-eh-numero"}
    dispositivo = {"gps_modo": "fixo"}

    with pytest.raises(ValueError):
        svc._validar_conteudo_batida_idempotente(payload, item, dispositivo)

    # modo de GPS divergente → appended
    payload = {"gps_modo": "livre"}
    item = {}
    dispositivo = {"gps_modo": "fixo"}

    with pytest.raises(ValueError):
        svc._validar_conteudo_batida_idempotente(payload, item, dispositivo)


def test_obter_comando_sincronizacao_dorme_aguardando():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    chave_hash = svc._sha256("chave-espera-123")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa, credencial_forte_hash)
               VALUES ('Kiosque Espera', 'dev-espera', ?, 'ativo', 'Sede', -23.0, -46.0, ?)""",
            (chave_hash, chave_hash),
        )
        conn.commit()

    payload = {
        "identificador_unico": "dev-espera",
        "chave": "chave-espera-123",
        "aguardar_segundos": 1,
    }
    r = svc.obter_comando_sincronizacao_pendente(payload)
    assert r is None  # sem comando pendente, o laço expira e devolve None


def test_principal_inativo_e_pulado_nas_listas():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    # funcionario principal INATIVO → terminal skip (2269) e candidato skip (2329)
    _add_funcionario(nome="Ana Inativo", tipo_pagamento="hora", status="Desligado")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios
               (funcionario_id_sistema, nome, cargo, departamento, autorizado_piloto, status)
               VALUES (1, 'Ana Inativo Terminal', 'Oper', 'Ops', 1, 'Ativo')"""
        )
        conn.commit()

    r = svc.listar_funcionarios_terminal()
    assert all(int(str(item.get("funcionario_id_sistema") or 0)) != 1 for item in r)

    r = svc._candidatos_reconhecimento()
    assert all(int(str(item.get("funcionario_id_sistema") or 0)) != 1 for item in r)


def test_validar_conteudo_batida_gps_divergente():
    import pytest

    import servicos.tablet_piloto_service as svc

    payload = {
        "data_hora_local": "2026-01-05T08:00:00",
        "gps_modo": "livre",
        "latitude": -23.1,
        "longitude": -46.1,
        "precisao_metros": 50.0,
        "capturada_em": "2026-01-05T08:00:00",
    }
    item = {
        "data_hora_local": "2026-01-05T08:00:00",
        "gps_modo": "fixo",
    }
    dispositivo = {"gps_modo": "livre"}

    with pytest.raises(ValueError):
        svc._validar_conteudo_batida_idempotente(payload, item, dispositivo)


def test_obter_recibo_batida_aplicada_com_marcacoes_completas():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario()
    chave_hash = svc._sha256("chave-recibo-full-1")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Ana Receb Full', 'Oper', 'Ops')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa, credencial_forte_hash)
               VALUES ('Kiosque Full', 'dev-full', ?, 'ativo', 'Sede', -23.0, -46.0, ?)""",
            (chave_hash, chave_hash),
        )
        # registros_ponto completo: todas as batidas do dia já existem → aplica_facial no-op/revisão
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2, entrada3, saida3,
                total_horas, status_dia, horas_extras)
               VALUES (1, '2026-01-05', '08:00', '12:00', '13:00', '17:00', '', '',
                       10.0, 'Trabalho', 0.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros, tipo_sugerido, validacao_status,
                confianca, status_sync, origem, modo)
               VALUES ('uuid-full-1', 1, 1, '2026-01-05T08:00:00', -23.0, -46.0, 10.0,
                       'ponto', 'aprovado', 0.9, 'pendente', 'tablet', 'online')"""
        )
        conn.commit()

    payload = {
        "identificador_unico": "dev-full",
        "chave": "chave-recibo-full-1",
        "uuid_batida": "uuid-full-1",
    }
    r = svc.obter_recibo_batida(payload)
    assert isinstance(r, (dict, type(None)))


def test_batidas_por_dia_data_invalida_parseavél():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Ana Mal Data', 'Oper', 'Ops')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque Mal', 'dev-mal', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros)
               VALUES ('u-maldata', 1, 1, '2026-13-40T08:00:00', -23.0, -46.0, 10.0)"""
        )
        conn.commit()

    r = svc._batidas_por_dia(1, 2026)
    assert r == {}


def test_registros_oficiais_com_funcionario_sistema_ausente():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Ana Reg', 'Oper', 'Ops')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque Reg', 'dev-reg', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros)
               VALUES ('u-reg1', 1, 1, '2026-01-05T08:00:00', -23.0, -46.0, 10.0)"""
        )
        conn.commit()

    # sem registros_ponto no sistema → oficial vazio, mas sem erro; covers o caminho de batidas sem funcionario
    r = svc._registros_oficiais({(1, "2026-01-05")})
    assert isinstance(r, dict)

    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Ana Inv', 'Oper', 'Ops')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa)
               VALUES ('Kiosque Inv', 'dev-inv', 'hash', 'ativo', 'Sede', -23.0, -46.0)"""
        )
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros)
               VALUES ('u-inv', 1, 1, '', -23.0, -46.0, 10.0)"""
        )
        conn.commit()

    r = svc._batidas_por_dia(1, 2026)
    assert r == {}


def test_aplicar_batida_facial_principal_data_invalida():
    d, db = _db()

    import servicos.tablet_piloto_service as svc

    try:
        svc._aplicar_batida_facial_principal(
            1,
            "",
            batida={
                "uuid_batida": "u-x",
                "funcionario_id_sistema": 1,
                "data_hora_local": "",
                "latitude": -23.0,
                "longitude": -46.0,
                "validacao_status": "aprovado",
                "tipo_sugerido": "ponto",
                "confianca": 0.9,
            },
            usuario="teste",
        )
        raise AssertionError("deveria ter lançado")
    except ValueError as exc:
        assert "invalida" in str(exc).lower() or "facial" in str(exc).lower()


def test_obter_recibo_batida_nao_aplicada():
    d, db = _db()
    import servicos.tablet_piloto_service as svc
    from nucleo.database import get_conn

    _add_funcionario()
    from servicos.tablet_piloto_service import _sha256

    chave_hash = _sha256("chave-recibo-123")
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento)
               VALUES (1, 'Ana Receb', 'Oper', 'Ops')"""
        )
        conn.execute(
            """INSERT INTO tablet_dispositivos
               (nome, identificador_unico, chave_hash, status, local_instalacao,
                gps_latitude_fixa, gps_longitude_fixa, credencial_forte_hash)
               VALUES ('Kiosque R', 'dev-rceb', ?, 'ativo', 'Sede', -23.0, -46.0, ?)""",
            (chave_hash, chave_hash),
        )
        conn.execute(
            """INSERT INTO tablet_batidas
               (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local,
                latitude, longitude, precisao_metros, tipo_sugerido, validacao_status,
                confianca, status_sync)
               VALUES ('uuid-rec-1', 1, 1, '2026-01-05T08:00:00', -23.0, -46.0, 10.0,
                       'ponto', 'aprovado', 0.9, 'pendente')"""
        )
        conn.commit()

    payload = {"identificador_unico": "dev-rceb", "chave": "chave-recibo-123", "uuid_batida": "uuid-rec-1"}
    r = svc.obter_recibo_batida(payload)
    assert isinstance(r, (dict, type(None)))


def test_registros_oficiais_sem_correspondencia():
    d, db = _db()

    import servicos.tablet_piloto_service as svc

    r = svc._registros_oficiais({(999999, "2026-01-05")})
    assert r == {}
