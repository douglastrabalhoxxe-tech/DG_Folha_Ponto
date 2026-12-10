"""
rotas/logs_rotas.py — Rotas para visualização de logs de auditoria (Admin Only)

Fornece endpoints para visualizar, filtrar e exportar logs estruturados.
Acessível apenas para usuários com role='admin'.
"""

import csv
import logging
from io import StringIO
from typing import Any

from flask import Response, jsonify, render_template, request, session

from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import permission_required
from nucleo.structured_logger import get_logs_count, get_logs_recent, structured_logger

logger = logging.getLogger(__name__)

def init_logs_routes(app: Any):
    """Registrar rotas de logs."""

    @app.route('/logs')
    @permission_required('logs.view')
    def logs_page():
        """Página de logs."""
        structured_logger.log_event(
            username=str(session.get('username') or ''),
            event_type='READ',
            resource='logs_auditoria',
            action='visualizar_logs',
            details={'page': 'logs'},
        )
        return render_template('logs.html', active='logs')

    @app.route('/api/logs', methods=['GET'])
    @app.route('/api/v1/logs', methods=['GET'])
    @permission_required('logs.view')
    def api_logs_get():
        """
        Listar logs de auditoria com filtros (ADMIN ONLY)
        ---
        tags:
          - Admin
          - Logs
        security:
          - ApiKeyAuth: []
        parameters:
          - in: query
            name: limit
            type: integer
            default: 100
            description: Número máximo de registros
          - in: query
            name: offset
            type: integer
            default: 0
            description: Para paginação
          - in: query
            name: username
            type: string
            description: Filtrar por usuário
          - in: query
            name: event_type
            type: string
            enum: [AUTH, CREATE, READ, UPDATE, DELETE, ERROR, EXPORT, CONFIG]
            description: Tipo de evento
          - in: query
            name: resource
            type: string
            description: Recurso afetado (ponto, funcionario, etc)
          - in: query
            name: status
            type: string
            enum: [success, failure, warning]
            description: Status do evento
        responses:
          200:
            description: Lista de logs com paginação
            schema:
              type: object
              properties:
                logs:
                  type: array
                  items:
                    type: object
                    properties:
                      id:
                        type: integer
                      username:
                        type: string
                      event_type:
                        type: string
                      resource:
                        type: string
                      action:
                        type: string
                      status:
                        type: string
                      timestamp:
                        type: string
                        format: date-time
                      details:
                        type: object
                total:
                  type: integer
                  description: Total de registros
          403:
            description: Acesso negado (sem permissão logs.view)
        """
        try:
            # Parâmetros
            limit = int(request.args.get('limit', 100))
            offset = int(request.args.get('offset', 0))
            username = request.args.get('username', '').strip() or None
            event_type = request.args.get('event_type', '').strip() or None
            resource = request.args.get('resource', '').strip() or None
            status = request.args.get('status', '').strip() or None

            # Limitar máximo
            limit = min(limit, 1000)

            # Recuperar logs
            logs = get_logs_recent(
                limit=limit,
                offset=offset,
                username=username,
                event_type=event_type,
                resource=resource,
                status=status,
            )

            # Contar total
            total = get_logs_count(
                username=username,
                event_type=event_type,
                resource=resource,
                status=status,
            )

            structured_logger.log_event(
                username=str(session.get('username') or ''),
                event_type='READ',
                resource='logs_auditoria',
                action='listar_logs',
                details={
                    'limit': limit,
                    'offset': offset,
                    'username': username,
                    'event_type': event_type,
                    'resource': resource,
                    'status': status,
                },
            )

            data: dict[str, object] = {
                'logs': logs,
                'total': total,
                'limit': limit,
                'offset': offset,
                'has_more': (offset + limit) < total,
            }
            if request.path.startswith('/api/v1/'):
                return api_v1_ok(
                    logs,
                    meta={key: data[key] for key in ('total', 'limit', 'offset', 'has_more')},
                )
            return jsonify(data)

        except Exception as e:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(e, {"origem": "logs_rotas", "etapa": "listar"})
            logger.error(f"Erro ao recuperar logs: {e}", exc_info=True)
            if request.path.startswith('/api/v1/'):
                return api_v1_error('erro_ao_recuperar_logs', 'Erro ao recuperar logs.', status=500)
            return jsonify({'error': 'Erro ao recuperar logs.'}), 500

    @app.route('/api/logs/export', methods=['GET'])
    @app.route('/api/v1/logs/exportacao.csv', methods=['GET'])
    @permission_required('logs.export')
    def export_logs():
        """
        Exportar logs como CSV (ADMIN ONLY)
        ---
        tags:
          - Admin
          - Logs
        parameters:
          - in: query
            name: username
            type: string
            description: Filtrar por usuário
          - in: query
            name: event_type
            type: string
            description: Tipo de evento
        responses:
          200:
            description: Arquivo CSV com logs
            schema:
              type: file
          403:
            description: Acesso negado (sem permissão logs.export)
        """
        try:
            username = request.args.get('username', '').strip() or None
            event_type = request.args.get('event_type', '').strip() or None
            resource = request.args.get('resource', '').strip() or None

            # Recuperar até 10000 logs para export
            logs = get_logs_recent(
                limit=10000,
                username=username,
                event_type=event_type,
                resource=resource,
            )

            # Gerar CSV
            output = StringIO()
            if logs:
                fieldnames = list(logs[0].keys())
                writer = csv.DictWriter(output, fieldnames=fieldnames)
                writer.writeheader()

                for log in logs:
                    # Serializar details de volta
                    if isinstance(log.get('details'), dict):
                        log['details'] = str(log['details'])
                    writer.writerow(log)

            structured_logger.log_event(
                username=str(session.get('username') or ''),
                event_type='EXPORT',
                resource='logs_auditoria',
                action='exportar_logs_csv',
                details={
                    'username': username,
                    'event_type': event_type,
                    'resource': resource,
                    'registros': len(logs),
                },
            )

            response = Response(
                output.getvalue(),
                mimetype='text/csv',
                headers={
                    'Content-Disposition': 'attachment; filename=logs_auditoria.csv'
                }
            )
            if request.path.startswith('/api/v1/'):
                response.headers['X-API-Version'] = '1'
            return response

        except Exception as e:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(e, {"origem": "logs_rotas", "etapa": "exportar"})
            logger.error(f"Erro ao exportar logs: {e}", exc_info=True)
            if request.path.startswith('/api/v1/'):
                return api_v1_error('erro_ao_exportar_logs', 'Erro ao exportar logs.', status=500)
            return jsonify({'error': 'Erro ao exportar logs.'}), 500

    @app.route('/api/logs/stats', methods=['GET'])
    @app.route('/api/v1/logs/estatisticas', methods=['GET'])
    @permission_required('logs.stats')
    def logs_stats():
        """
        Estatísticas de logs (ADMIN ONLY)
        ---
        tags:
          - Admin
          - Logs
        responses:
          200:
            description: Estatísticas dos logs
            schema:
              type: object
              properties:
                total_events:
                  type: integer
                events_today:
                  type: integer
                events_by_type:
                  type: object
                recent_errors:
                  type: integer
          403:
            description: Acesso negado (sem permissão logs.stats)
        """
        try:
            total = get_logs_count()
            errors = get_logs_count(status='failure')
            
            # Logs recentes
            recent_logs = get_logs_recent(limit=50)
            
            # Contar por tipo
            event_types: dict[str, int] = {}
            for log in recent_logs:
                event_type = str(log.get('event_type', 'UNKNOWN'))
                event_types[event_type] = event_types.get(event_type, 0) + 1

            data: dict[str, object] = {
                'total_events': total,
                'recent_errors': errors,
                'event_types': event_types,
                'top_users': list({
                    log['username']: log['username']
                    for log in recent_logs
                }.keys())[:5],
            }
            if request.path.startswith('/api/v1/'):
                return api_v1_ok(data)
            return jsonify(data)

        except Exception as e:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(e, {"origem": "logs_rotas", "etapa": "stats"})
            logger.error(f"Erro ao gerar stats: {e}")
            if request.path.startswith('/api/v1/'):
                return api_v1_error('erro_ao_gerar_estatisticas', 'Erro ao gerar estatísticas.', status=500)
            return jsonify({'error': 'Erro ao gerar estatísticas.'}), 500
# pyright: reportUnusedFunction=false
