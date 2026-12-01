"""Catraca de nomes acessíveis nos templates e contratos do detector.

O orçamento é por arquivo e usa igualdade: uma regressão falha, e uma melhoria
também pede a redução explícita do orçamento no mesmo commit. Arquivos novos ou
não listados têm orçamento zero.
"""

from html.parser import HTMLParser
from pathlib import Path

from tools.check_form_labels import check

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "templates"

# E2a zerou analytics/gestao.html (28) e analytics/gestao_avancada.html (26).
# E2b zerou perfil.html (21), configuracoes.html (18) e funcionarios.html (14).
# Os 50 casos restantes são dívida real medida, não uma meta aceitável: cada
# sublote seguinte deve reduzir estes números até o mapa ficar vazio.
BASELINE_POR_ARQUIVO = {
    "analytics/_filtros_avancados.html": 4,
    "analytics/dashboard_executivo.html": 4,
    "analytics/impactos.html": 1,
    "analytics/onboarding.html": 2,
    "auditoria.html": 4,
    "avisos_portal.html": 6,
    "contingencia.html": 2,
    "dashboard_clima_mes.html": 2,
    "fechamento_guiado.html": 2,
    "funcionario_app_perfil.html": 1,
    "logs.html": 4,
    "ponto.html": 3,
    "ponto_pendencias.html": 2,
    "relatorios.html": 3,
    "tablet_piloto_admin.html": 5,
    "usuarios.html": 4,
    "vales.html": 1,
}


def _problemas_por_arquivo() -> dict[str, list[str]]:
    return {
        path.relative_to(TEMPLATES).as_posix(): problemas
        for path in sorted(TEMPLATES.rglob("*.html"))
        if (problemas := check(path))
    }


def test_campos_com_nome_acessivel():
    problemas = _problemas_por_arquivo()
    contagens = {nome: len(mensagens) for nome, mensagens in problemas.items()}
    detalhes = "\n".join(
        mensagem for mensagens in problemas.values() for mensagem in mensagens
    )
    assert contagens == BASELINE_POR_ARQUIVO, (
        "A catraca por arquivo mudou; corrija regressões ou reduza o orçamento "
        f"após corrigir os campos.\n{detalhes}"
    )
    assert sum(contagens.values()) == 50


def test_detector_aceita_label_nested_aria_e_tipos_nao_editaveis(tmp_path):
    template = tmp_path / "validos.html"
    template.write_text(
        """
        <label>Nome <input id="nome"></label>
        <label for="setor">Setor</label><select id="setor"></select>
        <textarea aria-label="Observação"></textarea>
        <input aria-labelledby="titulo-campo">
        <input title="Código">
        <input type="hidden"><input type="submit"><input type="button">
        <label for="acao">Ação</label><button id="acao">Executar</button>
        <label for="campo-{{ item.id }}">Dinâmico</label>
        """,
        encoding="utf-8",
    )
    assert check(template) == []


def test_detector_encontra_campos_sem_nome_e_label_fantasma(tmp_path):
    template = tmp_path / "invalidos.html"
    template.write_text(
        """
        <input id="somente-placeholder" placeholder="CPF">
        <select id="setor"></select>
        <label>Rótulo visual sem associação</label><input id="nome">
        <label for="id-inexistente">Fantasma</label>
        """,
        encoding="utf-8",
    )
    problemas = check(template)
    assert len(problemas) == 4
    assert any("somente-placeholder" in item and "só placeholder" in item for item in problemas)
    assert any("<select id=setor>" in item for item in problemas)
    assert any("<input id=nome>" in item for item in problemas)
    assert any('for="id-inexistente"' in item for item in problemas)


def test_cpf_cnpj_do_e2b_tem_teclado_numerico_e_autocomplete_desligado():
    esperados = {
        "configuracoes.html": {"cfg-cnpj"},
        "funcionarios.html": {"mf-cpf", "mf-cnpj"},
        "perfil.html": {"ep-cpf", "ep-cnpj"},
    }

    class AttrsPorId(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.attrs: dict[str, dict[str, str]] = {}

        def handle_starttag(self, tag, attrs) -> None:
            values = {key: value or "" for key, value in attrs}
            if element_id := values.get("id"):
                self.attrs[element_id] = values

    for nome, ids in esperados.items():
        parser = AttrsPorId()
        parser.feed((TEMPLATES / nome).read_text(encoding="utf-8"))
        for field_id in ids:
            attrs = parser.attrs[field_id]
            assert attrs["inputmode"] == "numeric", (nome, field_id)
            assert attrs["autocomplete"] == "off", (nome, field_id)
