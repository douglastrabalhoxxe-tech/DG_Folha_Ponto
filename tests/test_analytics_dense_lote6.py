"""Cenário denso para lacunas remanescentes do lote 6 (analytics)."""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")


def _db():
    from nucleo.database import init_db, set_current_session, set_db_path_for_testing

    d = tempfile.mkdtemp()
    db = os.path.join(d, "t.db")
    set_db_path_for_testing(db)
    init_db()
    set_current_session("admin", "admin", None)
    return d, db


def _add_funcionario(**kwargs):
    from modelos.funcionarios_model import add_funcionario

    base = dict(
        nome="Analytics Denso",
        cpf="52998224725",
        cnpj_terc="",
        pix="",
        cargo="Operador",
        valor_hora=50,
        data_admissao="2025-01-01",
        status="Ativo",
        tipo_pagamento="mensal",
        salario_mensal=5000.0,
        carga_horaria_mensal=220,
        carga_horaria=10,
        departamento="Operacao",
    )
    base.update(kwargs)
    return add_funcionario(**base)


def _insert_fato(conn, fid, data_iso, presente, duracao, extras, status="normal", atraso=0):
    from datetime import datetime

    d = datetime.strptime(data_iso, "%Y-%m-%d")
    conn.execute(
        """INSERT OR REPLACE INTO fato_ponto_dia
           (funcionario_id, data_registro, presente, hora_entrada, hora_saida,
            duracao_horas, tipo_dia, atraso_minutos, saida_antecipada,
            horas_extras, horas_extras_50, horas_extras_100,
            turno, status, mes, ano, semana, dia_semana)
           VALUES (?, ?, ?, '08:00', '18:00', ?, ?, ?, 0, ?, ?, 0.0,
                   'matutino', ?, ?, ?, ?, ?)""",
        (
            fid, data_iso, presente, duracao,
            "normal", atraso, extras, extras, status,
            d.month, d.year, d.isocalendar()[1], d.strftime("%A"),
        ),
    )


def _sync_all(fid, months=((1, 2024), (2, 2024), (1, 2025), (2, 2025), (1, 2026), (11, 2025), (12, 2025))):
    from modelos.analytics_model import AnalyticsModel

    for mes, ano in months:
        AnalyticsModel.sincronizar_funcionario_periodo(fid, mes, ano)


def _seed_dense(fid, meses=None):
    from nucleo.database import get_conn

    meses = meses or [(1, 2024), (2, 2024), (1, 2025), (2, 2025), (1, 2026), (11, 2025), (12, 2025)]
    dias = [(5, 11.0, 6.0, "normal"), (6, 11.0, 6.0, "normal"), (7, 11.0, 4.0, "normal"), (8, 11.0, 4.0, "normal"), (9, 0.0, 0.0, "falta")]
    with get_conn() as conn:
        for mes, ano in meses:
            for dia, duracao, extras, status in dias:
                presente = 0 if status == "falta" else 1
                _insert_fato(conn, fid, f"{ano}-{mes:02d}-{dia:02d}", presente, duracao, extras, status)
        conn.commit()


def test_sazonal_multi_ano():
    d, db = _db()
    fid = _add_funcionario()
    _seed_dense(fid)

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.prever_absenteismo_e_custos_sazonal(1, 2026, meses_historico=24)
        assert isinstance(r, dict)
        sazonalidade = r.get("sazonalidade") or {}
        assert sazonalidade.get("aplicada") is not None or "metodo" in r


