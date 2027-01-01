"""Efeito no ponto de uma justificativa aprovada (atestado ou ajuste de horario).

As batidas originais continuam em tablet_batidas e ponto_marcacao_origens;
aqui muda somente o ponto tratado.
"""

import json
import re
from datetime import date, timedelta
from typing import Any

from modelos.funcionarios_model import get_funcionario
from modelos.ponto_model import upsert_registro
from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_text
from nucleo.ponto_integrity import decrypt_ponto_row
from servicos.ajuste_aceite_service import abrir_aceite, registrar_aceite_do_pedido
from servicos.ponto_origem_service import registrar_origem
from servicos.ponto_service import calcular_mensalista_dia

CAMPOS = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")
TIPOS_ABONO = {"atestado", "abono", "falta_justificada"}
TIPOS_AJUSTE = {"esquecimento", "ajuste_saude"}
STATUS_ABONO = "Atestado"
MAX_DIAS = 120
_HORA = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")


def validar_pedido(tipo: str, data: str, data_fim: str, horarios: Any) -> tuple[str, str]:
    """Devolve (data_fim, horarios em JSON) ou levanta ValueError."""
    inicio = date.fromisoformat(data)
    fim = date.fromisoformat(data_fim) if data_fim else inicio
    if fim < inicio or (fim - inicio).days >= MAX_DIAS:
        raise ValueError("Data final inválida.")
    marcas = {
        campo: str((horarios or {}).get(campo) or "").strip()
        for campo in CAMPOS
        if str((horarios or {}).get(campo) or "").strip()
    }
    if any(not _HORA.fullmatch(valor) for valor in marcas.values()):
        raise ValueError("Horário inválido; use HH:MM.")
    if tipo in TIPOS_AJUSTE:
        if not marcas:
            raise ValueError("Informe ao menos um horário correto.")
        if fim != inicio:
            raise ValueError("O ajuste de horário vale para um único dia.")
    elif marcas:
        raise ValueError("Horários só se aplicam a pedidos de ajuste.")
    return fim.isoformat(), json.dumps(marcas) if marcas else ""


def aplicar_aprovacao(justificativa: dict[str, Any], usuario: str) -> None:
    """Grava no ponto o que foi aprovado; tudo ou nada."""
    tipo = str(justificativa.get("tipo") or "")
    if tipo not in TIPOS_ABONO | TIPOS_AJUSTE:
        return
    fid = int(justificativa["funcionario_id"])
    inicio = date.fromisoformat(str(justificativa["data"]))
    fim = date.fromisoformat(str(justificativa.get("data_fim") or inicio.isoformat()))
    marcas = json.loads(justificativa.get("horarios") or "{}")
    func = dict(get_funcionario(fid, force_all=True, system_access=True) or {})
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        dia = inicio
        while dia <= fim:
            atual_dia, dia = dia, dia + timedelta(days=1)
            if tipo in TIPOS_ABONO and atual_dia.weekday() >= 5:
                continue
            data = atual_dia.isoformat()
            row = conn.execute(
                "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
                (fid, data),
            ).fetchone()
            atual = (decrypt_ponto_row(row) if row else None) or {}
            batidas = [str(atual.get(campo) or "") for campo in CAMPOS]
            antes = [valor[:5] for valor in batidas]
            status = STATUS_ABONO
            if tipo in TIPOS_AJUSTE:
                status = str(atual.get("status_dia") or "Trabalho")
                for indice, campo in enumerate(CAMPOS):
                    novo = marcas.get(campo)
                    if not novo or batidas[indice][:5] == novo:
                        continue
                    registrar_origem(
                        fid,
                        data,
                        campo,
                        novo,
                        "ajuste_manual",
                        detalhes={"horario_anterior": batidas[indice], "horario_novo": novo},
                        evento="ajuste_justificativa",
                        justificativa=str(justificativa.get("descricao") or ""),
                        usuario=usuario,
                        conn=conn,
                    )
                    batidas[indice] = novo
            calculo = calcular_mensalista_dia(func, data, *batidas, status)
            nota = f"Justificativa {justificativa['id']} aprovada ({tipo})."
            anterior = str(atual.get("observacao") or "")
            upsert_registro(
                fid,
                data,
                *batidas,
                status,
                calculo["extras_50_min"] / 60.0,
                calculo["extras_100_min"] / 60.0,
                calculo["faltas_min"] / 60.0,
                f"{anterior} | {nota}" if anterior else nota,
                usuario=usuario,
                conn=conn,
            )
            if tipo in TIPOS_AJUSTE:
                abrir_aceite(
                    conn,
                    fid,
                    data,
                    antes,
                    [valor[:5] for valor in batidas],
                    str(justificativa.get("descricao") or ""),
                    usuario,
                )
                registrar_aceite_do_pedido(conn, justificativa)
        conn.commit()


def pedidos_pendentes() -> dict[str, Any]:
    """O que espera decisao, de qualquer mes; a tela inicial so e aberta pelo admin."""
    with get_conn() as conn:
        linhas = conn.execute(
            "SELECT j.id, j.data, j.tipo, j.descricao, j.horarios, j.anexo_path, f.nome "
            "FROM justificativas_ponto j JOIN funcionarios f ON f.id=j.funcionario_id "
            "WHERE j.status='pendente' AND f.ativo=1 ORDER BY j.id LIMIT 50"
        ).fetchall()
        ferias = conn.execute("SELECT COUNT(*) FROM ferias WHERE status='pendente'").fetchone()[0]
        documentos = conn.execute(
            "SELECT COUNT(*) FROM documentos_solicitados WHERE status='enviado'"
        ).fetchone()[0]
    return {
        "justificativas": [
            {
                "id": linha["id"],
                "nome": decrypt_text(linha["nome"]),
                "data": linha["data"],
                "tipo": linha["tipo"],
                "descricao": decrypt_text(linha["descricao"]),
                "horarios": json.loads(linha["horarios"] or "{}"),
                "tem_anexo": bool(linha["anexo_path"]),
            }
            for linha in linhas
        ],
        "ferias": ferias,
        "documentos": documentos,
    }
