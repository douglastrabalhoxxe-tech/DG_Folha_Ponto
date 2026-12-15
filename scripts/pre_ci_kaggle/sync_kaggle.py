"""Pré-CI privada e temporária no Kaggle. Use --dry-run ou --run."""
from __future__ import annotations

import argparse
import fnmatch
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
import zipfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

# ───────────────────────── CONFIG (edite aqui) ─────────────────────────
KAGGLE_USER = os.environ.get("KAGGLE_USERNAME", "")
COV_TARGETS = ("app", "nucleo", "servicos", "modelos", "rotas")
COV_TARGET = ",".join(COV_TARGETS)
MIN_COV = 100                     # acompanha o gate canônico de linhas e branches
MAXFAIL = 50                      # aborta a suíte após N falhas (economiza tempo)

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

STAGE_ROOT = Path("D:/temp")
_own = set()
GIT = shutil.which("git") or "C:/Program Files/Git/bin/git.exe"
ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
ROOT: Path = Path.cwd()


# ───────────────────────── helpers ─────────────────────────
def git(*args: str, check: bool = True) -> str:
    r = subprocess.run([GIT, *args], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} falhou:\n{r.stderr.strip()}")
    return r.stdout


def kaggle(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    cli = shutil.which("kaggle")
    cmd = [cli] if cli else [sys.executable, "-m", "kaggle"]
    r = subprocess.run([*cmd, *args], capture_output=True, text=True, timeout=900,
                       encoding="utf-8", errors="replace", env=ENV)
    if check and r.returncode:
        raise SystemExit(f"Kaggle falhou em {args[:2]}")
    return r


def archive_path_allowed(name: str) -> bool:
    path = PurePosixPath(name)
    if "\\" in name or path.is_absolute() or not path.parts or any(part in {"", ".", ".."} for part in path.parts):
        return False
    normalized = path.as_posix()
    if normalized not in {
        ".env.example", "app.py", "pyproject.toml", "VERSION", "requirements.txt",
        "requirements-dev.txt", "requirements.lock", "scripts/windows/windows_service.py",
        "scripts/full_backup_package.py", "scripts/android/gerar_kiosque_offline_assets.py",
        "tests/_app_snapshot.json", "tests/_weak_asserts_baseline.json",
    } and not (
        path.parts[0] in {"modelos", "rotas", "servicos", "nucleo", "tests"} and path.suffix == ".py"
        or path.parts[0] == "templates" and path.suffix in {".html", ".jinja", ".txt"}
        or path.parts[0] == "static" and path.suffix in {".css", ".js", ".mjs", ".wasm", ".webmanifest"}
        and not {"logo", "branding"}.intersection(path.parts)
    ):
        return False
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


def validate_branch_policy(required_branch=None):
    branch = git("rev-parse", "--abbrev-ref", "HEAD").strip()
    if not re.fullmatch(r"teste|test/[A-Za-z0-9_./-]+", branch) or (required_branch and branch != required_branch):
        raise SystemExit("Use somente teste ou test/*.")
    return branch


def cleanup_stage(stage):
    if stage not in _own or stage.resolve() != stage or stage.parent != STAGE_ROOT.resolve():
        raise SystemExit("Pasta temporária não pertence a esta execução.")
    shutil.rmtree(stage)
    _own.remove(stage)


def build_stage(args, branch):
    STAGE_ROOT.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="dg-pre-ci-", dir=STAGE_ROOT)).resolve()
    _own.add(stage)
    try:
        return _build_stage(args, branch, stage)
    except BaseException:
        cleanup_stage(stage)
        raise


