"""Destinos sintéticos inclusive para imports e testes legados sem fixture de DB.

Não acelera hashes, não desliga integridade e não compartilha bases entre testes.
Cada teste continua responsável por set_db_path_for_testing + init_db.
Com pytest-xdist, cada worker recebe seu próprio diretório temporário, COVERAGE_FILE
e variáveis de ambiente isoladas para evitar conflitos de execução paralela.
"""

import importlib
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

import pytest

from tests import _model_db as _model_db_module
from tests import _route_cache
from tests import _sqlite_safety as _sqlite_safety_module
from tests._partes import trocar_nas_partes
from tests._sqlite_safety import SQLiteTestBoundary

# Garantir que os modelos faciais ONNX (YuNet/SFace) sejam encontrados.
# O diretório padrão é BASE_DIR/dados/modelos_face, mas em worktrees de teste
# o diretório dados/ é gitignored. Aponta para o diretório do worktree principal.
_MAIN_ROOT = Path(__file__).resolve().parent.parent
_FACE_MODELS_DIR = _MAIN_ROOT / "dados" / "modelos_face"
if _FACE_MODELS_DIR.exists():
    os.environ.setdefault("FOLHA_PONTO_FACE_MODELS_DIR", str(_FACE_MODELS_DIR))


def _get_worker_id(config):
    """Retorna o ID do worker quando rodando com pytest-xdist, senão 'master'."""
    if hasattr(config, "workerinput"):
        return config.workerinput.get("workerid", "master")
    return "master"


def pytest_configure(config):
    """Configura isolamento por worker antes da coleta.

    Cada worker do pytest-xdist recebe seu próprio COVERAGE_FILE para não
    sobrescrever dados de cobertura dos outros workers. O diretorio temporario
    (_sandbox, criado na importacao do modulo) ja e isolado por worker porque
    cada worker e um processo separado.
    """
    worker_id = _get_worker_id(config)
    config._folha_worker_id = worker_id

    # Isolar COVERAGE_FILE por worker para nao sobrescrever dados de cobertura.
    cov_file = os.getenv("COVERAGE_FILE")
    if cov_file:
        cov_path = Path(cov_file)
        cov_file_worker = str(cov_path.parent / f"{cov_path.stem}-{worker_id}{cov_path.suffix}")
        os.environ["COVERAGE_FILE"] = cov_file_worker


if os.name == "nt":
    # Windows exige privilegio para criar symlinks (WinError 1314). Para nao
    # pular testes de seguranca de path, simulamos o link no proprio pathlib:
    # resolve()/is_symlink() passam a enxergar o destino registrado.
    _SYMLINK_MAP: dict[str, str] = {}
    _resolve_original = Path.resolve
    _is_symlink_original = Path.is_symlink
    _symlink_to_original = Path.symlink_to

    def _windows_resolve(self, *args, **kwargs):
        destino = _SYMLINK_MAP.get(str(self))
        if destino:
            return _resolve_original(Path(destino), *args, **kwargs)
        return _resolve_original(self, *args, **kwargs)

    def _windows_is_symlink(self):
        return str(self) in _SYMLINK_MAP or _is_symlink_original(self)

    def _windows_symlink_to(self, target, target_is_directory=False):
        alvo = Path(target).resolve(strict=False)
        _SYMLINK_MAP[str(self)] = str(alvo)
        if target_is_directory:
            self.mkdir(parents=True, exist_ok=True)
        else:
            self.parent.mkdir(parents=True, exist_ok=True)
            self.write_bytes(b"")
        return self

    _symlink_original = os.symlink

    def _windows_os_symlink(src, dst, target_is_directory=False):
        alvo = Path(dst)
        _windows_symlink_to(alvo, src, target_is_directory)
        return None

    Path.resolve = _windows_resolve
    Path.is_symlink = _windows_is_symlink
    Path.symlink_to = _windows_symlink_to
    os.symlink = _windows_os_symlink
    _sqlite_safety_module._WINDOWS_SYMLINK_MAP = _SYMLINK_MAP


_ANDROID_PORTAL_APK = "Portal-do-Funcionario-9.9.9-interno.99.apk"
_ANDROID_PONTO_APK = "Kiosque-Fixo-9.9.9-interno.99.apk"
_ANDROID_ASSETLINKS = [
    {
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": "br.com.dgfolha.synthetic",
            "sha256_cert_fingerprints": ["AA:" * 31 + "BB"],
        },
    }
]


