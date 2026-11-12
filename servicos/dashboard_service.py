from typing import Any, cast
from collections import defaultdict
from datetime import datetime
import calendar as _cal
from nucleo.database import get_conn, get_current_role, get_current_func_id
from nucleo.field_crypto import decrypt_funcionario
from modelos.vales_model import get_vales
from modelos.feriados_model import get_feriados
from modelos.financeiro_model import get_ajustes_lote


def _parse_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _limites_mes(mes: int, ano: int) -> tuple[str, str]:
    inicio = f"{ano:04d}-{mes:02d}-01"
    proximo_mes = 1 if mes == 12 else mes + 1
    proximo_ano = ano + 1 if mes == 12 else ano
    return inicio, f"{proximo_ano:04d}-{proximo_mes:02d}-01"


def get_resumo_mes(mes: Any, ano: Any) -> list[dict[str, Any]]:
    with get_conn() as conn:
        params_emps: list[object] = []
        q_emps = "SELECT * FROM funcionarios WHERE status = 'Ativo'"
        if get_current_role() != 'admin':
            fid = get_current_func_id()
            if fid:
                q_emps += " AND id=?"
                params_emps.append(fid)
            else:
                q_emps += " AND 1=0"
        funcionarios = [
            funcionario
            for row in conn.execute(q_emps + " ORDER BY id", params_emps).fetchall()
            if (funcionario := decrypt_funcionario(row)) is not None
        ]
        funcionarios.sort(key=lambda item: str(item.get('nome', '')).lower())

        params_rec: list[object] = list(_limites_mes(mes, ano))
        q_records = "SELECT * FROM registros_ponto WHERE data >= ? AND data < ?"
        if get_current_role() != 'admin':
            fid = get_current_func_id()
            if fid:
                q_records += " AND funcionario_id=?"
                params_rec.append(fid)
            else:
                q_records += " AND 1=0"
        records_rows = conn.execute(q_records, params_rec).fetchall()

        records_by_func: dict[Any, dict[str, dict[str, Any]]] = {}
        for rec in records_rows:
            records_by_func.setdefault(rec['funcionario_id'], {})[rec['data']] = cast(
                dict[str, Any], dict(rec)
            )

        # Correção: acumular vales com defaultdict para suportar múltiplos vales por funcionário
        vales_dict: defaultdict[Any, float] = defaultdict(float)
        for r in get_vales(None, mes, ano):
            vales_dict[r['funcionario_id']] += float(r['valor'])

        feriados_mes = {f['data'] for f in get_feriados(ano) if f['data'].startswith(f'{ano}-{mes:02d}')}
        ajustes_por_func = get_ajustes_lote(
            (int(cast(int, func['id'])) for func in funcionarios), mes, ano, conn=conn
        )

        result: list[dict[str, Any]] = []
        for func in funcionarios:
            emp_id = cast(int, func['id'])
            daily_records = records_by_func.get(emp_id, {})
            tipo = func.get('tipo_pagamento') or 'hora'
            tv = vales_dict.get(emp_id, 0.0)
            ajustes_mes = ajustes_por_func.get(emp_id, [])
            total_ajustes = sum(
                float(a.get('valor') or 0) if a.get('tipo') == 'credito' else -float(a.get('valor') or 0)
                for a in ajustes_mes
            )

            if tipo == 'mensal':
                salario_base = _parse_float(func.get('salario_mensal'), 0.0)
                carga_mensal_h = _parse_float(func.get('carga_horaria_mensal'), 220.0)
                carga_diaria_h = _parse_float(func.get('carga_horaria'), 8.0)
                valor_hora_normal = salario_base / carga_mensal_h if carga_mensal_h > 0 else 0

                h_normais, h_ext_50, h_ext_100, h_falta = 0.0, 0.0, 0.0, 0.0
                num_days = _cal.monthrange(ano, mes)[1]

                for day_num in range(1, num_days + 1):
                    data_str = f'{ano}-{mes:02d}-{day_num:02d}'
                    dt_obj = datetime(ano, mes, day_num).date()
                    wd = dt_obj.weekday()

                    reg = daily_records.get(data_str)
                    status_dia = reg.get('status_dia', 'Trabalho') if reg else 'Trabalho'
                    total_h_dia = float(reg.get('total_horas', 0)) if reg else 0.0
                    tem_registro = bool(reg and any(reg.get(c, '') for c in ('entrada1', 'saida1', 'entrada2', 'saida2', 'entrada3', 'saida3')))

                    if wd == 6 or data_str in feriados_mes:
                        if total_h_dia > 0:
                            h_ext_100 += total_h_dia
                    elif wd == 5:
                        if total_h_dia > 0:
                            h_ext_50 += total_h_dia
                    else:
                        if status_dia == 'Falta':
                            h_falta += carga_diaria_h
                        elif status_dia == 'Trabalho' and tem_registro and reg is not None:
                            # Tolerância de 5 min por marcação válida (mensalistas, dias úteis)
                            _campos = ('entrada1', 'saida1', 'entrada2', 'saida2', 'entrada3', 'saida3')
                            num_marc = sum(1 for c in _campos if reg.get(c, '') not in ('', 'FALTA'))
                            tol_h = min(num_marc * 5, 10) / 60.0
                            excesso = total_h_dia - carga_diaria_h
                            if excesso > tol_h:
                                h_normais += carga_diaria_h
                                h_ext_50  += excesso
                            elif excesso < -tol_h:
                                h_normais += total_h_dia
                                h_falta   += -excesso
                            else:
                                h_normais += carga_diaria_h  # dentro da tolerância: sem extra, sem falta
                        elif status_dia != 'Trabalho':
                            h_normais += carga_diaria_h

                vb = salario_base + (h_ext_50 * valor_hora_normal * 1.5) + (h_ext_100 * valor_hora_normal * 2.0) - (h_falta * valor_hora_normal)
                total_h_mes = h_normais + h_ext_50 + h_ext_100
            else:
                total_h_mes = sum(float(r.get('total_horas', 0)) for r in daily_records.values())
                vb = total_h_mes * _parse_float(func.get('valor_hora'), 0.0)
                h_ext_50, h_ext_100, h_falta = 0, 0, 0

            result.append({
                'id': emp_id, 'nome': func['nome'], 'tipo_pagamento': tipo,
                'valor_hora': func['valor_hora'], 'salario_mensal': func.get('salario_mensal', 0),
                'total_horas': total_h_mes, 'horas_extras_50': h_ext_50, 'horas_extras_100': h_ext_100,
                'horas_falta': h_falta, 'valor_bruto': vb, 'total_vales': tv,
                'total_ajustes': total_ajustes, 'valor_final': vb - tv + total_ajustes,
            })
        return result

def get_horas_por_dia(mes: Any, ano: Any) -> list[Any]:
    with get_conn() as conn:
        params: list[object] = list(_limites_mes(mes, ano))
        q = "SELECT data, SUM(total_horas) as total_horas FROM registros_ponto WHERE data >= ? AND data < ?"
        if get_current_role() != 'admin':
            fid = get_current_func_id()
            if fid:
                q += " AND funcionario_id=?"
                params.append(fid)
            else:
                q += " AND 1=0"
        q += " GROUP BY data ORDER BY data"
        return conn.execute(q, params).fetchall()
