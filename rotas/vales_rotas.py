import logging
import math
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import ParamSpec, Protocol, TypeVar, cast

from flask import Flask, Response, jsonify, render_template, request, session
from flask.typing import ResponseReturnValue

from modelos import funcionarios_model as _funcionarios_model
from modelos import vales_model as _vales_model
from modelos.ciencia_vales_model import enriquecer_vales_com_ciencia
from modelos.empresa_model import get_empresa
from nucleo import auth as _auth
from nucleo.api_response import api_v1_error, api_v1_ok
from servicos.jobs_service import jobs_service

logger = logging.getLogger(__name__)

P = ParamSpec("P")
R = TypeVar("R")
type ValeData = dict[str, object]
type Periodo = tuple[int, int]


class _LoginRequired(Protocol):
    def __call__(self, function: Callable[P, R]) -> Callable[P, R]: ...


class _AccessDenied(Protocol):
    def __call__(
        self,
        message: object | None = None,
        *,
        detail: object | None = None,
        error_code: str = "Acesso negado",
    ) -> ResponseReturnValue: ...


class _GetFuncionarios(Protocol):
    def __call__(
        self,
        apenas_ativos: bool = False,
        force_all: bool = False,
        *,
        system_access: bool = False,
    ) -> list[ValeData]: ...


class _GetFuncionario(Protocol):
    def __call__(
        self,
        fid: int,
        force_all: bool = False,
        *,
        system_access: bool = False,
    ) -> ValeData | None: ...


class _GetVales(Protocol):
    def __call__(
        self,
        funcionario_id: int | None = None,
        mes: int | None = None,
        ano: int | None = None,
        force_all: bool = False,
    ) -> list[ValeData]: ...


class _GetValeById(Protocol):
    def __call__(self, vid: int, force_all: bool = False) -> ValeData | None: ...


class _AddVale(Protocol):
    def __call__(
        self,
        fid: int,
        data: str,
        valor: float,
        descricao: str = "",
        mes_desconto: int | None = None,
        ano_desconto: int | None = None,
        *,
        actor: str | None = None,
    ) -> int: ...


class _UpdateVale(Protocol):
    def __call__(
        self,
        vid: int,
        data: str,
        valor: float,
        descricao: str,
        mes_desconto: int | None = None,
        ano_desconto: int | None = None,
        *,
        actor: str | None = None,
    ) -> None: ...


class _DeleteVale(Protocol):
    def __call__(
        self,
        vid: int,
        *,
        actor: str | None = None,
        reason: str | None = None,
        force: bool = False,
    ) -> bool: ...


class _JobsService(Protocol):
    def enqueue_analytics_refresh(
        self,
        created_by: str = "system",
        source: str = "manual",
        *,
        funcionario_id: int | None = None,
        mes: int | None = None,
        ano: int | None = None,
    ) -> int: ...


login_required = cast(_LoginRequired, _auth.login_required)
has_permission = cast(Callable[[str], bool], _auth.has_permission)
is_admin = cast(Callable[[], bool], _auth.is_admin)
access_denied = cast(_AccessDenied, _auth.access_denied)
get_funcionarios = cast(
    _GetFuncionarios, _funcionarios_model.get_funcionarios
)
get_funcionario = cast(
    _GetFuncionario, _funcionarios_model.get_funcionario
)
get_vales = cast(_GetVales, _vales_model.get_vales)
get_vale_by_id = cast(_GetValeById, _vales_model.get_vale_by_id)
add_vale = cast(_AddVale, _vales_model.add_vale)
update_vale = cast(_UpdateVale, _vales_model.update_vale)
delete_vale = cast(_DeleteVale, _vales_model.delete_vale)
ValeComCienciaError = _vales_model.ValeComCienciaError
typed_jobs_service = cast(_JobsService, jobs_service)


