"""Pacote unico do mes para pasta do contador/RH: contabil + ciencia + contestacoes."""
from __future__ import annotations

import csv
import io
import zipfile
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from typing import Protocol, cast

from modelos import assinatura_model, contestacao_model
from servicos import fechamento_pacote_service

RowData = Mapping[str, object]
Package = dict[str, str | bytes]


class StatusAceitesLoader(Protocol):
    def __call__(
        self, mes: int, ano: int, *, apenas_obrigatorios: bool = True
    ) -> dict[str, object]: ...


class LogsAceitesLoader(Protocol):
    def __call__(
        self,
        *,
        funcionario_id: int | None = None,
        mes: int | None = None,
        ano: int | None = None,
        limit: int = 100,
    ) -> list[dict[str, object]]: ...


class ExportContabilLoader(Protocol):
    def __call__(
        self, mes: int, ano: int, force_all: bool = False
    ) -> dict[str, object]: ...


_listar_status_aceites = cast(
    StatusAceitesLoader, assinatura_model.listar_status_aceites_espelho
)
_listar_logs_aceites = cast(
    LogsAceitesLoader, assinatura_model.listar_logs_aceite_espelho
)
_listar_contestacoes = cast(
    Callable[..., list[dict[str, object]]], contestacao_model.listar_contestacoes
)
_gerar_export_contabil = cast(
    ExportContabilLoader, fechamento_pacote_service.gerar_export_contabil
)


def _mapping_list(value: object) -> list[RowData]:
    if not isinstance(value, list):
        return []
    items = cast(list[object], value)
    return [cast(RowData, item) for item in items if isinstance(item, Mapping)]


def _csv(rows: Sequence[RowData], headers: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=headers, extrasaction="ignore")
    w.writeheader()
    for row in rows:
        w.writerow({h: row.get(h, "") for h in headers})
    return buf.getvalue().encode("utf-8-sig")


def gerar_pacote_rh_mes(mes: int, ano: int) -> Package:
    """
    Retorna { filename, content_type, data: bytes } ZIP com:
    - export_contabil.xlsx (se disponivel)
    - ciencia_status.csv
    - ciencia_logs.csv
    - contestacoes.csv
    - README.txt
    """
    mes, ano = int(mes), int(ano)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # Contabil
        try:
            export = _gerar_export_contabil(mes, ano, force_all=True)
            raw = export.get("content") or export.get("data")
            if export and raw:
                name = str(
                    export.get("filename")
                    or f"export_contabil_{mes:02d}_{ano}.xlsx"
                )
                if not isinstance(raw, (str, bytes)):
                    raise TypeError("Conteudo do export contabil invalido.")
                zf.writestr(name, raw)
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "pacote_rh", "etapa": "export_contabil"})
            zf.writestr(
                "export_contabil_ERRO.txt",
                f"Falha ao gerar export contabil: {exc}\n",
            )

        # Ciencia
        aceites = _listar_status_aceites(mes, ano, apenas_obrigatorios=False)
        itens = _mapping_list(aceites.get("itens"))
        zf.writestr(
            "ciencia_status.csv",
            _csv(
                [
                    {
                        "funcionario_id": i.get("funcionario_id"),
                        "nome": i.get("nome"),
                        "status": i.get("status"),
                        "status_label": i.get("status_label"),
                        "obrigatorio": i.get("obrigatorio"),
                        "tem_biometria": i.get("tem_biometria"),
                        "assinado_em": i.get("assinado_em"),
                        "assinado_por": i.get("assinado_por"),
                        "autenticacao_metodo": i.get("autenticacao_metodo"),
                        "termo_versao": i.get("termo_versao") or "",
                    }
                    for i in itens
                ],
                [
                    "funcionario_id",
                    "nome",
                    "status",
                    "status_label",
                    "obrigatorio",
                    "tem_biometria",
                    "assinado_em",
                    "assinado_por",
                    "autenticacao_metodo",
                    "termo_versao",
                ],
            ),
        )
        logs = _listar_logs_aceites(mes=mes, ano=ano, limit=500)
        zf.writestr(
            "ciencia_logs.csv",
            _csv(
                [
                    {
                        "id": log.get("id"),
                        "funcionario_id": log.get("funcionario_id"),
                        "evento": log.get("evento"),
                        "status": log.get("status"),
                        "assinado_por": log.get("assinado_por"),
                        "assinado_em": log.get("assinado_em") or log.get("criado_em"),
                        "ip_address": log.get("ip_address"),
                    }
                    for log in logs
                ],
                [
                    "id",
                    "funcionario_id",
                    "evento",
                    "status",
                    "assinado_por",
                    "assinado_em",
                    "ip_address",
                ],
            ),
        )

        # Contestacoes do mes
        conts = _listar_contestacoes(mes=mes, ano=ano, limit=500)
        zf.writestr(
            "contestacoes.csv",
            _csv(
                [
                    {
                        "id": c.get("id"),
                        "funcionario_id": c.get("funcionario_id"),
                        "funcionario_nome": c.get("funcionario_nome"),
                        "status": c.get("status"),
                        "motivo": c.get("motivo"),
                        "parecer_rh": c.get("parecer_rh"),
                        "criado_em": c.get("criado_em"),
                        "tratado_em": c.get("tratado_em"),
                        "tratado_por": c.get("tratado_por"),
                    }
                    for c in conts
                ],
                [
                    "id",
                    "funcionario_id",
                    "funcionario_nome",
                    "status",
                    "motivo",
                    "parecer_rh",
                    "criado_em",
                    "tratado_em",
                    "tratado_por",
                ],
            ),
        )

        resumo_raw = aceites.get("resumo")
        resumo: RowData = (
            cast(RowData, resumo_raw) if isinstance(resumo_raw, Mapping) else {}
        )
        zf.writestr(
            "README.txt",
            (
                f"Pacote RH — {mes:02d}/{ano}\n"
                f"Gerado em: {datetime.now().isoformat(timespec='seconds')}\n\n"
                f"Ciencia: {resumo.get('pendentes', 0)} pendente(s), "
                f"{resumo.get('assinados', 0)} aceito(s), "
                f"{resumo.get('desatualizados', 0)} desatualizado(s).\n"
                f"Contestacoes no arquivo: {len(conts)}\n\n"
                "Conteudo:\n"
                "- export contabil (xlsx)\n"
                "- ciencia_status.csv / ciencia_logs.csv\n"
                "- contestacoes.csv\n"
            ),
        )

    return {
        "filename": f"pacote_rh_{ano}_{mes:02d}.zip",
        "content_type": "application/zip",
        "data": buf.getvalue(),
    }
