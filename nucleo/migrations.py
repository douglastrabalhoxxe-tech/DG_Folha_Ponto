"""Migrações versionadas e transacionais do banco principal.

O bootstrap histórico ainda garante compatibilidade com instalações antigas,
mas toda evolução nova deve entrar neste registro. Uma migração aplicada nunca
é repetida e uma falha interrompe a inicialização em vez de deixar o schema em
estado parcialmente atualizado.
"""

from __future__ import annotations

import hashlib
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict

from nucleo.database import validate_sql_identifier
from nucleo.migrations_support import (
    _ensure_schema_migrations_table,
    _record_applied_migration,
    _retry_locked,
)
from nucleo.time_utils import utc_now_iso

logger = logging.getLogger(__name__)
MigrationFn = Callable[[sqlite3.Connection], None]


class MigrationResult(TypedDict):
    version: int
    name: str
    applied_at: str


class MigrationStatus(TypedDict):
    current: int
    target: int
    pending: int
    pending_versions: list[int]
    applied: list[MigrationResult]


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: MigrationFn


def _column_names(conn: sqlite3.Connection, table: str) -> set[str]:
    safe_table = validate_sql_identifier(table, kind="table")
    return {
        str(row[1]) for row in conn.execute(f"PRAGMA table_info({safe_table})").fetchall()
    }


def _add_column(
    conn: sqlite3.Connection, table: str, name: str, definition: str
) -> None:
    safe_table = validate_sql_identifier(table, kind="table")
    safe_name = validate_sql_identifier(name, kind="column")
    if safe_name not in _column_names(conn, safe_table):
        conn.execute(f"ALTER TABLE {safe_table} ADD COLUMN {safe_name} {definition}")


def _execute_script(conn: sqlite3.Connection, script: str) -> None:
    """Executa DDL sem o commit implícito de sqlite3.executescript()."""
    for statement in script.split(";"):
        normalized = statement.strip()
        if normalized:
            conn.execute(normalized)


def _migration_001_operational_core(conn: sqlite3.Connection) -> None:
    _add_column(conn, "usuarios", "profile_key", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "usuarios", "must_change_password", "INTEGER NOT NULL DEFAULT 0")
    _add_column(conn, "job_queue", "claimed_by", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "job_queue", "lease_until", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "job_queue", "heartbeat_at", "TEXT NOT NULL DEFAULT ''")

    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS usuario_escopos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            escopo_tipo TEXT NOT NULL CHECK (escopo_tipo IN ('global', 'setor', 'funcionario')),
            escopo_valor TEXT NOT NULL DEFAULT '',
            criado_por TEXT NOT NULL DEFAULT 'system',
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(username, escopo_tipo, escopo_valor),
            FOREIGN KEY (username) REFERENCES usuarios(username) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS central_trabalho_itens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chave TEXT NOT NULL UNIQUE,
            origem TEXT NOT NULL,
            tipo TEXT NOT NULL,
            titulo TEXT NOT NULL,
            descricao TEXT NOT NULL DEFAULT '',
            prioridade TEXT NOT NULL DEFAULT 'media',
            status TEXT NOT NULL DEFAULT 'aberta',
            responsavel TEXT NOT NULL DEFAULT '',
            prazo TEXT NOT NULL DEFAULT '',
            sla_horas INTEGER NOT NULL DEFAULT 24,
            funcionario_id INTEGER,
            setor TEXT NOT NULL DEFAULT '',
            evidencia TEXT NOT NULL DEFAULT '',
            proximo_passo TEXT NOT NULL DEFAULT '',
            url_acao TEXT NOT NULL DEFAULT '',
            detectado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            concluido_em TEXT NOT NULL DEFAULT '',
            concluido_por TEXT NOT NULL DEFAULT '',
            ultima_ocorrencia_em TEXT NOT NULL,
            ativo_na_origem INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE SET NULL
        );

        CREATE INDEX IF NOT EXISTS idx_usuario_escopos_user
            ON usuario_escopos(username, escopo_tipo, escopo_valor);
        CREATE INDEX IF NOT EXISTS idx_central_trabalho_status
            ON central_trabalho_itens(status, prioridade, prazo, atualizado_em);
        CREATE INDEX IF NOT EXISTS idx_central_trabalho_func
            ON central_trabalho_itens(funcionario_id, status);
        CREATE INDEX IF NOT EXISTS idx_jobs_claim
            ON job_queue(status, lease_until, priority, scheduled_for);
        """,
    )


def _migration_002_audit_outbox_telemetry(conn: sqlite3.Connection) -> None:
    _add_column(conn, "auditoria_log", "hash_anterior", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "auditoria_log", "hash_registro", "TEXT NOT NULL DEFAULT ''")

    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS dominio_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            evento_tipo TEXT NOT NULL,
            agregado_tipo TEXT NOT NULL,
            agregado_id TEXT NOT NULL DEFAULT '',
            payload_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'pendente',
            tentativas INTEGER NOT NULL DEFAULT 0,
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            processado_em TEXT NOT NULL DEFAULT '',
            ultimo_erro TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS telemetria_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            capturado_em TEXT NOT NULL,
            status TEXT NOT NULL,
            total_requests INTEGER NOT NULL DEFAULT 0,
            total_errors INTEGER NOT NULL DEFAULT 0,
            client_errors INTEGER NOT NULL DEFAULT 0,
            server_errors INTEGER NOT NULL DEFAULT 0,
            error_rate REAL NOT NULL DEFAULT 0,
            p95_ms REAL NOT NULL DEFAULT 0,
            jobs_pending INTEGER NOT NULL DEFAULT 0,
            jobs_failed INTEGER NOT NULL DEFAULT 0,
            worker_alive INTEGER NOT NULL DEFAULT 0,
            backup_age_hours REAL,
            alertas_json TEXT NOT NULL DEFAULT '[]'
        );

        CREATE TABLE IF NOT EXISTS alertas_externos_entregas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alerta_chave TEXT NOT NULL,
            canal TEXT NOT NULL DEFAULT 'webhook',
            status TEXT NOT NULL,
            tentativa_em TEXT NOT NULL,
            resposta_status INTEGER,
            detalhe TEXT NOT NULL DEFAULT '',
            payload_json TEXT NOT NULL DEFAULT '{}'
        );

        CREATE INDEX IF NOT EXISTS idx_outbox_status
            ON dominio_outbox(status, criado_em);
        CREATE INDEX IF NOT EXISTS idx_telemetria_capturado
            ON telemetria_snapshots(capturado_em);
        CREATE INDEX IF NOT EXISTS idx_alertas_externos_chave
            ON alertas_externos_entregas(alerta_chave, tentativa_em);
        """,
    )


def _migration_003_access_policy_signatures(conn: sqlite3.Connection) -> None:
    """Renova assinaturas para incluir perfil e troca obrigatoria de senha."""
    from nucleo.security_integrity import sign_user

    for row in conn.execute("SELECT id FROM usuarios ORDER BY id").fetchall():
        sign_user(conn, int(row["id"]))