def _write_synthetic_apk(path: Path, marker: bytes = b"synthetic-apk") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"PK\x03\x04" + marker)


def _write_synthetic_assetlinks(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_ANDROID_ASSETLINKS), encoding="utf-8")


def _prepare_android_catalog(root: Path) -> dict[str, Path]:
    """Cria catálogo/assetlinks sintéticos; nunca inspeciona a origem operacional."""
    apk_dir = root / "runtime" / "apk"
    catalog = {
        "assetlinks": root / "config" / "android_assetlinks.json",
        "portal": apk_dir / _ANDROID_PORTAL_APK,
        "ponto": apk_dir / _ANDROID_PONTO_APK,
    }
    _write_synthetic_apk(catalog["portal"])
    _write_synthetic_apk(catalog["ponto"], b"synthetic-ponto-apk")
    _write_synthetic_assetlinks(catalog["assetlinks"])
    return catalog


def _android_environment(catalog: dict[str, Path]) -> dict[str, str]:
    return {
        "FOLHA_PONTO_ANDROID_ASSETLINKS_FILE": str(catalog["assetlinks"]),
        "FOLHA_PONTO_ANDROID_APK_PATH": str(catalog["portal"]),
        "FOLHA_PONTO_ANDROID_APK_VERSION": "9.9.9-interno.99",
        "FOLHA_PONTO_ANDROID_APK_VERSION_CODE": "99",
        "FOLHA_PONTO_ANDROID_APK_PACKAGE_ID": "br.com.dgfolha.synthetic.portal",
        "FOLHA_PONTO_ANDROID_APK_RESPONSAVEL": "synthetic-pytest",
        "FOLHA_PONTO_ANDROID_APK_PATH_PONTO": str(catalog["ponto"]),
        "FOLHA_PONTO_ANDROID_APK_VERSION_PONTO": "9.9.9-interno.99",
        "FOLHA_PONTO_ANDROID_APK_VERSION_CODE_PONTO": "99",
        "FOLHA_PONTO_ANDROID_APK_PACKAGE_ID_PONTO": "br.com.dgfolha.synthetic.ponto",
        "FOLHA_PONTO_ANDROID_APK_RESPONSAVEL_PONTO": "synthetic-pytest",
        "FOLHA_PONTO_STRICT_APK_MIME": "0",
        "FOLHA_PONTO_MAX_APK_BYTES": "1048576",
    }


# Precisa anteceder a coleta: database.py resolve caminhos durante o import.
# FOLHA_PONTO_TMPDIR permite forçar uso de RAM disk (tmpfs) para testes mais rápidos.
_tmp_env = os.getenv("FOLHA_PONTO_TMPDIR")
if _tmp_env:
    _tmp_root = Path(_tmp_env)
    _tmp_root.mkdir(parents=True, exist_ok=True)
    _sandbox = tempfile.TemporaryDirectory(dir=str(_tmp_root), prefix="folha-pytest-")
else:
    _sandbox = tempfile.TemporaryDirectory(prefix="folha-pytest-")
_root = Path(_sandbox.name)
_android_catalog = _prepare_android_catalog(_root)
_sqlite_boundary = SQLiteTestBoundary(_root, Path(__file__).resolve().parents[1], os.getenv("COVERAGE_FILE"))
sys.addaudithook(_sqlite_boundary.audit)
# Senhas de teste nunca ficam no repositorio publico: geradas a cada execucao.
# Usadas por todos os testes via os.environ (ver tests/README ou AGENTS.md).
_SENHA_ADMIN_TESTE = "Adm-" + secrets.token_urlsafe(18) + "9!"
_SENHA_USUARIO_TESTE = "Usr-" + secrets.token_urlsafe(18) + "9!"
_SENHA_NOVA_TESTE = "Nov-" + secrets.token_urlsafe(18) + "9!"
_SENHA_DEMO_TESTE = "Dem-" + secrets.token_urlsafe(18) + "9!"

