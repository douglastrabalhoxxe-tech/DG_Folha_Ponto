"""E6 — contratos da infraestrutura ESLint e do portão de zero erros."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_dependencias_e_scripts_sao_reproduziveis():
    package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    assert package["private"] is True
    assert package["devDependencies"] == {
        "axe-core": "4.14.1",
        "eslint": "9.39.5",
        "globals": "17.15.0",
    }
    assert package["scripts"]["lint:js"] == "eslint static/js"
    assert package["scripts"]["lint:js:errors"] == "eslint static/js --quiet"
    assert (ROOT / "package-lock.json").is_file()


def test_regras_de_erro_e_globais_reais_permanecem_ativas():
    config = (ROOT / "eslint.config.js").read_text(encoding="utf-8")
    for rule in (
        "no-undef",
        "no-implied-eval",
        "no-eval",
        "no-new-func",
        "no-script-url",
        "no-redeclare",
        "no-restricted-properties",
    ):
        assert f"'{rule}'" in config
    assert "'no-undef': 'error'" in config
    assert "'no-undef': 'off'" not in config
    assert "property: '__nativeFetch'" in config
    assert "allow: ['warn', 'error']" in config
    # Não se pode apagar a árvore analisada para obter zero erros.
    assert "files: ['static/js/**/*.js']" in config
    assert "ignores: ['static/js/vendor/**', 'node_modules/**', '.opencode/**']" in config
    assert "static/js/pages/**" not in config.split("ignores:", 1)[1].split("]", 1)[0]
    for name in (
        "appReadJson",
        "showConfirm",
        "showPrompt",
        "bootstrap",
        "construirUrlAnalytics",
        "editFunc",
        "editVale",
    ):
        assert f"{name}:" in config


def test_ci_instala_o_lockfile_e_exige_zero_erros():
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "name: JavaScript (ESLint)" in workflow
    assert "node-version: \"22\"" in workflow
    assert "run: npm ci" in workflow
    assert "run: npm run lint:js:errors" in workflow
    run_lines = [line for line in workflow.splitlines() if line.strip().startswith("run:")]
    assert all("--max-warnings=0" not in line for line in run_lines)