def init_vales_routes(app: Flask) -> None:
    def _can_manage_vales() -> bool:
        # Admin de role sempre gerencia vales; demais usuarios precisam da permissao dedicada.
        return is_admin() or has_permission("vales.manage")

    def _is_employee_self_access() -> bool:
        return bool(session.get("funcionario_id") and session.get("role") != "admin")

    def _optional_int(
        value: object,
        *,
        strict: bool = False,
        field: str = "valor",
    ) -> int | None:
        empty_values = (None, "", "null", "None")
        if value in empty_values or (not strict and value in ("Todos", "0")):
            return None
        try:
            return int(str(value))
        except (TypeError, ValueError):
            if strict:
                raise ValueError(f"{field} deve ser um numero inteiro.") from None
            return None

    def _list_vales(
        funcionario_id: int | None = None,
        mes: int | None = None,
        ano: int | None = None,
    ) -> list[ValeData] | None:
        if not _can_manage_vales():
            if not _is_employee_self_access():
                return None
            funcionario_id = int(str(session.get("funcionario_id")))
        items = get_vales(
            funcionario_id,
            mes,
            ano,
            force_all=_can_manage_vales(),
        )
        return cast(list[ValeData], enriquecer_vales_com_ciencia(items))

    def _vale_periodo(data: Mapping[str, object]) -> Periodo:
        data_vale = str(data.get("data") or "").strip()
        referencia = datetime.strptime(data_vale, "%Y-%m-%d")
        mes = _optional_int(data.get("mes_desconto")) or referencia.month
        ano = _optional_int(data.get("ano_desconto")) or referencia.year
        return int(mes), int(ano)

    def _refresh_analytics(
        funcionario_id: object,
        *periodos: Periodo,
    ) -> None:
        for mes, ano in set(periodos):
            try:
                typed_jobs_service.enqueue_analytics_refresh(
                    created_by=str(session.get("username") or "system"),
                    source="vale_mutation",
                    funcionario_id=int(str(funcionario_id)),
                    mes=int(mes),
                    ano=int(ano),
                )
            except Exception as exc:
                # L3: log detalhado do erro (mensagem ao usuario preservada).
                from nucleo.error_logger import log_exception
                log_exception(exc, {"origem": "vales", "etapa": "refresh_analitico"})
                logger.exception("Vale salvo, mas refresh analitico nao enfileirado")

    def _create_vale(data: Mapping[str, object]) -> int:
        fid = int(str(data.get("funcionario_id", 0)))
        value = float(str(data.get("valor", 0)))
        vale_id = add_vale(
            fid,
            str(data.get("data") or ""),
            value,
            str(data.get("descricao") or ""),
            _optional_int(data.get("mes_desconto")),
            _optional_int(data.get("ano_desconto")),
            actor=str(session.get("username") or "desconhecido"),
        )
        _refresh_analytics(fid, _vale_periodo(data))
        try:
            from servicos.system_events_service import emit_event

            emit_event(
                "vale_lancado",
                titulo=f"Vale lancado R$ {value:.2f}",
                payload={
                    "funcionario_id": fid,
                    "valor": data.get("valor"),
                    "data": data.get("data"),
                    "mes_desconto": data.get("mes_desconto"),
                    "ano_desconto": data.get("ano_desconto"),
                    "descricao": data.get("descricao"),
                },
                usuario=str(session.get("username") or ""),
                funcionario_id=fid,
                origem="admin",
            )
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "vales", "etapa": "auditoria"})
            pass
        return vale_id

    def _update_existing_vale(
        vid: int,
        vale: Mapping[str, object],
        data: Mapping[str, object],
    ) -> None:
        update_vale(
            vid,
            str(data.get("data", vale["data"])),
            float(str(data.get("valor", vale["valor"]))),
            str(data.get("descricao", vale["descricao"] or "")),
            _optional_int(data.get("mes_desconto")),
            _optional_int(data.get("ano_desconto")),
            actor=str(session.get("username") or "desconhecido"),
        )
        anterior = _vale_periodo(vale)
        atualizado: ValeData = dict(vale)
        atualizado.update(data)
        _refresh_analytics(
            vale.get("funcionario_id"),
            anterior,
            _vale_periodo(atualizado),
        )

    def _delete_existing_vale(
        vid: int,
        vale: Mapping[str, object],
        *,
        force: bool = False,
    ) -> None:
        delete_vale(
            vid,
            actor=str(session.get("username") or "desconhecido"),
            force=force,
        )
        _refresh_analytics(
            vale.get("funcionario_id"),
            _vale_periodo(vale),
        )

    def _force_requested(payload: Mapping[str, object] | None = None) -> bool:
        raw: object = request.args.get("force")
        if raw is None and payload is not None:
            raw = payload.get("force")
        return str(raw).strip().lower() in {"1", "true", "yes", "on", "sim"}

    def _validate_v1_payload(
        data: object,
        current: Mapping[str, object] | None = None,
        *,
        partial: bool = False,
    ) -> ValeData:
        if not isinstance(data, dict):
            raise ValueError("Envie um objeto JSON valido.")
        payload = cast(dict[str, object], data)

        allowed = {
            "funcionario_id",
            "data",
            "valor",
            "descricao",
            "mes_desconto",
            "ano_desconto",
        }
        unknown = sorted(set(payload) - allowed)
        if unknown:
            raise ValueError(f"Campos desconhecidos: {', '.join(unknown)}.")
        if partial and not payload:
            raise ValueError("Informe ao menos um campo para alterar.")
        if current and not partial:
            required_update = {
                "data",
                "valor",
                "descricao",
                "mes_desconto",
                "ano_desconto",
            }
            missing = sorted(required_update - set(payload))
            if missing:
                raise ValueError(
                    f"PUT exige todos os campos editaveis: {', '.join(missing)}."
                )
        if (
            current
            and "funcionario_id" in payload
            and int(str(payload["funcionario_id"])) != int(str(current["funcionario_id"]))
        ):
            raise ValueError("funcionario_id nao pode ser alterado.")

        base: ValeData = dict(current or {})
        base.update(payload)
        if not current:
            missing = [
                field
                for field in ("funcionario_id", "data", "valor")
                if base.get(field) in (None, "")
            ]
            if missing:
                raise ValueError(f"Campos obrigatorios: {', '.join(missing)}.")

        try:
            fid = int(str(base.get("funcionario_id", 0)))
        except (TypeError, ValueError) as exc:
            raise ValueError("funcionario_id deve ser um numero inteiro.") from exc
        if fid <= 0 or not get_funcionario(fid, force_all=True):
            raise ValueError("Funcionario nao encontrado.")

        date_value = str(base.get("data") or "")
        try:
            datetime.strptime(date_value, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("data deve usar o formato AAAA-MM-DD.") from exc

        try:
            value = float(str(base.get("valor") or "0"))
        except (TypeError, ValueError) as exc:
            raise ValueError("valor deve ser numerico.") from exc
        if not math.isfinite(value) or value <= 0:
            raise ValueError("valor deve ser maior que zero.")

        description = str(base.get("descricao") or "").strip()
        if len(description) > 1000:
            raise ValueError("descricao deve ter no maximo 1000 caracteres.")

        month = _optional_int(
            base.get("mes_desconto"), strict=True, field="mes_desconto"
        )
        year = _optional_int(
            base.get("ano_desconto"), strict=True, field="ano_desconto"
        )
        if (month is None) != (year is None):
            raise ValueError("mes_desconto e ano_desconto devem ser informados juntos.")
        if month is not None and not 1 <= month <= 12:
            raise ValueError("mes_desconto deve estar entre 1 e 12.")
        if year is not None and not 2020 <= year <= 2100:
            raise ValueError("ano_desconto deve estar entre 2020 e 2100.")

        return {
            "funcionario_id": fid,
            "data": date_value,
            "valor": value,
            "descricao": description,
            "mes_desconto": month,
            "ano_desconto": year,
        }

    def _v1_domain_error(exc: Exception) -> Response:
        message = str(exc)
        lowered = message.lower()
        if isinstance(exc, ValeComCienciaError):
            status = 409
            code = "vale_com_ciencia"
        elif "esta fechado" in lowered:
            status = 409
            code = "periodo_fechado"
        else:
            status = 400
            code = "payload_invalido"
        return api_v1_error(code, message, status=status)

    def _request_json() -> object:
        return cast(object, request.get_json(silent=True))

    def _legacy_json_payload() -> ValeData:
        payload = _request_json()
        if not isinstance(payload, dict):
            return {}
        return cast(ValeData, payload)

    @app.route("/vales")
    @login_required
    def vales() -> ResponseReturnValue:
        if _can_manage_vales():
            # Lancamentos e filtros de funcionario: apenas ativos
            funcs = get_funcionarios(apenas_ativos=True, force_all=True)
        elif not _is_employee_self_access():
            return access_denied()
        else:
            fid = session.get("funcionario_id")
            func = get_funcionario(int(str(fid))) if fid else None
            funcs = [func] if func else []
            funcs = [f for f in funcs if f and f.get("status", "Ativo") == "Ativo"]
        return render_template("vales.html", active="vales", funcionarios=funcs)

    @app.route("/api/vales", methods=["GET", "POST", "DELETE"])
    @login_required
    def api_vales() -> ResponseReturnValue:
        if request.method == "GET":
            items = _list_vales(
                _optional_int(request.args.get("funcionario_id")),
                _optional_int(request.args.get("mes")),
                _optional_int(request.args.get("ano")),
            )
            return access_denied() if items is None else jsonify(items)

        d = _legacy_json_payload()
        if request.method == "POST":
            if not _can_manage_vales():
                return access_denied()
            _create_vale(d)
            return jsonify({"ok": True})
        elif request.method == "DELETE":
            if not _can_manage_vales():
                return access_denied()
            vid = int(str(d.get("id", 0)))
            vale = get_vale_by_id(vid, force_all=True)
            if not vale:
                return access_denied()
            try:
                _delete_existing_vale(
                    vid, vale, force=_force_requested(d)
                )
            except ValeComCienciaError as exc:
                return (
                    jsonify(
                        {
                            "ok": False,
                            "error": "vale_com_ciencia",
                            "message": str(exc),
                        }
                    ),
                    409,
                )
            return jsonify({"ok": True})
        return jsonify({"ok": False, "error": "metodo_nao_permitido"}), 405

    @app.route("/api/vales/<int:vid>", methods=["PUT"])
    @login_required
    def api_vales_put(vid: int) -> ResponseReturnValue:
        if not _can_manage_vales():
            return access_denied()
        vale = get_vale_by_id(vid, force_all=True)
        if not vale:
            return jsonify({"error": "Vale não encontrado"}), 404
        d = _legacy_json_payload()
        _update_existing_vale(vid, vale, d)
        return jsonify({"ok": True})

    @app.route("/api/v1/vales", methods=["GET"])
    @login_required
    def api_v1_vales_list() -> ResponseReturnValue:
        """Lista vales no contrato versionado v1.
        ---
        tags: [Vales v1]
        security:
          - CookieSession: []
          - BearerAuth: []
        parameters:
          - {name: funcionario_id, in: query, type: integer, required: false}
          - {name: mes, in: query, type: integer, minimum: 1, maximum: 12}
          - {name: ano, in: query, type: integer}
        responses:
          200: {description: Lista paginavel de vales no envelope v1}
          400: {description: Filtros invalidos}
          401: {description: Nao autenticado}
          403: {description: Sem permissao}
        """
        try:
            employee_id = _optional_int(
                request.args.get("funcionario_id"),
                strict=True,
                field="funcionario_id",
            )
            month = _optional_int(request.args.get("mes"), strict=True, field="mes")
            year = _optional_int(request.args.get("ano"), strict=True, field="ano")
            if (month is None) != (year is None):
                raise ValueError("mes e ano devem ser informados juntos.")
            if month is not None and not 1 <= month <= 12:
                raise ValueError("mes deve estar entre 1 e 12.")
            effective_employee_id = employee_id
            if not _can_manage_vales() and _is_employee_self_access():
                effective_employee_id = int(str(session.get("funcionario_id")))
            items = _list_vales(effective_employee_id, month, year)
            if items is None:
                return access_denied()
            total = round(
                sum(float(str(item.get("valor") or 0)) for item in items),
                2,
            )
            return api_v1_ok(
                items,
                meta={
                    "count": len(items),
                    "total": total,
                    "filters": {
                        "funcionario_id": effective_employee_id,
                        "mes": month,
                        "ano": year,
                    },
                },
            )
        except ValueError as exc:
            return _v1_domain_error(exc)

    @app.route("/api/v1/vales", methods=["POST"])
    @login_required
    def api_v1_vales_create() -> ResponseReturnValue:
        """Cria um vale no contrato versionado v1.
        ---
        tags: [Vales v1]
        security:
          - CookieSession: []
          - BearerAuth: []
        parameters:
          - name: body
            in: body
            required: true
            schema:
              type: object
              required: [funcionario_id, data, valor]
              properties:
                funcionario_id: {type: integer}
                data: {type: string, format: date}
                valor: {type: number, minimum: 0.01}
                descricao: {type: string, maxLength: 1000}
                mes_desconto: {type: integer, minimum: 1, maximum: 12}
                ano_desconto: {type: integer}
        responses:
          201: {description: Vale criado}
          400: {description: Payload invalido}
          401: {description: Nao autenticado}
          403: {description: Sem permissao de gestao}
          409: {description: Periodo fechado}
        """
        if not _can_manage_vales():
            return access_denied()
        try:
            payload = _validate_v1_payload(_request_json())
            vale_id = _create_vale(payload)
            created = get_vale_by_id(vale_id, force_all=True)
            response = api_v1_ok(
                created,
                message="Vale criado com sucesso.",
                status=201,
            )
            response.headers["Location"] = f"/api/v1/vales/{vale_id}"
            return response
        except (TypeError, ValueError) as exc:
            return _v1_domain_error(exc)

    @app.route("/api/v1/vales/<int:vid>", methods=["GET"])
    @login_required
    def api_v1_vales_get(vid: int) -> ResponseReturnValue:
        """Retorna um vale respeitando isolamento por funcionario.
        ---
        tags: [Vales v1]
        security:
          - CookieSession: []
          - BearerAuth: []
        parameters:
          - {name: vid, in: path, type: integer, required: true}
        responses:
          200: {description: Vale encontrado}
          401: {description: Nao autenticado}
          404: {description: Vale inexistente ou fora do escopo do usuario}
        """
        vale = get_vale_by_id(vid, force_all=_can_manage_vales())
        if not vale:
            return api_v1_error(
                "vale_nao_encontrado", "Vale nao encontrado.", status=404
            )
        return api_v1_ok(vale)

    @app.route("/api/v1/vales/<int:vid>", methods=["PUT", "PATCH"])
    @login_required
    def api_v1_vales_update(vid: int) -> ResponseReturnValue:
        """Substitui ou altera parcialmente um vale.
        ---
        tags: [Vales v1]
        security:
          - CookieSession: []
          - BearerAuth: []
        parameters:
          - {name: vid, in: path, type: integer, required: true}
          - {name: body, in: body, required: true, schema: {type: object}}
        responses:
          200: {description: Vale atualizado}
          400: {description: Payload invalido}
          403: {description: Sem permissao de gestao}
          404: {description: Vale nao encontrado}
          409: {description: Periodo fechado}
        """
        if not _can_manage_vales():
            return access_denied()
        vale = get_vale_by_id(vid, force_all=True)
        if not vale:
            return api_v1_error(
                "vale_nao_encontrado", "Vale nao encontrado.", status=404
            )
        try:
            payload = _validate_v1_payload(
                _request_json(),
                current=vale,
                partial=request.method == "PATCH",
            )
            _update_existing_vale(vid, vale, payload)
            updated = get_vale_by_id(vid, force_all=True)
            return api_v1_ok(updated, message="Vale atualizado com sucesso.")
        except (TypeError, ValueError) as exc:
            return _v1_domain_error(exc)

    @app.route("/api/v1/vales/<int:vid>", methods=["DELETE"])
    @login_required
    def api_v1_vales_delete(vid: int) -> ResponseReturnValue:
        """Exclui um vale pelo endpoint REST do recurso.
        ---
        tags: [Vales v1]
        security:
          - CookieSession: []
          - BearerAuth: []
        parameters:
          - {name: vid, in: path, type: integer, required: true}
        responses:
          200: {description: Vale excluido}
          403: {description: Sem permissao de gestao}
          404: {description: Vale nao encontrado}
          409: {description: Periodo fechado}
        """
        if not _can_manage_vales():
            return access_denied()
        vale = get_vale_by_id(vid, force_all=True)
        if not vale:
            return api_v1_error(
                "vale_nao_encontrado", "Vale nao encontrado.", status=404
            )
        body = _request_json()
        try:
            _delete_existing_vale(
                vid,
                vale,
                force=_force_requested(
                    body if isinstance(body, dict) else None
                ),
            )
            return api_v1_ok(
                {"id": vid},
                message="Vale excluido com sucesso.",
            )
        except ValueError as exc:
            return _v1_domain_error(exc)

    @app.route("/recibo/vale/<int:vid>")
    @login_required
    def recibo_vale(vid: int) -> ResponseReturnValue:
        vale = get_vale_by_id(vid, force_all=_can_manage_vales())
        if not vale:
            return "Recibo não encontrado.", 404

        # Autorização já aplicada por get_vale_by_id via escopo
        # (self-service/escopo de setor). O recibo só existe para quem já
        # tem acesso ao vale.

        v = float(str(vale["valor"]))

        dd: int | str
        dm: str
        da: int | str
        try:
            dt = datetime.strptime(str(vale["data"]), "%Y-%m-%d")
            dd = dt.day
            dm = [
                "janeiro",
                "fevereiro",
                "março",
                "abril",
                "maio",
                "junho",
                "julho",
                "agosto",
                "setembro",
                "outubro",
                "novembro",
                "dezembro",
            ][dt.month - 1]
            da = dt.year
        except Exception as exc:
            # L3: log detalhado do erro (mensagem ao usuario preservada).
            from nucleo.error_logger import log_exception
            log_exception(exc, {"origem": "vales", "etapa": "parse_data"})
            dd, dm, da = "", "", ""

        return render_template(
            "recibo_vale.html",
            vale=vale,
            empresa=get_empresa(),
            func_cpf=vale.get("func_cnpj") or vale.get("func_cpf", ""),
            valor_extenso=f"R$ {v:.2f}",
            data_dia=dd,
            data_mes=dm,
            data_ano=da,
        )

    # As funcoes sao consumidas pelo registro de rotas do Flask nos decorators.
    _ = (
        vales,
        api_vales,
        api_vales_put,
        api_v1_vales_list,
        api_v1_vales_create,
        api_v1_vales_get,
        api_v1_vales_update,
        api_v1_vales_delete,
        recibo_vale,
    )
