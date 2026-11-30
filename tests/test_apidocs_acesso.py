"""S-01: a documentação Swagger NÃO pode ser pública. Descobre as rotas reais pelo url_map
(evitando depender de '/apidocs' vs '/api/docs')."""
import re

import pytest

DOC_RULE = re.compile(r"(apidocs|apispec|swagger|/api/docs|flasgger_static)", re.I)


def _doc_paths(app):
    paths = set()
    for rule in app.url_map.iter_rules():
        if DOC_RULE.search(rule.rule) and "GET" in (rule.methods or ()) and "<" not in rule.rule:
            paths.add(rule.rule)
    return sorted(paths)


def test_existem_rotas_de_documentacao_mapeadas(app):
    assert _doc_paths(app), "nenhuma rota de docs encontrada: ajuste DOC_RULE ao nome real da rota"


def test_docs_nao_sao_publicas(app):
    anon = app.test_client()
    publicas = []
    for path in _doc_paths(app):
        if "flasgger_static" in path:        # assets estáticos do UI podem ser públicos
            continue
        resp = anon.get(path, follow_redirects=False)
        if resp.status_code == 200:
            publicas.append(path)
    assert not publicas, f"documentação acessível sem login: {publicas}"