def _build_stage(args, branch, stage):
    commit = git("rev-parse", "HEAD").strip()
    if git("status", "--porcelain").strip():
        raise SystemExit("Árvore suja: commit obrigatório")
    nonce = uuid.uuid4().hex
    dataset_slug = "dg-src-" + nonce[:20]
    kernel_slug = "dg-ci-" + nonce[:20]
    dataset_ref = f"{KAGGLE_USER}/{dataset_slug}"
    kernel_ref = f"{KAGGLE_USER}/{kernel_slug}"
    ds, kn = stage / "dataset", stage / "kernel"
    ds.mkdir(parents=True)
    kn.mkdir()
    raw = subprocess.check_output([GIT, "archive", "--format=tar", commit], cwd=ROOT, timeout=120)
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
    bundle = getattr(args, "offline_bundle", None)
    if bundle:
        from kaggle_runner import BUILD, MODEL_COMMITS, PYTHON_SHA256, SOURCES

        supplied = Path(bundle).resolve(strict=True)
        if not supplied.is_relative_to(STAGE_ROOT.resolve()) or supplied.name != "offline.tar":
            raise SystemExit("Use offline.tar de prepare_offline em D:/temp.")
        pinned = {"python.tar.gz": PYTHON_SHA256}
        pinned.update({f"modelos/{name}": spec[2] for name, spec in MODEL_COMMITS.items()})
        pinned.update({f"wheels/{name}": digest for name, digest in BUILD.items()})
        lock = (ROOT / "requirements.lock").read_text(encoding="utf8")
        hashes = set(re.findall(r"--hash=sha256:([0-9a-f]{64})", lock))
        seen = set()
        with tarfile.open(supplied, "r:") as src, tarfile.open(ds / "offline.tar", "x:") as out:
            for entry in src:
                name = entry.name
                allowed = name in pinned or name in {f"wheels/{s}" for s in SOURCES}
                if not allowed and not re.fullmatch(r"wheels/[A-Za-z0-9_][A-Za-z0-9_.+-]*[.]whl", name):
                    raise SystemExit("Arquivo inesperado no pacote offline.")
                if not entry.isfile() or name in seen:
                    raise SystemExit("Entrada inválida no pacote offline.")
                seen.add(name)
                info = tarfile.TarInfo(name)
                info.size = entry.size
                with src.extractfile(entry) as content:
                    digest = hashlib.file_digest(content, "sha256").hexdigest()
                    if digest not in ({pinned[name]} if name in pinned else hashes):
                        raise SystemExit("Hash offline não reconhecido.")
                    content.seek(0)
                    out.addfile(info, content)
        if not pinned.keys() <= seen:
            raise SystemExit("Pacote offline incompleto.")
    elif getattr(args, "run", False):
        from prepare_offline import prepare_bundle
        prepare_bundle(ds)
    offline = ds / "offline.tar"
    if offline.exists():
        with offline.open("rb") as stream:
            meta["offline_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    elif getattr(args, "run", False):
        raise SystemExit("Pacote offline ausente.")
    meta.update(dataset_ref=dataset_ref, kernel_ref=kernel_ref)
    print("Arquivos do pacote:", *files, sep="\n")
    (ds / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (ds / "dataset-metadata.json").write_text(json.dumps({
        "title": dataset_slug, "id": dataset_ref, "isPrivate": True,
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
    runner = runner.replace("__OFFLINE_HASH__", meta.get("offline_sha256", "")).replace("__BRANCH__", branch)
    (kn / "runner.py").write_text(runner, encoding="utf-8")
    (kn / "kernel-metadata.json").write_text(json.dumps({
        "id": kernel_ref, "title": kernel_slug, "code_file": "runner.py",
        "language": "python", "kernel_type": "script", "is_private": True,
        "enable_gpu": False, "enable_tpu": False, "enable_internet": False,
        "dataset_sources": [dataset_ref],
        "competition_sources": [], "kernel_sources": [], "model_sources": [],
    }, indent=2), encoding="utf-8")
    return ds, kn, meta


# ───────────────────────── Kaggle ─────────────────────────
def _absent(kind, ref):
    r = kaggle(kind, "status", ref, check=False)
    # Kaggle conceals unknown private references with an access-denied response.
    output = (r.stderr + r.stdout).lower()
    return r.returncode != 0 and (
        "404" in output
        or (kind == "datasets" and "403 client error: forbidden" in output)
        or (kind == "kernels" and "permission 'kernels.get' was denied" in output)
    )


def cleanup_remote(kind, ref):
    kaggle(kind, "delete", ref, "-y")
    for _ in range(5):
        if _absent(kind, ref):
            return
        time.sleep(3)
    raise SystemExit(f"Exclusão não confirmada de {ref}")


def upload_dataset(ds, message):
    ref = json.loads((ds / "dataset-metadata.json").read_text(encoding="utf8"))["id"]
    upload = ds.parent / "upload"
    upload.mkdir()
    shutil.copyfile(ds / "dataset-metadata.json", upload / "dataset-metadata.json")
    with zipfile.ZipFile(upload / "inputs.bin", "x", compression=zipfile.ZIP_STORED) as archive:
        for filename in ("project.tar.gz", "meta.json", "offline.tar"):
            archive.write(ds / filename, filename)
    r = kaggle("datasets", "create", "-p", str(upload), "--dir-mode", "skip")
    if "private dataset is being created" not in r.stdout.lower() or ref not in r.stdout:
        raise SystemExit(f"Criação privada não confirmada para {ref}")


def _wait_private_dataset(ds, ref):
    for _ in range(90):
        r = kaggle("datasets", "status", ref, check=False)
        if not r.returncode and "ready" in r.stdout.lower():
            break
        time.sleep(10)
    else:
        raise SystemExit("Timeout do dataset")
    folder = ds.parent / "check-dataset"
    folder.mkdir()
    kaggle("datasets", "metadata", ref, "-p", str(folder))
    data = json.loads((folder / "dataset-metadata.json").read_text(encoding="utf8"))
    info = data.get("info", data)
    if info.get("isPrivate", info.get("is_private")) is not True:
        raise SystemExit("Privacidade do dataset não confirmada")


def fetch_output(kref: str, dest: Path) -> dict | None:
    dest.mkdir(parents=True, exist_ok=True)
    kaggle("kernels", "output", kref, "-p", str(dest), check=False)
    f = dest / "pre-ci" / "result.json"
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


def run_on_kaggle(ds, kn, meta, timeout_min):
    from contextlib import ExitStack

    dataset, kernel = meta["dataset_ref"], meta["kernel_ref"]
    with ExitStack() as cleanup:
        if not _absent("datasets", dataset) or not _absent("kernels", kernel):
            raise SystemExit("Não foi possível confirmar nomes livres")
        upload_dataset(ds, "")
        cleanup.callback(cleanup_remote, "datasets", dataset)
        _wait_private_dataset(ds, dataset)
        pushed = kaggle("kernels", "push", "-p", str(kn))
        if "Kernel version 1 successfully pushed" not in pushed.stdout or kernel not in pushed.stdout:
            raise SystemExit(f"Criação do kernel não confirmada para {kernel}")
        cleanup.callback(cleanup_remote, "kernels", kernel)
        folder = kn.parent / "check-kernel"
        folder.mkdir()
        kaggle("kernels", "pull", kernel, "-m", "-p", str(folder))
        data = json.loads((folder / "kernel-metadata.json").read_text(encoding="utf8"))
        if data.get("is_private") is not True or data.get("enable_internet") is not False:
            raise SystemExit("Configuração do kernel não confirmada")
        return wait_result(kernel, meta["nonce"], kn.parent / "result", timeout_min * 60)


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


def main():
    global ROOT
    ap = argparse.ArgumentParser(description=__doc__)
    modes = ap.add_mutually_exclusive_group(required=True)
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--run", action="store_true")
    modes.add_argument("--setup", action="store_true")
    ap.add_argument("--offline-bundle", type=Path)
    ap.add_argument("--yes", action="store_true", help="Confirma o envio privado já autorizado")
    ap.add_argument("--timeout-min", type=int, default=90)
    ap.set_defaults(cov_target=COV_TARGET, min_cov=MIN_COV)
    args = ap.parse_args()
    ROOT = Path(git("rev-parse", "--show-toplevel").strip())
    branch = validate_branch_policy()
    if args.timeout_min <= 0:
        raise SystemExit("Timeout inválido")
    if not args.dry_run:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", KAGGLE_USER):
            raise SystemExit("Defina KAGGLE_USERNAME para a conta autenticada.")
        kaggle("kernels", "list", "--mine", "--page-size", "1")
    if args.setup:
        return 0
    ds, kn, meta = build_stage(args, branch)
    try:
        if args.dry_run:
            return 0
        if not args.yes and input("Confirma envio privado dos arquivos revisados ao Kaggle? [sim/N] ").strip().lower() != "sim":
            raise SystemExit("Envio não autorizado")
        result = run_on_kaggle(ds, kn, meta, args.timeout_min)
        print(result.get("test_counts"), result.get("coverage"), result.get("branch_coverage"))
        validate_result(meta, result)
        return 0
    finally:
        cleanup_stage(ds.parent)


if __name__ == "__main__":
    sys.exit(main())