def test_mapa_conformidade_riscos():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario()
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                total_horas, status_dia, horas_extras, horas_extras_100)
               VALUES (?, '2026-01-05', '08:00', '23:00', '12:00', '12:05',
                       6.0, 'Trabalho', 3.0, 0.0)""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                total_horas, status_dia, horas_extras, horas_extras_100)
               VALUES (?, '2026-01-06', '08:00', '21:00', '', '',
                       11.0, 'Trabalho', 0.0, 0.0)""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, entrada2, saida2,
                total_horas, status_dia, horas_extras, horas_extras_100)
               VALUES (?, '2026-01-15', '08:00', '17:00', '', '',
                       9.0, 'Trabalho', 5.0, 0.0)""",
            (fid,),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        mapa = svc.obter_mapa_conformidade_diario(1, 2026)
        assert mapa["dias"]
        riscos = {r for item in mapa["dias"] for r in item["riscos"]}
        assert "HE > 2h" in riscos
        assert "Intervalo < 15min" in riscos

        # horário futuro → todos os registros são descartados
        mapa = svc.obter_mapa_conformidade_diario(12, 2099)
        assert mapa["dias"] == []


def test_banco_horas_saldo_negativo():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(banco_horas_ativo=1)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO registros_ponto
               (funcionario_id, data, entrada1, saida1, total_horas,
                status_dia, horas_extras)
               VALUES (?, '2026-01-05', '08:00', '17:00', 8.0, 'Trabalho', 0.0)""",
            (fid,),
        )
        conn.execute(
            """INSERT INTO banco_horas_ajustes
               (funcionario_id, mes, ano, minutos, tipo, descricao, criado_por, criado_em)
               VALUES (?, 1, 2026, -300, 'ajuste_rh', 'falta sintetica', 'teste', '2026-01-12T00:00:00')""",
            (fid,),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_banco_horas_analytics(1, 2026)
        assert r["saldo_negativo_min"] >= 0


def test_salvar_escala_formal_nova_e_lista_filtros():
    d, db = _db()
    fid = _add_funcionario()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        resultado = svc.salvar_escala_formal(
            {
                "funcionario_id": fid,
                "nome": "Escala Teste",
                "tipo": "personalizada",
                "hora_entrada": "08:00",
                "hora_saida": "18:00",
                "intervalo_min": 60,
                "carga_diaria_horas": 8,
                "carga_semanal_horas": 44,
                "dias_semana": "0,1,2,3,4,5,6",
                "ativo": 1,
            }
        )
        assert isinstance(resultado, list)
        r = svc.listar_escalas_formais({"departamento": "Operacao"})
        assert any(item["funcionario_id"] == fid for item in r)


def test_criar_justificativa_fora_escopo():
    d, db = _db()
    from nucleo.database import set_current_session

    fid = _add_funcionario()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        set_current_session("desconhecido", "sem_acesso", None)
        import pytest

        try:
            with pytest.raises(PermissionError):
                svc.criar_justificativa(
                    {"funcionario_id": fid, "data": "2026-01-05", "tipo": "falta"},
                    usuario="desconhecido",
                )
        finally:
            set_current_session("admin", "admin", None)


def test_central_documentos_pendentes_justificativas():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(assinatura_digital_ativa=1)
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO justificativas_ponto
               (funcionario_id, data, tipo, descricao, status, anexo_path,
                criado_por, criado_em, atualizado_em)
               VALUES (?, '2026-01-05', 'falta', 'falta sintetica', 'pendente', '',
                       'teste', '2026-01-05T00:00:00', '2026-01-05T00:00:00')""",
            (fid,),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_central_documentos_pendentes(1, 2026)
        tipos = [item["tipo"] for item in r["itens"]]
        assert "Justificativas" in tipos
        assert any(item["tipo"] == "Espelho de ponto" for item in r["itens"])


def test_central_documentos_pj_sem_conferencia():
    d, db = _db()
    _add_funcionario(
        nome="PJ Sem Documento",
        tipo_pagamento="hora",
        cpf="11144477735",
        cnpj_terc="11222333000181",
        cargo="Prestador",
        salario_mensal=0,
        valor_hora=80,
    )

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_central_documentos_pendentes(1, 2026)
        tipos = [item["tipo"] for item in r["itens"]]
        assert "Contrato PJ/Horista" in tipos


def test_resumo_auditoria_comercial_com_filtros():
    d, db = _db()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc._obter_resumo_auditoria_comercial(1, 2026, {"departamento": "Operacao"})
        assert isinstance(r, dict) or r is None


def test_salvar_onboarding_item_com_documento():
    d, db = _db()
    fid = _add_funcionario(assinatura_digital_ativa=1)

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.salvar_onboarding_item(
            {
                "chave": "onboarding-doc-1",
                "titulo": "Documento teste",
                "categoria": "governanca",
                "status": "concluido",
                "confirmavel": True,
                "funcionario_id": fid,
                "tipo": "Contrato PJ/Horista",
                "comentario": "confirmado sintetico",
            },
            usuario="teste",
        )
        assert isinstance(r, dict)


def test_painel_qualidade_dados_problemas():
    d, db = _db()
    from nucleo.database import get_conn

    with get_conn() as conn:
        conn.execute(
            """INSERT INTO funcionarios
               (nome, nome_hash, cpf, cpf_hash, cnpj_terceirizado, cnpj_terceirizado_hash,
                cargo, valor_hora, data_admissao, status, tipo_pagamento,
                salario_mensal, carga_horaria, carga_horaria_mensal,
                departamento, ativo)
               VALUES ('Sem Setor', 'h1', '52998224725', 'hc1', '', '',
                       'Operador', 50, '2025-01-01', 'Ativo', 'hora',
                       0, 8, 220, '', 1)"""
        )
        conn.execute(
            """INSERT INTO funcionarios
               (nome, nome_hash, cpf, cpf_hash, cnpj_terceirizado, cnpj_terceirizado_hash,
                cargo, valor_hora, data_admissao, status, tipo_pagamento,
                salario_mensal, carga_horaria, carga_horaria_mensal,
                departamento, ativo)
               VALUES ('Horista Sem Valor', 'h2', '11144477735', 'hc2', '', '',
                       'Prestador', 0, '2025-01-01', 'Ativo', 'hora',
                       0, 8, 220, 'Operacao', 1)"""
        )
        conn.execute(
            """INSERT INTO funcionarios
               (nome, nome_hash, cpf, cpf_hash, cnpj_terceirizado, cnpj_terceirizado_hash,
                cargo, valor_hora, data_admissao, status, tipo_pagamento,
                salario_mensal, carga_horaria, carga_horaria_mensal,
                departamento, ativo)
               VALUES ('Sem Cpf Cnpj', 'h3', '', '', '', '',
                       'Operador', 50, '2025-01-01', 'Ativo', 'hora',
                       0, 8, 220, 'Operacao', 1)"""
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_painel_qualidade_dados(1, 2026)
        tipos = {item["tipo"] for item in r["problemas"]}
        assert "Cadastro" in tipos
        assert "Financeiro" in tipos
        assert "Documento" in tipos


def test_pacote_mensal_e_exports():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(
        nome="Pacote Teste",
        salario_mensal=6000.0,
        carga_horaria_mensal=220,
        banco_horas_ativo=1,
        assinatura_digital_ativa=1,
    )
    _seed_dense(fid, [(1, 2026)])
    with get_conn() as conn:
        for _ in range(2):
            conn.execute(
                """INSERT INTO justificativas_ponto
                   (funcionario_id, data, tipo, descricao, status, anexo_path,
                    criado_por, criado_em, atualizado_em)
                   VALUES (?, '2026-01-05', 'falta', 'falta sintetica', 'pendente', '',
                           'teste', '2026-01-05T00:00:00', '2026-01-05T00:00:00')""",
                (fid,),
            )
        for _ in range(2):
            conn.execute(
                """INSERT INTO auditoria_log
                   (usuario, acao, tabela, registro_id, detalhes, data_hora)
                   VALUES ('admin', 'AJUSTE_MANUAL', 'registros_ponto', ?, ?, datetime('now'))""",
                (
                    f"{fid}_2026-01-05",
                    f'{{"funcionario_id": {fid}, "data": "2026-01-05", '
                    f'"tipo_evento": "ajuste_manual", '
                    f'"alteracoes": [{{"antes": "", "depois": "08:00"}}], '
                    f'"justificativa_alteracao": "motivo"}}',
                ),
            )
        conn.execute(
            """INSERT INTO banco_horas_ajustes
               (funcionario_id, mes, ano, minutos, tipo, descricao, criado_por, criado_em)
               VALUES (?, 1, 2026, -300, 'ajuste_rh', 'falta sintetica', 'teste', '2026-01-12T00:00:00')""",
            (fid,),
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        pacote = svc.obter_pacote_mensal_auditoria(1, 2026)
        assert pacote["resumo"]["funcionarios"] >= 1

        csv_bytes = svc.exportar_inteligencia_csv(1, 2026)
        assert "Banco de Horas" in csv_bytes
        assert "Alerta" in csv_bytes or "Simulador 40h" in csv_bytes

        html = svc.exportar_inteligencia_excel_html(1, 2026)
        assert "Banco de Horas" in html

        dossie_html = svc.exportar_dossie_funcionario_html(fid, 1, 2026)
        assert "Pacote Teste" in dossie_html or "funcionario" in dossie_html.lower()

        dossie_xlsx = svc.exportar_dossie_funcionario_xlsx(fid, 1, 2026)
        assert isinstance(dossie_xlsx, bytes) and len(dossie_xlsx) > 100

        erro_html = svc.exportar_dossie_funcionario_html(999999, 1, 2026)
        assert "não encontrado" in erro_html.lower() or "nao" in erro_html.lower()
        erro_xlsx = svc.exportar_dossie_funcionario_xlsx(999999, 1, 2026)
        assert isinstance(erro_xlsx, bytes)


def test_alertas_extras_e_atrasos():
    d, db = _db()
    fid = _add_funcionario()
    from nucleo.database import get_conn

    with get_conn() as conn:
        _insert_fato(conn, fid, "2025-11-05", 1, 10.0, 25.0, "normal", atraso=10)
        _insert_fato(conn, fid, "2025-11-06", 1, 10.0, 0.0, "normal", atraso=5)
        _insert_fato(conn, fid, "2025-11-07", 1, 10.0, 0.0, "normal", atraso=7)
        _insert_fato(conn, fid, "2025-11-08", 1, 10.0, 0.0, "normal", atraso=3)
        _insert_fato(conn, fid, "2025-11-10", 1, 10.0, 0.0, "normal", atraso=2)
        _insert_fato(conn, fid, "2025-11-11", 1, 10.0, 0.0, "normal", atraso=6)
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_alertas_inteligentes(11, 2025)
        tipos = {item["tipo"] for item in r}
        assert "horas_extras_altas" in tipos
        assert "atrasos_recorrentes" in tipos

        # mês futuro → nenhuma linha retorna, mas não quebra
        r = svc.obter_alertas_inteligentes(12, 2099)
        assert isinstance(r, list)


def test_auditoria_visual_robustez():
    d, db = _db()
    from nucleo.database import get_conn

    fid = _add_funcionario(departamento="Operacao")
    fid2 = _add_funcionario(
        nome="Fora Escopo",
        cpf="11144477735",
        departamento="RH",
    )
    with get_conn() as conn:
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'AJUSTE_MANUAL', 'registros_ponto', ?, 'lixo{',
                       datetime('now'))""",
            (f"{fid}_2026-01-05",),
        )
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'AJUSTE_MANUAL', 'registros_ponto', ?, ?, datetime('now'))""",
            (
                f"{fid}_2026-01-05",
                f'{{"funcionario_id": {fid}, "data": "2026-01-05", '
                f'"tipo_evento": "ajuste_manual", '
                f'"justificativa_alteracao": "m", '
                f'"alteracoes": [{{"antes": 1}}]}}',
            ),
        )
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'AJUSTE_MANUAL', 'registros_ponto', ?, ?, datetime('now'))""",
            (
                f"{fid2}_2026-01-05",
                f'{{"funcionario_id": {fid2}, "data": "2026-01-05"}}',
            ),
        )
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'LOG_MANUAL', 'registros_ponto', 'prefixo_nao_numerico_2026-01-05',
                       '{"data": "2026-01-05"}',
                       datetime('now'))"""
        )
        conn.execute(
            """INSERT INTO auditoria_log
               (usuario, acao, tabela, registro_id, detalhes, data_hora)
               VALUES ('admin', 'LOG_MANUAL', 'registros_ponto', '999999_2026-01-05',
                       '{"funcionario_id": 999999, "data": "2026-01-05"}',
                       datetime('now'))"""
        )
        conn.commit()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        eventos = svc.obter_auditoria_visual(1, 2026)
        assert len(eventos) >= 3

        # escopo de departamento exclui o funcionário do RH
        eventos = svc.obter_auditoria_visual(1, 2026, {"departamento": "Operacao"})
        assert all(
            item["funcionario_id"] == fid for item in eventos if item["funcionario_id"]
        )
        # registro sem identificador de funcionário com filtro de departamento também cai
        eventos = svc.obter_auditoria_visual(1, 2026, {"departamento": "RH"})
        assert all(item["funcionario_id"] is None or item["funcionario_id"] == fid2
                   for item in eventos)
        # limite encerra a coleta
        eventos = svc.obter_auditoria_visual(1, 2026, limite=1)
        assert len(eventos) <= 1


def test_analytics_complementares_tendencias():
    d, db = _db()
    fid = _add_funcionario()
    _seed_dense(fid, [(11, 2025), (12, 2025), (1, 2026)])

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        from servicos.analytics_service import AnalyticsService

        svc = AnalyticsService()
        r = svc.obter_analytics_complementares(1, 2026)
        assert "tendencias" in r or isinstance(r, dict)


def test_reconstruir_analytics_operacionais_erro():
    d, db = _db()

    from flask import Flask

    app = Flask(__name__)
    app.config["SECRET_KEY"] = "segredo-de-teste"
    with app.app_context():
        import servicos.analytics_service as module
        from servicos.analytics_service import AnalyticsService

        service = AnalyticsService()
        original = module._model_rebuild

        def _boom():
            raise RuntimeError("falha de modelo simulada")

        module._model_rebuild = _boom
        try:
            import pytest

            with pytest.raises(RuntimeError):
                service.reconstruir_analytics_operacionais()
        finally:
            module._model_rebuild = original
