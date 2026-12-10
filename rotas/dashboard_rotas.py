import contextlib
import os
from collections.abc import Callable
from datetime import date, datetime, timedelta
from time import perf_counter
from typing import Any, cast

from flask import (
    Response,
    after_this_request,
    current_app,
    jsonify,
    redirect,
    render_template,
    request,
    session,
)

from modelos.assinatura_model import get_assinatura
from modelos.backup_model import ultimo_backup_evento
from modelos.vales_model import get_vales
from nucleo.auth import (
    access_denied,
    is_admin,
    is_portal_employee,
    login_required,
    redirect_after_login,
    redirect_to_portal,
)
from nucleo.database import get_conn, get_current_func_id, get_current_role
from nucleo.field_crypto import decrypt_text
from servicos.dashboard_service import get_horas_por_dia, get_resumo_mes
from servicos.monitoring_service import build_operational_readiness_snapshot
from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db
from servicos.tablet_piloto_service import listar_batidas


def _start_response_timings(*, enabled: bool = True) -> Callable[[str], None]:
    """Mede etapas administrativas, sem dados pessoais, na resposta final v1."""
    started_at = last_stage = perf_counter()
    stages: list[str] = []

    def mark(name: str) -> None:
        nonlocal last_stage
        if enabled:
            now = perf_counter()
            stages.append(f"{name};dur={(now - last_stage) * 1000:.2f}")
            last_stage = now

    if enabled:
        @after_this_request
        def add_timings(response: Response) -> Response:
            total_ms = (perf_counter() - started_at) * 1000
            response.headers.add(
                "Server-Timing", ", ".join([*stages, f"total;dur={total_ms:.2f}"])
            )
            return response

    return mark


