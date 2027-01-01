"""Justificativas e escalas formais."""

from datetime import datetime

from nucleo.access_scope import can_access_employee, resolve_employee_scope
from nucleo.database import get_db
from nucleo.documentos_vinculo import registrar_vinculo
from nucleo.field_crypto import abrir_textos, decrypt_text, encrypt_text
from servicos.analytics.comum import AnalyticsResponse, AnalyticsRows, Filters, Payload, SqlParams
from servicos.analytics.sincronizacao import AnalyticsSincronizacao
from servicos.analytics_converters import _as_float, _as_int
from servicos.analytics_risco_trabalhista import is_pj_row


class AnalyticsJustificativas(AnalyticsSincronizacao):
    """Justificativas e escalas formais."""

    def listar_escalas_formais(self, filters: Filters = None) -> AnalyticsRows:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        clauses = [
            "f.ativo = 1",
            "f.tipo_pagamento = 'mensal'",
            "COALESCE(f.cnpj_terceirizado_hash, '') = ''",
        ]
        params: SqlParams = []
        if filtros.get("funcionario_id"):
            clauses.append("f.id = ?")
            params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            clauses.append("f.departamento = ?")
            params.append(filtros["departamento"])
        rows = cursor.execute(
            f"""
            SELECT e.*, f.nome AS funcionario_nome, f.departamento
            FROM escalas_funcionarios e
            JOIN funcionarios f ON f.id = e.funcionario_id
            WHERE {" AND ".join(clauses)}
            ORDER BY ordem_nome(f.nome), e.ativo DESC, e.nome
            """,
            params,
        ).fetchall()
        return [
            {
                **dict(row),
                "funcionario_nome": decrypt_text(row["funcionario_nome"]),
                "dias_semana_lista": [
                    int(dia)
                    for dia in str(row["dias_semana"] or "").split(",")
                    if str(dia).strip().isdigit()
                ],
            }
            for row in rows
        ]

    def salvar_escala_formal(self, payload: Payload) -> AnalyticsResponse:
        db = get_db()
        now = datetime.now().isoformat()
        escala_id = payload.get("id")
        funcionario_id = _as_int(payload.get("funcionario_id"))
        funcionario = db.execute(
            """
            SELECT id, tipo_pagamento, cnpj_terceirizado_hash
            FROM funcionarios
            WHERE id=? AND ativo=1
            """,
            (funcionario_id,),
        ).fetchone()
        if not funcionario:
            return {"erro": "Funcionário não encontrado."}
        if is_pj_row(funcionario):
            return {
                "erro": "Escala formal é aplicada apenas a CLT mensalista. PJ/Horista recebe somente pelas horas trabalhadas."
            }
        if db.execute(
            "SELECT 1 FROM escalas_funcionarios WHERE inicio<>'' AND (funcionario_id=? OR id=?)",
            (funcionario_id, escala_id),
        ).fetchone():
            return {"erro": "Os turnos deste funcionário ficam no cadastro dele, em Funcionários."}
        values: dict[str, object] = {
            "funcionario_id": funcionario_id,
            "nome": payload.get("nome") or "Padrao",
            "tipo": payload.get("tipo") or "personalizada",
            "hora_entrada": payload.get("hora_entrada") or "",
            "hora_saida": payload.get("hora_saida") or "",
            "intervalo_min": _as_int(payload.get("intervalo_min"), 60),
            "carga_diaria_horas": _as_float(payload.get("carga_diaria_horas") or 8),
            "carga_semanal_horas": _as_float(payload.get("carga_semanal_horas") or 44),
            "dias_semana": payload.get("dias_semana") or "0,1,2,3,4",
            "ativo": (
                1 if payload.get("ativo", 1) in (1, True, "1", "true", "on") else 0
            ),
            "observacao": payload.get("observacao") or "",
        }
        if escala_id:
            db.execute(
                """
                UPDATE escalas_funcionarios
                SET funcionario_id=?, nome=?, tipo=?, hora_entrada=?, hora_saida=?,
                    intervalo_min=?, carga_diaria_horas=?, carga_semanal_horas=?,
                    dias_semana=?, ativo=?, observacao=?, atualizado_em=?
                WHERE id=?
                """,
                [*values.values(), now, escala_id],
            )
        else:
            db.execute(
                """
                INSERT INTO escalas_funcionarios (
                    funcionario_id, nome, tipo, hora_entrada, hora_saida,
                    intervalo_min, carga_diaria_horas, carga_semanal_horas,
                    dias_semana, ativo, observacao, criado_em, atualizado_em
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [*values.values(), now, now],
            )
        db.commit()
        self.sincronizar_funcionario(funcionario_id)
        return self.listar_escalas_formais({"funcionario_id": funcionario_id})

    def listar_justificativas(
        self, mes: int, ano: int, filters: Filters = None
    ) -> AnalyticsRows:
        filtros = self._normalize_filters(filters)
        db = get_db()
        cursor = db.cursor()
        clauses = [
            "CAST(strftime('%m', j.data) AS INTEGER) = ?",
            "CAST(strftime('%Y', j.data) AS INTEGER) = ?",
            "f.ativo = 1",
            "((f.tipo_pagamento = 'mensal' AND COALESCE(f.cnpj_terceirizado_hash, '') = '') "
            "OR j.tipo IN ('esquecimento', 'ajuste_saude'))",
        ]
        params: SqlParams = [mes, ano]
        if filtros.get("funcionario_id"):
            clauses.append("j.funcionario_id = ?")
            params.append(filtros["funcionario_id"])
        if filtros.get("departamento"):
            clauses.append("f.departamento = ?")
            params.append(filtros["departamento"])
        # Reaplica o escopo efetivo no objeto, independentemente de a chamada
        # ter vindo pela rota (que também valida os filtros) ou diretamente do
        # serviço. Isso impede que um ID externo apareça em justificativas.
        scope = resolve_employee_scope(db)
        if not scope.global_access:
            scope_predicates: list[str] = []
            if scope.employee_ids:
                placeholders = ",".join("?" for _ in scope.employee_ids)
                scope_predicates.append(f"j.funcionario_id IN ({placeholders})")
                params.extend(scope.employee_ids)
            if scope.sectors:
                placeholders = ",".join("?" for _ in scope.sectors)
                scope_predicates.append(f"f.departamento IN ({placeholders})")
                params.extend(scope.sectors)
            clauses.append(
                "(" + " OR ".join(scope_predicates) + ")"
                if scope_predicates
                else "1=0"
            )
        rows = cursor.execute(
            f"""
            SELECT j.*, f.nome AS funcionario_nome, f.departamento
            FROM justificativas_ponto j
            JOIN funcionarios f ON f.id = j.funcionario_id
            WHERE {" AND ".join(clauses)}
            ORDER BY j.data DESC, j.id DESC
            """,
            params,
        ).fetchall()
        return [
            {**abrir_textos("justificativas_ponto", row), "funcionario_nome": decrypt_text(row["funcionario_nome"])}
            for row in rows
        ]

    def criar_justificativa(
        self, payload: Payload, usuario: str = "system"
    ) -> AnalyticsResponse:
        db = get_db()
        now = datetime.now().isoformat()
        funcionario_id = _as_int(payload.get("funcionario_id"))
        funcionario = db.execute(
            """
            SELECT id, tipo_pagamento, cnpj_terceirizado_hash
            FROM funcionarios
            WHERE id=? AND ativo=1
            """,
            (funcionario_id,),
        ).fetchone()
        if not funcionario:
            return {"erro": "Funcionário não encontrado."}
        if not can_access_employee(db, int(funcionario["id"])):
            raise PermissionError("Funcionário fora do seu escopo de acesso.")
        from servicos.justificativa_service import TIPOS_AJUSTE

        if is_pj_row(funcionario) and payload.get("tipo") not in TIPOS_AJUSTE:
            return {
                "erro": "Justificativas de falta/atestado são aplicadas apenas a CLT. Para PJ/Horista use a observação do ponto."
            }
        from servicos.justificativa_service import aplicar_aprovacao, validar_pedido

        try:
            data_fim, horarios = validar_pedido(
                str(payload.get("tipo") or "justificativa"),
                str(payload.get("data") or ""),
                str(payload.get("data_fim") or ""),
                payload.get("horarios") or payload,
            )
        except ValueError as exc:
            return {"erro": str(exc)}
        evidencia = payload.get("evidencia") or {}
        db.execute(
            """
            INSERT INTO justificativas_ponto (
                funcionario_id, data, tipo, descricao, status, anexo_path,
                criado_por, criado_em, atualizado_em, data_fim, horarios,
                latitude, longitude, foto_path, foto_hash, facial
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                funcionario_id,
                payload.get("data"),
                payload.get("tipo") or "justificativa",
                encrypt_text(payload.get("descricao") or ""),
                payload.get("status") or "pendente",
                payload.get("anexo_path") or "",
                usuario,
                now,
                now,
                data_fim,
                horarios,
                *[
                    encrypt_text(evidencia.get(chave) or "") for chave in ("latitude", "longitude")
                ],
                *[
                    str(evidencia.get(chave) or "") for chave in ("foto_path", "foto_hash", "facial")
                ],
            ),
        )
        justificativa_id = int(db.execute("SELECT last_insert_rowid()").fetchone()[0])
        # R-01: o vinculo entre arquivo, justificativa e funcionario e mantido
        # pelo servidor; nunca e inferido a partir do caminho informado.
        anexo_path = str(payload.get("anexo_path") or "").strip()
        if anexo_path:
            registrar_vinculo(db, justificativa_id, funcionario_id, anexo_path)
        db.commit()
        if payload.get("status") == "aprovado":
            nova = db.execute(
                "SELECT * FROM justificativas_ponto WHERE id=?", (justificativa_id,)
            ).fetchone()
            try:
                aplicar_aprovacao(abrir_textos("justificativas_ponto", nova), usuario)
            except ValueError as exc:
                db.execute(
                    "UPDATE justificativas_ponto SET status='pendente' WHERE id=?",
                    (justificativa_id,),
                )
                db.commit()
                return {"erro": str(exc)}
        self.invalidar_cache_analytics()
        data = str(payload.get("data") or datetime.now().date().isoformat())
        dt = datetime.strptime(data, "%Y-%m-%d")
        return self.listar_justificativas(
            dt.month, dt.year, {"funcionario_id": funcionario_id}
        )

    def atualizar_justificativa(
        self,
        justificativa_id: int,
        payload: Payload,
        usuario: str = "system",
    ) -> AnalyticsResponse:
        db = get_db()
        row = db.execute(
            "SELECT * FROM justificativas_ponto WHERE id=?",
            (justificativa_id,),
        ).fetchone()
        if not row:
            return {"erro": "Justificativa não encontrada."}
        if not can_access_employee(db, int(row["funcionario_id"])):
            raise PermissionError("Justificativa fora do seu escopo de acesso.")

        status = str(payload.get("status") or row["status"] or "pendente").strip().lower()
        if status not in {"pendente", "manual", "aprovado", "recusado"}:
            return {"erro": "Status de justificativa inválido."}
        if row["status"] == "aprovado" and status != "aprovado":
            return {
                "erro": "Justificativa já aplicada ao ponto; corrija o dia manualmente."
            }
        if status == "aprovado" and row["status"] != "aprovado":
            from servicos.justificativa_service import aplicar_aprovacao

            try:
                aplicar_aprovacao(
                    {**abrir_textos("justificativas_ponto", row), "tipo": payload.get("tipo") or row["tipo"]}, usuario
                )
            except ValueError as exc:
                return {"erro": str(exc)}

        now = datetime.now().isoformat()
        db.execute(
            """
            UPDATE justificativas_ponto
            SET tipo=?, descricao=?, status=?, anexo_path=?, atualizado_em=?
            WHERE id=?
            """,
            (
                payload.get("tipo") or row["tipo"],
                (
                    encrypt_text(payload.get("descricao"))
                    if "descricao" in payload
                    else row["descricao"]
                ),
                status,
                (
                    payload.get("anexo_path")
                    if "anexo_path" in payload
                    else row["anexo_path"]
                ),
                now,
                justificativa_id,
            ),
        )
        # R-01: ao trocar o anexo, o vinculo do servidor e refeito junto.
        if "anexo_path" in payload:
            novo_anexo = str(payload.get("anexo_path") or "").strip()
            if novo_anexo:
                registrar_vinculo(
                    db,
                    justificativa_id,
                    int(row["funcionario_id"]),
                    novo_anexo,
                )
        db.commit()
        self.invalidar_cache_analytics()
        dt = datetime.strptime(str(row["data"]), "%Y-%m-%d")
        return self.listar_justificativas(
            dt.month, dt.year, {"funcionario_id": row["funcionario_id"]}
        )