def _migration_004_analytics_schema(conn: sqlite3.Connection) -> None:
    """Centraliza estruturas analíticas antes criadas durante requisições."""
    from modelos.analytics_model import AnalyticsModel
    from servicos.analytics_forecast_freshness import DEFAULT_SCENARIOS
    from servicos.analytics_workflow_service import AnalyticsWorkflowService

    AnalyticsModel.criar_tabelas(conn, commit=False)
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS analytics_forecast_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referencia_mes INTEGER NOT NULL,
            referencia_ano INTEGER NOT NULL,
            alvo_mes INTEGER NOT NULL,
            alvo_ano INTEGER NOT NULL,
            scope_key TEXT NOT NULL,
            filters_json TEXT NOT NULL DEFAULT '{}',
            metodo TEXT NOT NULL DEFAULT 'media_ponderada',
            gerado_em TEXT NOT NULL,
            gerado_data TEXT NOT NULL,
            meses_historico INTEGER NOT NULL DEFAULT 0,
            confianca_score REAL NOT NULL DEFAULT 0,
            confianca_nivel TEXT NOT NULL DEFAULT 'baixa',
            absenteismo_previsto REAL NOT NULL DEFAULT 0,
            custo_previsto REAL NOT NULL DEFAULT 0,
            custo_ampliado_previsto REAL NOT NULL DEFAULT 0,
            faixas_json TEXT NOT NULL DEFAULT '{}',
            premissas_json TEXT NOT NULL DEFAULT '{}',
            absenteismo_realizado REAL,
            custo_realizado REAL,
            custo_ampliado_realizado REAL,
            erro_absenteismo REAL,
            erro_custo REAL,
            erro_custo_ampliado REAL,
            erro_percentual_absenteismo REAL,
            erro_percentual_custo REAL,
            erro_percentual_custo_ampliado REAL,
            avaliado_em TEXT,
            UNIQUE(alvo_ano, alvo_mes, scope_key, gerado_data)
        );
        CREATE INDEX IF NOT EXISTS idx_analytics_forecast_scope_alvo
            ON analytics_forecast_snapshots(scope_key, alvo_ano, alvo_mes);
        CREATE TABLE IF NOT EXISTS analytics_scenario_assumptions (
            chave TEXT PRIMARY KEY,
            nome TEXT NOT NULL,
            fator_absenteismo REAL NOT NULL DEFAULT 1,
            fator_custo REAL NOT NULL DEFAULT 1,
            fator_custo_ampliado REAL NOT NULL DEFAULT 1,
            descricao TEXT NOT NULL DEFAULT '',
            ativo INTEGER NOT NULL DEFAULT 1,
            atualizado_por TEXT NOT NULL DEFAULT 'system',
            atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS analytics_sync_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            status TEXT NOT NULL DEFAULT 'nunca_executado',
            iniciado_em TEXT,
            finalizado_em TEXT,
            duracao_ms INTEGER,
            origem TEXT NOT NULL DEFAULT 'analytics_service',
            ultimo_erro TEXT,
            registros_operacionais INTEGER NOT NULL DEFAULT 0,
            fatos_analiticos INTEGER NOT NULL DEFAULT 0,
            ultimo_registro_operacional TEXT,
            ultimo_fato_analitico TEXT,
            detalhes_json TEXT NOT NULL DEFAULT '{}'
        );
        CREATE TABLE IF NOT EXISTS analytics_clientes_receita (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            codigo TEXT NOT NULL DEFAULT '',
            ativo INTEGER NOT NULL DEFAULT 1,
            observacao TEXT NOT NULL DEFAULT '',
            criado_por TEXT NOT NULL DEFAULT 'system',
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            atualizado_por TEXT NOT NULL DEFAULT 'system',
            atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_analytics_cliente_codigo
            ON analytics_clientes_receita(lower(codigo)) WHERE trim(codigo) != '';
        CREATE TABLE IF NOT EXISTS analytics_contratos_receita (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cliente_id INTEGER NOT NULL,
            nome TEXT NOT NULL,
            codigo TEXT NOT NULL DEFAULT '',
            vigencia_inicio TEXT NOT NULL,
            vigencia_fim TEXT,
            modelo_receita TEXT NOT NULL DEFAULT 'mensal',
            receita_mensal REAL NOT NULL DEFAULT 0,
            valor_hora REAL NOT NULL DEFAULT 0,
            horas_vendidas REAL NOT NULL DEFAULT 0,
            centro_custo TEXT NOT NULL DEFAULT '',
            departamento TEXT NOT NULL DEFAULT '',
            ativo INTEGER NOT NULL DEFAULT 1,
            observacao TEXT NOT NULL DEFAULT '',
            criado_por TEXT NOT NULL DEFAULT 'system',
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            atualizado_por TEXT NOT NULL DEFAULT 'system',
            atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (cliente_id) REFERENCES analytics_clientes_receita(id)
                ON DELETE RESTRICT
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_analytics_contrato_codigo
            ON analytics_contratos_receita(lower(codigo)) WHERE trim(codigo) != '';
        CREATE INDEX IF NOT EXISTS idx_analytics_contrato_cliente
            ON analytics_contratos_receita(cliente_id, ativo);
        CREATE INDEX IF NOT EXISTS idx_analytics_contrato_vigencia
            ON analytics_contratos_receita(vigencia_inicio, vigencia_fim, ativo);
        CREATE TABLE IF NOT EXISTS analytics_metas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            indicador TEXT NOT NULL,
            escopo_tipo TEXT NOT NULL DEFAULT 'geral',
            escopo_valor TEXT NOT NULL DEFAULT '',
            vigencia_inicio TEXT NOT NULL DEFAULT '',
            vigencia_fim TEXT NOT NULL DEFAULT '',
            meta REAL NOT NULL,
            limite_atencao REAL,
            limite_critico REAL,
            responsavel TEXT NOT NULL DEFAULT '',
            ativo INTEGER NOT NULL DEFAULT 1,
            criado_por TEXT NOT NULL DEFAULT 'system',
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(indicador, escopo_tipo, escopo_valor, vigencia_inicio)
        );
        CREATE INDEX IF NOT EXISTS idx_analytics_metas_vigencia
            ON analytics_metas(indicador, ativo, vigencia_inicio, vigencia_fim);
        """,
    )
    for name, definition in {
        "responsavel": "TEXT NOT NULL DEFAULT ''",
        "prioridade": "TEXT NOT NULL DEFAULT 'media'",
        "vencimento": "TEXT NOT NULL DEFAULT ''",
        "sla_horas": "INTEGER NOT NULL DEFAULT 24",
        "impacto_financeiro": "REAL NOT NULL DEFAULT 0",
        "evidencia": "TEXT NOT NULL DEFAULT ''",
        "proximo_passo": "TEXT NOT NULL DEFAULT ''",
        "concluido_em": "TEXT NOT NULL DEFAULT ''",
        "resultado_revisao": "TEXT NOT NULL DEFAULT ''",
        "revisado_por": "TEXT NOT NULL DEFAULT ''",
        "revisado_em": "TEXT NOT NULL DEFAULT ''",
    }.items():
        _add_column(conn, "alerta_decisoes", name, definition)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_alerta_workflow_prazo "
        "ON alerta_decisoes(status, prioridade, vencimento)"
    )
    for scenario in DEFAULT_SCENARIOS:
        conn.execute(
            """
            INSERT OR IGNORE INTO analytics_scenario_assumptions (
                chave, nome, fator_absenteismo, fator_custo,
                fator_custo_ampliado, descricao
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                scenario["chave"],
                scenario["nome"],
                scenario["fator_absenteismo"],
                scenario["fator_custo"],
                scenario["fator_custo_ampliado"],
                scenario["descricao"],
            ),
        )
    conn.execute("INSERT OR IGNORE INTO analytics_sync_state (id) VALUES (1)")
    for indicador, meta, atencao, critico in AnalyticsWorkflowService.METAS_PADRAO:
        conn.execute(
            """
            INSERT OR IGNORE INTO analytics_metas (
                indicador, escopo_tipo, escopo_valor, meta,
                limite_atencao, limite_critico, responsavel, criado_por
            ) VALUES (?, 'geral', '', ?, ?, ?, 'Administracao', 'system')
            """,
            (indicador, meta, atencao, critico),
        )


