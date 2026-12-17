import configparser as _cp
import contextlib
import logging
import os
import platform
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, TypedDict, cast

from flask import (
    jsonify,
    render_template,
    request,
    send_file,
    session,
)
from werkzeug.utils import secure_filename

from modelos.backup_model import listar_backup_eventos, registrar_backup_evento
from modelos.empresa_model import get_empresa, save_empresa
from modelos.feriados_model import add_feriado, delete_feriado, get_feriados
from nucleo import paths
from nucleo.api_response import api_v1_error, api_v1_ok
from nucleo.auth import access_denied, has_permission, login_required
from nucleo.database import (
    get_current_backup_dir,
    get_current_db_path,
    validate_managed_path,
)
from nucleo.utils import rows_to_list
from rotas.auth_rotas import get_limiter
from scripts.full_backup_package import create as full_backup_create
from scripts.full_backup_package import discard_pending_restore as full_backup_discard_pending
from scripts.full_backup_package import pending_restore_info as full_backup_pending_info
from scripts.full_backup_package import stage_restore as full_backup_stage_restore
from servicos.analytics_service import AnalyticsService
from servicos.backup_service import list_backups, register_external_backup, restore_db
from servicos.busca_cadastral_service import BuscaCadastralError, buscar_cep, buscar_cnpj
from servicos.jobs_service import jobs_service
from servicos.ponto_import_service import (
    expected_schedule_config,
    save_expected_schedule_config,
)
from servicos.telemetry_service import telemetry_service

logger = logging.getLogger(__name__)

ALLOWED_LOGO_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}
MAX_LOGO_BYTES = 2 * 1024 * 1024
BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = paths.config_file()
WINDOWS_SCRIPTS_DIR = BASE_DIR / "scripts" / "windows"
TRAY_TASK_NAME = "FolhaPontoTray"
TASKBAR_SHORTCUT = "Folha Ponto - Painel dos Servidores.lnk"


class JobsResponse(TypedDict):
    stats: dict[str, object]
    items: list[dict[str, Any]]


