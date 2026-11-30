from typing import Any, cast
import contextlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import servicemanager
import win32event
import win32service
import win32serviceutil

BASE_DIR = Path(__file__).resolve().parents[2]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))
RUNTIME_DIR = BASE_DIR / "runtime"
APP_LOG = RUNTIME_DIR / "service-app.log"
REDIS_LOG = RUNTIME_DIR / "service-redis.log"
REDIS_ERR_LOG = RUNTIME_DIR / "service-redis.err.log"
SERVICE_LOG = RUNTIME_DIR / "windows-service.log"
RESTART_FLAG = RUNTIME_DIR / "restart_requested"
APP_PORT = 5001
REDIS_PORT = 6379
LOGIN_URL = f"http://127.0.0.1:{APP_PORT}/login"
HEALTH_URLS = (
    f"http://127.0.0.1:{APP_PORT}/ready",
    f"http://127.0.0.1:{APP_PORT}/health",
    f"http://127.0.0.1:{APP_PORT}/api/v1/system/health",
)
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def redis_maxmemory_mb():
    env = load_local_env(os.environ.copy())
    try:
        value = int(env.get("FOLHA_PONTO_REDIS_MAXMEMORY_MB", "128"))
    except (TypeError, ValueError):
        value = 128
    return max(32, min(value, 1024))


def load_local_env(target: Any):
    """Carrega .env sem substituir variaveis definidas pelo Windows/servico."""
    env_path = BASE_DIR / ".env"
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return target

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip().strip('"').strip("'")
        if name and name not in target:
            target[name] = value
    return target


def env_bool(name: Any, default: Any=False):
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def ensure_runtime_dir():
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)


def build_logger(name: Any="folha-ponto-service"):
    ensure_runtime_dir()
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    file_handler = RotatingFileHandler(
        SERVICE_LOG,
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    logger.propagate = False
    return logger


def is_port_listening(port: Any, host: Any="127.0.0.1", timeout: Any=1.0):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, int(port))) == 0


def wait_port(port: Any, attempts: Any=20, delay_seconds: Any=1.0):
    for _ in range(attempts):
        if is_port_listening(port):
            return True
        time.sleep(delay_seconds)
    return False


def wait_port_free(port: Any, attempts: Any=15, delay_seconds: Any=1.0):
    for _ in range(attempts):
        if not is_port_listening(port):
            return True
        time.sleep(delay_seconds)
    return False


def rotate_runtime_log(path: Any, max_bytes: Any=25 * 1024 * 1024, backups: Any=4):
    """Rotaciona stdout de processos filhos antes de abrir um novo handle."""
    candidate = Path(path)
    try:
        if not candidate.exists() or candidate.stat().st_size < max_bytes:
            return
        oldest = candidate.with_name(f"{candidate.name}.{backups}")
        if oldest.exists():
            oldest.unlink()
        for index in range(backups - 1, 0, -1):
            source = candidate.with_name(f"{candidate.name}.{index}")
            if source.exists():
                source.replace(candidate.with_name(f"{candidate.name}.{index + 1}"))
        candidate.replace(candidate.with_name(f"{candidate.name}.1"))
    except OSError:
        pass


