import os
import secrets
from datetime import date, datetime, timedelta
from typing import Any

from werkzeug.security import generate_password_hash

from modelos.empresa_model import save_empresa
from modelos.funcionarios_model import add_funcionario
from modelos.ponto_model import upsert_registro
from modelos.usuarios_model import PERMISSION_CATALOG
from nucleo.database import (
    get_conn,
    is_demo_mode_enabled,
    validate_demo_database_path,
)
from nucleo.security_integrity import sign_permission, sign_user


DEMO_SEED_VERSION = "2026-07-portal-v2"
DEMO_USERNAME = "demo_admin"
DEMO_CREDENTIAL_TTL_MINUTES = 30


DEMO_FUNCIONARIOS: list[dict[str, Any]] = [
    {
        "nome": "Marina Costa",
        "cpf": "90000000001",
        "cargo": "Coordenadora de RH",
        "valor_hora": 42.0,
        "data_admissao": "2024-02-05",
        "tipo_pagamento": "mensal",
        "salario_mensal": 6200.0,
        "departamento": "RH",
        "relogio_id": 101,
    },
    {
        "nome": "Rafael Almeida",
        "cpf": "90000000002",
        "cargo": "Analista Financeiro",
        "valor_hora": 36.0,
        "data_admissao": "2024-04-12",
        "tipo_pagamento": "mensal",
        "salario_mensal": 5400.0,
        "departamento": "Financeiro",
        "relogio_id": 102,
    },
    {
        "nome": "Camila Duarte",
        "cpf": "90000000003",
        "cargo": "Supervisora Operacional",
        "valor_hora": 34.0,
        "data_admissao": "2023-11-20",
        "tipo_pagamento": "mensal",
        "salario_mensal": 5100.0,
        "departamento": "Operacional",
        "relogio_id": 103,
    },
    {
        "nome": "Lucas Pereira",
        "cpf": "90000000004",
        "cargo": "Tecnico de Campo",
        "valor_hora": 28.0,
        "data_admissao": "2025-01-09",
        "tipo_pagamento": "hora",
        "salario_mensal": 0.0,
        "departamento": "Operacional",
        "relogio_id": 104,
    },
    {
        "nome": "Beatriz Nunes",
        "cpf": "90000000005",
        "cargo": "Consultora PJ",
        "valor_hora": 65.0,
        "data_admissao": "2025-03-18",
        "tipo_pagamento": "hora",
        "salario_mensal": 0.0,
        "departamento": "Projetos",
        "relogio_id": 105,
    },
]


def seed_demo_data_if_enabled(force: bool = False) -> dict[str, str] | bool:
    if not is_demo_mode_enabled():
        return False
    return seed_demo_data(force=force)


def seed_demo_data(force: bool = False) -> dict[str, str] | bool:
    if not is_demo_mode_enabled():
        raise RuntimeError("Modo demonstracao nao esta ativo.")
    # Validar antes de abrir/limpar qualquer tabela evita colisão com a base
    # operacional mesmo se o caminho tiver sido alterado após o boot.
    validate_demo_database_path()

    with get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS demo_seed_meta (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                seed_version TEXT NOT NULL,
                credential_issued_at TEXT NOT NULL DEFAULT '',
                credential_expires_at TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(demo_seed_meta)").fetchall()
        }
        if "credential_issued_at" not in columns:
            conn.execute(
                "ALTER TABLE demo_seed_meta ADD COLUMN credential_issued_at TEXT NOT NULL DEFAULT ''"
            )
        if "credential_expires_at" not in columns:
            conn.execute(
                "ALTER TABLE demo_seed_meta ADD COLUMN credential_expires_at TEXT NOT NULL DEFAULT ''"
            )
        current = conn.execute(
            "SELECT seed_version, credential_expires_at FROM demo_seed_meta WHERE id = 1"
        ).fetchone()
        now = datetime.now()
        if current and current["seed_version"] == DEMO_SEED_VERSION and not force:
            expires_at = _parse_demo_datetime(current["credential_expires_at"])
            if expires_at and expires_at > now:
                return False
            credential = _issue_demo_credential(conn, now)
            conn.commit()
            return credential
        credential = _new_demo_credential(now)
        _clear_demo_data(conn)
        conn.commit()

    _seed_empresa()
    funcionario_ids = _seed_funcionarios()
    _seed_usuarios(funcionario_ids, credential["password"])
    _seed_ponto(funcionario_ids)
    _seed_vales(funcionario_ids)
    _seed_alertas(funcionario_ids)

    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO demo_seed_meta (
                id, seed_version, credential_issued_at, credential_expires_at, updated_at
            ) VALUES (1, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (
                DEMO_SEED_VERSION,
                credential["issued_at"],
                credential["expires_at"],
            ),
        )
        conn.commit()
    return credential