def _tray_startup_task_enabled():
    if platform.system() != "Windows":
        return False
    result = subprocess.run(
        ["schtasks.exe", "/Query", "/TN", TRAY_TASK_NAME, "/XML"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and "<Enabled>true</Enabled>" in result.stdout


def _allowed_logo(filename: Any):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_LOGO_EXTENSIONS
    )


def _startup_dir():
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return None
    return (
        Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    )


def _taskbar_dir():
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return None
    return (
        Path(appdata)
        / "Microsoft"
        / "Internet Explorer"
        / "Quick Launch"
        / "User Pinned"
        / "TaskBar"
    )


def _desktop_dir():
    userprofile = os.environ.get("USERPROFILE", "")
    if not userprofile:
        return None
    return Path(userprofile) / "Desktop"


def _config_value(section: Any, option: Any, fallback: Any=""):
    cfg = _cp.ConfigParser()
    cfg.read(CONFIG_PATH, encoding="utf-8")
    return cfg.get(section, option, fallback=fallback).strip()


def _write_config_values(updates: Any):
    cfg = _cp.ConfigParser()
    cfg.read(CONFIG_PATH, encoding="utf-8")
    for section, values in updates.items():
        if section not in cfg:
            cfg[section] = {}
        for key, value in values.items():
            cfg[section][key] = str(value or "").strip()
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        cfg.write(f)


def _runtime_paths_payload() -> dict[str, object]:
    startup = _startup_dir()
    taskbar = _taskbar_dir()
    desktop = _desktop_dir()
    configured_db = _config_value("database", "path")
    configured_backup = _config_value("backup", "path")
    current_db_path = get_current_db_path()
    current_backup_dir = get_current_backup_dir()
    db_path = (
        Path(current_db_path).resolve()
        if current_db_path != ":memory:"
        else Path(":memory:")
    )
    backup_dir = Path(current_backup_dir).resolve()
    return {
        "base_dir": str(BASE_DIR),
        "config_path": str(CONFIG_PATH),
        "database": {
            "active_path": str(db_path),
            "configured_path": configured_db,
            "env_path": os.environ.get("FOLHA_PONTO_DB", ""),
            "exists": db_path.exists() if str(db_path) != ":memory:" else True,
            "restart_required_to_apply": bool(
                configured_db and Path(configured_db).resolve() != db_path
            ),
        },
        "backup": {
            "active_path": str(backup_dir),
            "configured_path": configured_backup,
            "env_path": os.environ.get("FOLHA_PONTO_BACKUP_DIR", ""),
            "exists": backup_dir.exists(),
            "restart_required_to_apply": bool(
                configured_backup and Path(configured_backup).resolve() != backup_dir
            ),
        },
        "shortcuts": {
            "platform": platform.system(),
            "startup_dir": str(startup) if startup else "",
            "startup_installed": _tray_startup_task_enabled(),
            "taskbar_dir": str(taskbar) if taskbar else "",
            "taskbar_shortcut_exists": bool(
                taskbar and (taskbar / TASKBAR_SHORTCUT).exists()
            ),
            "desktop_dir": str(desktop) if desktop else "",
            "desktop_shortcut_exists": bool(
                desktop and (desktop / TASKBAR_SHORTCUT).exists()
            ),
        },
        "scripts": {
            "install_startup": f"schtasks /Change /TN {TRAY_TASK_NAME} /ENABLE",
            "remove_startup": f"schtasks /Change /TN {TRAY_TASK_NAME} /DISABLE",
            "install_shortcuts": str(
                WINDOWS_SCRIPTS_DIR / "instalar_atalhos_usuario.ps1"
            ),
        },
    }


def _sniff_logo_mimetype(upload: Any) -> str | None:
    """Confere o tipo real do logo sem confiar na extensão declarada."""
    stream = getattr(upload, "stream", None)
    if stream is None:
        return None
    try:
        sample = stream.read(MAX_LOGO_BYTES + 1)
        stream.seek(0)
    except (OSError, ValueError):
        return None
    if len(sample) > MAX_LOGO_BYTES:
        return None
    if sample.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if sample.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if sample.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if sample.startswith(b"RIFF") and sample[8:12] == b"WEBP":
        return "image/webp"
    return None


def _run_windows_script(args: Any) -> tuple[dict[str, object], int]:
    if platform.system() != "Windows":
        return {"ok": False, "error": "Ação disponível apenas no Windows."}, 400
    result = subprocess.run(
        args,
        cwd=str(BASE_DIR),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return {
        "ok": result.returncode == 0,
        "returncode": result.returncode,
        "stdout": result.stdout[-4000:],
        "stderr": result.stderr[-4000:],
        "paths": _runtime_paths_payload(),
    }, (200 if result.returncode == 0 else 500)


RESTORE_UPLOAD_DIRNAME = "restore_upload"
# O limite global de 16 MB do Flask impediria enviar um full backup real.
# Somente estas duas rotas de upload aceitam arquivos grandes.
RESTORE_UPLOAD_MAX_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB
DB_BACKUP_SUFFIXES = (".db", ".db.enc")
FULL_BACKUP_SUFFIXES = (".tar.gz.aesgcm", ".aesgcm")


def _restore_upload_dir() -> Path:
    directory = BASE_DIR / "runtime" / RESTORE_UPLOAD_DIRNAME
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _full_backup_dir() -> Path:
    """Pacotes completos ficam junto dos demais dados, em dados/full_backups.

    Antes ficavam em runtime/full_backups; a migracao dos arquivos existentes
    e' feita na primeira chamada para nao perder pacotes ja gerados.
    """
    directory = paths.data_path("full_backups")
    directory.mkdir(parents=True, exist_ok=True)
    legacy = BASE_DIR / "runtime" / "full_backups"
    if legacy.is_dir() and legacy.resolve() != directory.resolve():
        for item in legacy.glob("backup_sistema_*.tar.gz.aesgcm"):
            destino = directory / item.name
            if not destino.exists():
                with contextlib.suppress(OSError):
                    shutil.move(str(item), str(destino))
    return directory


def _resolve_uploaded_backup(filename: Any) -> Path | None:
    """Resolve um arquivo previamente enviado para restauracao (sem traversal)."""
    raw = str(filename or "").strip()
    if not raw or "/" in raw or "\\" in raw or raw != Path(raw).name:
        return None
    root = _restore_upload_dir().resolve()
    candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _store_restore_file(source: Any, allowed_suffixes: tuple[str, ...]) -> Path:
    """Copia o backup escolhido (upload ou caminho do servidor) para staging.

    O arquivo original nunca e' modificado e nao entra na retencao automatica.
    """
    if hasattr(source, "save"):  # arquivo enviado pelo navegador
        original = secure_filename(source.filename or "")
        if not original:
            raise ValueError("Selecione um arquivo de backup.")
        if not original.lower().endswith(allowed_suffixes):
            raise ValueError(
                "Formato nao aceito. Envie " + " ou ".join(allowed_suffixes) + "."
            )
        name = original
        writer = source.save
    else:  # caminho ja existente no servidor
        raw = str(source or "").strip().strip('"')
        if not raw:
            raise ValueError("Informe o caminho do backup no servidor.")
        # SA-04/SA-08: so caminhos dentro das raizes aprovadas
        # (FOLHA_PONTO_ALLOWED_PATH_ROOTS/tenant) e sem ecoar o caminho.
        try:
            origin = Path(validate_managed_path(raw, kind="backup"))
        except ValueError as exc:
            logger.warning("Caminho de backup recusado: %s", exc)
            raise ValueError("Caminho fora das pastas permitidas para backup.") from exc
        if not origin.is_file():
            raise ValueError("Arquivo nao encontrado no servidor.")
        name = secure_filename(origin.name)
        if not name.lower().endswith(allowed_suffixes):
            raise ValueError(
                "Formato nao aceito. Informe " + " ou ".join(allowed_suffixes) + "."
            )

        def writer(target: Any) -> None:
            shutil.copy2(origin, target)

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    destination = _restore_upload_dir() / f"{stamp}_{os.urandom(4).hex()}_{name}"
    writer(str(destination))
    return destination


def _resolve_backup_restore_path(filename: Any):
    raw = str(filename or "").strip()
    if not raw or "/" in raw or "\\" in raw or raw != Path(raw).name:
        return None

    uploaded = _resolve_uploaded_backup(raw)
    if uploaded is not None and uploaded.name.lower().endswith(DB_BACKUP_SUFFIXES):
        return uploaded

    known_backups = {backup.get("filename") for backup in list_backups()}
    if raw not in known_backups:
        return None

    backup_dir = get_current_backup_dir()
    root = Path(backup_dir).resolve()
    candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None

    name = candidate.name.lower()
    if not (name.endswith(".db") or name.endswith(".db.enc")):
        return None
    return candidate


def _list_uploaded_backups(suffixes: tuple[str, ...]) -> list[dict[str, Any]]:
    """Arquivos enviados pelo operador, fora da retencao automatica."""
    items: list[dict[str, Any]] = []
    for item in _restore_upload_dir().iterdir():
        if not item.is_file() or item.name.endswith(".manifest.json"):
            continue
        if not item.name.lower().endswith(suffixes):
            continue
        stat = item.stat()
        items.append(
            {
                "filename": item.name,
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "uploaded": True,
            }
        )
    items.sort(key=lambda entry: entry["mtime"], reverse=True)
    return items


def _resolve_full_backup_package(filename: Any) -> Path | None:
    """Localiza o pacote entre os gerados pelo sistema e os enviados.

    O nome precisa ser um basename simples e o caminho resolvido tem de ficar
    dentro de uma das duas pastas permitidas.
    """
    raw = str(filename or "").strip()
    if not raw or "/" in raw or "\\" in raw or raw != Path(raw).name:
        return None
    uploaded = _resolve_uploaded_backup(raw)
    if uploaded is not None and uploaded.name.lower().endswith(FULL_BACKUP_SUFFIXES):
        return uploaded
    root = _full_backup_dir().resolve()
    candidate = (root / raw).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    if not candidate.is_file() or not candidate.name.startswith("backup_sistema_"):
        return None
    return candidate if candidate.name.lower().endswith(FULL_BACKUP_SUFFIXES) else None


def init_config_routes(app: Any):
    analytics_service = AnalyticsService()

    def _restore_with_worker_paused(filepath: Any) -> tuple[str, dict[str, object]]:
        worker_was_alive = jobs_service.get_stats().get("worker_alive", False)
        telemetry_was_alive = telemetry_service.is_alive()
        if worker_was_alive:
            jobs_service.stop_worker(wait=True, timeout=30)
        if telemetry_was_alive:
            telemetry_service.stop(timeout=10)
        try:
            return restore_db(
                str(filepath),
                actor=session.get("username", "admin"),
            )
        finally:
            if worker_was_alive:
                jobs_service.start_worker()
            if telemetry_was_alive:
                telemetry_service.start()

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

    def _can_manage_config():
        return has_permission("config.manage")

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

    @app.route("/api/backup", methods=["POST"])
    @app.route("/api/v1/configuracao/backups", methods=["POST"])
    @login_required
    def api_backup():
        if not _can_manage_config():
            return access_denied()
        try:
            job_id, created, job_status = jobs_service.enqueue_backup_job_with_status(
                created_by=request.remote_addr or "admin",
                source="manual",
            )
            if created:
                registrar_backup_evento(
                    "enfileirado",
                    status="queued",
                    usuario=request.remote_addr or "admin",
                    origem="manual",
                    detalhes={"job_id": job_id},
                )
                logger.info(
                    "Backup manual enfileirado por %s: job=%s", request.remote_addr, job_id
                )
            message = (
                "Backup enfileirado para execucao em background."
                if created else "Backup manual ja esta pendente ou em execucao."
            )
            data: dict[str, object] = {
                "ok": True,
                "queued": True,
                "created": created,
                "job_status": job_status,
                "job_id": job_id,
                "message": message,
            }
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"queued": True, "created": created, "job_status": job_status, "job_id": job_id},
                    status=202,
                    message=str(data["message"]),
                )
            return jsonify(data)
        except Exception as e:
            logger.error("Erro ao criar backup: %s", str(e))
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "erro_ao_criar_backup", "Erro ao criar backup.", status=500
                )
            return jsonify({"error": "Erro ao criar backup."}), 500

    @app.route("/api/backups_list", methods=["GET"])
    @app.route("/api/v1/configuracao/backups", methods=["GET"])
    @login_required
    def api_backups_list():
        if not _can_manage_config():
            return access_denied()
        try:
            backups = list_backups()
            result: list[dict[str, Any]] = []
            for b in backups:
                b = cast(dict[str, Any], b)
                dt = datetime.fromtimestamp(float(b["mtime"]))
                result.append(
                    {
                        "filename": b["filename"],
                        "size_kb": round(float(b["size"]) / 1024, 2),
                        "size_bytes": b["size"],
                        "datetime": dt.strftime("%d/%m/%Y %H:%M:%S"),
                        "filepath": b["filepath"],
                        "encrypted": b.get("encrypted", False),
                    }
                )
            for upload in _list_uploaded_backups(DB_BACKUP_SUFFIXES):
                result.append(
                    {
                        "filename": upload["filename"],
                        "size_kb": round(float(upload["size"]) / 1024, 2),
                        "size_bytes": upload["size"],
                        "datetime": datetime.fromtimestamp(
                            float(upload["mtime"])
                        ).strftime("%d/%m/%Y %H:%M:%S"),
                        "filepath": str(
                            _restore_upload_dir() / str(upload["filename"])
                        ),
                        "encrypted": str(upload["filename"]).endswith(".db.enc"),
                        "uploaded": True,
                    }
                )
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(result, meta={"count": len(result)})
            return jsonify(result)
        except Exception as e:
            logger.error("Erro ao salvar configuracao de backup: %s", str(e))
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "erro_ao_listar_backups", "Erro ao listar backups.", status=500
                )
            return jsonify({"error": "Erro ao salvar configuração de backup."}), 500

    @app.route("/api/config", methods=["GET"])
    @app.route("/api/v1/configuracao", methods=["GET"])
    @login_required
    def api_config_get():
        if not _can_manage_config():
            return access_denied()
        data = _runtime_paths_payload()
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(data)
        return jsonify(data)

    @app.route("/api/config/paths", methods=["POST"])
    @app.route("/api/v1/configuracao/caminhos", methods=["PATCH"])
    @login_required
    def api_config_paths_post():
        if not _can_manage_config():
            return access_denied()
        payload = cast(dict[str, Any], request.json or {})
        database_path = str(payload.get("database_path") or "").strip()
        backup_path = str(payload.get("backup_path") or "").strip()

        updates: dict[str, dict[str, str]] = {}
        try:
            validated_database = (
                validate_managed_path(database_path, kind="database")
                if database_path
                else ""
            )
            validated_backup = (
                validate_managed_path(backup_path, kind="backup")
                if backup_path
                else ""
            )
        except ValueError as exc:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("caminho_invalido", str(exc), status=400)
            return jsonify({"error": str(exc)}), 400

        if "database_path" in payload:
            updates.setdefault("database", {})["path"] = validated_database
            if validated_database and validated_database != ":memory:":
                Path(validated_database).parent.mkdir(parents=True, exist_ok=True)
        if "backup_path" in payload:
            updates.setdefault("backup", {})["path"] = validated_backup
            if validated_backup:
                Path(validated_backup).mkdir(parents=True, exist_ok=True)
        if updates:
            _write_config_values(updates)
            logger.warning(
                "Caminhos operacionais atualizados por %s: %s",
                request.remote_addr,
                updates,
            )

        data: dict[str, object] = {
            "ok": True,
            "restart_required": True,
            "message": "Caminhos salvos no config.ini. Reinicie o servidor para aplicar banco/backup em runtime.",
            "paths": _runtime_paths_payload(),
        }
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(
                {"restart_required": data["restart_required"], "paths": data["paths"]},
                message=str(data["message"]),
            )
        return jsonify(data)

    @app.route("/api/config/jornada", methods=["GET", "POST"])
    @app.route("/api/v1/configuracao/jornada", methods=["GET", "PUT"])
    @login_required
    def api_config_jornada():
        if not _can_manage_config():
            return access_denied()
        if request.method == "GET":
            data = expected_schedule_config()
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(data)
            return jsonify(data)
        try:
            schedule = save_expected_schedule_config(request.json or {})
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(schedule, message="Jornada atualizada.")
            return jsonify({"ok": True, "jornada": schedule})
        except ValueError as exc:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("jornada_invalida", str(exc), status=400)
            return jsonify({"error": str(exc)}), 400

    @app.route("/api/config/shortcuts", methods=["POST"])
    @app.route("/api/v1/configuracao/atalhos", methods=["POST"])
    @login_required
    def api_config_shortcuts_post():
        if not _can_manage_config():
            return access_denied()

        def shortcut_response(data: dict[str, Any], status: int):
            if not request.path.startswith("/api/v1/"):
                return jsonify(data), status
            if status >= 400:
                return api_v1_error(
                    "acao_atalho_falhou",
                    data.get("error") or "Falha ao executar ação de atalho.",
                    status=status,
                    data=data,
                )
            return api_v1_ok(data)

        payload = cast(dict[str, Any], request.json or {})
        action = str(payload.get("action") or "").strip()
        if action == "install_startup":
            data, status = _run_windows_script(
                ["schtasks.exe", "/Change", "/TN", TRAY_TASK_NAME, "/ENABLE"]
            )
            return shortcut_response(data, status)
        if action == "remove_startup":
            data, status = _run_windows_script(
                ["schtasks.exe", "/Change", "/TN", TRAY_TASK_NAME, "/DISABLE"]
            )
            return shortcut_response(data, status)
        if action == "install_shortcuts":
            data, status = _run_windows_script(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(WINDOWS_SCRIPTS_DIR / "instalar_atalhos_usuario.ps1"),
                    "-BaseDir",
                    str(BASE_DIR),
                ]
            )
            return shortcut_response(data, status)
        if request.path.startswith("/api/v1/"):
            return api_v1_error("acao_invalida", "Ação inválida.", status=400)
        return jsonify({"error": "Ação inválida"}), 400

    @app.route("/api/config_backup", methods=["POST"])
    @app.route("/api/v1/configuracao/backup-policy", methods=["PUT"])
    @login_required
    def api_config_backup():
        if not _can_manage_config():
            return access_denied()
        try:
            payload = cast(dict[str, Any], request.json or {})
            hora = int(payload.get("backup_hora", 12))
            if hora < 0 or hora > 23:
                if request.path.startswith("/api/v1/"):
                    return api_v1_error(
                        "hora_invalida", "Hora deve estar entre 0 e 23.", status=400
                    )
                return jsonify({"error": "Hora deve estar entre 0 e 23"}), 400

            config_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "config.ini",
            )
            cfg = _cp.ConfigParser()
            cfg.read(config_path, encoding="utf-8")

            if "server" not in cfg:
                cfg["server"] = {}
            cfg["server"]["backup_hora"] = str(hora)

            with open(config_path, "w", encoding="utf-8") as f:
                cfg.write(f)

            logger.info(
                "Hora do backup automático alterada para %d por %s",
                hora,
                request.remote_addr,
            )
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"backup_hora": hora}, message="Política de backup atualizada."
                )
            return jsonify({"ok": True, "backup_hora": hora})
        except Exception as e:
            logger.error("Erro ao carregar configuracao de backup: %s", str(e))
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "erro_ao_salvar_politica_backup",
                    "Erro ao salvar política de backup.",
                    status=500,
                )
            return jsonify({"error": "Erro ao carregar configuração de backup."}), 500

    @app.route("/api/config_backup", methods=["GET"])
    @app.route("/api/v1/configuracao/backup-policy", methods=["GET"])
    @login_required
    def api_config_backup_get():
        if not _can_manage_config():
            return access_denied()
        try:
            config_path = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "config.ini",
            )
            cfg = _cp.ConfigParser()
            cfg.read(config_path, encoding="utf-8")
            hora = int(cfg.get("server", "backup_hora", fallback="12"))
            if request.path.startswith("/api/v1/"):
                return api_v1_ok({"backup_hora": hora})
            return jsonify({"backup_hora": hora})
        except Exception as e:
            logger.error("Erro ao restaurar backup: %s", str(e))
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "erro_ao_ler_politica_backup",
                    "Erro ao carregar política de backup.",
                    status=500,
                )
            return jsonify({"error": "Erro ao restaurar backup."}), 500

    @app.route("/api/backup_restore", methods=["POST"])
    @login_required
    def api_backup_restore():
        if not _can_manage_config():
            return access_denied()
        try:
            payload = cast(dict[str, Any], request.json or {})
            filename = payload.get("filename")
            filepath = _resolve_backup_restore_path(filename)
            if not filepath:
                return jsonify({"error": "Arquivo de backup inválido"}), 400
            if not filepath.exists():
                return jsonify({"error": "Arquivo de backup não encontrado"}), 404
            restored = _restore_with_worker_paused(filepath)
            prev = os.path.basename(restored[0])
            _validation = restored[1]
            logger.warning(
                "Banco restaurado para %s por %s. Backup anterior: %s",
                filename,
                request.remote_addr,
                prev,
            )
            return jsonify(
                {
                    "ok": True,
                    "message": "Backup restaurado com sucesso",
                    "previous_backup": prev,
                }
            )
        except Exception as e:
            logger.error("Erro ao listar backups: %s", str(e))
            return jsonify({"error": "Erro ao listar backups."}), 500

    @app.route("/api/v1/configuracao/backups/<path:filename>/restore", methods=["POST"])
    @login_required
    def api_v1_backup_restore(filename: Any):
        if not _can_manage_config():
            return access_denied()
        try:
            filepath = _resolve_backup_restore_path(filename)
            if not filepath:
                return api_v1_error(
                    "backup_invalido", "Arquivo de backup inválido.", status=400
                )
            if not filepath.exists():
                return api_v1_error(
                    "backup_nao_encontrado",
                    "Arquivo de backup não encontrado.",
                    status=404,
                )
            restored = _restore_with_worker_paused(filepath)
            previous = os.path.basename(restored[0])
            validation = restored[1]
            return api_v1_ok(
                {"previous_backup": previous, "validation": validation},
                message="Backup restaurado com sucesso.",
            )
        except Exception:
            logger.exception("Erro ao restaurar backup v1")
            return api_v1_error(
                "erro_ao_restaurar_backup", "Erro ao restaurar backup.", status=500
            )

    @app.route("/api/backup_download/<path:filename>", methods=["GET"])
    @app.route("/api/v1/configuracao/backups/<path:filename>/download", methods=["GET"])
    @login_required
    def api_backup_download(filename: Any):
        if not _can_manage_config():
            return access_denied()
        filepath = _resolve_backup_restore_path(filename)
        if not filepath or not filepath.exists():
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "backup_nao_encontrado", "Arquivo de backup inválido.", status=404
                )
            return jsonify({"error": "Arquivo de backup inválido"}), 404
        response = send_file(
            str(filepath), as_attachment=True, download_name=filepath.name
        )
        if request.path.startswith("/api/v1/"):
            response.headers["X-API-Version"] = "1"
        return response

    @app.route("/api/backup_events", methods=["GET"])
    @app.route("/api/v1/configuracao/backup-events", methods=["GET"])
    @login_required
    def api_backup_events():
        if not _can_manage_config():
            return access_denied()
        limit = request.args.get("limit", 30, type=int)
        items = listar_backup_eventos(limit=limit)
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(items, meta={"count": len(items), "limit": limit})
        return jsonify(items)

    # ==================== FULL BACKUP (completo com chaves) ====================

    @app.route("/api/full_backup/create", methods=["POST"])
    @app.route("/api/v1/configuracao/full-backup/create", methods=["POST"])
    @login_required
    def api_full_backup_create():
        if not _can_manage_config():
            return access_denied()
        try:
            # O pacote inclui dados/ e configs da base; com banco ativo fora do
            # padrao (teste/dev), gerar o pacote leria producao indevidamente.
            from scripts.full_backup_package import active_db_is_default

            if not active_db_is_default(BASE_DIR):
                if request.path.startswith("/api/v1/"):
                    return api_v1_error(
                        "full_backup_non_default_db",
                        "O pacote completo so e' gerado sobre a base ativa do sistema.",
                        status=409,
                    )
                return jsonify(
                    {"error": "O pacote completo so e' gerado sobre a base ativa do sistema."}
                ), 409
            output_dir = _full_backup_dir()
            result = full_backup_create(BASE_DIR, output_dir)
            filename = result.name
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"filename": filename, "path": str(result)},
                    message="Full backup criado com sucesso."
                )
            return jsonify({"ok": True, "filename": filename, "path": str(result)})
        except RuntimeError as e:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("full_backup_create_failed", str(e), status=500)
            return jsonify({"error": str(e)}), 500
        except Exception:
            logger.exception("Erro ao criar full backup")
            if request.path.startswith("/api/v1/"):
                return api_v1_error("full_backup_create_error", "Erro interno.", status=500)
            return jsonify({"error": "Erro interno."}), 500

    @app.route("/api/full_backup/restore", methods=["POST"])
    @app.route("/api/v1/configuracao/full-backup/restore", methods=["POST"])
    @login_required
    def api_full_backup_restore():
        if not _can_manage_config():
            return access_denied()
        payload = request.get_json(silent=True) or {}
        filename = str(payload.get("filename") or "").strip()
        if not filename:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("filename_required", "Nome do arquivo é obrigatório.", status=400)
            return jsonify({"error": "Nome do arquivo é obrigatório."}), 400
        try:
            package_path = _resolve_full_backup_package(filename)
            if package_path is None:
                if request.path.startswith("/api/v1/"):
                    return api_v1_error("package_not_found", "Pacote não encontrado.", status=404)
                return jsonify({"error": "Pacote não encontrado."}), 404
            destination = BASE_DIR
            pending = full_backup_stage_restore(package_path, destination)
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"pending": str(pending)},
                    message=(
                        "Restauração preparada. O serviço aplicará o pacote ao "
                        "reiniciar; o estado atual será salvo em runtime/restore_safety/."
                    ),
                )
            return jsonify(
                {
                    "ok": True,
                    "pending": str(pending),
                    "message": "Restauração preparada. Reinicie o serviço para aplicar.",
                }
            )
        except FileExistsError:
            logger.warning("Restauracao completa recusada: destino ja existe.", exc_info=True)
            message = "Ja existe uma restauracao preparada. Cancele-a antes de preparar outra."
            if request.path.startswith("/api/v1/"):
                return api_v1_error("destination_exists", message, status=400)
            return jsonify({"error": message}), 400
        except Exception:
            logger.exception("Erro ao restaurar full backup")
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "full_backup_restore_error", "Erro ao restaurar full backup.", status=500,
                )
            return jsonify({"error": "Erro ao restaurar full backup."}), 500

    @app.route("/api/full_backup/download/<path:filename>", methods=["GET"])
    @app.route("/api/v1/configuracao/full-backup/download/<path:filename>", methods=["GET"])
    @login_required
    def api_full_backup_download(filename: Any):
        if not _can_manage_config():
            return access_denied()
        filepath = _resolve_full_backup_package(filename)
        if filepath is None:
            if request.path.startswith("/api/v1/"):
                return api_v1_error("file_not_found", "Arquivo não encontrado.", status=404)
            return jsonify({"error": "Arquivo não encontrado."}), 404
        response = send_file(str(filepath), as_attachment=True, download_name=filepath.name)
        if request.path.startswith("/api/v1/"):
            response.headers["X-API-Version"] = "1"
        return response

    @app.route("/api/v1/configuracao/backup/upload", methods=["POST"])
    @login_required
    def api_backup_upload():
        """Recebe um backup simples escolhido pelo operador e o valida.

        Aceita ``file`` (arquivo do computador) ou ``server_path`` (caminho de
        um backup feito manualmente no servidor). O arquivo so' fica apto a
        restaurar depois das validacoes de integridade do SQLite.
        """
        if not _can_manage_config():
            return access_denied()
        request.max_content_length = RESTORE_UPLOAD_MAX_BYTES
        source = request.files.get("file") or request.form.get("server_path")
        if source is None:
            source = (request.get_json(silent=True) or {}).get("server_path")
        try:
            stored = _store_restore_file(source, DB_BACKUP_SUFFIXES)
        except ValueError as exc:
            return api_v1_error("backup_upload_invalid", str(exc), status=400)
        try:
            result = register_external_backup(str(stored))
        except Exception as exc:
            logger.warning("Backup enviado reprovado na validacao: %s", exc)
            for artifact in (stored, Path(f"{stored}.manifest.json")):
                if artifact.exists():
                    artifact.unlink()
            return api_v1_error(
                "backup_upload_rejected",
                "Backup invalido ou incompativel. Consulte o log do servidor.",
                status=400,
            )
        return api_v1_ok(
            {
                "filename": stored.name,
                "size": stored.stat().st_size,
                "validation": result["validation"],
            },
            message="Backup recebido e validado. Confirme a restauracao.",
        )

    @app.route("/api/v1/configuracao/full-backup/upload", methods=["POST"])
    @login_required
    def api_full_backup_upload():
        """Recebe um pacote de full backup (.tar.gz.aesgcm) para restaurar."""
        if not _can_manage_config():
            return access_denied()
        request.max_content_length = RESTORE_UPLOAD_MAX_BYTES
        source = request.files.get("file") or request.form.get("server_path")
        if source is None:
            source = (request.get_json(silent=True) or {}).get("server_path")
        try:
            stored = _store_restore_file(source, FULL_BACKUP_SUFFIXES)
        except ValueError as exc:
            return api_v1_error("full_backup_upload_invalid", str(exc), status=400)
        try:
            with stored.open("rb") as handle:
                if handle.read(8) != b"FPFULL1\0":
                    raise ValueError("Arquivo nao e' um pacote de full backup.")
        except Exception as exc:
            logger.warning("Pacote de full backup reprovado: %s", exc)
            stored.unlink(missing_ok=True)
            return api_v1_error(
                "full_backup_upload_rejected",
                "Pacote invalido: arquivo nao e' um pacote de full backup.",
                status=400,
            )
        return api_v1_ok(
            {"filename": stored.name, "size": stored.stat().st_size},
            message="Pacote recebido. Confirme a restauracao.",
        )

    @app.route("/api/full_backup/list", methods=["GET"])
    @app.route("/api/v1/configuracao/full-backup/list", methods=["GET"])
    @login_required
    def api_full_backup_list():
        if not _can_manage_config():
            return access_denied()
        backup_dir = _full_backup_dir()
        files = []
        for f in sorted(backup_dir.glob("backup_sistema_*.tar.gz.aesgcm"), key=lambda x: x.stat().st_mtime, reverse=True):
            stat = f.stat()
            files.append({
                "filename": f.name,
                "size": stat.st_size,
                "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
            })
        for upload in _list_uploaded_backups(FULL_BACKUP_SUFFIXES):
            files.append({
                "filename": upload["filename"],
                "size": upload["size"],
                "mtime": datetime.fromtimestamp(upload["mtime"]).isoformat(),
                "size_mb": round(upload["size"] / (1024 * 1024), 2),
                "uploaded": True,
            })
        pending = full_backup_pending_info(BASE_DIR)
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(files, meta={"count": len(files), "pending": pending})
        return jsonify(files)

    @app.route("/api/v1/configuracao/full-backup/restore/cancel", methods=["POST"])
    @login_required
    def api_full_backup_restore_cancel():
        """Cancela uma restauracao preparada, antes de ser aplicada."""
        if not _can_manage_config():
            return access_denied()
        try:
            discarded = full_backup_discard_pending(BASE_DIR)
        except OSError:
            logger.exception("Falha ao cancelar restauracao pendente")
            return api_v1_error(
                "full_backup_cancel_failed",
                "Nao foi possivel cancelar a restauracao. Consulte o log do servidor.",
                status=500,
            )
        return api_v1_ok(
            {"discarded": discarded},
            message=(
                "Restauracao pendente cancelada."
                if discarded
                else "Nao havia restauracao pendente."
            ),
        )

    @app.route("/api/v1/configuracao/servico/reiniciar", methods=["POST"])
    @login_required
    def api_servico_reiniciar():
        """Pede ao supervisor do servico que reinicie a aplicacao.

        O supervisor roda em outro processo e e' o unico que pode encerrar e
        religar a aplicacao com seguranca: ele tambem aplica uma restauracao
        de full backup preparada. Aqui apenas registramos o pedido em um
        arquivo-sinal dentro de ``runtime/``; o supervisor o consome em ate
        alguns segundos. Nao tentamos reiniciar o proprio servico Windows de
        dentro dele (isso deixava o servico parado).
        """
        if not _can_manage_config():
            return access_denied()
        runtime_dir = BASE_DIR / "runtime"
        try:
            runtime_dir.mkdir(parents=True, exist_ok=True)
            (runtime_dir / "restart_requested").write_text(
                datetime.now().isoformat(), encoding="utf-8"
            )
        except OSError:
            logger.exception("Falha ao registrar pedido de reinicio")
            return api_v1_error(
                "reinicio_falhou",
                "Nao foi possivel registrar o pedido de reinicio. Consulte o log do servidor.",
                status=500,
            )
        return api_v1_ok(
            message=(
                "Reinicio solicitado. A aplicacao sera reiniciada pelo servico "
                "em alguns segundos."
            )
        )

    @app.route("/api/jobs", methods=["GET", "POST"])
    @app.route("/api/v1/configuracao/jobs", methods=["GET", "POST"])
    @login_required
    def api_jobs():
        if not (_can_manage_config() or has_permission("jobs.manage")):
            return access_denied()

        if request.method == "GET":
            limit = request.args.get("limit", 12, type=int)
            data: JobsResponse = {
                "stats": jobs_service.get_stats(),
                "items": jobs_service.list_jobs(limit=limit),
            }
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    data, meta={"count": len(data["items"]), "limit": limit}
                )
            return jsonify(data)

        payload = cast(dict[str, Any], request.get_json(silent=True) or {})
        action = str(payload.get("action") or "").strip().lower()
        if action == "requeue":
            try:
                job_id = jobs_service.requeue_failed(
                    int(payload.get("job_id") or 0),
                    actor=session.get("username") or "admin",
                )
            except (TypeError, ValueError) as exc:
                if request.path.startswith("/api/v1/"):
                    return api_v1_error("job_requeue_invalido", str(exc), status=400)
                return jsonify({"error": str(exc)}), 400
            if request.path.startswith("/api/v1/"):
                return api_v1_ok(
                    {"job_id": job_id}, status=202, message="Job reenfileirado."
                )
            return jsonify({"ok": True, "job_id": job_id})

        job_type = str(payload.get("job_type") or "").strip()
        if job_type == "backup.generate":
            job_id, created, job_status = jobs_service.enqueue_backup_job_with_status(
                created_by=session.get("username") or "admin",
                source="manual",
            )
        elif job_type == "analytics.invalidate_cache":
            job_id = jobs_service.enqueue_analytics_refresh(
                created_by=session.get("username") or "admin",
                source="manual",
            )
        else:
            if request.path.startswith("/api/v1/"):
                return api_v1_error(
                    "tipo_job_invalido", "Tipo de job inválido.", status=400
                )
            return jsonify({"error": "Tipo de job invalido"}), 400

        if job_type == "backup.generate":
            message = "Job enfileirado." if created else "Backup manual ja esta pendente ou em execucao."
            data = {"job_id": job_id, "created": created, "job_status": job_status}
        else:
            message = "Job enfileirado."
            data = {"job_id": job_id}
        if request.path.startswith("/api/v1/"):
            return api_v1_ok(data, status=202, message=message)
        return jsonify({"ok": True, **data, "message": message})
# pyright: reportUnusedFunction=false
