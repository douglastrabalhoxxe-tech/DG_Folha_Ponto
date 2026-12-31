import json
import os
import sqlite3
import threading
from contextlib import closing, contextmanager
from datetime import datetime
from os import PathLike
from pathlib import Path
from typing import Any, cast

from nucleo import paths

BASE_DIR = Path(__file__).resolve().parent.parent
LEGACY_TABLET_DB_PATH = paths.data_path("ponto_tablet_piloto.db")
_INIT_LOCK = threading.RLock()
_INITIALIZED_DB_PATHS: set[str] = set()


def tablet_db_path() -> Path:
    override = os.getenv("FOLHA_PONTO_TABLET_DB", "").strip()
    if override:
        return Path(override)
    from nucleo.database import get_current_db_path

    current_path = get_current_db_path()
    if not current_path:
        raise RuntimeError("Caminho do banco principal nao configurado.")
    return Path(current_path)


def _ensure_parent_dir(path: Any):
    if str(path) == ":memory:":
        return
    path.parent.mkdir(parents=True, exist_ok=True)


def _init_cache_key(db_path: Any = None) -> str | None:
    path = Path(db_path) if db_path else tablet_db_path()
    if str(path) == ":memory:":
        return None
    try:
        return str(path.resolve())
    except OSError:
        return str(path.absolute())


@contextmanager
def get_tablet_conn(db_path: Any=None):
    path = Path(db_path) if db_path else tablet_db_path()
    _ensure_parent_dir(path)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_tablet_piloto_db(db_path: str | PathLike[str] | None = None) -> None:
    cache_key = _init_cache_key(db_path)
    if cache_key and cache_key in _INITIALIZED_DB_PATHS and Path(cache_key).exists():
        return

    with _INIT_LOCK:
        # _INIT_LOCK serializa inicializacoes concorrentes; CREATE IF NOT EXISTS
        # e idempotente
        _init_tablet_piloto_db_uncached(db_path)
        if cache_key:
            _INITIALIZED_DB_PATHS.add(cache_key)