def _parse_demo_datetime(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value or ""))
    except (TypeError, ValueError):
        return None


def _new_demo_credential(now: datetime) -> dict[str, str]:
    configured = os.getenv("FOLHA_PONTO_DEMO_PASSWORD", "").strip()
    password = configured or secrets.token_urlsafe(32)
    expires_at = now + timedelta(minutes=DEMO_CREDENTIAL_TTL_MINUTES)
    return {
        "username": DEMO_USERNAME,
        "password": password,
        "issued_at": now.isoformat(timespec="seconds"),
        "expires_at": expires_at.isoformat(timespec="seconds"),
        "display_once": "true",
    }


def _issue_demo_credential(conn: Any, now: datetime) -> dict[str, str]:
    credential = _new_demo_credential(now)
    user = conn.execute(
        "SELECT id FROM usuarios WHERE username=?",
        (DEMO_USERNAME,),
    ).fetchone()
    if not user:
        raise RuntimeError("Usuario demo administrador nao encontrado.")
    conn.execute(
        "UPDATE usuarios SET password=?, must_change_password=1 WHERE id=?",
        (generate_password_hash(credential["password"]), int(user["id"])),
    )
    sign_user(conn, int(user["id"]))
    conn.execute(
        """
        UPDATE demo_seed_meta
        SET credential_issued_at=?, credential_expires_at=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=1
        """,
        (credential["issued_at"], credential["expires_at"]),
    )
    return credential


def _clear_demo_data(conn: Any):
    tables = [
        "alertas_analytics",
        "fato_vales",
        "fato_horas_extras",
        "fato_ponto_dia",
        "resumo_mensal_departamento",
        "resumo_mensal_funcionario",
        "kpi_cache_diario",
        "ponto_integridade_log",
        "logs_auditoria",
        "auditoria_log",
        "usuario_permissoes",
        "vales",
        "registros_ponto",
        "funcionarios",
        "usuarios",
    ]
    for table in tables:
        try:
            conn.execute(f"DELETE FROM {table}")
        except Exception:
            pass
    import sqlite3 as _sqlite3

    try:
        conn.execute("DELETE FROM sqlite_sequence")
    except _sqlite3.OperationalError:
        pass  # base sem tabelas AUTOINCREMENT: nada a limpar


def _seed_empresa():
    save_empresa(
        nome="Atlantida Demo RH",
        cnpj="00.000.000/0001-91",
        endereco="Avenida Comercial, 1000",
        cidade="Sao Paulo",
        estado="SP",
        cep="01000-000",
        telefone="(11) 3000-0000",
        email="demo@atlantidademo.com.br",
        logo_path="",
        cor_cabecalho="#0F172A",
        cor_texto_cabecalho="#FFFFFF",
        cor_fundo_paineis="#F8FAFC",
        cor_texto_paineis="#111827",
        cor_borda_paineis="#38BDF8",
        cor_texto_periodo="#0EA5E9",
    )


def _seed_funcionarios() -> dict[str, int]:
    funcionario_ids: dict[str, int] = {}
    for item in DEMO_FUNCIONARIOS:
        funcionario_ids[item["nome"]] = add_funcionario(
            item["nome"],
            item["cpf"],
            "",
            "",
            item["cargo"],
            item["valor_hora"],
            item["data_admissao"],
            "Ativo",
            tipo_pagamento=item["tipo_pagamento"],
            salario_mensal=item["salario_mensal"],
            carga_horaria=8.0,
            carga_horaria_mensal=220.0,
            departamento=item["departamento"],
            relogio_id=item["relogio_id"],
            assinatura_digital_ativa=1,
            banco_horas_ativo=1,
        )
    return funcionario_ids