def _migration_005_security_jobs_recovery(conn: sqlite3.Connection) -> None:
    """Fecha escopos implicitos e versiona autorizacao, retries e entregas."""
    _add_column(conn, "usuarios", "authz_version", "INTEGER NOT NULL DEFAULT 1")
    _add_column(conn, "sessoes_ativas", "authz_version", "INTEGER NOT NULL DEFAULT 1")
    _add_column(conn, "job_queue", "idempotency_key", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "job_queue", "retry_after", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "job_queue", "dead_lettered_at", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "job_queue", "resolved_at", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "dominio_outbox", "max_tentativas", "INTEGER NOT NULL DEFAULT 5")
    _add_column(
        conn, "dominio_outbox", "proxima_tentativa_em", "TEXT NOT NULL DEFAULT ''"
    )
    _add_column(conn, "dominio_outbox", "resolvido_em", "TEXT NOT NULL DEFAULT ''")
    _add_column(
        conn, "telemetria_snapshots", "jobs_failed_active", "INTEGER NOT NULL DEFAULT 0"
    )
    _add_column(
        conn,
        "alertas_externos_entregas",
        "proxima_tentativa_em",
        "TEXT NOT NULL DEFAULT ''",
    )
    _add_column(
        conn, "alertas_externos_entregas", "entregue_em", "TEXT NOT NULL DEFAULT ''"
    )
    _add_column(
        conn,
        "alertas_externos_entregas",
        "evento_tipo",
        "TEXT NOT NULL DEFAULT 'alerta'",
    )

    # Preserva o comportamento dos operadores historicos de forma explicita.
    # Depois desta migracao, ausencia de escopo significa ausencia de acesso.
    conn.execute("""
        INSERT OR IGNORE INTO usuario_escopos (
            username, escopo_tipo, escopo_valor, criado_por
        )
        SELECT u.username, 'global', '*', 'migration:005'
        FROM usuarios u
        WHERE lower(COALESCE(u.role, '')) != 'admin'
          AND u.funcionario_id IS NULL
          AND COALESCE(u.profile_key, '') != 'gestor_setor'
          AND EXISTS (
              SELECT 1 FROM usuario_permissoes up WHERE up.username=u.username
          )
          AND NOT EXISTS (
              SELECT 1 FROM usuario_escopos ue WHERE ue.username=u.username
          )
        """)
    conn.execute("""
        UPDATE sessoes_ativas
        SET authz_version=COALESCE((
            SELECT authz_version FROM usuarios
            WHERE usuarios.username=sessoes_ativas.username
        ), 0)
        """)
    from nucleo.security_integrity import sign_user

    for row in conn.execute("SELECT id FROM usuarios ORDER BY id").fetchall():
        sign_user(conn, int(row["id"]))
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS alertas_externos_estado (
            alerta_chave TEXT PRIMARY KEY,
            ativo INTEGER NOT NULL DEFAULT 1,
            primeiro_evento_em TEXT NOT NULL,
            ultimo_evento_em TEXT NOT NULL,
            ultima_entrega_em TEXT NOT NULL DEFAULT '',
            recuperacao_entregue_em TEXT NOT NULL DEFAULT ''
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_job_idempotency
            ON job_queue(job_type, idempotency_key)
            WHERE trim(idempotency_key) != '';
        CREATE INDEX IF NOT EXISTS idx_job_retry
            ON job_queue(status, retry_after, scheduled_for, priority);
        CREATE INDEX IF NOT EXISTS idx_outbox_retry
            ON dominio_outbox(status, proxima_tentativa_em, criado_em);
        CREATE INDEX IF NOT EXISTS idx_alertas_entrega_status
            ON alertas_externos_entregas(status, proxima_tentativa_em, tentativa_em);
        CREATE INDEX IF NOT EXISTS idx_alertas_estado_ativo
            ON alertas_externos_estado(ativo, ultimo_evento_em);
        """,
    )


def _migration_006_portal_requests_and_cleanup(conn: sqlite3.Connection) -> None:
    """Formaliza solicitações do portal e limpeza facial recuperável."""
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS portal_solicitacoes_cadastrais (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            protocolo TEXT NOT NULL UNIQUE,
            funcionario_id INTEGER NOT NULL,
            campo TEXT NOT NULL,
            valor_solicitado TEXT NOT NULL,
            justificativa TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pendente'
                CHECK (status IN ('pendente', 'em_analise', 'aprovada', 'recusada', 'cancelada')),
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            responsavel TEXT NOT NULL DEFAULT '',
            decisao TEXT NOT NULL DEFAULT '',
            decidido_em TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_portal_solicitacoes_func
            ON portal_solicitacoes_cadastrais(funcionario_id, status, criado_em);
        CREATE INDEX IF NOT EXISTS idx_portal_solicitacoes_status
            ON portal_solicitacoes_cadastrais(status, atualizado_em);

        CREATE TABLE IF NOT EXISTS facial_cleanup_outbox (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            motivo TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pendente'
                CHECK (status IN ('pendente', 'processando', 'concluido', 'falhou')),
            tentativas INTEGER NOT NULL DEFAULT 0,
            proxima_tentativa_em TEXT NOT NULL DEFAULT '',
            ultimo_erro TEXT NOT NULL DEFAULT '',
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            concluido_em TEXT NOT NULL DEFAULT ''
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_facial_cleanup_active_unique
            ON facial_cleanup_outbox(funcionario_id)
            WHERE status IN ('pendente', 'processando', 'falhou');
        CREATE INDEX IF NOT EXISTS idx_facial_cleanup_retry
            ON facial_cleanup_outbox(status, proxima_tentativa_em, criado_em);

        CREATE TABLE IF NOT EXISTS portal_comprovantes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            token TEXT NOT NULL UNIQUE,
            protocolo TEXT NOT NULL,
            tipo TEXT NOT NULL,
            referencia_id INTEGER NOT NULL,
            funcionario_id INTEGER NOT NULL,
            criado_em TEXT NOT NULL,
            UNIQUE(tipo, referencia_id),
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_portal_comprovantes_func
            ON portal_comprovantes(funcionario_id, criado_em);
        """,
    )


def _migration_007_money_cents(conn: sqlite3.Connection) -> None:
    """Adiciona representação exata sem quebrar consumidores legados de REAL."""
    _add_column(
        conn, "funcionarios", "valor_hora_centavos", "INTEGER NOT NULL DEFAULT 0"
    )
    _add_column(
        conn, "funcionarios", "salario_mensal_centavos", "INTEGER NOT NULL DEFAULT 0"
    )
    _add_column(
        conn, "ajustes_financeiros", "valor_centavos", "INTEGER NOT NULL DEFAULT 0"
    )
    _add_column(
        conn,
        "fechamentos_mensais",
        "valor_liquido_centavos",
        "INTEGER NOT NULL DEFAULT 0",
    )
    conn.execute(
        "UPDATE funcionarios SET valor_hora_centavos=CAST(ROUND(COALESCE(valor_hora,0)*100) AS INTEGER) "
        "WHERE valor_hora_centavos=0 AND COALESCE(valor_hora,0)<>0"
    )
    conn.execute(
        "UPDATE funcionarios SET salario_mensal_centavos=CAST(ROUND(COALESCE(salario_mensal,0)*100) AS INTEGER) "
        "WHERE salario_mensal_centavos=0 AND COALESCE(salario_mensal,0)<>0"
    )
    conn.execute(
        "UPDATE ajustes_financeiros SET valor_centavos=CAST(ROUND(COALESCE(valor,0)*100) AS INTEGER) "
        "WHERE valor_centavos=0 AND COALESCE(valor,0)<>0"
    )
    conn.execute(
        "UPDATE fechamentos_mensais SET valor_liquido_centavos=CAST(ROUND(COALESCE(valor_liquido,0)*100) AS INTEGER) "
        "WHERE valor_liquido_centavos=0 AND COALESCE(valor_liquido,0)<>0"
    )