def _init_tablet_piloto_db_uncached(db_path: Any=None):
    with get_tablet_conn(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tablet_dispositivos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                identificador_unico TEXT NOT NULL UNIQUE,
                chave_hash TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'ativo',
                local_instalacao TEXT DEFAULT '',
                gps_modo TEXT NOT NULL DEFAULT 'sempre',
                gps_latitude_fixa REAL DEFAULT NULL,
                gps_longitude_fixa REAL DEFAULT NULL,
                gps_precisao_fixa REAL DEFAULT NULL,
                gps_localizacao_fixa_em TEXT DEFAULT '',
                modo_kiosk INTEGER NOT NULL DEFAULT 0,
                codigo_pareamento TEXT DEFAULT '',
                apk_tipo TEXT DEFAULT '',
                apk_versao TEXT DEFAULT '',
                apk_atualizado_em TEXT DEFAULT '',
                offline_chave_publica_fingerprint TEXT DEFAULT '',
                offline_chave_rotacionada_em TEXT DEFAULT '',
                credencial_forte_hash TEXT DEFAULT '',
                credencial_forte_emitida_em TEXT DEFAULT '',
                ultimo_sync_em TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                revogado_em TEXT DEFAULT '',
                pareamento_expira_em TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS tablet_funcionarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id_sistema INTEGER NOT NULL UNIQUE,
                nome TEXT NOT NULL,
                cargo TEXT DEFAULT '',
                departamento TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Ativo',
                autorizado_piloto INTEGER NOT NULL DEFAULT 1,
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS tablet_biometrias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                funcionario_id_sistema INTEGER NOT NULL,
                versao_modelo TEXT DEFAULT '',
                foto_cadastro_path TEXT DEFAULT '',
                foto_cadastro_hash TEXT DEFAULT '',
                embedding_criptografado TEXT DEFAULT '',
                prova_vida_status TEXT NOT NULL DEFAULT 'nao_informada',
                prova_vida_motivo TEXT DEFAULT '',
                prova_vida_acao TEXT DEFAULT '',
                prova_vida_confianca REAL DEFAULT NULL,
                prova_vida_movimento REAL DEFAULT NULL,
                status TEXT NOT NULL DEFAULT 'ativo',
                origem_cadastro TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                excluido_em TEXT DEFAULT '',
                FOREIGN KEY (funcionario_id_sistema)
                    REFERENCES tablet_funcionarios(funcionario_id_sistema)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tablet_batidas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uuid_batida TEXT NOT NULL UNIQUE,
                funcionario_id_sistema INTEGER,
                dispositivo_id INTEGER NOT NULL,
                data_hora_local TEXT NOT NULL,
                data_hora_servidor TEXT DEFAULT '',
                timezone_dispositivo TEXT DEFAULT '',
                ultima_hora_servidor_conhecida TEXT DEFAULT '',
                tipo_sugerido TEXT DEFAULT '',
                validacao_status TEXT NOT NULL DEFAULT 'pendente',
                confianca REAL DEFAULT NULL,
                modo TEXT NOT NULL DEFAULT 'online',
                status_sync TEXT NOT NULL DEFAULT 'pendente',
                status_revisao TEXT NOT NULL DEFAULT 'pendente',
                revisado_por TEXT DEFAULT '',
                revisado_em TEXT DEFAULT '',
                revisao_tipo TEXT DEFAULT '',
                origem TEXT NOT NULL DEFAULT 'tablet',
                obra_local TEXT DEFAULT '',
                geolocalizacao_justificativa TEXT DEFAULT '',
                latitude REAL DEFAULT NULL,
                longitude REAL DEFAULT NULL,
                precisao_metros REAL DEFAULT NULL,
                localizacao_status TEXT NOT NULL DEFAULT 'nao_informada',
                localizacao_capturada_em TEXT DEFAULT '',
                localizacao_erro TEXT DEFAULT '',
                horario_suspeito INTEGER NOT NULL DEFAULT 0,
                motivo_rejeicao TEXT DEFAULT '',
                observacao TEXT DEFAULT '',
                hash_integridade TEXT DEFAULT '',
                registro_ponto_id INTEGER,
                status_aplicacao TEXT NOT NULL DEFAULT 'nao_aplicavel',
                aplicado_principal_em TEXT DEFAULT '',
                erro_aplicacao TEXT DEFAULT '',
                campo_ponto TEXT DEFAULT '',
                mapeamento_status TEXT NOT NULL DEFAULT 'pendente',
                mapeamento_observacao TEXT DEFAULT '',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                sincronizado_em TEXT DEFAULT '',
                FOREIGN KEY (dispositivo_id)
                    REFERENCES tablet_dispositivos(id)
                    ON DELETE RESTRICT,
                FOREIGN KEY (funcionario_id_sistema)
                    REFERENCES tablet_funcionarios(funcionario_id_sistema)
                    ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS tablet_auditoria (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entidade TEXT NOT NULL,
                entidade_id TEXT DEFAULT '',
                acao TEXT NOT NULL,
                detalhes_json TEXT DEFAULT '',
                origem TEXT DEFAULT 'system',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS tablet_sync_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dispositivo_id INTEGER,
                inicio_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                fim_em TEXT DEFAULT '',
                total_enviado INTEGER NOT NULL DEFAULT 0,
                total_aceito INTEGER NOT NULL DEFAULT 0,
                total_rejeitado INTEGER NOT NULL DEFAULT 0,
                erro TEXT DEFAULT '',
                ip_origem TEXT DEFAULT '',
                FOREIGN KEY (dispositivo_id)
                    REFERENCES tablet_dispositivos(id)
                    ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS tablet_comandos_dispositivo (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token TEXT NOT NULL UNIQUE,
                dispositivo_id INTEGER NOT NULL,
                tipo TEXT NOT NULL DEFAULT 'sincronizar_pendentes',
                status TEXT NOT NULL DEFAULT 'pendente'
                    CHECK(status IN ('pendente', 'recebido', 'concluido', 'erro')),
                solicitado_por TEXT NOT NULL DEFAULT 'system',
                solicitado_em TEXT NOT NULL,
                recebido_em TEXT DEFAULT '',
                finalizado_em TEXT DEFAULT '',
                total_enviado INTEGER NOT NULL DEFAULT 0,
                total_aceito INTEGER NOT NULL DEFAULT 0,
                total_rejeitado INTEGER NOT NULL DEFAULT 0,
                total_pendente INTEGER NOT NULL DEFAULT 0,
                erro TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL,
                FOREIGN KEY (dispositivo_id)
                    REFERENCES tablet_dispositivos(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tablet_diagnosticos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dispositivo_id INTEGER NOT NULL,
                evento_id TEXT NOT NULL,
                app_versao TEXT DEFAULT '',
                nivel TEXT NOT NULL DEFAULT 'info',
                evento TEXT NOT NULL,
                detalhes_json TEXT DEFAULT '',
                uuid_batida TEXT DEFAULT '',
                fila_pendente INTEGER DEFAULT NULL,
                modo_conexao TEXT DEFAULT '',
                criado_dispositivo_em TEXT DEFAULT '',
                recebido_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(dispositivo_id, evento_id),
                FOREIGN KEY (dispositivo_id)
                    REFERENCES tablet_dispositivos(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tablet_offline_provisionamentos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provision_id TEXT NOT NULL UNIQUE,
                dispositivo_id INTEGER NOT NULL,
                versao INTEGER NOT NULL DEFAULT 1,
                chave_publica_jwk TEXT NOT NULL,
                chave_publica_fingerprint TEXT NOT NULL,
                referencias_hash TEXT NOT NULL,
                gps_fixo_hash TEXT NOT NULL DEFAULT '',
                manifesto_hash TEXT NOT NULL,
                emitido_em TEXT NOT NULL,
                expira_em TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'ativo',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (dispositivo_id)
                    REFERENCES tablet_dispositivos(id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tablet_offline_referencias_snapshot (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                provision_id TEXT NOT NULL,
                funcionario_id_sistema INTEGER NOT NULL,
                modelo_versao TEXT NOT NULL,
                referencia_hash TEXT NOT NULL,
                embedding_hash TEXT NOT NULL,
                embedding_criptografado TEXT NOT NULL,
                retencao_status TEXT NOT NULL DEFAULT 'imutavel'
                    CHECK(retencao_status='imutavel'),
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(provision_id, funcionario_id_sistema),
                FOREIGN KEY (provision_id)
                    REFERENCES tablet_offline_provisionamentos(provision_id)
                    ON DELETE RESTRICT
            );

            CREATE TABLE IF NOT EXISTS tablet_offline_nonces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dispositivo_id INTEGER NOT NULL,
                provision_id TEXT NOT NULL,
                nonce TEXT NOT NULL,
                uuid_batida TEXT NOT NULL,
                pacote_hash TEXT NOT NULL,
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(dispositivo_id, nonce),
                UNIQUE(dispositivo_id, uuid_batida),
                FOREIGN KEY (dispositivo_id)
                    REFERENCES tablet_dispositivos(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (provision_id)
                    REFERENCES tablet_offline_provisionamentos(provision_id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tablet_apk_historico (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dispositivo_id INTEGER,
                apk_tipo TEXT NOT NULL DEFAULT '',
                versao_anterior TEXT DEFAULT '',
                versao_nova TEXT NOT NULL DEFAULT '',
                versao_publicada TEXT DEFAULT '',
                sha256_publicado TEXT DEFAULT '',
                responsavel TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT '',
                origem TEXT DEFAULT 'sync',
                criado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (dispositivo_id)
                    REFERENCES tablet_dispositivos(id)
                    ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS tablet_configuracoes (
                chave TEXT PRIMARY KEY,
                valor TEXT NOT NULL DEFAULT '',
                descricao TEXT DEFAULT '',
                atualizado_em TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE INDEX IF NOT EXISTS idx_tablet_batidas_func_data
                ON tablet_batidas(funcionario_id_sistema, data_hora_local);
            CREATE INDEX IF NOT EXISTS idx_tablet_batidas_data_hora
                ON tablet_batidas(data_hora_local);
            CREATE INDEX IF NOT EXISTS idx_tablet_batidas_dispositivo
                ON tablet_batidas(dispositivo_id, status_sync);
            CREATE INDEX IF NOT EXISTS idx_tablet_batidas_revisao
                ON tablet_batidas(status_revisao, horario_suspeito);
            CREATE INDEX IF NOT EXISTS idx_tablet_auditoria_entidade
                ON tablet_auditoria(entidade, entidade_id, criado_em);
            CREATE INDEX IF NOT EXISTS idx_tablet_sync_dispositivo
                ON tablet_sync_log(dispositivo_id, inicio_em);
            CREATE INDEX IF NOT EXISTS idx_tablet_sync_ultimo
                ON tablet_sync_log(dispositivo_id, id DESC);
            CREATE INDEX IF NOT EXISTS idx_tablet_comandos_dispositivo
                ON tablet_comandos_dispositivo(dispositivo_id, id DESC);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_tablet_comando_ativo_dispositivo
                ON tablet_comandos_dispositivo(dispositivo_id)
                WHERE status IN ('pendente', 'recebido');
            CREATE INDEX IF NOT EXISTS idx_tablet_diagnosticos_dispositivo
                ON tablet_diagnosticos(dispositivo_id, recebido_em);
            CREATE INDEX IF NOT EXISTS idx_tablet_diagnosticos_fila_atual
                ON tablet_diagnosticos(dispositivo_id, id DESC)
                WHERE fila_pendente IS NOT NULL;
            CREATE INDEX IF NOT EXISTS idx_tablet_diagnosticos_batida
                ON tablet_diagnosticos(uuid_batida, recebido_em);
            CREATE INDEX IF NOT EXISTS idx_tablet_offline_provision_dispositivo
                ON tablet_offline_provisionamentos(dispositivo_id, status, expira_em);
            CREATE INDEX IF NOT EXISTS idx_tablet_offline_snapshot_provision
                ON tablet_offline_referencias_snapshot(provision_id);
            CREATE INDEX IF NOT EXISTS idx_tablet_offline_nonce_provision
                ON tablet_offline_nonces(provision_id, criado_em);
            CREATE INDEX IF NOT EXISTS idx_tablet_apk_hist_dispositivo
                ON tablet_apk_historico(dispositivo_id, criado_em);
            CREATE UNIQUE INDEX IF NOT EXISTS idx_tablet_biometrias_funcionario
                ON tablet_biometrias(funcionario_id_sistema);

            CREATE TRIGGER IF NOT EXISTS trg_tablet_offline_snapshot_immutable_update
            BEFORE UPDATE ON tablet_offline_referencias_snapshot
            BEGIN
                SELECT RAISE(ABORT, 'snapshot facial offline imutavel');
            END;

            DROP TRIGGER IF EXISTS trg_tablet_offline_snapshot_immutable_delete;
            CREATE TRIGGER trg_tablet_offline_snapshot_immutable_delete
            BEFORE DELETE ON tablet_offline_referencias_snapshot
            WHEN NOT EXISTS (
                SELECT 1 FROM tablet_offline_provisionamentos p
                WHERE p.provision_id=OLD.provision_id AND (
                    datetime(p.expira_em) < datetime('now', '-30 days')
                    OR EXISTS (
                        SELECT 1 FROM tablet_offline_provisionamentos n
                        WHERE n.dispositivo_id=p.dispositivo_id AND n.id > p.id
                          AND datetime(n.emitido_em) < datetime('now', '-30 days')
                    )
                )
            )
            BEGIN
                SELECT RAISE(ABORT, 'snapshot facial offline retido');
            END;
            """
        )
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(tablet_batidas)").fetchall()
        }
        for statement, column in (
            ("ALTER TABLE tablet_batidas ADD COLUMN registro_ponto_id INTEGER", "registro_ponto_id"),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN status_aplicacao TEXT NOT NULL DEFAULT 'nao_aplicavel'",
                "status_aplicacao",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN aplicado_principal_em TEXT DEFAULT ''",
                "aplicado_principal_em",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN erro_aplicacao TEXT DEFAULT ''",
                "erro_aplicacao",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN campo_ponto TEXT DEFAULT ''",
                "campo_ponto",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN mapeamento_status TEXT NOT NULL DEFAULT 'pendente'",
                "mapeamento_status",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN mapeamento_observacao TEXT DEFAULT ''",
                "mapeamento_observacao",
            ),
            ("ALTER TABLE tablet_batidas ADD COLUMN latitude REAL", "latitude"),
            ("ALTER TABLE tablet_batidas ADD COLUMN longitude REAL", "longitude"),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN precisao_metros REAL",
                "precisao_metros",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN localizacao_status TEXT NOT NULL DEFAULT 'nao_informada'",
                "localizacao_status",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN localizacao_capturada_em TEXT DEFAULT ''",
                "localizacao_capturada_em",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN localizacao_erro TEXT DEFAULT ''",
                "localizacao_erro",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN offline_provision_id TEXT DEFAULT ''",
                "offline_provision_id",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN offline_nonce TEXT DEFAULT ''",
                "offline_nonce",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN offline_assinatura TEXT DEFAULT ''",
                "offline_assinatura",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN offline_pacote_hash TEXT DEFAULT ''",
                "offline_pacote_hash",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN offline_prova_criptografada TEXT DEFAULT ''",
                "offline_prova_criptografada",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN revisado_por TEXT DEFAULT ''",
                "revisado_por",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN revisado_em TEXT DEFAULT ''",
                "revisado_em",
            ),
            (
                "ALTER TABLE tablet_batidas ADD COLUMN revisao_tipo TEXT DEFAULT ''",
                "revisao_tipo",
            ),
        ):
            if column not in columns:
                conn.execute(statement)
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_tablet_batidas_mapeamento
            ON tablet_batidas(mapeamento_status, data_hora_local)
            """
        )
        # --- Migracao F-04 (pentest 2026-12-12): pareamento_expira_em em tablet_dispositivos ---
        disp_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(tablet_dispositivos)").fetchall()
        }
        if "pareamento_expira_em" not in disp_columns:
            conn.execute(
                "ALTER TABLE tablet_dispositivos ADD COLUMN pareamento_expira_em TEXT DEFAULT ''"
            )
            # Invalida todos os códigos de pareamento pendentes (D-3): coloca expiração no passado
            # para dispositivos que têm código mas não têm expiração ou têm expiração futura.
            conn.execute(
                """
                UPDATE tablet_dispositivos
                SET pareamento_expira_em = datetime('now', '-1 day')
                WHERE codigo_pareamento != ''
                  AND (pareamento_expira_em = '' OR pareamento_expira_em > datetime('now'))
                """
            )
        # --- Fim migracao F-04 ---
        try:
            from nucleo.field_crypto import encrypt_json

            reviews = conn.execute(
                """
                SELECT b.id, b.uuid_batida, b.funcionario_id_sistema,
                       b.dispositivo_id, b.status_revisao,
                       COALESCE(NULLIF(b.revisado_por, ''), a.origem) AS revisado_por,
                       COALESCE(NULLIF(b.revisado_em, ''), a.criado_em) AS revisado_em,
                       b.obra_local,
                       a.detalhes_json
                FROM tablet_batidas b
                JOIN tablet_auditoria a
                  ON a.entidade='batida'
                 AND a.acao='atualizar_revisao'
                 AND a.entidade_id IN (CAST(b.id AS TEXT), b.uuid_batida)
                 AND a.id=(
                    SELECT MAX(a2.id)
                    FROM tablet_auditoria a2
                    WHERE a2.entidade='batida'
                      AND a2.acao='atualizar_revisao'
                      AND a2.entidade_id IN (CAST(b.id AS TEXT), b.uuid_batida)
                 )
                WHERE NOT EXISTS (
                    SELECT 1 FROM auditoria_log l
                    WHERE l.tabela='tablet_batidas'
                      AND l.acao='REVISAO_PONTO_MOVEL'
                      AND l.registro_id=CAST(b.id AS TEXT)
                      AND l.usuario=COALESCE(NULLIF(b.revisado_por, ''), a.origem)
                )
                ORDER BY a.id
                """
            ).fetchall()
            for review in reviews:
                raw_details = str(review["detalhes_json"] or "")
                try:
                    decoded: Any = json.loads(raw_details) if raw_details else {}
                    details = (
                        cast(dict[str, Any], decoded)
                        if isinstance(decoded, dict)
                        else {}
                    )
                except (TypeError, ValueError):
                    details = {}
                details.update(
                    {
                        "batida_id": int(review["id"]),
                        "funcionario_id_sistema": review["funcionario_id_sistema"],
                        "dispositivo_id": review["dispositivo_id"],
                        "obra_local": review["obra_local"] or "",
                        "status_revisao": review["status_revisao"],
                    }
                )
                conn.execute(
                    """
                    INSERT INTO auditoria_log (
                        usuario, acao, tabela, registro_id, detalhes, data_hora
                    ) VALUES (?, 'REVISAO_PONTO_MOVEL', 'tablet_batidas', ?, ?, ?)
                    """,
                    (
                        review["revisado_por"] or "nao_identificado",
                        str(review["id"]),
                        encrypt_json(details),
                        review["revisado_em"] or datetime.now().isoformat(),
                    ),
                )
        except (RuntimeError, sqlite3.OperationalError):
            # A base isolada pode ainda nao ter a auditoria principal ou a
            # chave de campo. O proximo bootstrap completo conclui o backfill.
            pass
        # Versoes anteriores guardavam o aprovador apenas no log tecnico.
        # Materializa a autoria na batida para consulta e exportacao sem perder
        # a trilha original em tablet_auditoria.
        conn.execute(
            """
            UPDATE tablet_batidas AS b
            SET revisado_por=COALESCE(
                    (
                        SELECT NULLIF(a.origem, '')
                        FROM tablet_auditoria a
                        WHERE a.entidade='batida'
                          AND a.acao='atualizar_revisao'
                          AND a.entidade_id IN (CAST(b.id AS TEXT), b.uuid_batida)
                        ORDER BY a.id DESC
                        LIMIT 1
                    ),
                    CASE
                        WHEN EXISTS (
                            SELECT 1 FROM tablet_dispositivos d
                            WHERE d.id=b.dispositivo_id AND d.modo_kiosk=1
                        ) THEN 'sistema:kiosque_fixo'
                        ELSE 'nao_identificado'
                    END
                ),
                revisado_em=COALESCE(
                    (
                        SELECT NULLIF(a.criado_em, '')
                        FROM tablet_auditoria a
                        WHERE a.entidade='batida'
                          AND a.acao='atualizar_revisao'
                          AND a.entidade_id IN (CAST(b.id AS TEXT), b.uuid_batida)
                        ORDER BY a.id DESC
                        LIMIT 1
                    ),
                    NULLIF(b.aplicado_principal_em, ''),
                    b.criado_em
                ),
                revisao_tipo=CASE
                    WHEN EXISTS (
                        SELECT 1 FROM tablet_auditoria a
                        WHERE a.entidade='batida'
                          AND a.acao='atualizar_revisao'
                          AND a.entidade_id IN (CAST(b.id AS TEXT), b.uuid_batida)
                    ) THEN 'manual'
                    WHEN EXISTS (
                        SELECT 1 FROM tablet_dispositivos d
                        WHERE d.id=b.dispositivo_id AND d.modo_kiosk=1
                    ) THEN 'automatica_kiosque_fixo'
                    ELSE 'historica'
                END
            WHERE b.status_revisao IN ('aprovada', 'revisada', 'rejeitada')
              AND COALESCE(b.revisado_por, '')=''
            """
        )
        device_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(tablet_dispositivos)").fetchall()
        }
        for statement, column in (
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN gps_modo TEXT NOT NULL DEFAULT 'sempre'",
                "gps_modo",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN gps_latitude_fixa REAL",
                "gps_latitude_fixa",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN gps_longitude_fixa REAL",
                "gps_longitude_fixa",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN gps_precisao_fixa REAL",
                "gps_precisao_fixa",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN gps_localizacao_fixa_em TEXT DEFAULT ''",
                "gps_localizacao_fixa_em",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN modo_kiosk INTEGER NOT NULL DEFAULT 0",
                "modo_kiosk",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN codigo_pareamento TEXT DEFAULT ''",
                "codigo_pareamento",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN apk_tipo TEXT DEFAULT ''",
                "apk_tipo",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN apk_versao TEXT DEFAULT ''",
                "apk_versao",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN apk_atualizado_em TEXT DEFAULT ''",
                "apk_atualizado_em",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN offline_chave_publica_fingerprint TEXT DEFAULT ''",
                "offline_chave_publica_fingerprint",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN offline_chave_rotacionada_em TEXT DEFAULT ''",
                "offline_chave_rotacionada_em",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN credencial_forte_hash TEXT DEFAULT ''",
                "credencial_forte_hash",
            ),
            (
                "ALTER TABLE tablet_dispositivos ADD COLUMN credencial_forte_emitida_em TEXT DEFAULT ''",
                "credencial_forte_emitida_em",
            ),
        ):
            if column not in device_columns:
                conn.execute(statement)
        biometria_columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(tablet_biometrias)").fetchall()
        }
        for statement, column in (
            (
                "ALTER TABLE tablet_biometrias ADD COLUMN prova_vida_status TEXT NOT NULL DEFAULT 'nao_informada'",
                "prova_vida_status",
            ),
            (
                "ALTER TABLE tablet_biometrias ADD COLUMN prova_vida_motivo TEXT DEFAULT ''",
                "prova_vida_motivo",
            ),
            (
                "ALTER TABLE tablet_biometrias ADD COLUMN prova_vida_acao TEXT DEFAULT ''",
                "prova_vida_acao",
            ),
            (
                "ALTER TABLE tablet_biometrias ADD COLUMN prova_vida_confianca REAL",
                "prova_vida_confianca",
            ),
            (
                "ALTER TABLE tablet_biometrias ADD COLUMN prova_vida_movimento REAL",
                "prova_vida_movimento",
            ),
        ):
            if column not in biometria_columns:
                conn.execute(statement)
        provision_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(tablet_offline_provisionamentos)"
            ).fetchall()
        }
        if "gps_fixo_hash" not in provision_columns:
            conn.execute(
                "ALTER TABLE tablet_offline_provisionamentos ADD COLUMN gps_fixo_hash TEXT NOT NULL DEFAULT ''"
            )
        comando_columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(tablet_comandos_dispositivo)"
            ).fetchall()
        }
        if "total_pendente" not in comando_columns:
            conn.execute(
                "ALTER TABLE tablet_comandos_dispositivo "
                "ADD COLUMN total_pendente INTEGER NOT NULL DEFAULT 0"
            )
        try:
            from nucleo.field_crypto import encrypt_text, is_encrypted

            rows = conn.execute(
                """
                SELECT id, codigo_pareamento
                FROM tablet_dispositivos
                WHERE COALESCE(codigo_pareamento, '') <> ''
                """
            ).fetchall()
            for row in rows:
                codigo = str(row["codigo_pareamento"] or "")
                if codigo and not is_encrypted(codigo):
                    conn.execute(
                        "UPDATE tablet_dispositivos SET codigo_pareamento=? WHERE id=?",
                        (encrypt_text(codigo), int(row["id"])),
                    )
        except RuntimeError:
            # Ambientes sem chave de campo configurada continuam capazes de criar
            # a estrutura; a aplicacao completa exige a chave ao manipular dados.
            pass
        conn.executemany(
            """
            INSERT OR IGNORE INTO tablet_configuracoes (chave, valor, descricao)
            VALUES (?, ?, ?)
            """,
            [
                ("versao_schema", "14", "Versao da estrutura do ponto mobile/tablet."),
                ("mescla_automatica", "0", "Mescla manual em lote permanece desativada."),
                ("aplicacao_producao_habilitada", "1", "Batidas faciais aprovadas sao gravadas no ponto principal."),
                ("prazo_sync_offline_dias", "30", "Prazo maximo planejado para sincronizacao offline de obra/campo."),
            ],
        )
        conn.execute(
            """
            UPDATE tablet_configuracoes
            SET valor='14', atualizado_em=CURRENT_TIMESTAMP
            WHERE chave='versao_schema'
              AND CAST(COALESCE(valor, '0') AS INTEGER) < 14
            """
        )
        conn.execute(
            "UPDATE tablet_configuracoes SET valor='1', descricao='Batidas faciais aprovadas sao gravadas no ponto principal.', atualizado_em=CURRENT_TIMESTAMP WHERE chave='aplicacao_producao_habilitada'"
        )


def _table_exists(conn: Any, table_name: Any) -> bool:
    return bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (table_name,),
        ).fetchone()
    )