def _seed_usuarios(funcionario_ids: dict[str, int], admin_password: str) -> None:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO usuarios (username, password, role, funcionario_id)
            VALUES (?, ?, 'admin', NULL)
            """,
            (DEMO_USERNAME, generate_password_hash(admin_password)),
        )
        admin_id = cur.lastrowid
        if admin_id is None:
            raise RuntimeError("Nao foi possivel criar o usuario demo administrador.")
        sign_user(conn, admin_id)
        conn.executemany(
            """
            INSERT OR IGNORE INTO usuario_permissoes (username, permissao)
            VALUES (?, ?)
            """,
            [(DEMO_USERNAME, item["key"]) for item in PERMISSION_CATALOG],
        )
        for row in conn.execute(
            "SELECT id FROM usuario_permissoes WHERE username = ?",
            (DEMO_USERNAME,),
        ).fetchall():
            sign_permission(conn, row["id"])
        for nome, fid in funcionario_ids.items():
            username = _username_from_name(nome)
            cur = conn.execute(
                """
                INSERT INTO usuarios (username, password, role, funcionario_id)
                VALUES (?, ?, 'padrao', ?)
                """,
                (username, generate_password_hash(secrets.token_urlsafe(32)), fid),
            )
            user_id = cur.lastrowid
            if user_id is None:
                raise RuntimeError("Nao foi possivel criar o usuario demo.")
            sign_user(conn, user_id)
        conn.commit()


def _seed_ponto(funcionario_ids: Any):
    today = date.today()
    start = date(today.year, today.month, 1)
    current = start
    while current.month == today.month:
        weekday = current.weekday()
        for nome, fid in funcionario_ids.items():
            if weekday >= 5:
                upsert_registro(
                    fid, current.isoformat(), "", "", "", "", "", "",
                    status_dia="Folga", observacao="", usuario="demo_seed",
                )
                continue

            if nome == "Lucas Pereira" and current.day in {3, 17}:
                upsert_registro(
                    fid, current.isoformat(), "", "", "", "", "", "",
                    status_dia="Falta", horas_falta=8,
                    observacao="Ausencia justificada em validacao pelo RH",
                    usuario="demo_seed",
                )
                continue

            entrada1, saida1, entrada2, saida2 = _horarios_demo(nome, current.day)
            observacao = ""
            horas_extras = 0
            if nome == "Marina Costa" and current.day in {8, 15}:
                observacao = "Tratativa de alerta registrada para conferencia mensal"
            if nome == "Beatriz Nunes" and current.day in {10, 18}:
                observacao = "Contrato PJ conferido manualmente para demonstracao"
                horas_extras = 1
            upsert_registro(
                fid,
                current.isoformat(),
                entrada1,
                saida1,
                entrada2,
                saida2,
                "",
                "",
                status_dia="Trabalho",
                horas_extras_50=horas_extras,
                observacao=observacao,
                usuario="demo_seed",
            )
        current += timedelta(days=1)


def _horarios_demo(nome: Any, day: Any):
    atrasado = day in {2, 9, 16, 23}
    cedo = day in {6, 13, 20, 27}
    if nome == "Rafael Almeida" and atrasado:
        return "08:18", "12:00", "13:00", "17:20"
    if nome == "Camila Duarte" and cedo:
        return "07:45", "12:00", "13:00", "18:05"
    if nome == "Beatriz Nunes":
        return "09:00", "12:30", "13:30", "18:30"
    return "08:00", "12:00", "13:00", "17:00"


def _seed_vales(funcionario_ids: Any):
    today = date.today()
    rows = [
        ("Marina Costa", 180.0, "Vale refeicao demonstrativo"),
        ("Rafael Almeida", 150.0, "Vale transporte demonstrativo"),
        ("Camila Duarte", 220.0, "Auxilio deslocamento demonstrativo"),
    ]
    with get_conn() as conn:
        for nome, valor, descricao in rows:
            conn.execute(
                """
                INSERT INTO vales (
                    funcionario_id, data, valor, descricao, mes_desconto, ano_desconto
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    funcionario_ids[nome],
                    date(today.year, today.month, 5).isoformat(),
                    valor,
                    descricao,
                    today.month,
                    today.year,
                ),
            )
        conn.commit()


def _seed_alertas(funcionario_ids: Any):
    with get_conn() as conn:
        conn.executemany(
            """
            INSERT INTO alertas_analytics (
                tipo_alerta, funcionario_id, departamento, severidade, titulo,
                descricao, dados_alerta, resolvido
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "atrasos_frequentes",
                    funcionario_ids["Rafael Almeida"],
                    "Financeiro",
                    "warning",
                    "Atrasos recorrentes no mes",
                    "Cenario ficticio para demonstrar acompanhamento preventivo.",
                    "{}",
                    0,
                ),
                (
                    "pendencia_documental",
                    funcionario_ids["Beatriz Nunes"],
                    "Projetos",
                    "info",
                    "Documento PJ conferido",
                    "Exemplo seguro de decisao manual auditada para apresentacao.",
                    "{}",
                    1,
                ),
            ],
        )
        conn.commit()


def _username_from_name(nome: Any):
    first = nome.strip().split()[0].lower()
    return f"demo_{first}"