for _name, _value in {
    "FOLHA_PONTO_TESTING": "1",
    "FOLHA_PONTO_DB": str(_root / "bootstrap.db"),
    "FOLHA_PONTO_TABLET_DB": "",
    "FOLHA_PONTO_BACKUP_DIR": str(_root / "backup"),
    "FOLHA_PONTO_ALLOWED_PATH_ROOTS": os.pathsep.join(
        list(
            dict.fromkeys(
                [
                    tempfile.gettempdir(),
                    str(Path(tempfile.gettempdir()).parent),
                    str(Path(os.getenv("TMPDIR", "")).parent)
                    if os.getenv("TMPDIR")
                    else "",
                    str(Path(__file__).resolve().parents[1]),
                ]
            )
        )
    ),
    "FOLHA_PONTO_FIELD_KEY": "synthetic-pytest-field-key-2026-valid-32chars",
    "FOLHA_PONTO_PAIRING_KEY": "synthetic-pytest-pairing-key-2026-valid-32chars",
    "FOLHA_PONTO_SECRET": "synthetic-pytest-session-secret-2026",
    "FOLHA_PONTO_AUDIT_KEY": "synthetic-pytest-audit-key-32-characters",
    "FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD": _SENHA_ADMIN_TESTE,
    "FOLHA_PONTO_SENHA_TESTE": _SENHA_USUARIO_TESTE,
    "FOLHA_PONTO_SENHA_NOVA_TESTE": _SENHA_NOVA_TESTE,
    "FOLHA_PONTO_SENHA_DEMO_TESTE": _SENHA_DEMO_TESTE,
    "FOLHA_PONTO_DISABLE_REDIS": "1",
    # Suite faz muitos logins no mesmo IP; o limite de producao nao faz parte
    # destes contratos (o arquivo de tenant ja faz o mesmo ajuste local).
    "FOLHA_PONTO_LOGIN_RATE": "1000 per minute",
    "FOLHA_PONTO_API_LOGIN_RATE": "1000 per minute",
    "FOLHA_PONTO_DOCUMENTACAO_DIR": str(_root / "documentacao"),
    "FOLHA_PONTO_TABLET_DATA_KEY_FILE": str(_root / "tablet.keys.json"),
    "FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE": str(_root / "signature.keys.json"),
    "FOLHA_PONTO_SIGNATURE_PHOTO_DIR": str(_root / "signatures"),
    "FOLHA_PONTO_BRANDING_DIR": str(_root / "branding"),
    "FOLHA_PONTO_VAPID_PUBLIC": "",
    "FOLHA_PONTO_VAPID_PRIVATE": "",
    "FOLHA_PONTO_VAPID_CONTACT": "mailto:synthetic@example.invalid",
    **_android_environment(_android_catalog),
}.items():
    os.environ[_name] = _value

# Etapa 1: banco-modelo migrado uma vez por sessao; cada teste continua com
# set_db_path_for_testing + init_db e banco proprio. Instalado antes dos
# imports de servicos para alcancar tambem `from nucleo.database import init_db`.
_model_db_module.install(_sqlite_boundary, _root)
_route_cache.install()

# O serviço resolve o arquivo VAPID no import. Fixar também antes da coleta,
# sem inspecionar existência/conteúdo da chave operacional padrão.
_push_service = importlib.import_module("servicos.push_notification_service")
_push_service._VAPID_PATH = _root / "vapid-keys.json"

# O catálogo APK também tem fallbacks resolvidos no import. Fixar antes da
# coleta e permitir que a fixture por teste troque tudo para o tmp_path.
_android_apk_service = importlib.import_module("servicos.android_apk_service")
_android_apk_service.BASE_DIR = _root
_android_apk_service.DEFAULT_ANDROID_ASSETLINKS_PATH = _android_catalog["assetlinks"]
_android_apk_service.ANDROID_APK_DEFINITIONS["portal"]["fallback"] = _android_catalog["portal"]
_android_apk_service.ANDROID_APK_DEFINITIONS["ponto"]["fallback"] = _android_catalog["ponto"]
_apk_release_service = importlib.import_module("servicos.apk_release_service")
_apk_release_service.BASE_DIR = _root


def pytest_sessionstart(session):
    """Constroi o banco-modelo da Etapa 1 (uma vez por processo)."""
    _model_db_module.start_session(
        collectonly=bool(getattr(session.config.option, "collectonly", False))
    )


