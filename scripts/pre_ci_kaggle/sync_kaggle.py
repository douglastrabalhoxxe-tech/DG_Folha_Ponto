#!/usr/bin/env python3
"""
sync_kaggle.py - pré-CI no Kaggle com guardrails rígidos.

Regras obrigatórias deste fluxo:
  1. NUNCA executar nem fazer push a partir da `main` (ou `master`). Trabalhe sempre na branch `teste`
     (configurável em TEST_BRANCH).
  2. NUNCA pular testes: qualquer `skipped` ou `xfailed` reprova a execução.
  3. Só faz `git push` (e opcionalmente merge do PR via `--merge-pr`) se 100% dos testes passarem,
     sem testes pulados e atingindo a cobertura mínima.

Comandos principais:
  python sync_kaggle.py --setup                      # confere/configura credenciais do Kaggle (1x)
  python sync_kaggle.py --dry-run                    # monta .kaggle_stage/ e audita arquivos pesados
  python sync_kaggle.py --run                        # envia + roda no Kaggle + valida resultados
  python sync_kaggle.py --run --push                 # ... + git push na branch teste se tudo passar
  python sync_kaggle.py --run --push --merge-pr      # ... + faz merge e fecha o PR aberto (requer `gh` CLI)
  python sync_kaggle.py --clean                      # remove .kaggle_stage/ local

Códigos de saída: 0 = passou | 1 = falhou / regra violada.
"""
from __future__ import annotations

import argparse
import contextlib
import fnmatch
import getpass
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
import webbrowser
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

# ───────────────────────── CONFIG (edite aqui) ─────────────────────────
KAGGLE_USER = os.environ.get("KAGGLE_USERNAME", "douglasgonzaga")
DATASET_SLUG = "dg-folha-ponto-pre-ci-src"
DATASET_TITLE = "DG Folha Ponto Pre-CI"
KERNEL_SLUG = "dg-folha-ponto-pre-ci"
COV_TARGETS = ("app", "nucleo", "servicos", "modelos", "rotas")
COV_TARGET = ",".join(COV_TARGETS)
MIN_COV = 100                     # acompanha o gate canônico de linhas e branches
MAXFAIL = 50                      # aborta a suíte após N falhas (economiza tempo)

TEST_BRANCH = "teste"             # branch obrigatória de trabalho/validação
FORBIDDEN_BRANCHES = {"main", "master"}
LARGE_FILE_WARN_MB = 10.0         # avisa sobre arquivos individuais grandes no pacote
MAX_FILE_BYTES = 50 * 1024 * 1024