def _migration_008_profile_contacts_and_cleanup_history(
    conn: sqlite3.Connection,
) -> None:
    """Aplica pedidos aprovados e permite múltiplas revogações concluídas."""
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS funcionario_dados_cadastrais (
            funcionario_id INTEGER PRIMARY KEY,
            telefone TEXT NOT NULL DEFAULT '',
            email TEXT NOT NULL DEFAULT '',
            endereco TEXT NOT NULL DEFAULT '',
            contato_emergencia TEXT NOT NULL DEFAULT '',
            atualizado_em TEXT NOT NULL DEFAULT '',
            atualizado_por TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        """,
    )
    table_row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='facial_cleanup_outbox'"
    ).fetchone()
    table_sql = str(table_row[0] if table_row else "").replace(" ", "").lower()
    if "unique(funcionario_id,status)" in table_sql:
        _execute_script(
            conn,
            """
            ALTER TABLE facial_cleanup_outbox RENAME TO facial_cleanup_outbox_legacy;
            CREATE TABLE facial_cleanup_outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id INTEGER NOT NULL,
                motivo TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pendente'
                    CHECK (status IN ('pendente', 'processando', 'concluido', 'falhou')),
                tentativas INTEGER NOT NULL DEFAULT 0,
                proxima_tentativa_em TEXT NOT NULL DEFAULT '',
                ultimo_erro TEXT NOT NULL DEFAULT '',
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL,
                concluido_em TEXT NOT NULL DEFAULT ''
            );
            INSERT INTO facial_cleanup_outbox (
                id, funcionario_id, motivo, status, tentativas,
                proxima_tentativa_em, ultimo_erro, criado_em,
                atualizado_em, concluido_em
            )
            SELECT id, funcionario_id, motivo, status, tentativas,
                   proxima_tentativa_em, ultimo_erro, criado_em,
                   atualizado_em, concluido_em
            FROM facial_cleanup_outbox_legacy;
            DROP TABLE facial_cleanup_outbox_legacy;
            """,
        )
    conn.execute("""
        DELETE FROM facial_cleanup_outbox
        WHERE status IN ('pendente', 'processando', 'falhou')
          AND id NOT IN (
              SELECT MAX(id) FROM facial_cleanup_outbox
              WHERE status IN ('pendente', 'processando', 'falhou')
              GROUP BY funcionario_id
          )
        """)
    _execute_script(
        conn,
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_facial_cleanup_active_unique
            ON facial_cleanup_outbox(funcionario_id)
            WHERE status IN ('pendente', 'processando', 'falhou');
        CREATE INDEX IF NOT EXISTS idx_facial_cleanup_retry
            ON facial_cleanup_outbox(status, proxima_tentativa_em, criado_em);
        """,
    )


def _migration_009_portal_onboarding_account_identity(
    conn: sqlite3.Connection,
) -> None:
    """Converte o onboarding legado por username para o ID imutável da conta."""
    exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='portal_onboarding'"
    ).fetchone()
    if not exists:
        _execute_script(
            conn,
            """
            CREATE TABLE portal_onboarding (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                usuario_id INTEGER NOT NULL,
                funcionario_id INTEGER NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('concluido', 'pulado')),
                criado_em TEXT NOT NULL,
                atualizado_em TEXT NOT NULL,
                UNIQUE(usuario_id, funcionario_id),
                FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
                FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
            );
            """,
        )
        return
    if "usuario_id" in _column_names(conn, "portal_onboarding"):
        return

    conn.execute(
        "ALTER TABLE portal_onboarding RENAME TO portal_onboarding_username_legacy_v9"
    )
    _execute_script(
        conn,
        """
        CREATE TABLE portal_onboarding (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario_id INTEGER NOT NULL,
            funcionario_id INTEGER NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('concluido', 'pulado')),
            criado_em TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            UNIQUE(usuario_id, funcionario_id),
            FOREIGN KEY (usuario_id) REFERENCES usuarios(id) ON DELETE CASCADE,
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        """,
    )
    conn.execute("""
        INSERT OR IGNORE INTO portal_onboarding (
            usuario_id, funcionario_id, status, criado_em, atualizado_em
        )
        SELECT u.id, p.funcionario_id, p.status, p.criado_em, p.atualizado_em
        FROM portal_onboarding_username_legacy_v9 p
        JOIN usuarios u ON u.username=p.username
        """)
    conn.execute("DROP TABLE portal_onboarding_username_legacy_v9")


def _migration_010_report_acceptance_release(conn: sqlite3.Connection) -> None:
    _add_column(conn, "fechamentos_mensais", "aceite_liberado_em", "TEXT DEFAULT ''")
    _add_column(conn, "fechamentos_mensais", "aceite_liberado_por", "TEXT DEFAULT ''")
    _add_column(
        conn,
        "fechamentos_mensais",
        "aceite_liberado_observacao",
        "TEXT DEFAULT ''",
    )


def _migration_011_individual_vale_acceptance(conn: sqlite3.Connection) -> None:
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS ciencia_vales_itens (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vale_id INTEGER NOT NULL,
            funcionario_id INTEGER NOT NULL,
            vale_fingerprint TEXT NOT NULL,
            valor_vale REAL NOT NULL DEFAULT 0,
            assinado_em TEXT NOT NULL,
            assinado_por TEXT NOT NULL DEFAULT '',
            termo_versao TEXT NOT NULL DEFAULT '',
            observacao TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (vale_id) REFERENCES vales(id) ON DELETE CASCADE,
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_ciencia_vales_itens_vale
            ON ciencia_vales_itens(vale_id, id DESC);

        CREATE INDEX IF NOT EXISTS idx_ciencia_vales_itens_funcionario
            ON ciencia_vales_itens(funcionario_id, assinado_em DESC);
        """,
    )


def _is_session_token_digest(value: str) -> bool:
    return len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def _is_legacy_session_token(value: str) -> bool:
    return len(value) == 43 and all(
        char.isascii() and (char.isalnum() or char in "_-") for char in value
    )


def _migration_013_retire_plaintext_session_tokens(
    conn: sqlite3.Connection,
) -> None:
    """Remove bearer em claro e revoga suas sessões sem expor os valores."""
    table_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessoes_ativas'"
    ).fetchone()
    if not table_exists:
        return

    rows = conn.execute(
        "SELECT id, session_token, revoked_at FROM sessoes_ativas ORDER BY id"
    ).fetchall()
    digests: dict[str, int] = {}
    legacy_rows: list[tuple[int, str, bool]] = []

    for row in rows:
        session_id = int(row[0])
        stored = str(row[1] or "")
        if _is_session_token_digest(stored):
            digest = stored
        elif _is_legacy_session_token(stored):
            digest = hashlib.sha256(stored.encode("utf-8")).hexdigest()
            legacy_rows.append((session_id, digest, not bool(str(row[2] or ""))))
        else:
            raise RuntimeError(
                "SEC-019 abortada: formato de session_token desconhecido."
            )
        previous_id = digests.get(digest)
        if previous_id is not None and previous_id != session_id:
            raise RuntimeError(
                "SEC-019 abortada: colisão de session_token detectada."
            )
        digests[digest] = session_id

    retired_at = utc_now_iso()
    for session_id, digest, was_active in legacy_rows:
        if was_active:
            conn.execute(
                """
                UPDATE sessoes_ativas
                SET session_token=?, revoked_at=?, revoke_reason=?
                WHERE id=?
                """,
                (digest, retired_at, "sec019_legacy_token_retired", session_id),
            )
            conn.execute(
                """
                UPDATE sessoes_refresh
                SET revoked_at=?
                WHERE session_id=? AND COALESCE(revoked_at, '')=''
                """,
                (retired_at, session_id),
            )
        else:
            conn.execute(
                "UPDATE sessoes_ativas SET session_token=? WHERE id=?",
                (digest, session_id),
            )


def _migration_014_signature_photo_migration_journal(
    conn: sqlite3.Connection,
) -> None:
    """Registra a troca de fotos legadas sem alterar o log de aceite."""
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS assinatura_foto_migracoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            batch_id TEXT NOT NULL,
            source_kind TEXT NOT NULL DEFAULT 'referenced'
                CHECK (source_kind IN ('referenced', 'orphan')),
            legacy_path TEXT NOT NULL,
            encrypted_path TEXT NOT NULL,
            funcionario_id INTEGER NOT NULL,
            mes INTEGER NOT NULL,
            ano INTEGER NOT NULL,
            foto_hash TEXT NOT NULL,
            envelope_version INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'prepared'
                CHECK (status IN ('prepared', 'active', 'rolled_back')),
            legacy_removed INTEGER NOT NULL DEFAULT 0,
            retention_policy TEXT NOT NULL DEFAULT '',
            retention_until TEXT NOT NULL DEFAULT '',
            approval_reference TEXT NOT NULL DEFAULT '',
            legacy_removed_at TEXT NOT NULL DEFAULT '',
            legacy_removed_by TEXT NOT NULL DEFAULT '',
            rolled_back_at TEXT NOT NULL DEFAULT '',
            rolled_back_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            activated_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            UNIQUE(legacy_path, funcionario_id, mes, ano, foto_hash),
            UNIQUE(legacy_path),
            UNIQUE(encrypted_path)
        );

        CREATE INDEX IF NOT EXISTS idx_assinatura_foto_migracoes_lookup
            ON assinatura_foto_migracoes(
                legacy_path, funcionario_id, mes, ano, foto_hash, status
            );
        CREATE INDEX IF NOT EXISTS idx_assinatura_foto_migracoes_retention
            ON assinatura_foto_migracoes(status, retention_until, legacy_removed);
        CREATE INDEX IF NOT EXISTS idx_assinatura_foto_migracoes_batch
            ON assinatura_foto_migracoes(batch_id, status);
        CREATE INDEX IF NOT EXISTS idx_assinatura_foto_migracoes_source
            ON assinatura_foto_migracoes(source_kind, status, legacy_removed);
        """,
    )


