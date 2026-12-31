"""Dados da empresa, logotipo, feriados e buscas de CNPJ e CEP."""

import os
import time
from datetime import datetime
from typing import Any, cast

from flask import jsonify, render_template, request
from werkzeug.utils import secure_filename

from modelos.empresa_model import get_empresa, save_empresa
from modelos.feriados_model import add_feriado, delete_feriado, get_feriados
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import access_denied, login_required
from nucleo.utils import rows_to_list
from rotas.auth_rotas import get_limiter
from rotas.config.comum import _allowed_logo, _can_manage_config, _sniff_logo_mimetype, logger
from servicos.analytics_service import AnalyticsService
from servicos.busca_cadastral_service import BuscaCadastralError, buscar_cep, buscar_cnpj
from servicos.jobs_service import jobs_service


def registrar_empresa(app: Any) -> None:
    """Dados da empresa, logotipo, feriados e buscas de CNPJ e CEP."""

    analytics_service = AnalyticsService()

    def _sincronizar_feriado(data: Any):
        referencia = datetime.strptime(str(data), "%Y-%m-%d")
        try:
            analytics_service.sincronizar_periodo(
                referencia.month,
                referencia.year,
            )
        except Exception:
            logger.exception(
                "Falha ao sincronizar analytics apos alteracao de feriado %s; "
                "agendando reparo completo.",
                data,
            )
            try:
                jobs_service.enqueue_analytics_refresh(
                    created_by="configuracoes",
                    source=f"feriado:{data}",
                )
            except Exception:
                logger.exception(
                    "Falha ao agendar reparo de analytics para o feriado %s.",
                    data,
                )

    @app.route("/configuracoes")
    @login_required
    def configuracoes():
        if not _can_manage_config():
            return access_denied()
        return render_template("configuracoes.html", active="configuracoes")

    @app.route("/api/empresa", methods=["GET", "POST"])
    @app.route("/api/v1/configuracao/empresa", methods=["GET", "POST", "PUT"])
    @login_required
    def api_empresa():
        if request.method == "GET":
            data = get_empresa()
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(data)
            return jsonify(data)
        if not _can_manage_config():
            return access_denied()
        content_type = request.content_type or ""
        d = cast(
            dict[str, Any],
            request.form.to_dict()
            if content_type.startswith("multipart/form-data")
            else (request.json or {})
        )
        emp = get_empresa()
        logo_path = emp.get("logo_path", "")

        if content_type.startswith("multipart/form-data"):
            if d.get("remover_logo") == "1":
                logo_path = ""
            elif "logo" in request.files and request.files["logo"].filename:
                upload = request.files["logo"]
                if not _allowed_logo(upload.filename):
                    if request.path.startswith("/api/v1/"):
                        return api_v1_error(
                            "logo_invalida",
                            "Tipo de arquivo não permitido. Use PNG, JPG, GIF ou WEBP.",
                            status=400,
                        )
                    return (
                        jsonify(
                            {
                                "error": "Tipo de arquivo não permitido. Use PNG, JPG, GIF ou WEBP."
                            }
                        ),
                        400,
                    )
                detected_mimetype = _sniff_logo_mimetype(upload)
                expected_mimetype = {
                    "png": "image/png",
                    "jpg": "image/jpeg",
                    "jpeg": "image/jpeg",
                    "gif": "image/gif",
                    "webp": "image/webp",
                }.get(str(upload.filename or "").rsplit(".", 1)[-1].lower())
                if not detected_mimetype or detected_mimetype != expected_mimetype:
                    message = "Conteúdo do logo não corresponde ao tipo declarado."
                    if request.path.startswith("/api/v1/"):
                        return api_v1_error("logo_invalida", message, status=400)
                    return jsonify({"error": message}), 400
                fn = f"{int(time.time())}_{secure_filename(upload.filename or '')}"
                branding_dir = os.getenv("FOLHA_PONTO_BRANDING_DIR", "").strip()
                if branding_dir:
                    os.makedirs(branding_dir, exist_ok=True)
                    upload.save(os.path.join(branding_dir, fn))
                    logo_path = f"/tenant-logo/{fn}"
                else:
                    os.makedirs(
                        os.path.join(app.root_path, "static", "logo"), exist_ok=True
                    )
                    upload.save(os.path.join(app.root_path, "static", "logo", fn))
                    logo_path = f"/static/logo/{fn}"

        save_empresa(
            d.get("nome", emp.get("nome")),
            d.get("cnpj", emp.get("cnpj")),
            d.get("endereco", emp.get("endereco")),
            d.get("cidade", emp.get("cidade")),
            d.get("estado", emp.get("estado")),
            d.get("cep", emp.get("cep")),
            d.get("telefone", emp.get("telefone")),
            d.get("email", emp.get("email")),
            logo_path,
            str(d.get("cor_cabecalho", emp.get("cor_cabecalho")) or "#1A252F"),
            int(str(d.get("tamanho_fonte", emp.get("tamanho_fonte")) or 11)),
            str(
                d.get("cor_texto_cabecalho", emp.get("cor_texto_cabecalho"))
                or "#FFFFFF"
            ),
            int(
                str(d.get(
                    "tamanho_fonte_cabecalho",
                    emp.get("tamanho_fonte_cabecalho"),
                ) or 20)
            ),
            str(
                d.get("cor_fundo_paineis", emp.get("cor_fundo_paineis"))
                or "#F8F9FA"
            ),
            str(
                d.get("cor_texto_paineis", emp.get("cor_texto_paineis"))
                or "#1A252F"
            ),
            str(
                d.get("cor_borda_paineis", emp.get("cor_borda_paineis"))
                or "#2C3E50"
            ),
            int(str(d.get("tamanho_fonte_paineis", emp.get("tamanho_fonte_paineis")) or 11)),
            str(
                d.get("cor_texto_assinaturas", emp.get("cor_texto_assinaturas"))
                or "#333333"
            ),
            str(
                d.get("cor_linha_assinaturas", emp.get("cor_linha_assinaturas"))
                or "#333333"
            ),
            int(
                str(d.get("tamanho_fonte_assinaturas", emp.get("tamanho_fonte_assinaturas")) or 11)
            ),
            int(
                str(d.get(
                    "tamanho_fonte_sub_cabecalho",
                    emp.get("tamanho_fonte_sub_cabecalho"),
                ) or 11)
            ),
            str(
                d.get(
                    "cor_texto_sub_cabecalho",
                    emp.get("cor_texto_sub_cabecalho"),
                )
                or "#FFFFFF"
            ),
            str(
                d.get("cor_texto_periodo", emp.get("cor_texto_periodo"))
                or "#F39C12"
            ),
            str(d.get("dominio", emp.get("dominio")) or ""),
        )
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(get_empresa(), message="Empresa atualizada.")
        return jsonify({"ok": True})

    @app.route("/api/feriados/<int:ano>", methods=["GET"])
    @login_required
    def api_feriados_get(ano: Any):
        return jsonify(rows_to_list(get_feriados(ano)))

    @app.route("/api/feriados", methods=["POST", "DELETE"])
    @login_required
    def api_feriados_post_del():
        if not _can_manage_config():
            return access_denied()
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        data = str(payload.get("data") or "").strip()
        if not data:
            return jsonify({"error": "Data do feriado é obrigatória."}), 400
        if request.method == "POST":
            descricao = str(payload.get("descricao") or "").strip()
            if not descricao:
                return jsonify({"error": "Descrição do feriado é obrigatória."}), 400
            add_feriado(data, descricao)
        else:
            delete_feriado(data)
        _sincronizar_feriado(data)
        return jsonify({"ok": True})

    @app.route("/api/v1/configuracao/feriados/<int:ano>", methods=["GET"])
    @login_required
    def api_v1_feriados_get(ano: Any):
        if not _can_manage_config():
            return access_denied()
        items = rows_to_list(get_feriados(ano))
        return api_v1_ok(items, meta={"count": len(items), "ano": ano})

    @app.route("/api/v1/configuracao/feriados", methods=["POST"])
    @login_required
    def api_v1_feriados_post():
        if not _can_manage_config():
            return access_denied()
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        data = str(payload.get("data") or "").strip()
        descricao = str(payload.get("descricao") or "").strip()
        if not data or not descricao:
            return api_v1_error(
                "feriado_invalido", "Data e descrição são obrigatórias.", status=400
            )
        add_feriado(data, descricao)
        _sincronizar_feriado(data)
        response = api_v1_ok(
            {"data": data, "descricao": descricao},
            status=201,
            message="Feriado cadastrado.",
        )
        response.headers["Location"] = f"/api/v1/configuracao/feriados/{data}"
        return response

    @app.route("/api/v1/configuracao/feriados/<string:data>", methods=["DELETE"])
    @login_required
    def api_v1_feriados_delete(data: Any):
        if not _can_manage_config():
            return access_denied()
        delete_feriado(data)
        _sincronizar_feriado(data)
        return api_v1_ok({"data": data}, message="Feriado excluído.")

    @app.route("/api/v1/configuracao/feriados-importar", methods=["POST"])
    @login_required
    def api_v1_feriados_importar():
        if not _can_manage_config():
            return access_denied()
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            ano = int(payload.get("ano") or 0)
        except (TypeError, ValueError):
            ano = 0
        if ano < 2000 or ano > 2100:
            return api_v1_error(
                "ano_invalido", "Ano invalido (2000-2100).", status=400
            )
        try:
            import json as _json
            import urllib.request as _urllib
            url = f"https://brasilapi.com.br/api/feriados/v1/{ano}"
            req = _urllib.Request(url, headers={"User-Agent": "DG-Folha-Ponto/1.0"})
            with _urllib.urlopen(req, timeout=15) as resp:
                dados = _json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            return api_v1_error(
                "falha_importacao",
                f"Nao foi possivel obter feriados online: {exc}",
                status=502,
            )
        if not isinstance(dados, list):
            return api_v1_error(
                "resposta_invalida", "Resposta da API invalida.", status=502
            )
        importados = 0
        for item in dados:
            if not isinstance(item, dict):
                continue
            data = str(item.get("date") or "").strip()
            descricao = str(item.get("name") or "").strip()
            if not data or not descricao:
                continue
            try:
                add_feriado(data, descricao)
                _sincronizar_feriado(data)
                importados += 1
            except Exception:
                continue
        return api_v1_ok(
            {"ano": ano, "importados": importados, "total": len(dados)},
            message=f"{importados} feriado(s) importado(s).",
        )

    busca_limite = get_limiter().limit(os.getenv("FOLHA_PONTO_BUSCA_CADASTRAL_RATE", "20 per minute"))

    def _busca_cadastral(buscar: Any, campo: str):
        if not _can_manage_config():
            return access_denied()
        if not app.config.get("ENABLE_ONLINE_FEATURES", True):
            return api_v1_error(
                "online_desativado",
                "Busca online desativada (modo local/offline). Preencha os dados manualmente.",
                status=503,
            )
        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        try:
            return api_v1_ok(buscar(payload.get(campo)))
        except BuscaCadastralError as exc:
            return api_v1_error(exc.code, exc.message, status=exc.status)
        except Exception as exc:
            # Erro inesperado (rede, parsing, tipo): nunca vaza o detalhe ao usuário.
            logger.warning("Falha inesperada na busca cadastral: %s", type(exc).__name__)
            return api_v1_error(
                "servico_indisponivel",
                "Não foi possível concluir a busca agora. Tente novamente ou preencha manualmente.",
                status=502,
            )

    # POST com JSON: o CNPJ/CEP não fica na URL nem nos logs de acesso.
    @app.route("/api/v1/configuracao/busca-cnpj", methods=["POST"])
    @login_required
    @busca_limite
    def api_v1_busca_cnpj():
        return _busca_cadastral(buscar_cnpj, "cnpj")

    @app.route("/api/v1/configuracao/busca-cep", methods=["POST"])
    @login_required
    @busca_limite
    def api_v1_busca_cep():
        return _busca_cadastral(buscar_cep, "cep")