def _table_columns(conn: Any, table_name: Any) -> list[str]:
    if not _table_exists(conn, table_name):
        return []
    return [
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    ]


def _insert_compatible(
    conn: Any, table_name: Any, row: Any, overrides: Any = None
) -> int:
    target_columns = set(_table_columns(conn, table_name))
    values = {
        key: value
        for key, value in dict(row).items()
        if key != "id" and key in target_columns
    }
    values.update(overrides or {})
    values = {key: value for key, value in values.items() if key in target_columns}
    if not values:
        return 0
    columns = list(values)
    placeholders = ", ".join("?" for _ in columns)
    cursor = conn.execute(
        f"INSERT OR IGNORE INTO {table_name} ({', '.join(columns)}) VALUES ({placeholders})",
        [values[column] for column in columns],
    )
    return max(0, int(cursor.rowcount or 0))


def _backup_sqlite(source_path: Any, destination_path: Any):
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    source_conn = sqlite3.connect(str(source_path))
    destination_conn = sqlite3.connect(str(destination_path))
    try:
        source_conn.backup(destination_conn)
        destination_conn.commit()
    finally:
        destination_conn.close()
        source_conn.close()


def migrate_legacy_tablet_db(
    source_path: str | PathLike[str] | None = None,
    archive: bool = False,
) -> dict[str, object]:
    source_path = Path(source_path) if source_path else LEGACY_TABLET_DB_PATH
    target_path = tablet_db_path()
    copied: dict[str, int] = {}
    result: dict[str, object] = {
        "source": str(source_path),
        "target": str(target_path),
        "migrated": False,
        "already_migrated": False,
        "archived_to": "",
        "legacy_removed": False,
        "copied": copied,
    }
    if not source_path.exists() or source_path.resolve() == target_path.resolve():
        return result

    init_tablet_piloto_db(target_path)
    with get_tablet_conn(target_path) as target_conn:
        marker = target_conn.execute(
            "SELECT valor FROM tablet_configuracoes WHERE chave='migracao_banco_tablet_principal'"
        ).fetchone()
        if marker and str(marker["valor"] or "") == "concluida":
            result["already_migrated"] = True
        else:
            with closing(sqlite3.connect(str(source_path))) as source_conn:
                source_conn.row_factory = sqlite3.Row
                device_map: dict[int, int] = {}
                if _table_exists(source_conn, "tablet_dispositivos"):
                    for row in source_conn.execute("SELECT * FROM tablet_dispositivos"):
                        copied["tablet_dispositivos"] = (
                            copied.get("tablet_dispositivos", 0)
                            + _insert_compatible(target_conn, "tablet_dispositivos", row)
                        )
                        target = target_conn.execute(
                            "SELECT id FROM tablet_dispositivos WHERE identificador_unico=?",
                            (row["identificador_unico"],),
                        ).fetchone()
                        if target:
                            device_map[int(row["id"])] = int(target["id"])

                if _table_exists(source_conn, "tablet_funcionarios"):
                    for row in source_conn.execute("SELECT * FROM tablet_funcionarios"):
                        copied["tablet_funcionarios"] = (
                            copied.get("tablet_funcionarios", 0)
                            + _insert_compatible(target_conn, "tablet_funcionarios", row)
                        )

                for table_name in ("tablet_biometrias", "tablet_configuracoes"):
                    if not _table_exists(source_conn, table_name):
                        continue
                    for row in source_conn.execute(f"SELECT * FROM {table_name}"):
                        copied[table_name] = (
                            copied.get(table_name, 0)
                            + _insert_compatible(target_conn, table_name, row)
                        )

                if _table_exists(source_conn, "tablet_batidas"):
                    for row in source_conn.execute("SELECT * FROM tablet_batidas"):
                        old_device_id = int(row["dispositivo_id"] or 0)
                        mapped_device_id = device_map.get(old_device_id)
                        if not mapped_device_id:
                            raise RuntimeError(
                                f"Dispositivo {old_device_id} da batida {row['uuid_batida']} nao foi migrado."
                            )
                        copied["tablet_batidas"] = (
                            copied.get("tablet_batidas", 0)
                            + _insert_compatible(
                                target_conn,
                                "tablet_batidas",
                                row,
                                {"dispositivo_id": mapped_device_id},
                            )
                        )

                if _table_exists(source_conn, "tablet_sync_log"):
                    for row in source_conn.execute("SELECT * FROM tablet_sync_log"):
                        old_device_id = int(row["dispositivo_id"] or 0)
                        copied["tablet_sync_log"] = (
                            copied.get("tablet_sync_log", 0)
                            + _insert_compatible(
                                target_conn,
                                "tablet_sync_log",
                                row,
                                {
                                    "dispositivo_id": device_map.get(old_device_id)
                                    if old_device_id
                                    else None
                                },
                            )
                        )

                if _table_exists(source_conn, "tablet_auditoria"):
                    for row in source_conn.execute("SELECT * FROM tablet_auditoria"):
                        copied["tablet_auditoria"] = (
                            copied.get("tablet_auditoria", 0)
                            + _insert_compatible(target_conn, "tablet_auditoria", row)
                        )

            target_conn.execute(
                """
                INSERT OR REPLACE INTO tablet_configuracoes (
                    chave, valor, descricao, atualizado_em
                ) VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (
                    "migracao_banco_tablet_principal",
                    "concluida",
                    f"Dados migrados de {source_path.name} para o banco principal.",
                ),
            )
            result["migrated"] = True

    if archive:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        archive_path = paths.data_path("backup") / (
            f"ponto_tablet_piloto_antes_unificacao_{timestamp}.db"
        )
        _backup_sqlite(source_path, archive_path)
        result["archived_to"] = str(archive_path)
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(f"{source_path}{suffix}")
            if candidate.exists():
                candidate.unlink()
        result["legacy_removed"] = not source_path.exists()

    return result


def tablet_schema_tables(db_path: Any=None):
    with get_tablet_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type='table' AND name LIKE 'tablet_%'
            ORDER BY name
            """
        ).fetchall()
        return [row["name"] for row in rows]