def http_probe(url: Any):
    request = urllib.request.Request(
        url, headers={"User-Agent": "FolhaPontoService/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            content = response.read().decode("utf-8", errors="replace")
            return response.status, content
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, ValueError):
        return None, None


def wait_app_ready(attempts: Any=30, delay_seconds: Any=1.0):
    for _ in range(attempts):
        for url in HEALTH_URLS:
            status_code, content = http_probe(url)
            if status_code in (200, 503) and content is not None:
                try:
                    payload = json.loads(content)
                except json.JSONDecodeError:
                    payload = None
                if payload and payload.get("status") in {"ok", "degraded"}:
                    return {"source": "health", "url": url, "payload": payload}

        status_code, _ = http_probe(LOGIN_URL)
        if status_code == 200:
            return {"source": "login", "url": LOGIN_URL, "payload": None}

        time.sleep(delay_seconds)

    return None


def resolve_python() -> str:
    override = os.getenv("FOLHA_PONTO_PYTHON", "").strip()
    if override and Path(override).exists():
        return override

    venv_python = BASE_DIR / ".venv" / "Scripts" / "python.exe"
    if venv_python.exists():
        return str(venv_python)

    candidates: list[str] = []
    executable = sys.executable
    if executable:
        candidates.append(executable)

    local_app_data = Path(os.getenv("LOCALAPPDATA", ""))
    for root in (
        local_app_data / "Programs" / "Python",
        local_app_data / "Python",
    ):
        if root.exists():
            candidates.extend(str(path) for path in root.rglob("python.exe"))

    for candidate in candidates:
        if candidate and Path(candidate).exists() and "WindowsApps" not in candidate:
            return candidate

    raise RuntimeError("Python nao encontrado para o servico do Windows.")


def resolve_redis_exe():
    candidates = (
        BASE_DIR / "tools" / "redis" / "portable" / "Redis" / "redis-server.exe",
        BASE_DIR / "tools" / "redis" / "redis-server.exe",
        BASE_DIR / "tools" / "redis" / "extracted" / "redis-server.exe",
        BASE_DIR
        / "tools"
        / "redis"
        / "extracted"
        / "Program Files"
        / "Redis"
        / "redis-server.exe",
        Path(r"C:\Program Files\Redis\redis-server.exe"),
        Path(r"C:\Program Files (x86)\Redis\redis-server.exe"),
    )

    for candidate in candidates:
        if candidate.exists():
            return str(candidate)

    tools_dir = BASE_DIR / "tools"
    if tools_dir.exists():
        for path in tools_dir.rglob("redis-server.exe"):
            return str(path)

    return None


class ServiceSupervisor:
    def __init__(self, logger: Any):
        self.logger = logger
        self.app_process = None
        self.redis_process = None
        self.owns_app = False
        self.owns_redis = False
        self._app_log_handle = None
        self._redis_log_handle = None
        self._redis_err_log_handle = None

    def _build_env(self):
        env = load_local_env(os.environ.copy())
        env.setdefault("FLASK_ENV", "production")
        env.setdefault("FOLHA_PONTO_DISABLE_REDIS", "0")
        redis_disabled = str(env.get("FOLHA_PONTO_DISABLE_REDIS", "0")).lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if redis_disabled:
            env.setdefault("REDIS_URL", "")
            env.setdefault("RATELIMIT_STORAGE_URI", "memory://")
        else:
            env.setdefault("REDIS_URL", "redis://127.0.0.1:6379/0")
            env.setdefault("RATELIMIT_STORAGE_URI", "redis://127.0.0.1:6379/1")
        env.setdefault("FOLHA_PONTO_DB", str(BASE_DIR / "dados" / "folha_ponto.db"))
        env.setdefault("FOLHA_PONTO_PORT", str(APP_PORT))
        # Este servico atende a publicacao oficial atras do Cloudflare Tunnel.
        # O .env pode desativar explicitamente estes controles em um ambiente
        # local sem TLS, mas producao nunca inicia com cookie inseguro por padrao.
        env.setdefault("FOLHA_PONTO_TRUST_PROXY", "1")
        env.setdefault("FOLHA_PONTO_TRUSTED_PROXY_IPS", "127.0.0.1,::1")
        env.setdefault("FOLHA_PONTO_COOKIE_SECURE", "1")
        env.setdefault("FOLHA_PONTO_FORCE_HTTPS", "1")
        env.setdefault("FOLHA_PONTO_FORCE_HSTS", "1")
        env.setdefault(
            "FOLHA_PONTO_TRUSTED_HOSTS",
            "example.com,127.0.0.1,localhost",
        )
        env.setdefault("FOLHA_PONTO_USE_WAITRESS", "1")
        env.setdefault("FOLHA_PONTO_ENABLE_JOBS", "1")
        env.setdefault("FOLHA_PONTO_ENABLE_SCHEDULER", "1")
        return env

    def _kill_tree(self, pid: Any, label: Any):
        if not pid:
            return
        self.logger.info("Encerrando %s (PID %s)", label, pid)
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW,
            check=False,
        )

    def _close_logs(self):
        for handle_attr in (
            "_app_log_handle",
            "_redis_log_handle",
            "_redis_err_log_handle",
        ):
            handle = getattr(self, handle_attr)
            if handle:
                handle.close()
                setattr(self, handle_attr, None)

    def start_redis(self):
        if is_port_listening(REDIS_PORT):
            self.logger.info("Redis ja esta ouvindo na porta %s.", REDIS_PORT)
            self.owns_redis = False
            return

        redis_exe = resolve_redis_exe()
        if not redis_exe:
            raise RuntimeError(
                "Redis nao encontrado. Producao nao inicia com rate limit em memoria."
            )

        ensure_runtime_dir()
        rotate_runtime_log(REDIS_LOG)
        rotate_runtime_log(REDIS_ERR_LOG)
        self._redis_log_handle = open(REDIS_LOG, "ab")
        self._redis_err_log_handle = open(REDIS_ERR_LOG, "ab")
        self.redis_process = subprocess.Popen(
            [
                redis_exe,
                "--port",
                str(REDIS_PORT),
                "--bind",
                "127.0.0.1",
                "--maxmemory",
                f"{redis_maxmemory_mb()}mb",
                "--maxmemory-policy",
                "allkeys-lru",
            ],
            cwd=str(BASE_DIR),
            stdout=self._redis_log_handle,
            stderr=self._redis_err_log_handle,
            creationflags=CREATE_NO_WINDOW,
        )
        self.owns_redis = True
        if wait_port(REDIS_PORT, attempts=20, delay_seconds=1.0):
            self.logger.info("Redis local iniciado com sucesso.")
        else:
            raise RuntimeError("Redis nao respondeu a tempo.")

    def start_app(self):
        if is_port_listening(APP_PORT):
            if env_bool("FOLHA_PONTO_ALLOW_EXTERNAL_APP", False):
                self.logger.warning(
                    "Aplicacao externa aceita explicitamente na porta %s.", APP_PORT
                )
                self.owns_app = False
                return
            raise RuntimeError(
                f"Porta {APP_PORT} ocupada por processo que nao pertence ao servico."
            )

        python_exe = resolve_python()
        ensure_runtime_dir()
        rotate_runtime_log(APP_LOG)
        self._app_log_handle = open(APP_LOG, "ab")
        self.app_process = subprocess.Popen(
            [python_exe, str(BASE_DIR / "app.py")],
            cwd=str(BASE_DIR),
            env=self._build_env(),
            stdout=self._app_log_handle,
            stderr=self._app_log_handle,
            creationflags=CREATE_NO_WINDOW,
        )
        self.owns_app = True
        readiness = wait_app_ready(attempts=40, delay_seconds=1.0)
        if readiness:
            self.logger.info("Aplicacao iniciou com sucesso em %s.", readiness["url"])
        else:
            self.logger.error(
                "Aplicacao nao respondeu nas verificacoes de health/login."
            )
            raise RuntimeError("Aplicacao nao iniciou corretamente no servico Windows.")

    def apply_pending_restore(self):
        """Aplica full backup preparado pela UI antes de abrir banco/app.

        Um arquivo ``runtime/discard_restore_requested`` cancela a restauracao
        pendente em vez de aplica-la. E' a saida de emergencia quando a
        interface nao esta acessivel: o staging fica com ACL privada do
        servico, entao so' o proprio supervisor consegue remove-lo.
        """
        try:
            from scripts.full_backup_package import (
                apply_pending_restore,
                discard_pending_restore,
            )

            discard_flag = RUNTIME_DIR / "discard_restore_requested"
            if discard_flag.exists():
                with contextlib.suppress(OSError):
                    discard_flag.unlink()
                discarded = discard_pending_restore(BASE_DIR)
                self.logger.warning(
                    "Restauracao pendente cancelada por arquivo de emergencia "
                    "(descartado=%s). Nenhum dado foi alterado.",
                    discarded,
                )
                return

            safety = apply_pending_restore(BASE_DIR)
        except Exception as exc:  # noqa: BLE001 - servico deve subir e registrar
            self.logger.exception("Falha ao aplicar restauracao pendente: %s", exc)
            return
        if safety:
            self.logger.info(
                "Restauracao de full backup aplicada. Estado anterior em %s", safety
            )

    def start(self):
        self.apply_pending_restore()
        service_env = load_local_env(os.environ.copy())
        redis_disabled = str(
            service_env.get("FOLHA_PONTO_DISABLE_REDIS", "0")
        ).lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if redis_disabled:
            if str(service_env.get("FLASK_ENV", "production")).lower() == "production":
                raise RuntimeError(
                    "Redis/rate limit nao pode ser desativado em producao."
                )
            self.logger.info("Redis desativado no ambiente de desenvolvimento.")
        else:
            self.start_redis()
        self.start_app()

    def ensure_running(self):
        if RESTART_FLAG.exists():
            with contextlib.suppress(OSError):
                RESTART_FLAG.unlink()
            self.logger.info("Reinicio da aplicacao solicitado pela interface.")
            if self.owns_app and self.app_process:
                self._kill_tree(self.app_process.pid, "aplicacao")
                self.app_process = None
                self.owns_app = False
            if not wait_port_free(APP_PORT):
                self.logger.warning(
                    "Porta %s ainda ocupada apos parada; nova tentativa no proximo ciclo.",
                    APP_PORT,
                )
                return
            self.apply_pending_restore()
            self.start_app()
            return

        if (
            self.owns_redis
            and self.redis_process
            and self.redis_process.poll() is not None
        ):
            self.logger.warning("Redis encerrou inesperadamente. Reiniciando.")
            self.owns_redis = False
            self.start_redis()

        app_down = not is_port_listening(APP_PORT)
        if self.owns_app and self.app_process and self.app_process.poll() is not None:
            self.logger.warning("Aplicacao encerrou inesperadamente. Reiniciando.")
            self.owns_app = False
            app_down = True

        if app_down:
            self.start_app()

    def stop(self):
        if self.owns_app and self.app_process:
            self._kill_tree(self.app_process.pid, "aplicacao")
            self.app_process = None
            self.owns_app = False

        if self.owns_redis and self.redis_process:
            self._kill_tree(self.redis_process.pid, "Redis")
            self.redis_process = None
            self.owns_redis = False

        self._close_logs()


