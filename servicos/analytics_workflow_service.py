"""Metas e workflow humano dos alertas do Analytics.

O módulo mantém decisões explicáveis: nenhum alerta altera ponto, cadastro ou
folha automaticamente. Ele apenas organiza responsável, prazo, evidência e
conclusão para revisão administrativa.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import SupportsFloat, SupportsIndex, SupportsInt, TypeAlias, cast

from nucleo.database import get_db


Payload: TypeAlias = Mapping[str, object]
Meta: TypeAlias = dict[str, object]
DecisaoNormalizada: TypeAlias = dict[str, str | int | float]
ConversivelParaFloat: TypeAlias = (
    str | bytes | bytearray | SupportsFloat | SupportsIndex
)
ConversivelParaInt: TypeAlias = str | bytes | bytearray | SupportsInt | SupportsIndex


class AnalyticsWorkflowService:
    STATUS_VALIDOS: set[str] = {"pendente", "visto", "em_analise", "tratado"}
    PRIORIDADES_VALIDAS: set[str] = {"baixa", "media", "alta", "critica"}
    RESULTADOS_REVISAO_VALIDOS: set[str] = {
        "",
        "confirmada",
        "falso_positivo",
        "inconclusiva",
    }
    METAS_PADRAO: tuple[tuple[str, float, float, float], ...] = (
        ("assiduidade", 95.0, 92.0, 88.0),
        ("absenteismo", 3.0, 5.0, 8.0),
        ("horas_extras", 0.0, 10.0, 20.0),
        ("qualidade_dados", 98.0, 95.0, 90.0),
    )

    @staticmethod
    def _agora() -> str:
        return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    @classmethod
    def garantir_schema(cls, db: sqlite3.Connection | None = None) -> sqlite3.Connection:
        db = db or get_db()
        tables = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        required_columns = {
            "responsavel",
            "prioridade",
            "vencimento",
            "sla_horas",
            "evidencia",
            "proximo_passo",
            "resultado_revisao",
        }
        workflow_columns = {
            row[1]
            for row in db.execute("PRAGMA table_info(alerta_decisoes)").fetchall()
        }
        if "analytics_metas" not in tables or not required_columns.issubset(
            workflow_columns
        ):
            raise RuntimeError(
                "Schema do workflow pendente. Execute as migracoes formais."
            )
        return db

    @classmethod
    def listar_metas(
        cls,
        data_referencia: str = "",
        escopo_tipo: str = "",
        escopo_valor: str = "",
    ) -> list[Meta]:
        db = cls.garantir_schema()
        referencia = str(data_referencia or datetime.now().date().isoformat())
        params: list[str] = [referencia, referencia]
        filtros: list[str] = [
            "ativo=1",
            "(vigencia_inicio='' OR vigencia_inicio<=?)",
            "(vigencia_fim='' OR vigencia_fim>=?)",
        ]
        if escopo_tipo:
            filtros.append(
                "(escopo_tipo='geral' OR (escopo_tipo=? AND escopo_valor IN ('', ?)))"
            )
            params.extend([str(escopo_tipo), str(escopo_valor or "")])
        else:
            filtros.append("escopo_tipo='geral'")
        rows = db.execute(
            f"SELECT * FROM analytics_metas WHERE {' AND '.join(filtros)} "
            "ORDER BY indicador, CASE WHEN escopo_tipo='geral' THEN 1 ELSE 0 END, "
            "CASE WHEN escopo_valor='' THEN 1 ELSE 0 END, "
            "CASE WHEN vigencia_inicio='' THEN 1 ELSE 0 END, "
            "vigencia_inicio DESC, atualizado_em DESC, id DESC",
            params,
        ).fetchall()
        escolhidas: dict[str, Meta] = {}
        for row in rows:
            item: Meta = dict(row)
            escolhidas.setdefault(str(item["indicador"]), item)
        return list(escolhidas.values())

    @classmethod
    def obter_meta(
        cls,
        indicador: object,
        data_referencia: str = "",
        escopo_tipo: str = "",
        escopo_valor: str = "",
    ) -> Meta | None:
        """Resolve a meta vigente, priorizando o escopo mais específico."""
        indicador_normalizado = str(indicador or "").strip().lower()
        for item in cls.listar_metas(data_referencia, escopo_tipo, escopo_valor):
            if item["indicador"] == indicador_normalizado:
                return item
        return None

    @classmethod
    def salvar_meta(
        cls, payload: Payload, usuario: str = "system"
    ) -> list[Meta]:
        indicador = str(payload.get("indicador") or "").strip().lower()
        if not indicador:
            raise ValueError("Indicador da meta é obrigatório.")
        try:
            meta = float(cast(ConversivelParaFloat, payload["meta"]))
            atencao = float(
                cast(ConversivelParaFloat, payload.get("limite_atencao", meta))
            )
            critico = float(
                cast(ConversivelParaFloat, payload.get("limite_critico", atencao))
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Meta e limites devem ser numéricos.") from exc
        db = cls.garantir_schema()
        agora = cls._agora()
        valores = (
            indicador,
            str(payload.get("escopo_tipo") or "geral").strip().lower(),
            str(payload.get("escopo_valor") or "").strip(),
            str(payload.get("vigencia_inicio") or "").strip(),
            str(payload.get("vigencia_fim") or "").strip(),
            meta,
            atencao,
            critico,
            str(payload.get("responsavel") or "").strip(),
            0 if payload.get("ativo") is False else 1,
            usuario,
            agora,
            agora,
        )
        db.execute(
            """
            INSERT INTO analytics_metas (
                indicador, escopo_tipo, escopo_valor, vigencia_inicio,
                vigencia_fim, meta, limite_atencao, limite_critico,
                responsavel, ativo, criado_por, criado_em, atualizado_em
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(indicador, escopo_tipo, escopo_valor, vigencia_inicio)
            DO UPDATE SET vigencia_fim=excluded.vigencia_fim,
                meta=excluded.meta, limite_atencao=excluded.limite_atencao,
                limite_critico=excluded.limite_critico,
                responsavel=excluded.responsavel, ativo=excluded.ativo,
                atualizado_em=excluded.atualizado_em
            """,
            valores,
        )
        db.commit()
        return cls.listar_metas(
            str(payload.get("vigencia_inicio") or ""),
            str(payload.get("escopo_tipo") or ""),
            str(payload.get("escopo_valor") or ""),
        )

    @classmethod
    def normalizar_decisao(
        cls,
        payload: Payload,
        decisao_atual: Payload | None = None,
        usuario: str = "system",
    ) -> DecisaoNormalizada:
        atual = decisao_atual or {}
        status = (
            str(payload.get("status") or atual.get("status") or "visto").strip().lower()
        )
        if status not in cls.STATUS_VALIDOS:
            raise ValueError("Status de alerta inválido.")
        prioridade = (
            str(payload.get("prioridade") or atual.get("prioridade") or "media")
            .strip()
            .lower()
        )
        if prioridade not in cls.PRIORIDADES_VALIDAS:
            raise ValueError("Prioridade de alerta inválida.")
        resultado_revisao = (
            str(
                payload.get("resultado_revisao", atual.get("resultado_revisao", ""))
                or ""
            )
            .strip()
            .lower()
        )
        if resultado_revisao not in cls.RESULTADOS_REVISAO_VALIDOS:
            raise ValueError("Resultado de revisão inválido.")
        if resultado_revisao in {"confirmada", "falso_positivo"}:
            status = "tratado"
        elif resultado_revisao == "inconclusiva":
            status = "em_analise"

        revisado_em = str(atual.get("revisado_em") or "")
        revisado_por = str(atual.get("revisado_por") or "")
        if resultado_revisao:
            if (
                resultado_revisao != str(atual.get("resultado_revisao") or "")
                or not revisado_em
            ):
                revisado_em = cls._agora()
            revisado_por = str(usuario or "system").strip()
        else:
            revisado_em = ""
            revisado_por = ""
        concluido_em = str(atual.get("concluido_em") or "")
        if status == "tratado" and not concluido_em:
            concluido_em = cls._agora()
        elif status != "tratado":
            concluido_em = ""
        try:
            sla_horas = max(
                0,
                int(
                    cast(
                        ConversivelParaInt,
                        payload.get("sla_horas", atual.get("sla_horas", 24)) or 0,
                    )
                ),
            )
            impacto = max(
                0.0,
                float(
                    cast(
                        ConversivelParaFloat,
                        payload.get(
                            "impacto_financeiro",
                            atual.get("impacto_financeiro", 0),
                        )
                        or 0,
                    )
                ),
            )
        except (TypeError, ValueError) as exc:
            raise ValueError("SLA e impacto financeiro devem ser numéricos.") from exc
        return {
            "status": status,
            "prioridade": prioridade,
            "responsavel": str(
                payload.get("responsavel", atual.get("responsavel", "")) or ""
            ).strip(),
            "vencimento": str(
                payload.get("vencimento", atual.get("vencimento", "")) or ""
            ).strip(),
            "sla_horas": sla_horas,
            "impacto_financeiro": impacto,
            "evidencia": str(
                payload.get("evidencia", atual.get("evidencia", "")) or ""
            ).strip(),
            "proximo_passo": str(
                payload.get("proximo_passo", atual.get("proximo_passo", "")) or ""
            ).strip(),
            "concluido_em": concluido_em,
            "resultado_revisao": resultado_revisao,
            "revisado_por": revisado_por,
            "revisado_em": revisado_em,
        }
