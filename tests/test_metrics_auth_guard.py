"""Guard estático: endpoint Prometheus não pode ficar anônimo.

O runtime de métricas exige ``prometheus_client`` (presente no CI); este teste
não depende da lib e garante, por AST, que a view registrada em ``/metrics``
carrega o decorator de permissão ``system.metrics``.
"""

import ast
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app.py"


def _metrics_view():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            if not isinstance(deco, ast.Call):
                continue
            func = deco.func
            if isinstance(func, ast.Attribute) and func.attr == "route":
                args = [a.value for a in deco.args if isinstance(a, ast.Constant)]
                if "/metrics" in args:
                    return node
    raise AssertionError("view de /metrics não encontrada em app.py")


def test_metrics_exige_permissao_system_metrics():
    view = _metrics_view()
    decorators = []
    for deco in view.decorator_list:
        func = deco.func if isinstance(deco, ast.Call) else deco
        if isinstance(func, ast.Name):
            decorators.append(func.id)
        elif isinstance(func, ast.Attribute):
            decorators.append(func.attr)
    assert "permission_required" in decorators
    chamadas = [
        deco
        for deco in view.decorator_list
        if isinstance(deco, ast.Call)
        and isinstance(deco.func, ast.Name)
        and deco.func.id == "permission_required"
    ]
    assert chamadas, "permission_required deve ser aplicado com argumento"
    args = [a.value for a in chamadas[0].args if isinstance(a, ast.Constant)]
    assert "system.metrics" in args


def test_metrics_nao_e_rota_publica_por_lista_explicita():
    # Nenhum outro decorator pode marcar a view como pública.
    view = _metrics_view()
    for deco in view.decorator_list:
        func = deco.func if isinstance(deco, ast.Call) else deco
        nome = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
        assert nome not in {"public", "anon", "csrf_exempt", "login_exempt"}, nome