class FolhaPontoWindowsService(win32serviceutil.ServiceFramework):
    _svc_name_ = "FolhaPontoService"
    _svc_display_name_ = "Folha Ponto Web Service"
    _svc_description_ = (
        "Servico Windows local do Folha_Ponto com aplicacao Flask/Waitress."
    )

    def __init__(self, args: Any):
        super().__init__(args)
        self.stop_event = win32event.CreateEvent(None, 0, 0, None)
        self.logger = build_logger()
        self.supervisor = ServiceSupervisor(self.logger)

    def SvcStop(self):
        self.logger.info("Solicitacao de parada recebida pelo servico.")
        cast(Any, self).ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        win32event.SetEvent(self.stop_event)

    def SvcDoRun(self):
        servicemanager.LogInfoMsg(f"{self._svc_name_} iniciando.")
        self.logger.info("Servico Windows iniciando.")
        try:
            self.supervisor.start()
            while True:
                wait_result = win32event.WaitForSingleObject(self.stop_event, 5000)
                if wait_result == win32event.WAIT_OBJECT_0:
                    break
                self.supervisor.ensure_running()
        except Exception as exc:
            self.logger.exception("Falha no servico Windows: %s", exc)
            servicemanager.LogErrorMsg(f"{self._svc_name_} falhou: {exc}")
            raise
        finally:
            self.supervisor.stop()
            self.logger.info("Servico Windows finalizado.")
            servicemanager.LogInfoMsg(f"{self._svc_name_} finalizado.")


