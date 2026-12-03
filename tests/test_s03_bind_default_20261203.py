"""S-03 (2026-12-03): bind padrao local-only e override explicito.

Contrato verificado:

- sem ``FOLHA_PONTO_HOST``, ``app.main()`` escuta em ``127.0.0.1`` (Waitress e
  caminho HTTPS/Flask);
- ``FOLHA_PONTO_HOST`` continua soberano quando definido (LAN/container);
- o modo demonstracao mantem seu proprio contrato (localhost por padrao);
- os manifests de container (Dockerfile, docker-compose, K8s) declaram
  ``FOLHA_PONTO_HOST=0.0.0.0`` explicitamente, porque dentro do container o
  bind local nao seria alcancavel pelo mapeamento de portas/Service;
- ``.env.example`` documenta o padrao local.
"""

from __future__ import annotations

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def _limpar_env(monkeypatch):
    for nome in (
        "FOLHA_PONTO_HOST",
        "FOLHA_PONTO_DEMO_HOST",
        "FOLHA_PONTO_DEMO_ALLOW_LAN",
        "FOLHA_PONTO_DEV_HOST",
    ):
        monkeypatch.delenv(nome, raising=False)
    monkeypatch.setenv("FOLHA_PONTO_PORT", "5050")


def _preparar_waitress(monkeypatch):
    import waitress

    import app as app_module

    chamado: dict[str, object] = {}

    def fake_serve(application, host, port, threads, **kwargs):
        chamado.update(host=host, port=port, threads=threads)

    monkeypatch.setattr(waitress, "serve", fake_serve)
    monkeypatch.setattr(app_module, "_should_use_waitress", lambda: True)
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: object())
    monkeypatch.setattr(app_module, "_start_watchdog_ping", lambda **k: None)
    monkeypatch.setattr(app_module, "_sd_notify", lambda *a, **k: None)
    return app_module, chamado


def test_waitress_sem_host_usa_127_0_0_1(monkeypatch):
    _limpar_env(monkeypatch)
    app_module, chamado = _preparar_waitress(monkeypatch)
    monkeypatch.setattr(app_module, "is_demo_mode_enabled", lambda: False)

    app_module.main()

    assert chamado["host"] == "127.0.0.1"


def test_waitress_host_explicito_soberano(monkeypatch):
    _limpar_env(monkeypatch)
    monkeypatch.setenv("FOLHA_PONTO_HOST", "0.0.0.0")
    app_module, chamado = _preparar_waitress(monkeypatch)
    monkeypatch.setattr(app_module, "is_demo_mode_enabled", lambda: False)

    app_module.main()

    assert chamado["host"] == "0.0.0.0"


def test_https_sem_host_usa_127_0_0_1(monkeypatch):
    _limpar_env(monkeypatch)
    import app as app_module

    chamado: dict[str, object] = {}

    class FakeApp:
        def run(self, **kwargs):
            chamado.update(kwargs)

    monkeypatch.setattr(app_module, "_ssl_context", lambda: ("cert.pem", "key.pem"))
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: FakeApp())
    monkeypatch.setattr(app_module, "_start_watchdog_ping", lambda **k: None)
    monkeypatch.setattr(app_module, "_sd_notify", lambda *a, **k: None)

    app_module.main()

    assert chamado["host"] == "127.0.0.1"
    assert chamado["ssl_context"] == ("cert.pem", "key.pem")


def test_https_host_explicito_soberano(monkeypatch):
    _limpar_env(monkeypatch)
    monkeypatch.setenv("FOLHA_PONTO_HOST", "10.20.30.40")
    import app as app_module

    chamado: dict[str, object] = {}

    class FakeApp:
        def run(self, **kwargs):
            chamado.update(kwargs)

    monkeypatch.setattr(app_module, "_ssl_context", lambda: ("cert.pem", "key.pem"))
    monkeypatch.setattr(app_module, "get_app", lambda *a, **k: FakeApp())
    monkeypatch.setattr(app_module, "_start_watchdog_ping", lambda **k: None)
    monkeypatch.setattr(app_module, "_sd_notify", lambda *a, **k: None)

    app_module.main()

    assert chamado["host"] == "10.20.30.40"


def _declara_host_externo(texto: str) -> bool:
    direto = re.search(r"FOLHA_PONTO_HOST[\"']?\s*[:=]\s*[\"']?0\.0\.0\.0", texto)
    k8s = re.search(
        r"name:\s*FOLHA_PONTO_HOST\s*\n\s*value:\s*[\"']?0\.0\.0\.0", texto
    )
    return bool(direto or k8s)


def test_container_e_k8s_declaram_bind_externo_explicito():
    for relativo in ("Dockerfile", "docker-compose.yml", "k8s/deployment.yaml"):
        texto = (RAIZ / relativo).read_text(encoding="utf-8")
        assert _declara_host_externo(texto), (
            f"{relativo} precisa de FOLHA_PONTO_HOST=0.0.0.0 explicito: "
            "o padrao da aplicacao e local-only"
        )


def test_env_example_documenta_padrao_local():
    texto = (RAIZ / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"^FOLHA_PONTO_HOST=127\.0\.0\.1$", texto, re.M)
    assert "0.0.0.0" in texto  # instrucao para LAN


def test_service_windows_nao_forca_host_local_nem_externo():
    """O servico Windows herda o .env; nao deve sobrescrever o host.

    Garantir que o bind nao seja fixado no codigo do servico: a decisao fica no
    .env (producao usa 0.0.0.0 explicitamente) e o padrao da app e local-only.
    """
    texto = (RAIZ / "scripts/windows/windows_service.py").read_text(encoding="utf-8")
    assert "FOLHA_PONTO_HOST" not in texto