def _migration_015_tenant_provisioning_requests(conn: sqlite3.Connection) -> None:
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS tenant_provisioning_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tenant TEXT NOT NULL UNIQUE,
            domain TEXT NOT NULL,
            port INTEGER NOT NULL,
            emitir_https INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'pendente',
            message TEXT NOT NULL DEFAULT '',
            created_by TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            started_at TEXT NOT NULL DEFAULT '',
            finished_at TEXT NOT NULL DEFAULT ''
        );

        CREATE INDEX IF NOT EXISTS idx_tenant_provisioning_status
            ON tenant_provisioning_requests(status, created_at);
        """,
    )



def _migration_016_empresa_dominio(conn: sqlite3.Connection) -> None:
    _add_column(conn, "empresa", "dominio", "TEXT NOT NULL DEFAULT ''")




def _migration_017_tenant_empresa_onboarding(conn: sqlite3.Connection) -> None:
    _add_column(conn, "tenant_provisioning_requests", "empresa_nome", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "tenant_provisioning_requests", "empresa_cnpj", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "tenant_provisioning_requests", "empresa_endereco", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "tenant_provisioning_requests", "empresa_cidade", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "tenant_provisioning_requests", "empresa_estado", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "tenant_provisioning_requests", "empresa_cep", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "tenant_provisioning_requests", "empresa_telefone", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "tenant_provisioning_requests", "empresa_email", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "tenant_provisioning_requests", "logo_filename", "TEXT NOT NULL DEFAULT ''")
    _add_column(conn, "tenant_provisioning_requests", "admin_username", "TEXT NOT NULL DEFAULT 'admin'")
    _add_column(conn, "tenant_provisioning_requests", "admin_password_enc", "TEXT NOT NULL DEFAULT ''")


def _migration_018_tenant_redis_option(conn: sqlite3.Connection) -> None:
    _add_column(conn, "tenant_provisioning_requests", "usar_redis", "INTEGER NOT NULL DEFAULT 0")


def _migration_019_database_indexes(conn: sqlite3.Connection) -> None:
    """Indices idempotentes para consultas frequentes (T4)."""
    statements = [
        "CREATE INDEX IF NOT EXISTS idx_registros_ponto_func_mes_ano ON registros_ponto(funcionario_id, mes, ano)",
        "CREATE INDEX IF NOT EXISTS idx_registros_ponto_data ON registros_ponto(data)",
        "CREATE INDEX IF NOT EXISTS idx_logs_auditoria_timestamp ON logs_auditoria(timestamp)",
        "CREATE INDEX IF NOT EXISTS idx_logs_auditoria_username ON logs_auditoria(username)",
        "CREATE INDEX IF NOT EXISTS idx_auditoria_log_data_hora ON auditoria_log(data_hora)",
    ]
    for sql in statements:
        conn.execute(sql)


def _migration_020_justificativa_anexos(conn: sqlite3.Connection) -> None:
    """Vinculo servidor -> anexo -> justificativa -> funcionario (R-01)."""
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS justificativa_anexos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            justificativa_id INTEGER NOT NULL,
            funcionario_id INTEGER NOT NULL,
            caminho TEXT NOT NULL,
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(justificativa_id),
            FOREIGN KEY (justificativa_id)
                REFERENCES justificativas_ponto(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_justificativa_anexos_just
            ON justificativa_anexos(justificativa_id);
        CREATE INDEX IF NOT EXISTS idx_justificativa_anexos_func
            ON justificativa_anexos(funcionario_id);
        """,
    )


def _migration_021_composite_indexes(conn: sqlite3.Connection) -> None:
    """Indices compostos para consultas frequentes (performance T4).

    Cria indices apenas se as tabelas e colunas existirem, para evitar falhas
    em bases de teste que ainda nao possuem todos os schemas.
    """
    # Verifica quais tabelas/colunas existem
    tables = {
        row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }

    def has_column(table: str, column: str) -> bool:
        if table not in tables:
            return False
        cols = {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        return column in cols

    statements = [
        # Registros de ponto - consultas por funcionario + mes/ano
        ("registros_ponto", "funcionario_id", "CREATE INDEX IF NOT EXISTS idx_registros_ponto_fid_mes_ano ON registros_ponto(funcionario_id, mes, ano)"),
        # Registros de ponto - busca por data
        ("registros_ponto", "data", "CREATE INDEX IF NOT EXISTS idx_registros_ponto_data ON registros_ponto(data)"),
        # Logs de auditoria - consultas por timestamp
        ("logs_auditoria", "timestamp", "CREATE INDEX IF NOT EXISTS idx_logs_auditoria_timestamp ON logs_auditoria(timestamp)"),
        ("logs_auditoria", "username", "CREATE INDEX IF NOT EXISTS idx_logs_auditoria_username ON logs_auditoria(username)"),
        # Auditoria log - consultas por data/hora
        ("auditoria_log", "data_hora", "CREATE INDEX IF NOT EXISTS idx_auditoria_log_data_hora ON auditoria_log(data_hora)"),
        # Registros ponto - busca por funcionario + data
        ("registros_ponto", "funcionario_id", "CREATE INDEX IF NOT EXISTS idx_registros_ponto_fid_data ON registros_ponto(funcionario_id, data)"),
        # Job queue - filtros comuns
        ("job_queue", "status", "CREATE INDEX IF NOT EXISTS idx_job_queue_status_scheduled ON job_queue(status, scheduled_for, priority)"),
        # Backups - listagem por data
        ("backup_eventos", "criado_em", "CREATE INDEX IF NOT EXISTS idx_backup_eventos_criado ON backup_eventos(criado_em)"),
        # Feriados - busca por data
        ("feriados", "data", "CREATE INDEX IF NOT EXISTS idx_feriados_data ON feriados(data)"),
        # Justificativas - consultas por funcionario + periodo
        ("justificativas_ponto", "funcionario_id", "CREATE INDEX IF NOT EXISTS idx_justificativas_fid_data ON justificativas_ponto(funcionario_id, data)"),
    ]

    for table, column, sql in statements:
        if has_column(table, column):
            try:
                conn.execute(sql)
            except sqlite3.OperationalError as e:
                # Log mas nao falha a migracao se o indice ja existe ou a tabela/coluna nao existe
                logger.warning("Indice nao criado (%s): %s", sql, e)

def _migration_027_adicional_noturno(conn: sqlite3.Connection) -> None:
    # shortcut: dias ja salvos ficam em zero nas somas SQL ate serem regravados.
    for coluna in ("noturno_min", "adicional_noturno_min"):
        _add_column(conn, "registros_ponto", coluna, "INTEGER NOT NULL DEFAULT 0")


def _migration_028_justificativa_ajuste(conn: sqlite3.Connection) -> None:
    for coluna in ("data_fim", "horarios"):
        _add_column(conn, "justificativas_ponto", coluna, "TEXT NOT NULL DEFAULT ''")


def _migration_029_avisos_aceite(conn: sqlite3.Connection) -> None:
    for coluna in ("latitude", "longitude", "foto_path", "foto_hash", "facial"):
        _add_column(conn, "justificativas_ponto", coluna, "TEXT NOT NULL DEFAULT ''")
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS ponto_avisos_confirmados (
            funcionario_id INTEGER NOT NULL,
            data TEXT NOT NULL,
            marcacoes TEXT NOT NULL,
            confirmado_por TEXT NOT NULL,
            confirmado_em TEXT NOT NULL,
            PRIMARY KEY (funcionario_id, data)
        );
        CREATE TABLE IF NOT EXISTS ponto_ajuste_aceites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            data TEXT NOT NULL,
            antes TEXT NOT NULL,
            depois TEXT NOT NULL,
            motivo TEXT NOT NULL DEFAULT '',
            ajustado_por TEXT NOT NULL,
            ajustado_em TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pendente',
            respondido_em TEXT NOT NULL DEFAULT '',
            resposta TEXT NOT NULL DEFAULT '',
            latitude TEXT NOT NULL DEFAULT '',
            longitude TEXT NOT NULL DEFAULT '',
            precisao TEXT NOT NULL DEFAULT '',
            foto_path TEXT NOT NULL DEFAULT '',
            foto_hash TEXT NOT NULL DEFAULT '',
            ip TEXT NOT NULL DEFAULT '',
            facial TEXT NOT NULL DEFAULT '',
            comprovante_hash TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_ajuste_aceites_func
            ON ponto_ajuste_aceites(funcionario_id, status);
        """,
    )


def _migration_030_rep_registros(conn: sqlite3.Connection) -> None:
    """Registro do REP-P (NSR), somente inclusao."""
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS rep_registros (
            nsr INTEGER PRIMARY KEY,
            tipo TEXT NOT NULL,
            funcionario_id INTEGER NOT NULL DEFAULT 0,
            uuid_batida TEXT UNIQUE,
            marcado_em TEXT NOT NULL,
            chave TEXT NOT NULL DEFAULT '',
            hash TEXT NOT NULL DEFAULT '',
            linha TEXT NOT NULL
        );
        """,
    )
    for operacao, verbo in (("UPDATE", "alterado"), ("DELETE", "apagado")):
        conn.execute(
            f"CREATE TRIGGER IF NOT EXISTS rep_registros_sem_{operacao.lower()} "
            f"BEFORE {operacao} ON rep_registros "
            f"BEGIN SELECT RAISE(ABORT, 'registro do REP nao pode ser {verbo}'); END"
        )


