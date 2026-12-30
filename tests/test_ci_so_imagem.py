import pytest

from scripts.ci_so_imagem import so_imagem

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
        (BUMP, K8S, False),
        ([], "", False),
    ],
)
def test_so_pula_a_suite_quando_o_pr_so_troca_imagem(mudancas, diff_k8s, esperado):
    assert so_imagem(mudancas, diff_k8s) is esperado