def pytest_sessionfinish(session, exitstatus):
    _model_db_module.finish_session()


@pytest.fixture(scope="session")
def sqlite_test_directory():
    """Registra diretório novo de fixture module/session antes de abrir SQLite."""
    return _sqlite_boundary.approve_directory


@pytest.fixture(autouse=True)
def caminhos_sinteticos(tmp_path, monkeypatch):
    """Isola os destinos com constantes históricas, sem substituir operações."""
    _sqlite_boundary.approve_directory(tmp_path)
    import nucleo.limite_pareamento as limite_pareamento

    monkeypatch.setenv("FOLHA_PONTO_DISABLE_SHARED_RATE_LIMIT", "1")
    limite_pareamento.reset_state_for_testing()
    import app
    import modelos.funcionarios_model as funcionarios
    import nucleo.database as database
    import nucleo.field_crypto as field_crypto
    import rotas.config_rotas as config
    import servicos.android_apk_service as android_apk
    import servicos.apk_release_service as apk_release
    import servicos.monitoring_service as monitoring
    import servicos.ponto_import_service as ponto_import
    import servicos.push_notification_service as push
    import servicos.tablet_piloto_db as tablet_db
    import servicos.tablet_piloto_service as tablet

    # A sessao corrente e por thread: sem isto, o usuario deixado por um teste
    # valeria no seguinte e o resultado dependeria da ordem de execucao.
    database.set_current_session(None, None, None)

    cfg = tmp_path / "config.ini"
    cfg.write_text("[server]\nsecret_key=synthetic-test-config-secret\n", encoding="utf-8")
    monkeypatch.setattr(app, "_CONFIG_PATH", str(cfg))
    monkeypatch.setattr(database, "_CONFIG_PATH", str(cfg))
    monkeypatch.setattr(field_crypto, "_CONFIG_PATH", str(cfg))
    trocar_nas_partes(monkeypatch, config, "CONFIG_PATH", cfg)
    monkeypatch.setattr(ponto_import, "CONFIG_PATH", cfg)
    monkeypatch.setattr(monitoring, "CONFIG_PATH", cfg)
    monkeypatch.setattr(funcionarios, "BASE_DIR", tmp_path)
    monkeypatch.setattr(funcionarios, "FUNCIONARIO_FOTO_DIR", tmp_path / "fotos")
    trocar_nas_partes(monkeypatch, tablet, "BIOMETRIA_DIR", tmp_path / "biometria")
    monkeypatch.setattr(tablet_db, "BASE_DIR", tmp_path)
    monkeypatch.setattr(tablet_db, "LEGACY_TABLET_DB_PATH", tmp_path / "legacy-tablet-synthetic.db")
    monkeypatch.setattr(push, "_VAPID_PATH", tmp_path / "vapid-keys.json")
    android_catalog = _prepare_android_catalog(tmp_path)
    for name, value in _android_environment(android_catalog).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(android_apk, "BASE_DIR", tmp_path)
    monkeypatch.setattr(android_apk, "DEFAULT_ANDROID_ASSETLINKS_PATH", android_catalog["assetlinks"])
    monkeypatch.setitem(android_apk.ANDROID_APK_DEFINITIONS["portal"], "fallback", android_catalog["portal"])
    monkeypatch.setitem(android_apk.ANDROID_APK_DEFINITIONS["ponto"], "fallback", android_catalog["ponto"])
    android_apk._cached_apk_sha256.cache_clear()
    monkeypatch.setattr(apk_release, "BASE_DIR", tmp_path)
    monkeypatch.setenv("FOLHA_PONTO_DOCUMENTACAO_DIR", str(tmp_path / "documentacao"))
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(tmp_path))
    monkeypatch.setenv("FOLHA_PONTO_BACKUP_DIR", str(tmp_path / "backup"))
    monkeypatch.setenv("FOLHA_PONTO_BRANDING_DIR", str(tmp_path / "branding"))
    yield
    limite_pareamento.reset_state_for_testing()


@pytest.fixture(scope="function")
def app():
    """Fixture padrão create_app(TESTING=True) para testes que precisam do app Flask."""
    from app import create_app
    return create_app({"TESTING": True, "WTF_CSRF_SSL_STRICT": False})