EXCLUDE_DIRS = {
    ".git", ".venv", "venv", "env", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tox", ".nox", "node_modules", "htmlcov", ".idea", ".vscode",
    ".kaggle_stage", "dados", "runtime", "logs", "log", "dist", "build", "tools",
    "segredos", "secrets", "ssh_keys",
}
EXCLUDE_PATHS = {
    ".opencode",
    "config/cloudflared",
    "config/segredos",
    "config/ssl",
}
EXCLUDE_GLOBS = [
    "*.pyc", "*.pyo", "*.db*", "*.sqlite*", "*.dmp", "*.enc", "*.backup*",
    ".coverage", ".coverage.*", "coverage.xml",
    ".env", ".env.*", "config.ini", "config.*.ini", "*.pem", "*.key", "*.p12", "*.pfx",
    "*.jks", "*.keystore", "*.crt", "*.cer", "*.asc", "*.dmp",
]
KEEP_NAMES = {".env.example", ".env.sample", ".env.template"}
FORBIDDEN_NAMES = {"kaggle.json", "access_token", "credentials.json", "service.json", "auth.json"}
SECRET_PATTERNS = (
    re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(rb"gh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(rb"github_pat_[A-Za-z0-9_]{30,}"),
    re.compile(rb"KGAT_[A-Za-z0-9_-]{20,}"),
    re.compile(rb"AKIA[0-9A-Z]{16}"),
)
# ───────────────────────────────────────────────────────────────────────

STAGE_NAME = ".kaggle_stage"
SKIP_CI_RE = re.compile(r"\[(skip ci|ci skip|no ci|skip actions|actions skip)\]", re.I)
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
ROOT: Path = Path.cwd()


# ───────────────────────── helpers ─────────────────────────
def git(*args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} falhou:\n{r.stderr.strip()}")
    return r.stdout


def kaggle(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    cli = shutil.which("kaggle")
    if not cli:
        executable = "kaggle.exe" if os.name == "nt" else "kaggle"
        candidate = Path(sys.executable).parent / executable
        if candidate.is_file():
            cli = str(candidate)
    if not cli:
        raise SystemExit("CLI 'kaggle' não encontrada. Instale com: pip install kaggle")
    r = subprocess.run([cli, *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=ENV)
    if check and r.returncode != 0:
        raise SystemExit(f"kaggle {' '.join(args)} falhou:\n{r.stdout}\n{r.stderr}")
    return r


def archive_path_allowed(name: str) -> bool:
    path = PurePosixPath(name)
    if "\\" in name or path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        return False
    normalized = path.as_posix()
    if any(part in EXCLUDE_DIRS for part in path.parts):
        return False
    if any(normalized == prefix or normalized.startswith(prefix + "/") for prefix in EXCLUDE_PATHS):
        return False
    if path.name in FORBIDDEN_NAMES:
        return False
    return path.name in KEEP_NAMES or not any(
        fnmatch.fnmatch(path.name, pattern) for pattern in EXCLUDE_GLOBS
    )


def contains_secret(data: bytes) -> bool:
    return any(pattern.search(data) for pattern in SECRET_PATTERNS)


def ensure_local_ignore() -> None:
    """Requer .kaggle_stage no .gitignore versionado."""
    ignore = ROOT / ".gitignore"
    if not ignore.is_file() or ".kaggle_stage/" not in ignore.read_text(encoding="utf-8"):
        raise SystemExit("Adicione .kaggle_stage/ ao .gitignore antes de executar.")


def remote_url() -> str | None:
    try:
        url = git("remote", "get-url", "origin").strip()
    except SystemExit:
        return None
    m = re.search(r"github\.com[:/]+([^/]+)/(.+?)(?:\.git)?/?$", url)
    return f"https://github.com/{m.group(1)}/{m.group(2)}.git" if m else url


def validate_branch_policy(required_branch: str | None) -> str:
    """Bloqueia qualquer operação na main/master e exige a branch de teste configurada."""
    branch = git("rev-parse", "--abbrev-ref", "HEAD", check=False).strip() or "unknown"
    if branch in ("HEAD", "unknown"):
        raise SystemExit("REGRA VIOLADA: HEAD destacado (detached). Faça checkout da branch de teste antes.")
    if branch in FORBIDDEN_BRANCHES:
        raise SystemExit(
            f"REGRA VIOLADA: operação proibida na branch '{branch}'. "
            f"Mude para a branch '{required_branch or TEST_BRANCH}' (git checkout -b {required_branch or TEST_BRANCH})."
        )
    if required_branch and branch != required_branch:
        raise SystemExit(
            f"REGRA VIOLADA: branch atual é '{branch}', mas a política exige '{required_branch}'. "
            f"Use `git checkout {required_branch}` ou ajuste --branch."
        )
    return branch


# ───────────────────────── credenciais do Kaggle ─────────────────────────
KAGGLE_DIR = Path(os.environ.get("KAGGLE_CONFIG_DIR") or (Path.home() / ".kaggle"))
CRED_JSONS = [KAGGLE_DIR / "kaggle.json", Path.home() / ".config" / "kaggle" / "kaggle.json"]
TOKEN_FILE = KAGGLE_DIR / "access_token"
USER_FILE = KAGGLE_DIR / "pre_ci_user.txt"
SETTINGS_URL = "https://www.kaggle.com/settings"
YES = ("", "s", "sim", "y", "yes")


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)


def _ask(msg: str, secret: bool = False) -> str:
    return (getpass.getpass(msg) if secret else input(msg)).strip()


def saved_user() -> str | None:
    try:
        return USER_FILE.read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def find_credentials() -> tuple[str | None, str | None]:
    if os.environ.get("KAGGLE_API_TOKEN"):
        return "variável KAGGLE_API_TOKEN", os.environ.get("KAGGLE_USERNAME")
    if os.environ.get("KAGGLE_USERNAME") and os.environ.get("KAGGLE_KEY"):
        return "variáveis KAGGLE_USERNAME/KAGGLE_KEY", os.environ["KAGGLE_USERNAME"]
    for p in CRED_JSONS:
        d = _read_json(p)
        if d.get("key"):
            return str(p), d.get("username")
    try:
        tok = TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        tok = ""
    if tok:
        ENV["KAGGLE_API_TOKEN"] = tok
        return str(TOKEN_FILE), None
    return None, None


def prompt_credentials() -> str | None:
    if not sys.stdin.isatty():
        raise SystemExit("Sem credenciais do Kaggle e sem terminal interativo. Defina KAGGLE_API_TOKEN, "
                         "ou crie ~/.kaggle/kaggle.json (kaggle.com/settings > API) e rode de novo.")
    print("\n[auth] Não encontrei um token de API do Kaggle válido neste computador.")
    print("       Estar logado no site não basta: a CLI usa um token próprio (kaggle.com/settings > API).")
    if _ask("       Abrir a página de configurações no navegador agora? [S/n] ").lower() in YES:
        webbrowser.open(SETTINGS_URL)
    raw = _ask("       Cole o token (KGAT_..., key de 32 caracteres ou o JSON do kaggle.json): ", secret=True)
    user = None
    if raw.startswith("{"):
        try:
            d = json.loads(raw)
        except ValueError:
            raise SystemExit("JSON inválido.") from None
        user, key = d.get("username"), d.get("key")
        if not (user and key):
            raise SystemExit("O JSON precisa ter 'username' e 'key'.")
        ENV["KAGGLE_USERNAME"], ENV["KAGGLE_KEY"] = user, key
        target, content = KAGGLE_DIR / "kaggle.json", json.dumps({"username": user, "key": key})
    elif raw.startswith("KGAT_"):
        ENV["KAGGLE_API_TOKEN"] = raw
        target, content = TOKEN_FILE, raw
    elif re.fullmatch(r"[0-9a-fA-F]{32}", raw):
        user = _ask("       Seu usuário do Kaggle (o que aparece em kaggle.com/<usuario>): ")
        if not user:
            raise SystemExit("Usuário vazio.")
        ENV["KAGGLE_USERNAME"], ENV["KAGGLE_KEY"] = user, raw
        target, content = KAGGLE_DIR / "kaggle.json", json.dumps({"username": user, "key": raw})
    else:
        raise SystemExit("Formato de token não reconhecido.")
    if _ask(f"       Salvar em {target} (permissão restrita) para as próximas vezes? [S/n] ").lower() in YES:
        _write_private(target, content)
        print(f"       salvo em {target}")
    return user


def _auth_ok() -> subprocess.CompletedProcess:
    return kaggle("datasets", "list", "--mine", check=False)


def ensure_auth() -> str:
    src, user = find_credentials()
    if src:
        print(f"[auth] usando credenciais já cadastradas: {src}")
    else:
        user = prompt_credentials()
    r = _auth_ok()
    if r.returncode != 0:
        print("[auth] o Kaggle recusou as credenciais (expiradas/revogadas?): "
              + (r.stderr or r.stdout).strip()[-200:])
        user = prompt_credentials() or user
        if _auth_ok().returncode != 0:
            raise SystemExit("Credenciais ainda inválidas. Gere um token novo em kaggle.com/settings.")
    if not (KAGGLE_USER or user):
        m = re.search(r"username\W+([A-Za-z0-9_.-]+)", kaggle("config", "view", check=False).stdout or "", re.I)
        user = m.group(1) if m and m.group(1).lower() not in ("none", "null") else None
    user = KAGGLE_USER or user or saved_user()
    if not user:
        if not sys.stdin.isatty():
            raise SystemExit("Não descobri seu usuário: defina KAGGLE_USER no script ou a env KAGGLE_USERNAME.")
        user = _ask("[auth] Seu usuário do Kaggle (o que aparece em kaggle.com/<usuario>): ")
        if not user:
            raise SystemExit("Usuário vazio.")
    if user != saved_user():
        _write_private(USER_FILE, user)
    print(f"[auth] OK, usuário: {user}")
    return user


def offline_user() -> str:
    _, u = find_credentials()
    return KAGGLE_USER or u or saved_user() or "SEU_USUARIO_KAGGLE"


# ───────────────────────── empacotamento ─────────────────────────
def build_stage(args, branch):
    commit = git("rev-parse", "HEAD").strip()
    if git("status", "--porcelain").strip():
        raise SystemExit("Árvore suja: commit obrigatório")
    nonce = uuid.uuid4().hex
    stage = ROOT / STAGE_NAME / nonce
    ds, kn = stage / "dataset", stage / "kernel"
    ds.mkdir(parents=True)
    kn.mkdir()
    raw = subprocess.check_output(["git", "archive", "--format=tar", commit], cwd=ROOT, timeout=120)
    with tarfile.open(fileobj=io.BytesIO(raw)) as src, tarfile.open(ds / "project.tar.gz", "w:gz") as dst:
        files = []
        for m in src:
            if m.isdir():
                continue
            if not m.isfile():
                raise SystemExit("Arquivo não regular: " + m.name)
            if not archive_path_allowed(m.name):
                continue
            if m.size > MAX_FILE_BYTES:
                raise SystemExit("Arquivo acima de 50 MiB: " + m.name)
            if m.size > LARGE_FILE_WARN_MB * 1024 * 1024:
                print(f"[aviso] arquivo grande incluído ({m.size / 1024 / 1024:.1f} MiB): {m.name}")
            source = src.extractfile(m)
            if source is None:
                raise SystemExit("Não foi possível ler arquivo do commit: " + m.name)
            data = source.read()
            if contains_secret(data):
                raise SystemExit("Possível segredo: " + m.name)
            dst.addfile(m, io.BytesIO(data))
            files.append(m.name)
    if not files:
        raise SystemExit("Pacote vazio")
    meta = {"nonce": nonce, "commit": commit, "branch": branch, "dirty": False,
            "cov_target": args.cov_target, "min_cov": args.min_cov, "maxfail": MAXFAIL,
            "n_files": len(files), "created_at": datetime.now(UTC).isoformat(),
            "archive_sha256": hashlib.sha256((ds / "project.tar.gz").read_bytes()).hexdigest()}
    print("Arquivos do pacote:", *files, sep="\n")
    (ds / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (ds / "dataset-metadata.json").write_text(json.dumps({
        "title": DATASET_TITLE, "id": f"{KAGGLE_USER}/{DATASET_SLUG}",
        "licenses": [{"name": "other"}],
    }, indent=2), encoding="utf-8")

    runner = Path(__file__).with_name("kaggle_runner.py").read_text(encoding="utf-8")
    placeholder = 'EXPECTED_NONCE = "__NONCE__"\nEXPECTED_HASH = "__HASH__"'
    if placeholder not in runner:
        raise SystemExit("kaggle_runner.py precisa conter placeholders de nonce e hash.")
    runner = runner.replace(
        placeholder,
        f'EXPECTED_NONCE = "{nonce}"\nEXPECTED_HASH = "{meta["archive_sha256"]}"',
    )
    (kn / "runner.py").write_text(runner, encoding="utf-8")
    (kn / "kernel-metadata.json").write_text(json.dumps({
        "id": f"{KAGGLE_USER}/{KERNEL_SLUG}", "title": KERNEL_SLUG, "code_file": "runner.py",
        "language": "python", "kernel_type": "script", "is_private": "true",
        "enable_gpu": "false", "enable_tpu": "false", "enable_internet": "true",
        "dataset_sources": [f"{KAGGLE_USER}/{DATASET_SLUG}"],
        "competition_sources": [], "kernel_sources": [], "model_sources": [],
    }, indent=2), encoding="utf-8")
    return ds, kn, meta


# ───────────────────────── Kaggle ─────────────────────────
def upload_dataset(ds: Path, message: str) -> None:
    ref = f"{KAGGLE_USER}/{DATASET_SLUG}"
    r = kaggle("datasets", "version", "-p", str(ds), "-m", message, "--dir-mode", "skip", check=False)
    if r.returncode != 0:
        print("[kaggle] 'datasets version' falhou; tentando criar o dataset (1ª vez)...")
        c = kaggle("datasets", "create", "-p", str(ds), "--dir-mode", "skip", check=False)
        if c.returncode != 0:
            raise SystemExit(f"Falha ao enviar dataset.\n--version--\n{r.stdout}{r.stderr}\n"
                             f"--create--\n{c.stdout}{c.stderr}")
    print(f"[kaggle] dataset enviado: {ref} (privado por padrão)")
    time.sleep(8)
    t0 = time.time()
    while time.time() - t0 < 900:
        out = (kaggle("datasets", "status", ref, check=False).stdout or "").strip().lower()
        if "ready" in out:
            return
        if "error" in out or "fail" in out:
            raise SystemExit(f"Dataset com erro de processamento: {out}")
        print(f"  dataset: {out or 'processando...'}")
        time.sleep(8)
    raise SystemExit("Timeout esperando o dataset ficar 'ready'.")


def fetch_output(kref: str, dest: Path) -> dict | None:
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    kaggle("kernels", "output", kref, "-p", str(dest), check=False)
    f = dest / "result.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            return None
    return None


def wait_result(kref: str, nonce: str, dest: Path, timeout_s: int) -> dict:
    t0, terminal_hits = time.time(), 0
    time.sleep(20)
    while time.time() - t0 < timeout_s:
        st = (kaggle("kernels", "status", kref, check=False).stdout or "").lower()
        state = "running"
        if "complete" in st:
            state = "complete"
        elif "error" in st or "fail" in st or "cancel" in st:
            state = "error"
        print(f"  [{int(time.time() - t0):>4}s] {st.strip() or '...'}")
        if state == "running":
            terminal_hits = 0
        else:
            res = fetch_output(kref, dest)
            if res and res.get("nonce") == nonce:
                return res
            terminal_hits += 1
            if terminal_hits >= 6:
                return {"ok": False, "error": f"kernel terminou ({state}) sem result.json deste run; "
                                              f"veja o log no Kaggle"}
        time.sleep(20)
    return {"ok": False, "error": "timeout aguardando o kernel"}


def run_on_kaggle(nonce: str, kn: Path, dest: Path, timeout_min: int) -> dict:
    kref = f"{KAGGLE_USER}/{KERNEL_SLUG}"
    for attempt in range(1, 4):
        print(f"[kaggle] enviando/rodando kernel (tentativa {attempt})...")
        kaggle("kernels", "push", "-p", str(kn))
        res = wait_result(kref, nonce, dest, timeout_min * 60)
        if res.get("stale"):
            print("  dataset ainda não propagou para o kernel; tentando de novo em 30s")
            time.sleep(30)
            continue
        return res
    return {"ok": False, "error": "dataset desatualizado após 3 tentativas"}


def show_result(res: dict, dest: Path) -> None:
    out = dest / "pytest_output.txt"
    lines = out.read_text(encoding="utf-8", errors="replace").splitlines() if out.exists() else []
    counts = res.get("test_counts") or {}
    print("\n" + "=" * 70)
    if res.get("ok"):
        print(f"PASSOU no Kaggle | {res.get('summary')} | cobertura {res.get('coverage')}% "
              f"linhas / {res.get('branch_coverage')}% branches "
              f"| skipped={counts.get('skipped', 0)} | {res.get('duration_s')}s")
    else:
        print("FALHOU no Kaggle:")
        if res.get("error"):
            print("  Motivo:", res["error"])
        if res.get("pytest_exit") is not None:
            print("  Exit code:", res["pytest_exit"])
        for ln in lines[-60:]:
            print("  " + ln)
    print(f"(artefatos: {dest})")
    print("=" * 70)


# ───────────────────────── push local + merge PR ─────────────────────────
def validate_result(meta, res):
    import math
    counts = res.get("test_counts") or {}
    cov = res.get("coverage")
    branch_cov = res.get("branch_coverage")
    if not (res.get("ok") is True and type(res.get("pytest_exit")) is int and res["pytest_exit"] == 0
            and all(res.get(k) == meta[k] for k in ("nonce", "commit", "archive_sha256", "branch"))
            and type(counts.get("tests")) is int and counts["tests"] > 0
            and all(type(counts.get(k)) is int and counts[k] == 0 for k in ("failures", "errors", "skipped", "xfailed", "xpassed", "deselected"))
            and type(cov) in (int, float) and math.isfinite(cov) and meta["min_cov"] <= cov <= 100
            and type(branch_cov) in (int, float) and math.isfinite(branch_cov)
            and meta["min_cov"] <= branch_cov <= 100
            and not res.get("skip_violation")):
        raise SystemExit("Resultado inválido: operação bloqueada")


def local_push_and_merge(meta, res, merge_pr):
    validate_result(meta, res)
    validate_branch_policy("teste")
    if git("rev-parse", "HEAD").strip() != meta["commit"] or git("status", "--porcelain").strip():
        raise SystemExit("HEAD ou árvore alterada")
    subprocess.run(["git", "push", "origin", meta["commit"] + ":refs/heads/teste"], cwd=ROOT, check=True, timeout=120)
    if merge_pr:
        fields = "number,state,baseRefName,headRefName,headRefOid,isCrossRepository"
        pr = json.loads(subprocess.check_output(["gh", "pr", "view", "teste", "--json", fields], cwd=ROOT, timeout=60))
        if not (pr["state"] == "OPEN" and pr["baseRefName"] == "main" and pr["headRefName"] == "teste" and pr["headRefOid"] == meta["commit"] and pr["isCrossRepository"] is False):
            raise SystemExit("PR incompatível")
        subprocess.run(["gh", "pr", "merge", str(pr["number"]), "--merge", "--match-head-commit", meta["commit"]], cwd=ROOT, check=True, timeout=120)

# ───────────────────────── main ─────────────────────────
def main() -> int:
    global ROOT, KAGGLE_USER
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setup", action="store_true", help="só confere/configura as credenciais do Kaggle")
    ap.add_argument("--clean", action="store_true", help="apaga a pasta .kaggle_stage/ local e sai")
    ap.add_argument("--dry-run", action="store_true", help="só monta .kaggle_stage/ e verifica regras")
    ap.add_argument("--run", action="store_true", help="roda o runner no Kaggle e espera o resultado")
    ap.add_argument("--push", action="store_true", help="git push local se todos os testes passarem (implica --run)")
    ap.add_argument("--merge-pr", action="store_true", help="após --push, faz merge e fecha o PR via `gh` CLI")
    ap.add_argument("--cov-target", default=COV_TARGET, help=f"pacote alvo de cobertura (padrão: {COV_TARGET})")
    ap.add_argument("--min-cov", type=int, default=MIN_COV, help=f"cobertura mínima %% (padrão: {MIN_COV})")
    ap.add_argument("--timeout-min", type=int, default=90, help="espera máxima pelo kernel (padrão 90)")
    ap.add_argument("-m", "--message", help="mensagem da versão do dataset")
    args = ap.parse_args()

    if args.merge_pr:
        args.push = True
    if args.push:
        args.run = True

    r = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    ROOT = Path(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip() else Path.cwd()
    ensure_local_ignore()

    if args.clean:
        shutil.rmtree(ROOT / STAGE_NAME, ignore_errors=True)
        print(f"[clean] {STAGE_NAME}/ removido.")
        return 0

    if args.setup:
        ensure_auth()
        return 0

    required_branch = TEST_BRANCH
    branch = validate_branch_policy(required_branch)

    if args.push and git("status", "--porcelain").strip():
        raise SystemExit("--push exige árvore limpa (commit antes). Evita enviar algo diferente do testado.")
    KAGGLE_USER = offline_user() if args.dry_run else ensure_auth()

    if not MIN_COV <= args.min_cov <= 100 or args.timeout_min <= 0 or args.cov_target != COV_TARGET:
        raise SystemExit("Configuração inválida")
    ds, kn, meta = build_stage(args, branch)
    if args.dry_run:
        print(f"[dry-run] conferido em {ROOT / STAGE_NAME} (branch '{branch}'). Nada foi enviado.")
        return 0

    if not args.run:
        raise SystemExit("Use --run ou --dry-run")
    msg = args.message or f"{meta['branch']}@{meta['commit'][:8]} {meta['created_at'][:19]}Z"
    if input("Confirma envio privado dos arquivos revisados ao Kaggle? [sim/N] ").strip().lower() != "sim":
        raise SystemExit("Envio não autorizado")
    upload_dataset(ds, msg)


    dest = ds.parent / "result"
    res = run_on_kaggle(meta["nonce"], kn, dest, args.timeout_min)
    show_result(res, dest)
    validate_result(meta, res)
    if args.push:
        local_push_and_merge(meta, res, args.merge_pr)
    return 0


if __name__ == "__main__":
    lock = Path(tempfile.gettempdir()) / "pre_ci_kaggle_global.lock"
    try:
        lock.mkdir()
    except FileExistsError:
        raise SystemExit(
            "Execução concorrente ou lock residual: verifique antes de remover " + str(lock)
        ) from None
    try:
        sys.exit(main())
    finally:
        lock.rmdir()
