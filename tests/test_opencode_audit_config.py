"""Contrato estático do perfil OpenCode; não acessa auth.json nem chama LLMs."""

import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / ".opencode" / "opencode.json"
MODEL = "opencode/deepseek-v4.1-flash-free"
SMALL_MODEL = "opencode/inkling-2-small-free"
AGENTS = ("folha-coordenador", "folha-facial", "folha-ponto-banco", "folha-portal-analytics", "folha-qualidade-seguranca")
SKILLS = ("pytest-coverage-audit", "flask-security-audit", "sqlite-integrity", "facial-recognition-tests", "test-performance", "code-review", "handoff-documentation")


def test_execucao_free_catalogo_opencode_e_sem_snapshots_git():
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    assert config["model"] == MODEL
    assert config["small_model"] == SMALL_MODEL
    # Modelos gratuitos autorizados por pedido explícito; openai permanece
    # habilitado apenas como opção manual, sem fallback automático. nvidia
    # reabilitado por pedido explícito do usuário em 12/11/2026.
    assert config["enabled_providers"] == ["openai", "opencode", "nvidia"]
    assert config["snapshot"] is False
    assert config["default_agent"] == "folha-coordenador"
    assert all(agent["model"] == MODEL and agent["variant"] == "high" for agent in config["agent"].values())
    # GitHub reautorizado pelo usuário em 2026-11-16 (PRs e merges); guards
    # permanentes: sem force-push, sem reset --hard; demais permissões migradas
    # para allow com sudo/systemctl/docker em deny.
    assert config["permission"]["bash"]["git push --force*"] == "deny"
    assert config["permission"]["bash"]["git push -f*"] == "deny"
    assert config["permission"]["bash"]["git reset --hard*"] == "deny"
    assert "git *" not in config["permission"]["bash"]
    assert "gh *" not in config["permission"]["bash"]
    for name in ("build", "plan", "general", "explore", "title", "summary", "compaction"):
        assert config["agent"][name]["model"] == MODEL


@pytest.mark.parametrize("name", AGENTS)
def test_agente_declara_modelo_e_esforco_explicitamente(name):
    path = ROOT / ".opencode" / "agent" / f"{name}.md"
    document = path.read_text(encoding="utf-8")
    _empty, frontmatter, body = document.split("---", 2)
    agent = yaml.safe_load(frontmatter)
    assert agent["model"] == MODEL
    assert agent["variant"] == "high"
    assert agent["mode"] == ("primary" if name == "folha-coordenador" else "subagent")
    assert "WORKFLOW_AUDITORIA.md" in body
    if name != "folha-coordenador":
        assert agent["permission"]["bash"] == "deny"
        assert agent["permission"]["task"] == "deny"
        assert agent["permission"]["edit"]["*"] == "deny"


@pytest.mark.parametrize("name", SKILLS)
def test_skills_tem_contrato_de_seguranca_e_validacao(name):
    path = ROOT / ".opencode" / "skills" / name / "SKILL.md"
    document = path.read_text(encoding="utf-8")
    _empty, frontmatter, body = document.split("---", 2)
    metadata = yaml.safe_load(frontmatter)
    assert metadata["name"] == name
    assert metadata["description"]
    for heading in ("Objetivo", "Quando utilizar", "Procedimento", "Segurança", "Critérios de aceite", "Validações obrigatórias"):
        assert f"## {heading}" in body


def test_reservas_iniciais_nao_liberam_edicao_concorrente():
    registry = json.loads((ROOT / ".opencode" / "ownership.json").read_text(encoding="utf-8"))
    # ownership.json usa model_matrix_por_fase; validar estrutura esperada
    assert "model_matrix_por_fase" in registry
    assert registry["active_edit_leases"] == {}
    families = registry.get("candidate_test_families", {})
    # candidate_test_families pode não existir; se existir, validar
    if families:
        assert len(set(families.values())) == len(families)
        assert set(families) == {"folha-facial", "folha-ponto-banco", "folha-portal-analytics"}
