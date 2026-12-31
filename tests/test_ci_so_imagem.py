import pytest

from scripts.ci_so_imagem import pode_pular

BUMP = [("M", "VERSION"), ("M", "CHANGELOG.md"), ("M", "README.md"), ("M", "k8s/deployment.yaml")]
K8S = "--- a/k\n+++ b/k\n-  image: folha-ponto:v3.3.25\n+  image: folha-ponto:v3.3.26\n"
ICONE = ("M", "static/branding/icon-512.png")


@pytest.mark.parametrize(
    ("mudancas", "diff_k8s", "esperado"),
    [
        ([ICONE], "", True),
        ([ICONE, *BUMP], K8S, True),
        ([ICONE, *BUMP], K8S + "+  privileged: true\n", False),
        ([ICONE, ("M", "app.py")], "", False),
        ([ICONE, ("M", "templates/base.html")], "", False),
        ([ICONE, ("M", ".github/workflows/ci.yml")], "", False),
        ([("A", "static/x.svg")], "", False),
        ([("D", "static/logo/a.png")], "", False),
        ([("M", "docs/A.md"), ("A", "docs/uso/tela.png"), ("M", "AGENTS.md"), *BUMP], K8S, True),
        ([("D", "docs/coverage.json"), ("D", "docs/MANUAL.html"), ("D", "AUDITORIA/x.md")], "", True),
        ([("M", "k8s/README.md"), ("M", ".github/pull_request_template.md")], "", True),
        ([("M", "docs/A.md"), ("M", "app.py")], "", False),
        ([("M", "docs/A.md"), ("M", "docker-compose.yml")], "", False),
        ([("M", "docs/A.md"), ("M", "k8s/deployment.yaml")], K8S + "+  privileged: true\n", False),
        ([("M", "docs/MANUAL.html")], "", False),
        ([("A", "docs/x.py")], "", False),
        ([("D", "AUDITORIA/x.json")], "", False),
        ([("M", ".opencode/agent/folha-facial.md")], "", False),
        ([("M", "tests/README.md")], "", False),
        ([("D", "docs")], "", False),
        ([("D", "README.md")], "", False),
        (BUMP, K8S, False),
        ([], "", False),
    ],
)
def test_so_pula_a_suite_quando_o_pr_so_troca_imagem_ou_documentacao(mudancas, diff_k8s, esperado):
    assert pode_pular(mudancas, diff_k8s) is esperado