def _migration_031_rh_modulos(conn: sqlite3.Connection) -> None:
    """Ferias, locais permitidos, documentos pedidos e entregas de EPI."""
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS ferias (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            periodo TEXT NOT NULL,
            inicio TEXT NOT NULL,
            fim TEXT NOT NULL,
            dias INTEGER NOT NULL,
            abono INTEGER NOT NULL DEFAULT 0,
            historico INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'pendente'
                CHECK (status IN ('pendente', 'aprovado', 'recusado', 'cancelado')),
            dias_marcados TEXT NOT NULL DEFAULT '[]',
            solicitado_por TEXT NOT NULL,
            solicitado_em TEXT NOT NULL,
            decidido_por TEXT NOT NULL DEFAULT '',
            decidido_em TEXT NOT NULL DEFAULT '',
            motivo TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_ferias_func ON ferias(funcionario_id, status);
        CREATE TABLE IF NOT EXISTS locais_permitidos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            raio_metros INTEGER NOT NULL,
            ativo INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS documentos_solicitados (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            titulo TEXT NOT NULL,
            descricao TEXT NOT NULL DEFAULT '',
            prazo TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'pendente'
                CHECK (status IN ('pendente', 'enviado', 'aprovado', 'recusado')),
            arquivo TEXT NOT NULL DEFAULT '',
            arquivo_hash TEXT NOT NULL DEFAULT '',
            enviado_em TEXT NOT NULL DEFAULT '',
            solicitado_por TEXT NOT NULL,
            solicitado_em TEXT NOT NULL,
            decidido_por TEXT NOT NULL DEFAULT '',
            decidido_em TEXT NOT NULL DEFAULT '',
            motivo TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_documentos_func
            ON documentos_solicitados(funcionario_id, status);
        CREATE TABLE IF NOT EXISTS equipamentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            ca_numero TEXT NOT NULL DEFAULT '',
            ca_validade TEXT NOT NULL DEFAULT '',
            ativo INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS equipamento_entregas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            equipamento_id INTEGER NOT NULL,
            nome TEXT NOT NULL,
            ca_numero TEXT NOT NULL DEFAULT '',
            ca_validade TEXT NOT NULL DEFAULT '',
            quantidade INTEGER NOT NULL,
            data TEXT NOT NULL,
            motivo TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'entregue'
                CHECK (status IN ('entregue', 'devolvido', 'cancelado')),
            entregue_por TEXT NOT NULL,
            registrado_em TEXT NOT NULL,
            baixa_data TEXT NOT NULL DEFAULT '',
            baixa_condicao TEXT NOT NULL DEFAULT '',
            baixa_por TEXT NOT NULL DEFAULT '',
            baixa_em TEXT NOT NULL DEFAULT '',
            ciencia_em TEXT NOT NULL DEFAULT '',
            latitude REAL,
            longitude REAL,
            precisao REAL,
            foto_path TEXT NOT NULL DEFAULT '',
            foto_hash TEXT NOT NULL DEFAULT '',
            facial TEXT NOT NULL DEFAULT '',
            ip TEXT NOT NULL DEFAULT '',
            comprovante_hash TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_entregas_func ON equipamento_entregas(funcionario_id);
        """,
    )
    # NR-6 6.5.1: o fornecimento fica registrado; correcao e por baixa ou cancelamento.
    conn.execute(
        "CREATE TRIGGER IF NOT EXISTS equipamento_entregas_sem_delete "
        "BEFORE DELETE ON equipamento_entregas "
        "BEGIN SELECT RAISE(ABORT, 'entrega de equipamento nao pode ser apagada'); END"
    )


def _migration_022_jornada_5x2(conn: sqlite3.Connection) -> None:
    """EC 141/2026 (escala 5x2): regime individual de jornada por funcionario.

    Tabela aditiva; nao altera regras de ponto nem recalcula lancamentos.
    """
    _execute_script(
        conn,
        """
        CREATE TABLE IF NOT EXISTS jornada_regime_funcionario (
            funcionario_id INTEGER PRIMARY KEY,
            regime TEXT NOT NULL DEFAULT 'normal',
            escolaridade_superior INTEGER NOT NULL DEFAULT 0,
            renda_mensal REAL NOT NULL DEFAULT 0,
            atividade TEXT NOT NULL DEFAULT 'demais',
            atualizado_em TEXT NOT NULL DEFAULT '',
            atualizado_por TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        """,
    )


def _migration_023_ponto_indexes(conn: sqlite3.Connection) -> None:
    """Indices idempotentes para consultas de ponto por funcionario/mes/ano/data."""
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ponto_func_mes_ano "
        "ON registros_ponto(funcionario_id, mes, ano)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_ponto_func_data "
        "ON registros_ponto(funcionario_id, data)"
    )


# DB-01: validação numérica com TRIGGERS (sem recriar a tabela).
# Em SQLite, ALTER TABLE ADD CONSTRAINT exige recriar a tabela, e `funcionarios`
# é referenciada por mais de dez tabelas com ON DELETE CASCADE — recriá-la
# dispararia os cascades e apagaria os filhos (registros de ponto, vales,
# fechamentos). Triggers dão a mesma garantia sem recriar nada.
REGRAS_FUNCIONARIOS = {
    "valor_hora": "NEW.valor_hora NOT LIKE 'enc:v1:%' AND (NEW.valor_hora < 0 OR NEW.valor_hora > 1e9)",
    "valor_hora_centavos": (
        "NEW.valor_hora_centavos < 0 OR NEW.valor_hora_centavos > 1e11"
    ),
    "salario_mensal": (
        "NEW.salario_mensal NOT LIKE 'enc:v1:%' AND (NEW.salario_mensal < 0 OR NEW.salario_mensal > 1e12)"
    ),
    "salario_mensal_centavos": (
        "NEW.salario_mensal_centavos < 0 OR NEW.salario_mensal_centavos > 1e14"
    ),
    "carga_horaria": "NEW.carga_horaria <= 0 OR NEW.carga_horaria > 24",
}


def triggers_ddl(tabela: str, regras: dict[str, str]) -> list[str]:
    """Um CREATE TRIGGER por item (nunca junte com ';' nem use executescript()
    em migração: executescript faz COMMIT implícito e quebraria o SAVEPOINT).
    """
    cond_ins = " OR ".join(f"({c})" for c in regras.values())
    stmts = [
        f"CREATE TRIGGER IF NOT EXISTS trg_{tabela}_chk_ins BEFORE INSERT ON {tabela} WHEN {cond_ins} "
        f"BEGIN SELECT RAISE(ABORT, '{tabela}: valor numerico fora da faixa permitida'); END"
    ]
    for col, cond in regras.items():
        stmts.append(
            f"CREATE TRIGGER IF NOT EXISTS trg_{tabela}_chk_upd_{col} BEFORE UPDATE OF {col} ON {tabela} WHEN {cond} "
            f"BEGIN SELECT RAISE(ABORT, '{tabela}.{col}: valor fora da faixa permitida'); END"
        )
    return stmts


def _migration_024_numeric_guards(conn: sqlite3.Connection) -> None:
    """Chamada pelo runner dentro do SAVEPOINT da migração."""
    for stmt in triggers_ddl("funcionarios", REGRAS_FUNCIONARIOS):
        conn.execute(stmt)


def _migration_025_security_alerts(conn: sqlite3.Connection) -> None:
    """Cria tabela de alertas de segurança para lockout repetido (OBS-04)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS security_alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo TEXT NOT NULL,
            username TEXT NOT NULL,
            origem TEXT DEFAULT '',
            detalhes TEXT NOT NULL,
            severidade TEXT NOT NULL DEFAULT 'media',
            criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            lido_em TEXT DEFAULT '',
            resolvido_em TEXT DEFAULT ''
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_security_alerts_username ON security_alerts(username)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_security_alerts_tipo ON security_alerts(tipo)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_security_alerts_criado_em ON security_alerts(criado_em)"
    )


def _migration_026_blind_index_hkdf_v2(conn: sqlite3.Connection) -> None:
    # SA-11: recalcula os indices cegos com a subchave HKDF; uma falha de
    # decifragem aborta o SAVEPOINT inteiro (sem meia migracao).
    from nucleo.field_crypto import rehash_blind_indexes

    rehash_blind_indexes(conn)


def _migration_032_fechamento_regra_calculo(conn: sqlite3.Connection) -> None:
    # 0 = mes finalizado antes desta versao, que conserva o calculo antigo.
    _add_column(conn, "fechamento_mensal_guiado", "regra_calculo", "INTEGER NOT NULL DEFAULT 0")


def _migration_033_privacidade_ciencias(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS privacidade_ciencias (
            funcionario_id INTEGER NOT NULL,
            versao TEXT NOT NULL,
            ciente_em TEXT NOT NULL,
            PRIMARY KEY (funcionario_id, versao),
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        )
        """
    )


def _migration_034_banco_horas_fechamento(conn: sqlite3.Connection) -> None:
    # Quem tinha banco de horas, e com que prazo, quando o mes foi finalizado:
    # mudar o cadastro depois nao pode mudar o valor de um mes fechado.
    # Domingo e feriado so entram no banco se o acordo coletivo permitir.
    _add_column(conn, "banco_horas_config", "domingo_no_banco", "INTEGER NOT NULL DEFAULT 0")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS banco_horas_fechamento (
            funcionario_id INTEGER NOT NULL,
            mes INTEGER NOT NULL,
            ano INTEGER NOT NULL,
            validade_meses INTEGER NOT NULL,
            domingo_no_banco INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (funcionario_id, ano, mes),
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        )
        """)


def _migration_035_turnos_funcionario(conn: sqlite3.Connection) -> None:
    # A escala ja guardava a primeira entrada e a ultima saida. "inicio" vazio
    # marca a escala antiga, que nao diz a duracao de cada turno.
    for coluna in ("saida1", "entrada2", "inicio"):
        _add_column(conn, "escalas_funcionarios", coluna, "TEXT NOT NULL DEFAULT ''")


def _migration_036_cifrar_valores(conn: sqlite3.Connection) -> None:
    """Cifra salario, valor da hora e o texto e a localizacao de justificativas e ajustes."""
    from nucleo.field_crypto import CAMPOS_TEXTO, encrypt_decimal, encrypt_text

    # Os gatilhos antigos tratam texto como numero fora da faixa.
    for coluna in ("ins", *(f"upd_{campo}" for campo in REGRAS_FUNCIONARIOS)):
        conn.execute(f"DROP TRIGGER IF EXISTS trg_funcionarios_chk_{coluna}")
    for linha in conn.execute(
        "SELECT id, valor_hora, valor_hora_centavos, salario_mensal, salario_mensal_centavos FROM funcionarios"
    ).fetchall():
        fid, hora, hora_centavos, salario, salario_centavos = tuple(linha)
        conn.execute(
            "UPDATE funcionarios SET valor_hora=?, valor_hora_centavos=0, "
            "salario_mensal=?, salario_mensal_centavos=0 WHERE id=?",
            (
                encrypt_decimal(hora_centavos / 100 if hora_centavos else hora),
                encrypt_decimal(salario_centavos / 100 if salario_centavos else salario),
                fid,
            ),
        )
    for stmt in triggers_ddl("funcionarios", REGRAS_FUNCIONARIOS):
        conn.execute(stmt)
    for tabela, campos in CAMPOS_TEXTO.items():
        for linha in conn.execute(f"SELECT id, {', '.join(campos)} FROM {tabela}").fetchall():
            rid, *valores = tuple(linha)
            conn.execute(
                f"UPDATE {tabela} SET {', '.join(f'{campo}=?' for campo in campos)} WHERE id=?",
                (*(encrypt_text(valor) for valor in valores), rid),
            )


def _migration_037_folha_pagamento(conn: sqlite3.Connection) -> None:
    # Dados de pessoas ficam cifrados (nucleo.field_crypto); so datas e situacoes ficam abertas.
    _execute_script(conn, """
        CREATE TABLE IF NOT EXISTS folha_config (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            ativo INTEGER NOT NULL DEFAULT 0,
            opcoes TEXT NOT NULL DEFAULT '{}',
            aprovados TEXT NOT NULL DEFAULT '{}',
            atualizado_por TEXT NOT NULL DEFAULT '',
            atualizado_em TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS folha_tabelas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            tipo TEXT NOT NULL,
            inicio TEXT NOT NULL,
            fim TEXT NOT NULL DEFAULT '',
            dados TEXT NOT NULL,
            fonte TEXT NOT NULL,
            criado_por TEXT NOT NULL,
            criado_em TEXT NOT NULL,
            conferido_por TEXT NOT NULL DEFAULT '',
            conferido_em TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS folha_fichas (
            funcionario_id INTEGER PRIMARY KEY,
            dados TEXT NOT NULL,
            atualizado_por TEXT NOT NULL,
            atualizado_em TEXT NOT NULL,
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS folha_salarios (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            vigencia TEXT NOT NULL,
            valor TEXT NOT NULL,
            motivo TEXT NOT NULL,
            criado_por TEXT NOT NULL,
            criado_em TEXT NOT NULL,
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_folha_salarios ON folha_salarios (funcionario_id, vigencia);
        CREATE TABLE IF NOT EXISTS folha_dependentes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            dados TEXT NOT NULL,
            inicio TEXT NOT NULL,
            fim TEXT NOT NULL DEFAULT '',
            criado_por TEXT NOT NULL,
            criado_em TEXT NOT NULL,
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_folha_dependentes ON folha_dependentes (funcionario_id);
        CREATE TABLE IF NOT EXISTS folha_lancamentos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            verba TEXT NOT NULL,
            inicio TEXT NOT NULL,
            fim TEXT NOT NULL DEFAULT '',
            dados TEXT NOT NULL,
            cancelado INTEGER NOT NULL DEFAULT 0,
            criado_por TEXT NOT NULL,
            criado_em TEXT NOT NULL,
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_folha_lancamentos ON folha_lancamentos (funcionario_id);
        CREATE TABLE IF NOT EXISTS folha_classificacoes (
            origem TEXT NOT NULL CHECK (origem IN ('vale', 'ajuste')),
            origem_id INTEGER NOT NULL,
            verba TEXT NOT NULL,
            PRIMARY KEY (origem, origem_id)
        );
        CREATE TABLE IF NOT EXISTS folha_calculos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            funcionario_id INTEGER NOT NULL,
            tipo TEXT NOT NULL,
            referencia TEXT NOT NULL,
            competencia TEXT NOT NULL,
            data_pagamento TEXT NOT NULL,
            versao INTEGER NOT NULL,
            status TEXT NOT NULL,
            parametros TEXT NOT NULL,
            resultado TEXT NOT NULL,
            motivo TEXT NOT NULL DEFAULT '',
            criado_por TEXT NOT NULL,
            criado_em TEXT NOT NULL,
            aprovado_por TEXT NOT NULL DEFAULT '',
            aprovado_em TEXT NOT NULL DEFAULT '',
            pago_por TEXT NOT NULL DEFAULT '',
            pago_em TEXT NOT NULL DEFAULT '',
            FOREIGN KEY (funcionario_id) REFERENCES funcionarios(id) ON DELETE CASCADE
        );
        CREATE UNIQUE INDEX IF NOT EXISTS idx_folha_calculo_vigente
            ON folha_calculos (funcionario_id, tipo, referencia)
            WHERE status IN ('conferencia', 'aprovado', 'pago')
        """)
    from servicos.folha.tabelas import semear

    semear(conn)


MIGRATIONS = (
    Migration(1, "operational_core", _migration_001_operational_core),
    Migration(2, "audit_outbox_telemetry", _migration_002_audit_outbox_telemetry),
    Migration(3, "access_policy_signatures", _migration_003_access_policy_signatures),
    Migration(4, "analytics_schema", _migration_004_analytics_schema),
    Migration(5, "security_jobs_recovery", _migration_005_security_jobs_recovery),
    Migration(
        6,
        "portal_requests_and_cleanup",
        _migration_006_portal_requests_and_cleanup,
    ),
    Migration(7, "money_cents", _migration_007_money_cents),
    Migration(
        8,
        "profile_contacts_and_cleanup_history",
        _migration_008_profile_contacts_and_cleanup_history,
    ),
    Migration(
        9,
        "portal_onboarding_account_identity",
        _migration_009_portal_onboarding_account_identity,
    ),
    Migration(
        10,
        "report_acceptance_release",
        _migration_010_report_acceptance_release,
    ),
    Migration(
        11,
        "individual_vale_acceptance",
        _migration_011_individual_vale_acceptance,
    ),
    # A versão 12 já foi usada em instalações operacionais anteriores.
    Migration(
        13,
        "retire_plaintext_session_tokens",
        _migration_013_retire_plaintext_session_tokens,
    ),
    Migration(
        14,
        "signature_photo_migration_journal",
        _migration_014_signature_photo_migration_journal,
    ),
    Migration(
        15,
        "tenant_provisioning_requests",
        _migration_015_tenant_provisioning_requests,
    ),
    Migration(
        16,
        "empresa_dominio",
        _migration_016_empresa_dominio,
    ),
    Migration(
        17,
        "tenant_empresa_onboarding",
        _migration_017_tenant_empresa_onboarding,
    ),
    Migration(
        18,
        "tenant_redis_option",
        _migration_018_tenant_redis_option,
    ),
    Migration(
        19,
        "database_indexes",
        _migration_019_database_indexes,
    ),
    Migration(
        20,
        "justificativa_anexos",
        _migration_020_justificativa_anexos,
    ),
    Migration(
        21,
        "composite_indexes",
        _migration_021_composite_indexes,
    ),
    Migration(
        22,
        "jornada_5x2",
        _migration_022_jornada_5x2,
    ),
    Migration(
        23,
        "ponto_indexes",
        _migration_023_ponto_indexes,
    ),
    Migration(24, "numeric_guards", _migration_024_numeric_guards),
    Migration(25, "security_alerts", _migration_025_security_alerts),
    Migration(26, "blind_index_hkdf_v2", _migration_026_blind_index_hkdf_v2),
    Migration(27, "adicional_noturno", _migration_027_adicional_noturno),
    Migration(28, "justificativa_ajuste", _migration_028_justificativa_ajuste),
    Migration(29, "avisos_e_aceite_ajuste", _migration_029_avisos_aceite),
    Migration(30, "rep_registros", _migration_030_rep_registros),
    Migration(31, "rh_modulos", _migration_031_rh_modulos),
    Migration(32, "fechamento_regra_calculo", _migration_032_fechamento_regra_calculo),
    Migration(33, "privacidade_ciencias", _migration_033_privacidade_ciencias),
    Migration(34, "banco_horas_fechamento", _migration_034_banco_horas_fechamento),
    Migration(35, "turnos_funcionario", _migration_035_turnos_funcionario),
    Migration(36, "cifrar_valores", _migration_036_cifrar_valores),
    Migration(37, "folha_pagamento", _migration_037_folha_pagamento),
)


def run_migrations(conn: sqlite3.Connection) -> list[MigrationResult]:
    _ensure_schema_migrations_table(conn)
    applied = {
        int(row[0])
        for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
    }
    results: list[MigrationResult] = []
    for migration in MIGRATIONS:
        if migration.version in applied:
            continue
        savepoint = f"migration_{migration.version}"
        bookkeeping: dict[str, str] = {}

        def apply_unit(
            migration: Migration = migration,
            savepoint: str = savepoint,
            bookkeeping: dict[str, str] = bookkeeping,
        ) -> None:
            conn.execute(f"SAVEPOINT {savepoint}")
            try:
                migration.apply(conn)
                applied_at = utc_now_iso()
                _record_applied_migration(
                    conn, migration.version, migration.name, applied_at
                )
                conn.execute(f"RELEASE SAVEPOINT {savepoint}")
                bookkeeping["applied_at"] = applied_at
            except Exception:
                conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                conn.execute(f"RELEASE SAVEPOINT {savepoint}")
                raise

        try:
            _retry_locked(apply_unit, version=migration.version)
        except Exception:
            logger.exception(
                "Falha na migracao %s (%s).",
                migration.version,
                migration.name,
            )
            raise
        results.append(
            {
                "version": migration.version,
                "name": migration.name,
                "applied_at": bookkeeping.get("applied_at", utc_now_iso()),
            }
        )
        logger.info("Migracao %s (%s) aplicada.", migration.version, migration.name)
    conn.commit()
    return results


def migration_status(conn: sqlite3.Connection) -> MigrationStatus:
    try:
        rows = conn.execute(
            "SELECT version, name, applied_at FROM schema_migrations ORDER BY version"
        ).fetchall()
    except Exception:
        rows = []
    current = max((int(row[0]) for row in rows), default=0)
    target = max((migration.version for migration in MIGRATIONS), default=0)
    applied_versions = {int(row[0]) for row in rows}
    pending_versions = [
        migration.version
        for migration in MIGRATIONS
        if migration.version not in applied_versions
    ]
    return {
        "current": current,
        "target": target,
        "pending": len(pending_versions),
        "pending_versions": pending_versions,
        "applied": [
            {
                "version": int(row[0]),
                "name": str(row[1]),
                "applied_at": str(row[2]),
            }
            for row in rows
        ],
    }
