"""Testes do versionamento automático (build info, health, login, bump tool).

Cobre 100% de nucleo/build_info.py e os novos campos de /api/v1/system/health
e do rodapé do login (versão + branch + commit), alem do scripts/bump_version.py.
Dados sintéticos em tmp_path; nenhuma regra de negócio alterada.
"""

import importlib.util
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "synthetic-pytest-audit-key-32-characters")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

from nucleo import build_info  # noqa: E402


def _app():
    from app import create_app
    from nucleo.database import init_db, set_db_path_for_testing

    d = tempfile.mkdtemp()
    set_db_path_for_testing(os.path.join(d, "t.db"))
    init_db()
    return create_app({"TESTING": True})


def _load_bump_tool():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = importlib.util.spec_from_file_location(
        "bump_version_tool", os.path.join(root, "scripts", "bump_version.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ============================================================================
# nucleo/build_info.py — 100% linhas/branches
# ============================================================================
def test_git_dir_diretorio(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    assert build_info._git_dir(str(tmp_path)) == str(git)


def test_git_dir_arquivo_gitdir_absoluto(tmp_path):
    real = tmp_path / "real_git"
    real.mkdir()
    (tmp_path / ".git").write_text(f"gitdir: {real}\n", encoding="utf-8")
    assert build_info._git_dir(str(tmp_path)) == str(real)


def test_git_dir_arquivo_gitdir_relativo(tmp_path):
    real = tmp_path / "real_git"
    real.mkdir()
    (tmp_path / ".git").write_text("gitdir: real_git\n", encoding="utf-8")
    assert build_info._git_dir(str(tmp_path)) == str(real)


def test_git_dir_arquivo_sem_gitdir(tmp_path):
    (tmp_path / ".git").write_text("outra coisa\n", encoding="utf-8")
    assert build_info._git_dir(str(tmp_path)) == ""


def test_git_dir_arquivo_gitdir_inexistente(tmp_path):
    (tmp_path / ".git").write_text("gitdir: /nao/existe/xyz\n", encoding="utf-8")
    assert build_info._git_dir(str(tmp_path)) == ""


def test_git_dir_ausente(tmp_path):
    assert build_info._git_dir(str(tmp_path)) == ""


def test_git_dir_arquivo_erro_leitura(monkeypatch, tmp_path):
    (tmp_path / ".git").write_text("gitdir: x\n", encoding="utf-8")

    def _boom(*a, **kw):
        raise OSError("sem permissao")

    monkeypatch.setattr(build_info, "open", _boom, raising=False)
    assert build_info._git_dir(str(tmp_path)) == ""


def test_read_build_info_ausente(tmp_path):
    assert build_info.read_build_info(str(tmp_path)) == {}


def test_read_build_info_json_invalido(tmp_path):
    (tmp_path / ".build_info.json").write_text("{nao eh json", encoding="utf-8")
    assert build_info.read_build_info(str(tmp_path)) == {}


def test_read_build_info_nao_dict(tmp_path):
    (tmp_path / ".build_info.json").write_text("[1, 2]", encoding="utf-8")
    assert build_info.read_build_info(str(tmp_path)) == {}


def test_read_build_info_ok(tmp_path):
    (tmp_path / ".build_info.json").write_text(
        json.dumps({"version": "1.2.3", "commit": "abc1234", "branch": "main"}),
        encoding="utf-8",
    )
    assert build_info.read_build_info(str(tmp_path)) == {
        "version": "1.2.3",
        "commit": "abc1234",
        "branch": "main",
    }


def test_read_app_version_arquivo(tmp_path):
    (tmp_path / "VERSION").write_text("4.5.6\n", encoding="utf-8")
    assert build_info.read_app_version(str(tmp_path)) == "4.5.6"


def test_read_app_version_arquivo_vazio_usa_build_info(tmp_path):
    (tmp_path / "VERSION").write_text("  \n", encoding="utf-8")
    (tmp_path / ".build_info.json").write_text('{"version": "7.7.7"}', encoding="utf-8")
    assert build_info.read_app_version(str(tmp_path)) == "7.7.7"


def test_read_app_version_sem_arquivo_sem_build_info(tmp_path):
    assert build_info.read_app_version(str(tmp_path)) == build_info.FALLBACK_APP_VERSION


def test_read_app_version_build_info_sem_version(tmp_path):
    (tmp_path / ".build_info.json").write_text('{"commit": "abc1234"}', encoding="utf-8")
    assert build_info.read_app_version(str(tmp_path)) == build_info.FALLBACK_APP_VERSION


def test_read_head_ok_e_erro(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    assert build_info._read_head(str(git)) == "ref: refs/heads/main"
    assert build_info._read_head(str(tmp_path / "vazio")) == ""


def test_resolve_commit_ref_arquivo(tmp_path):
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "refs" / "heads" / "main").write_text("abc1234567890\n", encoding="utf-8")
    assert build_info._resolve_commit_from_ref(str(git), "refs/heads/main") == "abc1234"


def test_resolve_commit_packed_refs(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "packed-refs").write_text(
        "# pack\nzzz9999 refs/heads/outra\nabc1234567 refs/heads/main\n", encoding="utf-8"
    )
    assert build_info._resolve_commit_from_ref(str(git), "refs/heads/main") == "abc1234"


def test_resolve_commit_packed_refs_sem_match(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "packed-refs").write_text("# pack\nabc1234 refs/heads/outra\n", encoding="utf-8")
    assert build_info._resolve_commit_from_ref(str(git), "refs/heads/main") == ""


def test_resolve_commit_sem_arquivo_sem_packed(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    assert build_info._resolve_commit_from_ref(str(git), "refs/heads/main") == ""


def test_resolve_commit_packed_erro_leitura(monkeypatch, tmp_path):
    git = tmp_path / ".git"
    git.mkdir()

    class _RealOpen:
        def __init__(self):
            self.chamadas = 0

        def __call__(self, path, *a, **kw):
            self.chamadas += 1
            if self.chamadas == 1:
                raise OSError("ref sumiu")
            raise OSError("packed tambem")

    monkeypatch.setattr(build_info, "open", _RealOpen(), raising=False)
    assert build_info._resolve_commit_from_ref(str(git), "refs/heads/main") == ""


def test_common_git_dir_sem_arquivo(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    assert build_info._common_git_dir(str(git)) == str(git)


def test_common_git_dir_vazio(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "commondir").write_text("  \n", encoding="utf-8")
    assert build_info._common_git_dir(str(git)) == str(git)


def test_common_git_dir_relativo(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    common = tmp_path / "common"
    common.mkdir()
    (git / "commondir").write_text("../common\n", encoding="utf-8")
    assert build_info._common_git_dir(str(git)) == str(common)


def test_common_git_dir_erro_leitura(monkeypatch, tmp_path):
    git = tmp_path / ".git"
    git.mkdir()

    def _boom(*a, **kw):
        raise OSError("sem commondir")

    monkeypatch.setattr(build_info, "open", _boom, raising=False)
    assert build_info._common_git_dir(str(git)) == str(git)


def test_resolve_commit_ref_no_commondir_do_worktree(tmp_path):
    # worktree: .git/arquivo -> gitdir do worktree; refs ficam no commondir
    common = tmp_path / "common"
    (common / "refs" / "heads").mkdir(parents=True)
    (common / "refs" / "heads" / "teste").write_text("abc1234567890\n", encoding="utf-8")
    wt = tmp_path / "wt"
    git_wt = wt / ".git"
    git_wt.mkdir(parents=True)
    (git_wt / "commondir").write_text("../../common\n", encoding="utf-8")
    assert build_info._resolve_commit_from_ref(str(git_wt), "refs/heads/teste") == "abc1234"


def test_resolve_commit_ref_packed_no_commondir(tmp_path):
    common = tmp_path / "common"
    common.mkdir()
    (common / "packed-refs").write_text(
        "# pack\nabc1234567 refs/heads/teste\n", encoding="utf-8"
    )
    wt = tmp_path / "wt"
    git_wt = wt / ".git"
    git_wt.mkdir(parents=True)
    (git_wt / "commondir").write_text(str(common) + "\n", encoding="utf-8")
    assert build_info._resolve_commit_from_ref(str(git_wt), "refs/heads/teste") == "abc1234"


def test_commit_head_direto(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("deadbeef987654321\n", encoding="utf-8")
    assert build_info.read_git_commit_short(str(tmp_path)) == "deadbee"


def test_commit_ref_resolvida(tmp_path):
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/teste\n", encoding="utf-8")
    (git / "refs" / "heads" / "teste").write_text("abc1234567890\n", encoding="utf-8")
    assert build_info.read_git_commit_short(str(tmp_path)) == "abc1234"


def test_commit_ref_nao_resolvida_cai_build_info(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("ref: refs/heads/sumida\n", encoding="utf-8")
    (tmp_path / ".build_info.json").write_text('{"commit": "cafe1234567"}', encoding="utf-8")
    assert build_info.read_git_commit_short(str(tmp_path)) == "cafe123"


def test_commit_head_vazio_cai_build_info(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("", encoding="utf-8")
    (tmp_path / ".build_info.json").write_text('{"commit": "cafe1234567"}', encoding="utf-8")
    assert build_info.read_git_commit_short(str(tmp_path)) == "cafe123"


def test_commit_sem_git_usa_build_info(tmp_path):
    (tmp_path / ".build_info.json").write_text('{"commit": "cafe1234567"}', encoding="utf-8")
    assert build_info.read_git_commit_short(str(tmp_path)) == "cafe123"


def test_commit_sem_git_sem_build_info(tmp_path):
    assert build_info.read_git_commit_short(str(tmp_path)) == ""


def test_branch_ref_heads(tmp_path):
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/teste\n", encoding="utf-8")
    assert build_info.read_git_branch(str(tmp_path)) == "teste"


def test_branch_head_destacado(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("abc1234567890\n", encoding="utf-8")
    assert build_info.read_git_branch(str(tmp_path)) == "detached"


def test_branch_head_vazio_cai_build_info(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("", encoding="utf-8")
    (tmp_path / ".build_info.json").write_text('{"branch": "main"}', encoding="utf-8")
    assert build_info.read_git_branch(str(tmp_path)) == "main"


def test_branch_sem_git_sem_build_info(tmp_path):
    assert build_info.read_git_branch(str(tmp_path)) == ""


def test_worktree_state_packaged_sem_git(tmp_path):
    assert build_info.read_git_worktree_state(str(tmp_path)) == "packaged"


def test_worktree_state_clean_dirty_unknown_erro(monkeypatch, tmp_path):
    git = tmp_path / ".git"
    git.mkdir()

    class _R:
        def __init__(self, rc, out):
            self.returncode = rc
            self.stdout = out

    monkeypatch.setattr(build_info.subprocess, "run", lambda *a, **kw: _R(0, ""))
    assert build_info.read_git_worktree_state(str(tmp_path)) == "clean"
    monkeypatch.setattr(build_info.subprocess, "run", lambda *a, **kw: _R(0, " M x\n"))
    assert build_info.read_git_worktree_state(str(tmp_path)) == "dirty"
    monkeypatch.setattr(build_info.subprocess, "run", lambda *a, **kw: _R(1, ""))
    assert build_info.read_git_worktree_state(str(tmp_path)) == "unknown"

    def _boom(*a, **kw):
        raise OSError("git fora")

    monkeypatch.setattr(build_info.subprocess, "run", _boom)
    assert build_info.read_git_worktree_state(str(tmp_path)) == "unknown"


# ============================================================================
# Health e login expõem version/commit/branch
# ============================================================================
def test_health_anonimo_nao_expoe_commit_nem_branch():
    app = _app()
    resp = app.test_client().get("/api/v1/system/health")
    assert resp.status_code in {200, 503}
    data = resp.get_json()["data"]
    assert data["status"] in {"ok", "degraded"}
    assert isinstance(data["version"], str) and data["version"]
    assert "commit" not in data
    assert "branch" not in data


def test_health_com_permissao_inclui_commit_e_branch(monkeypatch):
    import rotas.system_rotas as system_rotas

    monkeypatch.setattr(system_rotas, "has_permission", lambda permission: permission == "system.metrics")
    app = _app()
    resp = app.test_client().get("/api/v1/system/health")
    data = resp.get_json()["data"]
    assert isinstance(data["commit"], str)
    assert isinstance(data["branch"], str)


def test_login_mostra_versao_e_detalhe_de_build_so_para_admin(monkeypatch):
    """PT-01: anonimo ve so a versao; branch/commit ficam para admin autenticado."""
    from flask import render_template, session

    import app as modulo

    app = _app()
    monkeypatch.setattr(modulo, "APP_VERSION", "9.9.9")
    monkeypatch.setattr(modulo, "APP_BRANCH", "teste-sintetico")
    monkeypatch.setattr(modulo, "APP_COMMIT_SHORT", "abc1234")
    html = app.test_client().get("/login").get_data(as_text=True)
    assert "v9.9.9" in html
    assert "teste-sintetico" not in html
    assert "commit abc1234" not in html
    assert "github.com" not in html
    with app.test_request_context("/login"):
        session.update(logged_in=True, role="admin")
        html = render_template("login.html", error=None)
    assert "teste-sintetico" in html
    assert "commit abc1234" in html
    assert "github.com" in html


def test_login_sem_branch_nao_quebra(monkeypatch):
    import app as modulo

    app = _app()
    monkeypatch.setattr(modulo, "APP_BRANCH", "")
    monkeypatch.setattr(modulo, "APP_COMMIT_SHORT", "")
    html = app.test_client().get("/login").get_data(as_text=True)
    assert "v" + modulo.APP_VERSION in html
    assert "commit " not in html.split("iniciado")[0]


# ============================================================================
# scripts/bump_version.py
# ============================================================================
def _repo_sintetico(tmp_path):
    (tmp_path / "VERSION").write_text("3.3.1\n", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text("## antigo\n\n- coisa\n", encoding="utf-8")
    (tmp_path / "README.md").write_text(
        "- Versão: arquivo `VERSION` (3.3.1)\n", encoding="utf-8"
    )
    k8s = tmp_path / "k8s"
    k8s.mkdir()
    (k8s / "deployment.yaml").write_text(
        '    app.kubernetes.io/version: "1.0.0"\n'
        "        image: folha-ponto:latest\n"
        "        image: folha-ponto:v1.0.0\n",
        encoding="utf-8",
    )
    return tmp_path


def test_bump_tool_aplica_patch(tmp_path):
    tool = _load_bump_tool()
    root = _repo_sintetico(tmp_path)
    rc = tool.main(["--root", str(root), "--part", "patch", "--pr", "170", "--title", "feat: x"])
    assert rc == 0
    assert (root / "VERSION").read_text(encoding="utf-8").strip() == "3.3.2"
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    assert changelog.startswith("## 3.3.2 - ")
    assert "(PR #170)" in changelog and "- feat: x" in changelog
    assert "(3.3.2)" in (root / "README.md").read_text(encoding="utf-8")
    yaml = (root / "k8s" / "deployment.yaml").read_text(encoding="utf-8")
    assert 'app.kubernetes.io/version: "3.3.2"' in yaml
    assert yaml.count("image: folha-ponto:v3.3.2") == 2


def test_bump_tool_idempotente_por_pr(tmp_path):
    tool = _load_bump_tool()
    root = _repo_sintetico(tmp_path)
    assert tool.main(["--root", str(root), "--pr", "171", "--title", "a"]) == 0
    antes = (root / "VERSION").read_text(encoding="utf-8")
    # segunda execução com o mesmo PR não muda nada
    assert tool.main(["--root", str(root), "--pr", "171", "--title", "a"]) == 0
    assert (root / "VERSION").read_text(encoding="utf-8") == antes
    # PR diferente bumpia de novo
    assert tool.main(["--root", str(root), "--pr", "172", "--title", "b"]) == 0
    assert (root / "VERSION").read_text(encoding="utf-8").strip() == "3.3.3"


def test_bump_tool_partes_e_version_invalida(tmp_path):
    tool = _load_bump_tool()
    root = _repo_sintetico(tmp_path)
    assert tool.main(["--root", str(root), "--part", "minor"]) == 0
    assert (root / "VERSION").read_text(encoding="utf-8").strip() == "3.4.0"
    assert tool.main(["--root", str(root), "--part", "major"]) == 0
    assert (root / "VERSION").read_text(encoding="utf-8").strip() == "4.0.0"
    (root / "VERSION").write_text("abc\n", encoding="utf-8")
    try:
        tool.read_version(root)
    except ValueError:
        pass
    else:
        raise AssertionError("VERSION inválido deveria levantar ValueError")