def run_console(duration_seconds: Any=None):
    logger = build_logger("folha-ponto-service-console")
    supervisor = ServiceSupervisor(logger)
    logger.info("Executando supervisor em modo console.")
    supervisor.start()
    started_at = time.time()
    try:
        while True:
            supervisor.ensure_running()
            if duration_seconds and (time.time() - started_at) >= duration_seconds:
                break
            time.sleep(5)
    finally:
        supervisor.stop()
        logger.info("Supervisor em modo console finalizado.")


def run_service():
    """Roda o supervisor como serviço Windows (para WinSW) - sem win32serviceutil."""
    logger = build_logger("folha-ponto-service")
    supervisor = ServiceSupervisor(logger)
    logger.info("Iniciando supervisor como servico Windows (WinSW).")
    supervisor.start()
    try:
        while True:
            supervisor.ensure_running()
            time.sleep(5)
    except KeyboardInterrupt:
        logger.info("Recebido sinal de interrupcao (Ctrl+C).")
    finally:
        supervisor.stop()
        logger.info("Supervisor finalizado.")


def main():
    if len(sys.argv) >= 2:
        cmd = sys.argv[1]
        if cmd == "console":
            duration = None
            if len(sys.argv) >= 3:
                duration = int(sys.argv[2])
            run_console(duration_seconds=duration)
            return
        if cmd == "service":
            run_service()
            return

    cast(Any, win32serviceutil).HandleCommandLine(FolhaPontoWindowsService)


if __name__ == "__main__":
    main()
