import json
from typing import Any, cast

from flask import jsonify, render_template, request

from modelos.auditoria_model import get_logs_paginated, get_security_alerts_paginated
from modelos.funcionarios_model import get_funcionarios
from nucleo.api_response import api_v1_ok
from nucleo.auth import access_denied, has_permission, login_required
from nucleo.utils import rows_to_list


def _int_or_none(value: Any):
    try:
        number = int(value)
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def _funcionario_id_do_log(log: Any, detalhes: Any):
    log_map = cast(dict[str, Any], log)
    if isinstance(detalhes, dict):
        detalhes_map = cast(dict[str, Any], detalhes)
        for key in ('funcionario_id', 'funcionario_id_sistema'):
            fid = _int_or_none(detalhes_map.get(key))
            if fid:
                return fid
        for nested_key in ('depois', 'antes'):
            nested = detalhes_map.get(nested_key)
            if isinstance(nested, dict):
                nested_map = cast(dict[str, Any], nested)
                fid = _int_or_none(nested_map.get('funcionario_id') or nested_map.get('funcionario_id_sistema'))
                if fid:
                    return fid

    registro_id = str(log_map.get('registro_id') or '')
    if (log_map.get('tabela') or '') == 'registros_ponto' and '_' in registro_id:
        return _int_or_none(registro_id.split('_', 1)[0])
    return None


def _enriquecer_logs_com_funcionario(logs: Any):
    logs_list = rows_to_list(logs)
    parsed: list[tuple[dict[str, Any], Any, int | None]] = []
    funcionario_ids: set[int] = set()

    for log in logs_list:
        detalhes: Any = {}
        if log.get('detalhes'):
            try:
                detalhes = json.loads(log['detalhes'])
            except (TypeError, ValueError):
                detalhes = {}
        fid = _funcionario_id_do_log(log, detalhes)
        if fid:
            funcionario_ids.add(fid)
        parsed.append((log, detalhes, fid))

    if not funcionario_ids:
        return logs_list

    funcionarios = get_funcionarios(apenas_ativos=False, force_all=True)
    nomes = {
        int(func['id']): func.get('nome', '')
        for func in funcionarios
        if _int_or_none(func.get('id')) in funcionario_ids
    }

    for log, detalhes, fid in parsed:
        if fid is None:
            continue
        nome = nomes.get(fid)
        if not nome or not isinstance(detalhes, dict):
            continue
        detalhes_map = cast(dict[str, Any], detalhes)
        detalhes_map.setdefault('funcionario_id', fid)
        detalhes_map['funcionario_nome'] = nome
        log['detalhes'] = json.dumps(detalhes_map, ensure_ascii=False)

    return logs_list


def init_auditoria_routes(app: Any):
    @app.route('/auditoria')
    @login_required
    def auditoria():
        if not has_permission('logs.view'):
            return access_denied()
        return render_template('auditoria.html', active='auditoria')

    @app.route('/api/auditoria')
    @app.route('/api/v1/auditoria', methods=['GET'])
    @login_required
    def api_auditoria():
        if not has_permission('logs.view'):
            return access_denied()
        
        filtro_usuario = request.args.get('usuario') or None
        filtro_acao = request.args.get('acao') or None
        filtro_tabela = request.args.get('tabela') or None
        try:
            limite = int(request.args.get('limite', 100))
            pagina = int(request.args.get('pagina', 1))
            if limite < 1 or limite > 1000:
                limite = 100
            if pagina < 1:
                pagina = 1
        except ValueError:
            limite = 100
            pagina = 1
        
        offset = (pagina - 1) * limite
        logs, total = get_logs_paginated(filtro_usuario, filtro_acao, filtro_tabela, limite, offset)
        total_paginas = (total + limite - 1) // limite
        
        data: dict[str, object] = {
            'logs': _enriquecer_logs_com_funcionario(logs),
            'pagina': pagina,
            'total_paginas': total_paginas,
            'total': total
        }
        if request.path.startswith('/api/v1/'):
            return api_v1_ok(
                data['logs'],
                meta={
                    'pagina': pagina,
                    'total_paginas': total_paginas,
                    'total': total,
                    'limite': limite,
                },
            )
        return jsonify(data)
# pyright: reportUnusedFunction=false


def _enriquecer_alertas_com_funcionario(alertas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Adiciona nome do funcionário/usuario aos alertas quando aplicável."""
    enriquecidos: list[dict[str, Any]] = []
    for alerta in alertas:
        item = dict(alerta)
        username = str(item.get("username") or "").strip()
        if username:
            from modelos.usuarios_model import get_usuario_by_username
            user = get_usuario_by_username(username)
            item["func_nome"] = user.get("func_nome") if user and user.get("func_nome") else username
        else:
            item["func_nome"] = item.get("origem") or "Sistema"
        enriquecidos.append(item)
    return enriquecidos


def init_security_alerts_routes(app: Any):
    @app.route("/admin/security/alerts")
    @login_required
    def security_alerts():
        if not has_permission("logs.view"):
            return access_denied()
        # Fetch first page of alerts for initial render
        alertas, total = get_security_alerts_paginated(limite=50, offset=0)
        total_paginas = (total + 50 - 1) // 50 if total > 0 else 0
        alertas_enriquecidos = _enriquecer_alertas_com_funcionario(alertas)
        return render_template(
            "security_alerts.html",
            active="security_alerts",
            alertas=alertas_enriquecidos,
            pagina=1,
            total_paginas=total_paginas,
            total=total,
            limite=50,
        )

    @app.route("/api/v1/admin/security/alerts", methods=["GET"])
    @login_required
    def api_security_alerts():
        if not has_permission("logs.view"):
            return access_denied()

        filtro_tipo = (request.args.get("tipo") or "").strip() or None
        filtro_username = (request.args.get("username") or "").strip() or None
        filtro_origem = (request.args.get("origem") or "").strip() or None
        filtro_severidade = (request.args.get("severidade") or "").strip() or None
        try:
            limite = int(request.args.get("limite", 50))
            pagina = int(request.args.get("pagina", 1))
            if limite < 1 or limite > 200:
                limite = 50
            if pagina < 1:
                pagina = 1
        except ValueError:
            limite = 50
            pagina = 1

        offset = (pagina - 1) * limite
        alertas, total = get_security_alerts_paginated(
            filtro_tipo=filtro_tipo,
            filtro_username=filtro_username,
            filtro_origem=filtro_origem,
            filtro_severidade=filtro_severidade,
            limite=limite,
            offset=offset,
        )
        total_paginas = (total + limite - 1) // limite

        alertas_enriquecidos = _enriquecer_alertas_com_funcionario(alertas)

        data: dict[str, object] = {
            "alertas": alertas_enriquecidos,
            "pagina": pagina,
            "total_paginas": total_paginas,
            "total": total,
            "limite": limite,
        }
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(
                data["alertas"],
                meta={
                    "pagina": pagina,
                    "total_paginas": total_paginas,
                    "total": total,
                    "limite": limite,
                },
            )
        return jsonify(data)

# pyright: reportUnusedFunction=false
