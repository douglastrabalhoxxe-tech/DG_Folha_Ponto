"""Cobertura densa da timeline do funcionario com banco sintetico."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def test_timeline_densa_e_periodo_mes():
    from modelos.auditoria_model import log_acao
    from modelos.funcionarios_model import add_funcionario
    from modelos.ponto_model import upsert_registro
    from modelos.vales_model import add_vale
    from nucleo.database import get_conn, init_db, set_current_session, set_db_path_for_testing
    from nucleo.field_crypto import encrypt_json
    from servicos.funcionario_timeline_service import FuncionarioTimelineService
    from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db
    from servicos.tablet_piloto_service import criar_dispositivo

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    init_tablet_piloto_db()
    fid = add_funcionario(
        "Timeline Ana", "11144477735", "", "", "Analista", 50,
        "2025-01-01", "Ativo", tipo_pagamento="hora", departamento="Operacao",
    )
    upsert_registro(fid, "2026-01-05", "08:00:00", "17:00:00", "", "", "", "", "Trabalho")

    with get_conn() as conn:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(
            "INSERT INTO tablet_funcionarios (funcionario_id_sistema, nome, cargo, departamento, status, autorizado_piloto, criado_em, atualizado_em) VALUES (?, 'Timeline Ana', 'Analista', 'Operacao', 'Ativo', 1, '2026-01-05 08:00:00', '2026-01-05 08:00:00')",
            (fid,),
        )
        conn.execute(
            "INSERT INTO documentos_conferencias (funcionario_id, tipo, mes, ano, escopo, status, detalhe, referencia, criado_por, criado_em, atualizado_em) VALUES (?, 'Contrato PJ/Horista', 1, 2026, 'mensal', 'conferido', 'Contrato sintetico', 'REF-001', 'admin', '2026-01-06T08:00:00', '2026-01-06T08:00:00')",
            (fid,),
        )
        conn.execute(
            "INSERT INTO assinaturas_espelho_ponto (funcionario_id, mes, ano, assinatura_hash, assinado_por, assinado_role, assinado_em, observacao, autenticacao_metodo, autenticacao_hash, foto_hash, foto_path, dispositivo_info, termo_versao, termo_aceito_em) VALUES (?, 1, 2026, ?, 'admin', 'admin', '2026-01-31T10:00:00', 'Aceite sintetico', 'session', 'hash', 'foto', 'path', 'navegador', '1.0', '2026-01-31T10:00:00')",
            (fid, "a" * 64),
        )
        conn.execute(
            "INSERT INTO fechamentos_mensais (funcionario_id, mes, ano, valor_liquido, status, observacao, criado_por, criado_em, atualizado_em, valor_liquido_centavos) VALUES (?, 1, 2026, 3200, 'pago', 'Pago em teste', 'admin', '2026-01-31T10:05:00', '2026-01-31T10:05:00', 320000)",
            (fid,),
        )
        conn.execute(
            "INSERT INTO ponto_integridade_log (registro_ponto_id, funcionario_id, data, acao, usuario, hash_anterior, hash_novo, payload_anterior, payload_novo, previous_chain_hash, chain_hash, created_at) SELECT id, ?, '2026-01-05', 'INSERT', 'system', '', 'hash-novo', NULL, '{}', '', 'chain', '2026-01-05T09:00:00' FROM registros_ponto WHERE funcionario_id=? AND data='2026-01-05'",
            (fid, fid),
        )
        conn.commit()

    criar_dispositivo({
        "nome": "Kiosque Timeline",
        "identificador_unico": "timeline-dev",
        "gps_modo": "fixo",
        "chave": "9911",
        "modo_kiosk": True,
    })
    with get_tablet_conn() as conn:
        conn.execute(
            "INSERT INTO tablet_batidas (uuid_batida, funcionario_id_sistema, dispositivo_id, data_hora_local, data_hora_servidor, validacao_status, origem, obra_local, criado_em) VALUES ('uuid-timeline', ?, 1, '2026-01-07T08:00:00', '2026-01-07T08:01:00', 'aprovada', 'tablet', 'Obra Timeline', '2026-01-07T08:00:00')",
            (fid,),
        )
        conn.execute(
            "INSERT INTO tablet_biometrias (funcionario_id_sistema, versao_modelo, foto_cadastro_path, foto_cadastro_hash, embedding_criptografado, prova_vida_status, status, origem_cadastro, atualizado_em, excluido_em) VALUES (?, 'sface-2021dec-v1', 'biometria/timeline.enc', ?, ?, 'aprovado', 'ativo', 'teste', '2026-01-07T09:00:00', '')",
            (fid, "b" * 64, encrypt_json({"valores": [0.01 * i for i in range(128)]})),
        )
        conn.execute(
            "INSERT INTO tablet_auditoria (entidade, entidade_id, acao, detalhes_json, origem, criado_em) VALUES ('ponto', ?, 'atualizar', ?, 'tablet', '2026-01-07T09:30:00')",
            (str(fid), '{"detalhe":"biometria atualizada"}'),
        )
        conn.commit()

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO justificativas_ponto (funcionario_id, data, tipo, descricao, status, anexo_path, criado_por, criado_em, atualizado_em) VALUES (?, '2026-01-05', 'atestado', 'Atestado sintetico', 'aprovado', 'docs/atestado.pdf', 'admin', '2026-01-05T09:00:00', '2026-01-05T10:00:00')",
            (fid,),
        )
        conn.commit()

    set_current_session("admin", "admin", None)
    add_vale(fid, "2026-01-05", 180.0, "Vale transporte", mes_desconto=1, ano_desconto=2026)
    log_acao(
        "admin",
        "UPDATE",
        "funcionarios",
        registro_id=fid,
        detalhes={"alteracoes": [{"campo": "valor_hora", "antes": "50", "depois": "55"}]},
    )

    svc = FuncionarioTimelineService()
    timeline = svc.obter_timeline_funcionario(fid, 1, 2026)
    assert timeline
    categorias = {evento["categoria"] for evento in timeline["eventos"]}
    for categoria in ("justificativa", "financeiro", "documento", "aprovacao", "ponto"):
        assert categoria in categorias
    assert timeline["funcionario"]["id"] == fid
    assert timeline["resumo"]["total"] > 0

    recent = svc.obter_timeline_funcionario(fid, limite_meses=2, limite=10)
    assert recent and recent["periodo"]["modo"] == "recente" and len(recent["eventos"]) <= 10
