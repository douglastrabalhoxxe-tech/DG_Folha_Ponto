"""Avisos de ponto fora do esperado, com confirmacao ou pedido de correcao.

Vale para CLT e PJ. O aviso nao altera o ponto: a pessoa confirma que esta
certo ou pede o ajuste.
"""

import logging
from datetime import date
from typing import Any

from modelos.auditoria_model import log_acao
from modelos.funcionarios_model import get_funcionario
from nucleo.database import get_conn
from nucleo.time_utils import utc_now_iso
from nucleo.utils import calc_turn_min, time_to_min
from servicos.cerca_service import aviso_da_batida, avisos_por_registro

logger = logging.getLogger(__name__)
CAMPOS = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")
# CLT art. 71: acima de 6h continuas e obrigatorio o intervalo.
SEM_INTERVALO_MIN = 6 * 60
# CLT art. 59: ate 2h extras por dia.
EXTRA_MAXIMA_MIN = 2 * 60
DESVIO_ENTRADA_MIN = 2 * 60


def _hm(minutos: int) -> str:
    return f"{minutos // 60}h{minutos % 60:02d}"


def avisos_do_dia(
    func: dict[str, Any],
    registro: dict[str, Any],
    entrada_prevista: str,
    em_andamento: bool = False,
) -> list[str]:
    """Textos de aviso para um dia; ``em_andamento`` ignora batida ainda por vir."""
    if str(registro.get("status_dia") or "Trabalho") != "Trabalho":
        return []
    slots = [str(registro.get(campo) or "") for campo in CAMPOS]
    slots = ["" if valor.upper() == "FALTA" else valor for valor in slots]
    if not any(slots):
        return []
    avisos: list[str] = []
    total = 0
    for turno in range(3):
        entrada, saida = slots[turno * 2], slots[turno * 2 + 1]
        if entrada and saida:
            duracao = calc_turn_min(entrada, saida)
            total += duracao
            if duracao > SEM_INTERVALO_MIN:
                avisos.append(f"{_hm(duracao)} seguidas sem pausa para almoço ou intervalo.")
            elif duracao == 0:
                avisos.append(f"Saída do {turno + 1}º turno antes da entrada.")
        elif (entrada or saida) and not em_andamento:
            faltando = "saída" if entrada else "entrada"
            avisos.append(f"Falta a {faltando} do {turno + 1}º turno.")
    carga = int(float(func.get("carga_horaria") or 8.0) * 60)
    if total > carga + EXTRA_MAXIMA_MIN:
        avisos.append(f"{_hm(total)} no dia: mais de 2h além da jornada de {_hm(carga)}.")
    primeira = next(valor for valor in slots if valor)
    desvio = abs(time_to_min(primeira) - time_to_min(entrada_prevista))
    if min(desvio, 1440 - desvio) > DESVIO_ENTRADA_MIN:
        avisos.append(
            f"Entrada às {primeira[:5]}, fora da jornada configurada ({entrada_prevista[:5]})."
        )
    return avisos


def _marcacoes(registro: dict[str, Any]) -> str:
    return "|".join(str(registro.get(campo) or "") for campo in CAMPOS)


def listar_avisos(funcionario_id: int, mes: int, ano: int) -> list[dict[str, Any]]:
    """Dias com aviso ainda nao confirmado no mes."""
    from servicos.ponto_import_service import expected_schedule_config

    func = get_funcionario(funcionario_id, force_all=True, system_access=True)
    if not func:
        return []
    func = dict(func)
    previsto = expected_schedule_config()["entrada1"]
    with get_conn() as conn:
        confirmados = {
            row["data"]: row["marcacoes"]
            for row in conn.execute(
                "SELECT data, marcacoes FROM ponto_avisos_confirmados WHERE funcionario_id=?",
                (funcionario_id,),
            )
        }
        linhas = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND mes=? AND ano=? ORDER BY data",
            (funcionario_id, mes, ano),
        ).fetchall()
    fora = avisos_por_registro(funcionario_id, mes, ano)
    hoje = date.today().isoformat()
    saida: list[dict[str, Any]] = []
    for linha in linhas:
        registro = dict(linha)
        data = str(registro["data"])
        if data > hoje or confirmados.get(data) == _marcacoes(registro):
            continue
        avisos = avisos_do_dia(func, registro, previsto, em_andamento=data == hoje)
        avisos += fora.get(registro["id"], [])
        if avisos:
            saida.append(
                {
                    "funcionario_id": funcionario_id,
                    "data": data,
                    "marcacoes": [str(registro.get(c) or "")[:5] for c in CAMPOS],
                    "avisos": avisos,
                }
            )
    return saida


def anexar_avisos(batida: dict[str, Any]) -> dict[str, Any]:
    """Avisos do dia na resposta da batida; a marcacao ja foi aceita."""
    from servicos.ponto_import_service import expected_schedule_config
    from servicos.rep_service import sincronizar

    try:
        sincronizar()  # NSR e comprovante logo apos cada batida
    except Exception:  # a batida ja foi gravada: o registro e refeito depois
        logger.exception("Falha ao levar a batida ao registro do REP")

    if not isinstance(batida, dict):
        return batida
    with get_conn() as conn:
        comprovante = conn.execute(
            "SELECT nsr, hash FROM rep_registros WHERE uuid_batida=?", (batida.get("uuid_batida"),)
        ).fetchone()
    if comprovante:
        batida = {**batida, "nsr": comprovante["nsr"], "hash_marcacao": comprovante["hash"]}
    fora = aviso_da_batida(batida)
    if fora:
        batida = {**batida, "avisos": fora}
    registro_id = batida.get("registro_ponto_id")
    if not registro_id:
        return batida
    with get_conn() as conn:
        linha = conn.execute(
            "SELECT * FROM registros_ponto WHERE id=?", (registro_id,)
        ).fetchone()
    if not linha:
        return batida
    func = get_funcionario(linha["funcionario_id"], force_all=True, system_access=True)
    avisos = avisos_do_dia(
        dict(func or {}),
        dict(linha),
        expected_schedule_config()["entrada1"],
        em_andamento=True,
    )
    return {**batida, "avisos": avisos + fora}


def confirmar_aviso(funcionario_id: int, data: str, usuario: str) -> None:
    """Registra que as batidas do dia estao corretas; vale enquanto nao mudarem."""
    date.fromisoformat(data)
    with get_conn() as conn:
        linha = conn.execute(
            "SELECT * FROM registros_ponto WHERE funcionario_id=? AND data=?",
            (funcionario_id, data),
        ).fetchone()
        if not linha:
            raise ValueError("Dia sem marcações.")
        conn.execute(
            "INSERT OR REPLACE INTO ponto_avisos_confirmados "
            "(funcionario_id, data, marcacoes, confirmado_por, confirmado_em) "
            "VALUES (?, ?, ?, ?, ?)",
            (funcionario_id, data, _marcacoes(dict(linha)), usuario, utc_now_iso()),
        )
        log_acao(
            usuario,
            "PONTO_AVISO_CONFIRMADO",
            "registros_ponto",
            registro_id=funcionario_id,
            detalhes={"data": data},
            conn=conn,
        )
        conn.commit()