def init_dashboard_routes(app: Any):
    def _is_empty_mark(value: Any):
        value = str(value or "").strip()
        return not value

    def _is_falta_turno(value: Any):
        return str(value or "").strip().upper() == "FALTA"

    def _turnos_incompletos(row: Any) -> list[dict[str, str]]:
        turnos = [
            ("1° turno", "entrada1", "saida1"),
            ("2° turno", "entrada2", "saida2"),
            ("3° turno", "entrada3", "saida3"),
        ]
        incompletos: list[dict[str, str]] = []
        for label, entrada_field, saida_field in turnos:
            entrada = row[entrada_field]
            saida = row[saida_field]
            if _is_falta_turno(entrada) or _is_falta_turno(saida):
                continue
            tem_entrada = not _is_empty_mark(entrada)
            tem_saida = not _is_empty_mark(saida)
            if tem_entrada != tem_saida:
                incompletos.append(
                    {
                        "turno": label,
                        "campo_faltando": "saída" if tem_entrada else "entrada",
                        "marcacao": entrada or saida or "",
                    }
                )
        return incompletos

    def _alertas_ponto_incompleto(mes: Any, ano: Any) -> list[dict[str, Any]]:
        query = """
            SELECT
                rp.funcionario_id, rp.data,
                rp.entrada1, rp.saida1, rp.entrada2, rp.saida2, rp.entrada3, rp.saida3,
                f.nome
            FROM registros_ponto rp
            JOIN funcionarios f ON f.id = rp.funcionario_id
            WHERE rp.mes = ?
              AND rp.ano = ?
              AND rp.data < ?
              AND COALESCE(rp.status_dia, 'Trabalho') = 'Trabalho'
        """
        params: list[object] = [mes, ano, date.today().isoformat()]
        if get_current_role() != "admin":
            fid = get_current_func_id()
            if not fid:
                return []
            query += " AND rp.funcionario_id = ?"
            params.append(fid)
        query += " ORDER BY f.nome, rp.data"

        agrupados: dict[int, dict[str, Any]] = {}
        with get_conn() as conn:
            rows = conn.execute(query, params).fetchall()

        for row in rows:
            incompletos = _turnos_incompletos(row)
            if not incompletos:
                continue
            fid = int(row["funcionario_id"])
            nome = decrypt_text(row["nome"])
            item = agrupados.setdefault(
                fid,
                {
                    "funcionario_id": fid,
                    "nome": nome,
                    "total_dias": 0,
                    "total_ocorrencias": 0,
                    "dias": [],
                    "href": "",
                },
            )
            dt = date.fromisoformat(row["data"])
            detalhes = [
                f"{turno['turno']} sem {turno['campo_faltando']}"
                for turno in incompletos
            ]
            if not item["href"]:
                item["href"] = (
                    f"/ponto?fid={fid}&mes={dt.month}&ano={dt.year}&data={row['data']}"
                )
            item["total_dias"] += 1
            item["total_ocorrencias"] += len(incompletos)
            item["dias"].append(
                {
                    "data": row["data"],
                    "data_fmt": dt.strftime("%d/%m/%Y"),
                    "detalhes": detalhes,
                    "href": (
                        f"/ponto?fid={fid}&mes={dt.month}&ano={dt.year}&data={row['data']}"
                    ),
                }
            )

        return sorted(
            agrupados.values(),
            key=lambda item: (-item["total_dias"], item["nome"].lower()),
        )

    def _alertas_batidas_externas() -> list[dict[str, Any]]:
        if get_current_role() != "admin":
            return []
        rows = [
            item
            for item in listar_batidas(limit=500, dias=365)
            if str(item.get("validacao_status") or "") == "aprovado"
            and str(item.get("status_revisao") or "")
            in {"pendente", "horario_suspeito"}
            and str(item.get("status_aplicacao") or "")
            in {"pendente_aprovacao", "pendente", "erro"}
            and not int(str(item.get("modo_kiosk") or 0))
        ][:20]
        alertas: list[dict[str, Any]] = []
        for row in rows:
            nome = row.get("funcionario_nome")
            try:
                nome = decrypt_text(nome) if nome else ""
            except Exception as exc:
                # L3: log detalhado do erro (mensagem ao usuario preservada).
                from nucleo.error_logger import log_exception
                log_exception(exc, {"origem": "dashboard", "etapa": "decrypt_nome"})
                nome = nome or ""
            data_hora = str(row.get("data_hora_local") or "")
            data_fmt = data_hora
            with contextlib.suppress(ValueError):
                data_fmt = datetime.fromisoformat(
                    data_hora.replace("Z", "+00:00")
                ).strftime("%d/%m/%Y %H:%M")
            alertas.append(
                {
                    "id": int(str(row["id"])),
                    "uuid_batida": row.get("uuid_batida"),
                    "funcionario_id": row.get("funcionario_id_sistema"),
                    "funcionario_nome": nome or "Funcionário não identificado",
                    "dispositivo_nome": row.get("dispositivo_nome")
                    or row.get("identificador_unico")
                    or "-",
                    "data_hora": data_hora,
                    "data_hora_fmt": data_fmt,
                    "status_revisao": row.get("status_revisao"),
                    "status_aplicacao": row.get("status_aplicacao"),
                    "latitude": row.get("latitude"),
                    "longitude": row.get("longitude"),
                    "precisao_metros": row.get("precisao_metros"),
                    "href": "/tablet/piloto",
                }
            )
        return alertas

    def _table_exists(conn: Any, table_name: Any):
        return bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                (table_name,),
            ).fetchone()
        )

    def _alertas_apk_publicacao() -> list[dict[str, Any]]:
        try:
            snapshot = cast(dict[str, Any], build_operational_readiness_snapshot())
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "dashboard", "etapa": "alerta_apk"})
            current_app.logger.exception("Erro ao avaliar publicacao dos APKs")
            return []

        alertas: list[dict[str, Any]] = []
        checks = cast(list[dict[str, Any]], snapshot.get("checks", []))
        for check in checks:
            if check.get("id") not in {"android_apks", "android_signing_key"}:
                continue
            if check.get("status") == "ok":
                continue
            if check.get("id") == "android_apks":
                alertas.append(
                    {
                        "key": f"apk_publicacao:{check.get('status')}:{check.get('detail')}",
                        "dismissible": True,
                        "kind": "computed",
                        "titulo": "APK interno indisponivel",
                        "mensagem": check.get("detail")
                        or "Arquivo APK interno nao encontrado.",
                        "href": "/tablet/piloto",
                        "icone": "bi-android2",
                        "cor": "text-warning",
                    }
                )
            else:
                alertas.append(
                    {
                        "key": f"apk_chave:{check.get('status')}:{check.get('detail')}",
                        "dismissible": True,
                        "kind": "computed",
                        "titulo": "Chave APK ausente",
                        "mensagem": check.get("detail")
                        or "Chave interna do APK nao localizada.",
                        "href": "/configuracoes",
                        "icone": "bi-key",
                        "cor": "text-danger",
                    }
                )
        return alertas

    def _alertas_tablet_notificacoes(hoje: Any) -> list[dict[str, Any]]:
        now = datetime.now()
        alertas: list[dict[str, Any]] = []
        try:
            init_tablet_piloto_db()
            with get_tablet_conn() as conn:
                if _table_exists(conn, "tablet_batidas") and _table_exists(
                    conn, "tablet_dispositivos"
                ):
                    tablet_pendencias = conn.execute("""
                        SELECT COUNT(*) AS total
                        FROM tablet_batidas b
                        JOIN tablet_dispositivos d ON d.id = b.dispositivo_id
                        WHERE b.validacao_status='aprovado'
                          AND b.status_revisao IN ('pendente','horario_suspeito')
                          AND b.status_aplicacao IN ('pendente_aprovacao','pendente','erro')
                          AND COALESCE(d.modo_kiosk, 0)=0
                        """).fetchone()
                    if tablet_pendencias and int(tablet_pendencias["total"] or 0) > 0:
                        alertas.append(
                            {
                                "key": f"tablet_pendencias:{tablet_pendencias['total']}",
                                "dismissible": True,
                                "kind": "computed",
                                "titulo": "Pendências de ponto externo",
                                "mensagem": f"{tablet_pendencias['total']} batida(s) externas aguardando revisão administrativa.",
                                "href": "/tablet/piloto",
                                "icone": "bi-exclamation-circle",
                                "cor": "text-warning",
                            }
                        )

                    desde_24h = (now - timedelta(hours=24)).isoformat(
                        timespec="seconds"
                    )
                    horario = conn.execute(
                        """
                        SELECT COUNT(*) AS total, MAX(data_hora_local) AS ultima
                        FROM tablet_batidas
                        WHERE data_hora_local >= ?
                          AND validacao_status='aprovado'
                          AND status_revisao <> 'rejeitada'
                          AND (horario_suspeito=1 OR status_revisao='horario_suspeito')
                        """,
                        (desde_24h,),
                    ).fetchone()
                    if horario and int(horario["total"] or 0) > 0:
                        total = int(horario["total"] or 0)
                        alertas.append(
                            {
                                "key": f"tablet_horario_suspeito:{hoje.isoformat()}:{total}",
                                "dismissible": True,
                                "kind": "computed",
                                "titulo": "Batida fora do horario normal",
                                "mensagem": f"{total} batida(s) com horario suspeito nas ultimas 24 horas.",
                                "href": "/tablet/piloto",
                                "icone": "bi-clock-history",
                                "cor": "text-warning",
                            }
                        )

                    falhas = conn.execute(
                        """
                        SELECT
                            COALESCE(f.nome, '') AS funcionario_nome,
                            d.nome AS dispositivo_nome,
                            d.identificador_unico,
                            COUNT(*) AS total,
                            MAX(b.data_hora_local) AS ultima
                        FROM tablet_batidas b
                        JOIN tablet_dispositivos d ON d.id = b.dispositivo_id
                        LEFT JOIN tablet_funcionarios f
                          ON f.funcionario_id_sistema = b.funcionario_id_sistema
                        WHERE b.data_hora_local >= ?
                          AND (
                              b.validacao_status NOT IN ('aprovado','aprovado_offline','botao_sem_camera')
                              OR b.status_revisao='rejeitada'
                          )
                        GROUP BY COALESCE(b.funcionario_id_sistema, 0), b.dispositivo_id
                        HAVING COUNT(*) >= 3
                        ORDER BY total DESC, ultima DESC
                        LIMIT 3
                        """,
                        (desde_24h,),
                    ).fetchall()
                    if falhas:
                        falha = falhas[0]
                        alvo = (
                            str(falha["funcionario_nome"] or "").strip()
                            or str(
                                falha["dispositivo_nome"]
                                or falha["identificador_unico"]
                                or ""
                            ).strip()
                            or "terminal"
                        )
                        alertas.append(
                            {
                                "key": f"tablet_facial_rejeitado:{hoje.isoformat()}:{falha['total']}:{alvo}",
                                "dismissible": True,
                                "kind": "computed",
                                "titulo": "Reconhecimento facial com falhas",
                                "mensagem": f"{alvo}: {falha['total']} falha(s) de validação/revisão nas ultimas 24 horas.",
                                "href": "/tablet/piloto",
                                "icone": "bi-person-x",
                                "cor": "text-danger",
                            }
                        )

                if _table_exists(conn, "tablet_funcionarios") and _table_exists(
                    conn, "tablet_biometrias"
                ):
                    pendentes = conn.execute("""
                        SELECT f.funcionario_id_sistema, f.nome
                        FROM tablet_funcionarios f
                        LEFT JOIN tablet_biometrias b
                          ON b.funcionario_id_sistema = f.funcionario_id_sistema
                         AND b.status='ativo'
                        WHERE f.autorizado_piloto=1
                          AND f.status='Ativo'
                          AND b.id IS NULL
                        ORDER BY f.nome
                        LIMIT 101
                        """).fetchall()
                    if pendentes:
                        total = len(pendentes)
                        nomes = [
                            str(
                                row["nome"] or f"ID {row['funcionario_id_sistema']}"
                            ).strip()
                            for row in pendentes[:3]
                        ]
                        alertas.append(
                            {
                                "key": f"biometria_pendente:{hoje.isoformat()}:{total}",
                                "dismissible": True,
                                "kind": "computed",
                                "titulo": "Cadastro facial pendente",
                                "mensagem": (
                                    f"{total} funcionario(s) autorizado(s) sem biometria facial ativa: "
                                    + ", ".join(nomes)
                                ),
                                "href": "/tablet/piloto",
                                "icone": "bi-person-badge",
                                "cor": "text-warning",
                            }
                        )

        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "dashboard", "etapa": "alertas_tablet"})
            current_app.logger.exception("Erro ao gerar alertas operacionais do tablet")
            return alertas
        return alertas

    def _resumo_executivo_dashboard(
        alertas_ponto: Any, alertas_mobile: Any = None
    ) -> dict[str, object]:
        alertas_mobile = alertas_mobile or []
        ultimo_upload = None
        with get_conn() as conn:
            row = conn.execute("""
                SELECT usuario, data_hora
                FROM auditoria_log
                WHERE acao = 'IMPORT_PONTO'
                ORDER BY data_hora DESC
                LIMIT 1
                """).fetchone()
            if row:
                ultimo_upload = {
                    "usuario": row["usuario"],
                    "data_hora": row["data_hora"],
                }

        return {
            "alertas_abertos": len(alertas_ponto) + len(alertas_mobile),
            "pendencias_ponto": sum(
                int(item.get("total_dias") or 0) for item in alertas_ponto
            ),
            "ocorrencias_ponto": sum(
                int(item.get("total_ocorrencias") or 0) for item in alertas_ponto
            ),
            "pendencias_mobile": len(alertas_mobile),
            "ultimo_upload": ultimo_upload,
        }

    @app.route("/")
    def index():
        # Raiz configuravel por instancia (multi-tenant). O padrao continua sendo o
        # PWA do funcionario (portal). Definindo FOLHA_PONTO_ROOT_LANDING=admin
        # (ex.: empresas de demonstracao) a raiz leva ao login administrativo
        # /login. O acesso administrativo tambem permanece explicito em /login e o
        # quiosque em /tablet/ponto, que e o start_url do manifest do terminal.
        if "logged_in" not in session:
            landing = os.getenv("FOLHA_PONTO_ROOT_LANDING", "portal").strip().lower()
            if landing == "admin":
                return redirect("/login")
            return redirect("/app/funcionario/login")
        return redirect_after_login()

    @app.route("/dashboard/clima-mes")
    @login_required
    def dashboard_clima_mes():
        """Indicadores do mes: ciencia, pendencias, extras e BH a vencer."""
        if is_portal_employee():
            return redirect_to_portal()
        if not (is_admin() or session.get("role") == "admin"):
            from nucleo.auth import has_permission

            if not (
                has_permission("relatorios.view")
                or has_permission("analytics.view")
                or has_permission("fechamento.manage")
            ):
                return access_denied()
        hoje = date.today()
        mes = request.args.get("mes", type=int) or hoje.month
        ano = request.args.get("ano", type=int) or hoje.year
        from servicos.clima_mes_service import obter_clima_mes

        clima = obter_clima_mes(mes, ano)
        return render_template(
            "dashboard_clima_mes.html",
            active="dashboard",
            clima=clima,
            mes=mes,
            ano=ano,
        )

    @app.route("/api/dashboard/clima-mes", methods=["GET"])
    @login_required
    def api_dashboard_clima_mes():
        if is_portal_employee():
            return jsonify({"error": "Acesso restrito"}), 403
        from nucleo.auth import has_permission

        if not (
            is_admin()
            or has_permission("relatorios.view")
            or has_permission("analytics.view")
            or has_permission("fechamento.manage")
        ):
            return access_denied()
        hoje = date.today()
        mes = request.args.get("mes", type=int) or hoje.month
        ano = request.args.get("ano", type=int) or hoje.year
        from servicos.clima_mes_service import obter_clima_mes

        return jsonify(obter_clima_mes(mes, ano))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        # Tela inicial administrativa: somente role admin.
        if is_portal_employee():
            return redirect_to_portal()
        if not is_admin():
            return redirect_after_login()
        return render_template("dashboard.html", active="dashboard")

    @app.route("/api/dashboard")
    @login_required
    def api_dashboard():
        if is_portal_employee():
            return jsonify({"error": "Acesso restrito ao portal do funcionario"}), 403
        if not is_admin():
            return jsonify({"error": "Acesso restrito a administradores"}), 403
        try:
            mes = int(request.args.get("mes", date.today().month))
            ano = int(request.args.get("ano", date.today().year))
            if not (1 <= mes <= 12) or not (2020 <= ano <= 2035):
                mes, ano = date.today().month, date.today().year
        except ValueError:
            mes, ano = date.today().month, date.today().year

        mark_timing = _start_response_timings()
        try:
            resumo = get_resumo_mes(mes, ano)
            mark_timing("resumo")
            horas_dia = get_horas_por_dia(mes, ano)
            mark_timing("horas")
            alertas_ponto = _alertas_ponto_incompleto(mes, ano)
            mark_timing("alertas_painel")
            alertas_mobile = _alertas_batidas_externas()
            mark_timing("alertas_externos")
            executivo = _resumo_executivo_dashboard(alertas_ponto, alertas_mobile)
            mark_timing("executivo")
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "dashboard", "etapa": "painel"})
            current_app.logger.exception("Erro ao gerar dashboard")
            return jsonify({"error": "Erro interno ao gerar dashboard"}), 500

        return jsonify(
            {
                "resumo": resumo,
                "horas_dia": [
                    {"data": r["data"], "total_horas": r["total_horas"]}
                    for r in horas_dia
                ],
                "alertas_ponto_incompleto": alertas_ponto,
                "alertas_batidas_externas": alertas_mobile,
                "executivo": executivo,
                "totais": {
                    "total_horas": sum(r["total_horas"] for r in resumo),
                    "total_pagar": sum(r["valor_final"] for r in resumo),
                    "total_vales": sum(r["total_vales"] for r in resumo),
                    "ativos": len(resumo),
                },
            }
        )

    @app.route("/api/notificacoes")
    @login_required
    def api_notificacoes():
        """Retorna alertas: faltas não justificadas recentes, vales do mês"""
        mark_timing = _start_response_timings(enabled=is_admin())
        notifs: list[dict[str, Any]] = []
        hoje = date.today()
        username = session.get("username") or "anonimo"

        with get_conn() as conn:
            dismissed = {
                row["chave"]
                for row in conn.execute(
                    "SELECT chave FROM notificacao_dispensada WHERE username=?",
                    (username,),
                ).fetchall()
            }

            # Faltas não justificadas nos últimos 3 dias úteis
            for i in range(7):
                dt = hoje - timedelta(days=i)
                if dt.weekday() >= 5:  # pula fim de semana
                    continue

                query = """
                    SELECT f.nome, rp.data 
                    FROM registros_ponto rp 
                    JOIN funcionarios f ON f.id = rp.funcionario_id 
                    WHERE rp.data = ? AND rp.status_dia = 'Falta'
                """
                params: list[object] = [dt.strftime("%Y-%m-%d")]

                if get_current_role() != "admin":
                    fid = get_current_func_id()
                    if fid:
                        query += " AND rp.funcionario_id = ?"
                        params.append(fid)

                rows = conn.execute(query, params).fetchall()
                for row in rows:
                    nome = decrypt_text(row["nome"])
                    chave = f"falta:{row['data']}:{nome}"
                    if chave in dismissed:
                        continue
                    notifs.append(
                        {
                            "key": chave,
                            "dismissible": True,
                            "kind": "computed",
                            "titulo": "Falta não justificada",
                            "mensagem": f"{nome} - {dt.strftime('%d/%m/%Y')}",
                            "icone": "bi-exclamation-triangle-fill",
                            "cor": "text-danger",
                        }
                    )

            mark_timing("faltas")
            # Turnos incompletos recentes: um lado do par entrada/saida foi batido e o outro ficou vazio.
            since = hoje - timedelta(days=45)
            query = """
                SELECT
                    rp.funcionario_id, rp.data,
                    rp.entrada1, rp.saida1, rp.entrada2, rp.saida2, rp.entrada3, rp.saida3,
                    f.nome
                FROM registros_ponto rp
                JOIN funcionarios f ON f.id = rp.funcionario_id
                WHERE rp.data >= ?
                  AND rp.data < ?
                  AND COALESCE(rp.status_dia, 'Trabalho') = 'Trabalho'
            """
            params = cast(
                list[object], [since.strftime("%Y-%m-%d"), hoje.isoformat()]
            )
            if get_current_role() != "admin":
                fid = get_current_func_id()
                if fid:
                    query += " AND rp.funcionario_id = ?"
                    params.append(fid)
            query += " ORDER BY rp.data DESC, f.nome"

            rows = conn.execute(query, params).fetchall()
            for row in rows:
                nome = None
                for item in _turnos_incompletos(row):
                    chave = f"turno_incompleto:{row['funcionario_id']}:{row['data']}:{item['turno']}"
                    if chave in dismissed:
                        continue
                    if nome is None:
                        nome = decrypt_text(row["nome"])
                    dt = date.fromisoformat(row["data"])
                    notifs.append(
                        {
                            "key": chave,
                            "dismissible": True,
                            "kind": "computed",
                            "titulo": "Turno incompleto",
                            "mensagem": (
                                f"{nome} - {dt.strftime('%d/%m/%Y')} - "
                                f"{item['turno']} sem {item['campo_faltando']}"
                            ),
                            "href": (
                                f"/ponto?fid={int(row['funcionario_id'])}"
                                f"&mes={dt.month}&ano={dt.year}&data={row['data']}"
                            ),
                            "icone": "bi-clock-history",
                            "cor": "text-warning",
                        }
                    )

            mark_timing("turnos")
            # Vales do mês atual
            mes_atual = hoje.strftime("%m")
            ano_atual = str(hoje.year)
            current_func_id = get_current_func_id()
            funcionario_id = (
                int(str(current_func_id))
                if get_current_role() != "admin" and current_func_id is not None
                else None
            )
            vales_por_func: dict[int, dict[str, Any]] = {}
            for vale in get_vales(funcionario_id, int(mes_atual), int(ano_atual)):
                item = vales_por_func.setdefault(
                    vale["funcionario_id"],
                    {"nome": vale.get("func_nome", ""), "total": 0, "valor_total": 0.0},
                )
                item["total"] += 1
                item["valor_total"] += float(vale.get("valor") or 0)

            for row in vales_por_func.values():
                chave = f"vales:{ano_atual}-{mes_atual}:{row['nome']}:{row['total']}:{row['valor_total']:.2f}"
                if chave in dismissed:
                    continue
                notifs.append(
                    {
                        "key": chave,
                        "dismissible": True,
                        "kind": "computed",
                        "titulo": "Vales lançados",
                        "mensagem": f"{row['nome']}: {row['total']} vale(s) - R$ {row['valor_total']:.2f}",
                        "icone": "bi-cash-stack",
                        "cor": "text-warning",
                    }
                )

            mark_timing("vales")
            if get_current_role() == "admin":
                for alerta in (
                    _alertas_tablet_notificacoes(hoje) + _alertas_apk_publicacao()
                ):
                    chave = alerta.get("key")
                    if chave and chave not in dismissed:
                        notifs.append(alerta)

                ultimo_backup = ultimo_backup_evento(tipo="geracao", status="ok")
                backup_desatualizado = True
                if ultimo_backup and ultimo_backup.get("criado_em"):
                    try:
                        criado = datetime.fromisoformat(
                            str(ultimo_backup["criado_em"])
                        )
                        backup_desatualizado = datetime.now() - criado > timedelta(
                            days=2
                        )
                    except ValueError:
                        backup_desatualizado = True
                if backup_desatualizado:
                    chave = "backup:desatualizado"
                    if chave not in dismissed:
                        notifs.append(
                            {
                                "key": chave,
                                "dismissible": True,
                                "kind": "computed",
                                "titulo": "Backup pendente",
                                "mensagem": "Nenhum backup concluído nas últimas 48 horas.",
                                "href": "/configuracoes",
                                "icone": "bi-cloud-exclamation",
                                "cor": "text-danger",
                            }
                        )

                failed_job = conn.execute("""
                    SELECT id, job_type
                    FROM job_queue
                    WHERE status='failed' AND COALESCE(resolved_at, '')=''
                    ORDER BY finished_at DESC, id DESC
                    LIMIT 1
                    """).fetchone()
                if failed_job:
                    chave = f"job_failed:{failed_job['id']}"
                    if chave not in dismissed:
                        notifs.append(
                            {
                                "key": chave,
                                "dismissible": True,
                                "kind": "computed",
                                "titulo": "Job com falha",
                                "mensagem": f"{failed_job['job_type']} falhou. Verifique o painel operacional.",
                                "href": "/configuracoes",
                                "icone": "bi-exclamation-octagon",
                                "cor": "text-danger",
                            }
                        )

                mark_timing("avisos_operacionais")
                fechamentos = conn.execute("""
                    SELECT fm.funcionario_id, fm.mes, fm.ano, f.nome, f.assinatura_digital_ativa
                    FROM fechamentos_mensais fm
                    JOIN funcionarios f ON f.id = fm.funcionario_id
                    WHERE fm.status IN ('pago', 'transferido')
                    ORDER BY fm.atualizado_em DESC, fm.id DESC
                    LIMIT 12
                    """).fetchall()
                for fechamento in fechamentos:
                    if int(fechamento["assinatura_digital_ativa"] or 0) != 1:
                        continue
                    chave = (
                        f"assinatura_pendente:{fechamento['funcionario_id']}:"
                        f"{fechamento['mes']}:{fechamento['ano']}"
                    )
                    if chave in dismissed:
                        continue
                    assinatura = cast(
                        dict[str, object],
                        get_assinatura(
                            int(fechamento["funcionario_id"]),
                            int(fechamento["mes"]),
                            int(fechamento["ano"]),
                        ),
                    )
                    if assinatura.get("valida"):
                        continue
                    nome = decrypt_text(fechamento["nome"])
                    notifs.append(
                        {
                            "key": chave,
                            "dismissible": True,
                            "kind": "computed",
                            "titulo": "Espelho sem assinatura",
                            "mensagem": f"{nome} - {int(fechamento['mes']):02d}/{fechamento['ano']}",
                            "href": (
                                f"/relatorio/imprimir/{int(fechamento['funcionario_id'])}/"
                                f"{int(fechamento['mes'])}/{int(fechamento['ano'])}"
                            ),
                            "icone": "bi-pen",
                            "cor": "text-warning",
                        }
                    )

                mark_timing("assinaturas")
                from servicos.jornada_service import listar_saldos_jornada_lote

                for jornada in listar_saldos_jornada_lote(
                    hoje.month,
                    hoje.year,
                    limite_abs_min=20 * 60,
                ):
                    raw_funcionario_id = jornada.get("funcionario_id")
                    if raw_funcionario_id is None:
                        continue
                    fid = int(str(raw_funcionario_id))
                    chave = f"banco_horas:{fid}:{hoje.year}:{hoje.month}:{jornada.get('saldo_min')}"
                    if chave in dismissed:
                        continue
                    notifs.append(
                        {
                            "key": chave,
                            "dismissible": True,
                            "kind": "computed",
                            "titulo": "Saldo de jornada elevado",
                            "mensagem": f"{jornada['nome']}: {jornada.get('saldo_fmt')} no mês atual.",
                            "href": f"/relatorio/imprimir/{fid}/{hoje.month}/{hoje.year}",
                            "icone": "bi-hourglass-split",
                            "cor": "text-warning",
                        }
                    )

                mark_timing("saldos")
                alertas = conn.execute("""
                    SELECT id, titulo, descricao, severidade
                    FROM alertas_analytics
                    WHERE resolvido = 0
                      AND tipo_alerta = 'violacao_integridade'
                    ORDER BY data_criacao DESC
                    LIMIT 5
                    """).fetchall()
                for alerta in alertas:
                    notifs.insert(
                        0,
                        {
                            "key": f"alerta:{alerta['id']}",
                            "alert_id": alerta["id"],
                            "dismissible": True,
                            "kind": "alert",
                            "titulo": alerta["titulo"],
                            "mensagem": alerta["descricao"]
                            or "Violação de integridade detectada.",
                            "icone": "bi-shield-exclamation",
                            "cor": (
                                "text-danger"
                                if alerta["severidade"] == "critical"
                                else "text-warning"
                            ),
                        },
                    )

        mark_timing("integridade")
        return jsonify(notifs[:10])  # máximo 10 notificações

    @app.route("/api/notificacoes/dispensar", methods=["POST"])
    @login_required
    def api_notificacoes_dispensar():
        payload = cast(dict[str, Any], request.json or {})
        username = session.get("username") or "anonimo"
        kind = str(payload.get("kind") or "computed")
        chave = str(payload.get("key") or "").strip()
        titulo = str(payload.get("titulo") or "")[:120]

        if kind == "alert":
            if get_current_role() != "admin":
                return access_denied()
            alerta_id = int(payload.get("alert_id") or 0)
            if alerta_id <= 0:
                return jsonify({"error": "Alerta inválido"}), 400
            with get_conn() as conn:
                conn.execute(
                    """
                    UPDATE alertas_analytics
                    SET resolvido=1, data_resolucao=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                    (alerta_id,),
                )
                conn.commit()
            return jsonify({"ok": True})

        if not chave:
            return jsonify({"error": "Notificação inválida"}), 400

        with get_conn() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO notificacao_dispensada (username, chave, titulo)
                VALUES (?, ?, ?)
                """,
                (username, chave, titulo),
            )
            conn.commit()
        return jsonify({"ok": True})
# pyright: reportUnusedFunction=false
