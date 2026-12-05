"""Regressoes do isolamento de caminhos por tenant (A-01 multiempresa).

O contrato coberto aqui:

- sem ``FOLHA_PONTO_HOME``, os defaults historicos do projeto nao mudam;
- com ``FOLHA_PONTO_HOME``, banco, keyrings, fotos, VAPID e ``config.ini``
  passam a ser derivados da raiz do tenant;
- overrides explicitos (``FOLHA_PONTO_CONFIG_FILE`` e
  ``FOLHA_PONTO_VAPID_KEY_FILE``) vencem a raiz do tenant;
- as raizes aprovadas de banco/backup incluem o tenant e recusam outro tenant;
- dois processos com homes distintos nao compartilham nenhum caminho.

Os subprocessos usam ``FOLHA_PONTO_EAGER_APP=0`` para importar ``app`` sem
criar a aplicacao, banco ou arquivos. O import de ``nucleo.database`` executa
``_load_db_path`` (comportamento pre-existente) e cria somente ``dados`` e
``dados/backup``; o teste garante que esse efeito fica contido no tenant e que
nenhum arquivo (banco, keyring, VAPID, fotos, ``config.ini``) e criado.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

from nucleo import database_validation, paths

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

_TENANT_ENV_VARS = (
    "FOLHA_PONTO_HOME",
    "FOLHA_PONTO_CONFIG_FILE",
    "FOLHA_PONTO_VAPID_KEY_FILE",
    "FOLHA_PONTO_ALLOWED_PATH_ROOTS",
    "FOLHA_PONTO_DB",
    "FOLHA_PONTO_BACKUP_DIR",
    "FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE",
    "FOLHA_PONTO_SIGNATURE_PHOTO_DIR",
    "FOLHA_PONTO_TABLET_DATA_KEY_FILE",
    "FOLHA_PONTO_FACE_MODELS_DIR",
    "FOLHA_PONTO_DEMO_MODE",
    "FOLHA_PONTO_DEMO_DB",
    "FOLHA_PONTO_EAGER_APP",
)

_PROBE = textwrap.dedent(
    """
    import json

    import app as app_module
    import modelos.assinatura_model as assinatura
    import modelos.funcionarios_model as funcionarios
    import nucleo.database as database
    import nucleo.field_crypto as field_crypto
    import nucleo.signature_photo_crypto as spc
    import nucleo.tablet_data_crypto as tdc
    import rotas.config_rotas as config_rotas
    import servicos.monitoring_service as monitoring
    import servicos.ponto_import_service as ponto_import
    import servicos.push_notification_service as push
    import servicos.reconhecimento_facial_service as facial
    import servicos.tablet_piloto_db as tablet_db
    import servicos.tablet_piloto_service as tablet_service
    from nucleo import paths

    print(
        json.dumps(
            {
                "home": str(paths.tenant_home()) if paths.tenant_home() else None,
                "paths_data": str(paths.data_dir()),
                "paths_config": str(paths.config_dir()),
                "paths_config_file": str(paths.config_file()),
                "paths_vapid": str(paths.vapid_key_file()),
                "db": database._DEFAULT_DB_PATH,
                "backup_dir": database._DEFAULT_BACKUP_DIR,
                "database_config": database._CONFIG_PATH,
                "field_config": field_crypto._CONFIG_PATH,
                "app_config": app_module._CONFIG_PATH,
                "keyring_fotos": str(spc.DEFAULT_KEYRING_PATH),
                "photo_root": str(spc.DEFAULT_PHOTO_ROOT),
                "keyring_tablet": str(tdc.DEFAULT_KEYRING_PATH),
                "assinaturas": str(assinatura.ASSINATURAS_FOTO_DIR),
                "funcionarios": str(funcionarios.FUNCIONARIO_FOTO_DIR),
                "vapid": str(push._VAPID_PATH),
                "legacy_tablet": str(tablet_db.LEGACY_TABLET_DB_PATH),
                "biometria": str(tablet_service.BIOMETRIA_DIR),
                "modelos": str(facial.MODELOS_DIR),
                "ponto_import_config": str(ponto_import.CONFIG_PATH),
                "monitoring_config": str(monitoring.CONFIG_PATH),
                "config_rotas_config": str(config_rotas.CONFIG_PATH),
            },
            ensure_ascii=False,
        )
    )
    """
)


def _run_probe(home: Path | None, extra_env: dict[str, str] | None = None) -> dict[str, str]:
    env = os.environ.copy()
    for name in _TENANT_ENV_VARS:
        env.pop(name, None)
    env.pop("PYTEST_CURRENT_TEST", None)
    env.pop("PYTHONPATH", None)
    env["PYTHONPATH"] = str(_PROJECT_ROOT)
    env["FOLHA_PONTO_EAGER_APP"] = "0"
    env["FOLHA_PONTO_DISABLE_REDIS"] = "1"
    if home is not None:
        env["FOLHA_PONTO_HOME"] = str(home)
        # Impede que um .env local do projeto vaze para o subprocesso com
        # home sintetico: _load_local_env() so preenche variaveis ausentes
        # (getenv is None). Cada override aponta para o proprio caminho
        # esperado dentro do tenant, preservando os asserts abaixo.
        tenant_overrides = {
            "FOLHA_PONTO_CONFIG_FILE": str(home / "config.ini"),
            "FOLHA_PONTO_DB": str(home / "dados" / "folha_ponto.db"),
            "FOLHA_PONTO_BACKUP_DIR": str(home / "dados" / "backup"),
            "FOLHA_PONTO_VAPID_KEY_FILE": str(home / "dados" / "vapid_keys.json"),
            "FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE": str(
                home / "config" / "segredos" / "fotos_faciais.keys.json"
            ),
            "FOLHA_PONTO_SIGNATURE_PHOTO_DIR": str(
                home / "dados" / "assinaturas_espelho"
            ),
            "FOLHA_PONTO_TABLET_DATA_KEY_FILE": str(
                home / "config" / "segredos" / "tablet_dados.keys.json"
            ),
            "FOLHA_PONTO_FACE_MODELS_DIR": str(home / "dados" / "modelos_face"),
            "FOLHA_PONTO_ALLOWED_PATH_ROOTS": str(home),
            "FOLHA_PONTO_DEMO_MODE": "0",
            "FOLHA_PONTO_DEMO_DB": str(home / "dados" / "folha_ponto_demo.db"),
        }
        env.update(tenant_overrides)
    if extra_env:
        env.update(extra_env)
    completed = subprocess.run(
        [sys.executable, "-c", _PROBE],
        cwd=str(_PROJECT_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def _same_path(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(str(Path(left))) == os.path.normcase(str(Path(right)))


def _clear_tenant_env(monkeypatch) -> None:
    for name in _TENANT_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def _assert_import_side_effects_scoped(home: Path) -> None:
    """Importar os modulos so pode criar ``dados`` e ``dados/backup`` no home."""

    if not home.exists():
        return
    entries = sorted(
        path.relative_to(home).as_posix() for path in home.rglob("*")
    )
    assert entries == ["dados", "dados/backup"], entries
    assert not any(path.is_file() for path in home.rglob("*")), (
        "importar modulos criou arquivos no tenant"
    )


def test_sem_home_mantem_defaults_historicos(monkeypatch):
    _clear_tenant_env(monkeypatch)

    assert paths.tenant_home() is None
    assert paths.data_dir() == _PROJECT_ROOT / "dados"
    assert paths.config_dir() == _PROJECT_ROOT / "config"
    assert paths.config_file() == _PROJECT_ROOT / "config.ini"
    assert paths.vapid_key_file() == _PROJECT_ROOT / "dados" / "vapid_keys.json"
    assert paths.data_path("a", "b.db") == _PROJECT_ROOT / "dados" / "a" / "b.db"
    assert paths.config_path("segredos", "x.keys.json") == (
        _PROJECT_ROOT / "config" / "segredos" / "x.keys.json"
    )


def test_home_deriva_dados_config_e_vapid(monkeypatch, tmp_path):
    _clear_tenant_env(monkeypatch)
    home = tmp_path / "tenant-a"
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(home))

    assert paths.tenant_home() == home.resolve(strict=False)
    assert paths.data_dir() == home / "dados"
    assert paths.config_dir() == home / "config"
    assert paths.config_file() == home / "config.ini"
    assert paths.vapid_key_file() == home / "dados" / "vapid_keys.json"
    assert paths.data_path("folha_ponto.db") == home / "dados" / "folha_ponto.db"
    assert paths.config_path("segredos", "fotos_faciais.keys.json") == (
        home / "config" / "segredos" / "fotos_faciais.keys.json"
    )


def test_home_com_espacos_e_normalizado(monkeypatch, tmp_path):
    _clear_tenant_env(monkeypatch)
    home = tmp_path / "tenant-com-espacos"
    monkeypatch.setenv("FOLHA_PONTO_HOME", f"   {home}   ")

    assert paths.tenant_home() == home.resolve(strict=False)
    assert paths.data_dir() == home / "dados"


def test_home_vazio_ou_somente_espacos_e_ignorado(monkeypatch):
    _clear_tenant_env(monkeypatch)
    monkeypatch.setenv("FOLHA_PONTO_HOME", "   ")

    assert paths.tenant_home() is None
    assert paths.data_dir() == _PROJECT_ROOT / "dados"
    assert paths.config_file() == _PROJECT_ROOT / "config.ini"


def test_overrides_especificos_vencem_home(monkeypatch, tmp_path):
    _clear_tenant_env(monkeypatch)
    home = tmp_path / "tenant-a"
    config_file = tmp_path / "config-explicito.ini"
    vapid_file = tmp_path / "vapid-explicito.json"
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(home))
    monkeypatch.setenv("FOLHA_PONTO_CONFIG_FILE", str(config_file))
    monkeypatch.setenv("FOLHA_PONTO_VAPID_KEY_FILE", str(vapid_file))

    assert paths.config_file() == config_file.resolve(strict=False)
    assert paths.vapid_key_file() == vapid_file.resolve(strict=False)
    assert paths.data_dir() == home / "dados"
    assert paths.config_dir() == home / "config"


def test_overrides_especificos_sem_home(monkeypatch, tmp_path):
    _clear_tenant_env(monkeypatch)
    config_file = tmp_path / "config-explicito.ini"
    vapid_file = tmp_path / "vapid-explicito.json"
    monkeypatch.setenv("FOLHA_PONTO_CONFIG_FILE", str(config_file))
    monkeypatch.setenv("FOLHA_PONTO_VAPID_KEY_FILE", str(vapid_file))

    assert paths.config_file() == config_file.resolve(strict=False)
    assert paths.vapid_key_file() == vapid_file.resolve(strict=False)
    assert paths.data_dir() == _PROJECT_ROOT / "dados"
    assert paths.config_dir() == _PROJECT_ROOT / "config"


def test_approved_roots_sem_home_e_sem_override(monkeypatch):
    _clear_tenant_env(monkeypatch)

    assert database_validation._approved_path_roots() == (_PROJECT_ROOT.resolve(),)


def test_approved_roots_com_home_aceita_banco_do_tenant_e_recusa_outro(monkeypatch, tmp_path):
    _clear_tenant_env(monkeypatch)
    home_a = tmp_path / "tenant-a"
    home_b = tmp_path / "tenant-b"
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(home_a))

    assert database_validation._approved_path_roots() == (home_a.resolve(strict=False),)

    db_a = home_a / "dados" / "folha_ponto.db"
    resolved = database_validation.validate_managed_path(str(db_a), kind="database")
    assert _same_path(resolved, db_a)
    backup_a = home_a / "dados" / "backup"
    assert _same_path(
        database_validation.validate_managed_path(str(backup_a), kind="backup"),
        backup_a,
    )

    db_b = home_b / "dados" / "folha_ponto.db"
    try:
        database_validation.validate_managed_path(str(db_b), kind="database")
    except ValueError as exc:
        assert "fora das raizes" in str(exc)
    else:  # pragma: no cover - falha explicita se o isolamento regredir
        raise AssertionError("banco de outro tenant foi aceito")


def test_approved_roots_override_explicito_tem_precedencia_sobre_home(monkeypatch, tmp_path):
    _clear_tenant_env(monkeypatch)
    home = tmp_path / "tenant-a"
    explicit = tmp_path / "explicit-root"
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(home))
    monkeypatch.setenv("FOLHA_PONTO_ALLOWED_PATH_ROOTS", str(explicit))

    assert database_validation._approved_path_roots() == (explicit.resolve(strict=False),)
    allowed_db = explicit / "dados" / "folha_ponto.db"
    assert _same_path(
        database_validation.validate_managed_path(str(allowed_db), kind="database"),
        allowed_db,
    )

    home_db = home / "dados" / "folha_ponto.db"
    try:
        database_validation.validate_managed_path(str(home_db), kind="database")
    except ValueError:
        pass
    else:  # pragma: no cover - override explicito deve substituir o home
        raise AssertionError("home foi aceito apesar do override explicito")


def test_subprocessos_isolam_banco_keyrings_fotos_vapid_e_config(tmp_path):
    home_a = tmp_path / "tenant-a"
    home_b = tmp_path / "tenant-b"

    result_a = _run_probe(home_a)
    result_b = _run_probe(home_b)

    _assert_import_side_effects_scoped(home_a)
    _assert_import_side_effects_scoped(home_b)

    for result, home in ((result_a, home_a), (result_b, home_b)):
        resolved_home = home.resolve(strict=False)
        assert _same_path(result["home"], resolved_home)
        for key, value in result.items():
            if key == "home":
                continue
            assert Path(value).resolve(strict=False).is_relative_to(resolved_home), (
                f"{key} fora do tenant: {value}"
            )
        assert _same_path(result["db"], resolved_home / "dados" / "folha_ponto.db")
        assert _same_path(
            result["backup_dir"], resolved_home / "dados" / "backup"
        )
        assert _same_path(result["database_config"], resolved_home / "config.ini")
        assert _same_path(result["app_config"], resolved_home / "config.ini")
        assert _same_path(result["field_config"], resolved_home / "config.ini")
        assert _same_path(result["ponto_import_config"], resolved_home / "config.ini")
        assert _same_path(result["monitoring_config"], resolved_home / "config.ini")
        assert _same_path(result["config_rotas_config"], resolved_home / "config.ini")
        assert _same_path(
            result["keyring_fotos"],
            resolved_home / "config" / "segredos" / "fotos_faciais.keys.json",
        )
        assert _same_path(
            result["keyring_tablet"],
            resolved_home / "config" / "segredos" / "tablet_dados.keys.json",
        )
        assert _same_path(
            result["photo_root"], resolved_home / "dados" / "assinaturas_espelho"
        )
        assert _same_path(
            result["assinaturas"], resolved_home / "dados" / "assinaturas_espelho"
        )
        assert _same_path(
            result["funcionarios"], resolved_home / "dados" / "funcionarios_fotos"
        )
        assert _same_path(result["vapid"], resolved_home / "dados" / "vapid_keys.json")
        assert _same_path(
            result["legacy_tablet"],
            resolved_home / "dados" / "ponto_tablet_piloto.db",
        )
        assert _same_path(
            result["biometria"], resolved_home / "dados" / "tablet_biometria"
        )
        assert _same_path(result["modelos"], resolved_home / "dados" / "modelos_face")

    values_a = {value for key, value in result_a.items() if key != "home"}
    values_b = {value for key, value in result_b.items() if key != "home"}
    assert values_a.isdisjoint(values_b), "tenants compartilharam caminhos"
    project = _PROJECT_ROOT.resolve(strict=False)
    for value in values_a | values_b:
        assert not Path(value).resolve(strict=False).is_relative_to(project)


def test_subprocesso_sem_home_reproduz_defaults_e_respeita_overrides(tmp_path):
    config_override = tmp_path / "config-override.ini"
    vapid_override = tmp_path / "vapid-override.json"

    result = _run_probe(
        None,
        {
            "FOLHA_PONTO_CONFIG_FILE": str(config_override),
            "FOLHA_PONTO_VAPID_KEY_FILE": str(vapid_override),
        },
    )

    assert result["home"] is None
    assert _same_path(result["db"], _PROJECT_ROOT / "dados" / "folha_ponto.db")
    assert _same_path(result["backup_dir"], _PROJECT_ROOT / "dados" / "backup")
    assert _same_path(
        result["keyring_fotos"],
        _PROJECT_ROOT / "config" / "segredos" / "fotos_faciais.keys.json",
    )
    assert _same_path(
        result["keyring_tablet"],
        _PROJECT_ROOT / "config" / "segredos" / "tablet_dados.keys.json",
    )
    assert _same_path(
        result["photo_root"], _PROJECT_ROOT / "dados" / "assinaturas_espelho"
    )
    assert _same_path(
        result["assinaturas"], _PROJECT_ROOT / "dados" / "assinaturas_espelho"
    )
    assert _same_path(
        result["funcionarios"], _PROJECT_ROOT / "dados" / "funcionarios_fotos"
    )
    assert _same_path(
        result["legacy_tablet"], _PROJECT_ROOT / "dados" / "ponto_tablet_piloto.db"
    )
    assert _same_path(
        result["biometria"], _PROJECT_ROOT / "dados" / "tablet_biometria"
    )
    assert _same_path(result["modelos"], _PROJECT_ROOT / "dados" / "modelos_face")

    for key in (
        "database_config",
        "field_config",
        "app_config",
        "ponto_import_config",
        "monitoring_config",
        "config_rotas_config",
        "paths_config_file",
    ):
        assert _same_path(result[key], config_override), key
    assert _same_path(result["vapid"], vapid_override)
    assert _same_path(result["paths_vapid"], vapid_override)
