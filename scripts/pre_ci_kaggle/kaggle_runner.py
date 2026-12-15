#!/usr/bin/env python3
"""
kaggle_runner.py - roda DENTRO do Kaggle (como script kernel ou colado numa célula de notebook).

Fluxo: acha o dataset em /kaggle/input -> verifica SHA-256 -> extrai em
/tmp -> instala dependências offline com hashes em Python 3.12 ->
pytest com cobertura mínima -> valida ZERO testes pulados -> escreve result.json.

Regras rígidas aplicadas:
- Nunca roda nem empurra na branch `main` (nem `master`).
- Nunca permite pular testes (`skipped > 0` ou `xfailed > 0` falha a execução).
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import uuid
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path


EXPECTED_NONCE = "__NONCE__"
EXPECTED_HASH = "__HASH__"
EXPECTED_OFFLINE_HASH = "__OFFLINE_HASH__"
EXPECTED_COV_TARGETS = ("app", "nucleo", "servicos", "modelos", "rotas")
EXPECTED_MIN_COV = 100

EXTRA_ENV = {"APP_ENV": "testing"}                                     # variáveis extras para a suíte
REQUIRED_BRANCH = "__BRANCH__"

WORK = Path("/kaggle/working/pre-ci")
INPUT = os.environ.get("KAGGLE_INPUT", "/kaggle/input")
BASE = Path("/tmp") / f"dgfp-pre-ci-{uuid.uuid4().hex}"
TMP = BASE / "tmp"
PY_ROOT = BASE / "python312"
PYTHON_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/"
    "20261201/cpython-3.12.16%2B20261201-x86_64-unknown-linux-gnu-install_only.tar.gz"
)
PYTHON_SHA256 = "ed82eead6b80ced86c75b6c7ecaa204e2dc4cb5b780eea0475f68414595afe55"
MODEL_COMMITS = {
    "face_detection_yunet_2023mar.onnx": (
        "face_detection_yunet",
        "f12e12798e8314f7c074a6656816c048dcc95b7a",
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    ),
    "face_recognition_sface_2021dec.onnx": (
        "face_recognition_sface",
        "ba91a3b91d00d76e86540d4013f944bd6b514e39",
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
    ),
}
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[mK]")


def sh(cmd, **kw):
    print("$ " + " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def scrub(text, *secrets):
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    return text


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def find_input():
    paths = list(Path(INPUT).rglob("inputs.bin"))
    if len(paths) != 1:
        raise RuntimeError("Esperado um pacote privado")
    work = BASE / "input"
    work.mkdir()
    with zipfile.ZipFile(paths[0]) as archive:
        expected = {"project.tar.gz", "meta.json", "offline.tar"}
        if sorted(archive.namelist()) != sorted(expected):
            raise RuntimeError("Conteúdo inesperado no pacote")
        archive.extractall(work)
    return work


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


OFFLINE = BASE / "offline"
BUILD = {
    "setuptools-80.9.0-py3-none-any.whl": "062d34222ad13e0cc312a4c02d73f059e86a4acbfbdea8f8f76b28c99f306922",
    "wheel-0.45.1-py3-none-any.whl": "708e7481cc80179af0e556bbf0cc00b8444c7321e2700b8d8580231d13017248",
}
SOURCES = {"flasgger-0.9.7.1.tar.gz", "pywebpush-2.0.1.tar.gz"}


def extract_offline(archive: Path, dest: Path, expected_hash: str):
    if sha256_file(archive) != expected_hash:
        raise RuntimeError("SHA-256 offline divergente")
    expected = {"python.tar.gz": PYTHON_SHA256}
    expected.update({f"modelos/{name}": spec[2] for name, spec in MODEL_COMMITS.items()})
    expected.update({f"wheels/{name}": digest for name, digest in BUILD.items()})
    seen = set()
    with tarfile.open(archive, "r:") as tar:
        for member in tar:
            name = member.name
            if not member.isfile() or name in seen or not (
                name in expected or re.fullmatch(r"wheels/[A-Za-z0-9_][A-Za-z0-9_.+-]*\.whl", name)
                or name in {f"wheels/{src}" for src in SOURCES}
            ):
                raise RuntimeError("Entrada TAR insegura")
            seen.add(name)
        if not expected.keys() <= seen:
            raise RuntimeError("Pacote offline incompleto")
        dest.mkdir(parents=True)
        tar.extractall(dest, filter="data")
    for name, digest in expected.items():
        if sha256_file(dest / name) != digest:
            raise RuntimeError("SHA-256 offline divergente")


def ensure_python() -> Path:
    PY_ROOT.mkdir(parents=True)
    with tarfile.open(OFFLINE / "python.tar.gz", "r:gz") as package:
        package.extractall(PY_ROOT, filter="data")
    return PY_ROOT / "python" / "bin" / "python3"


def ensure_models(project: Path) -> None:
    target = project / "dados" / "modelos_face"
    target.mkdir(parents=True, exist_ok=True)
    for name in MODEL_COMMITS:
        shutil.copyfile(OFFLINE / "modelos" / name, target / name)


def extract(tar_path, dest):
    dest.mkdir(parents=True)
    with tarfile.open(tar_path, "r:gz") as tar:
        for m in tar.getmembers():
            target = Path(m.name)
            if (
                not m.isfile()
                or "\\" in m.name
                or target.is_absolute()
                or not target.parts
                or any(part in {"", ".", ".."} for part in target.parts)
                or not (dest / target).resolve().is_relative_to(dest.resolve())
            ):
                raise RuntimeError("Entrada TAR insegura")
        tar.extractall(dest, filter="data")


def validate_coverage_meta(meta: dict) -> None:
    if (
        meta.get("cov_target") != ",".join(EXPECTED_COV_TARGETS)
        or meta.get("min_cov") != EXPECTED_MIN_COV
    ):
        raise RuntimeError("Meta de cobertura não corresponde ao gate canônico.")


def install_command(py):
    return [
        str(py), "-m", "pip", "install", "--no-index", "--find-links", str(OFFLINE / "wheels"),
        "--no-build-isolation", "--require-hashes", "--no-cache-dir", "-r", "requirements.lock",
    ]


def install(py, proj):
    wheels = OFFLINE / "wheels"
    sh([py, "-m", "pip", "install", "--no-index", "--no-deps", *(wheels / name for name in BUILD)], cwd=TMP)
    sh(install_command(py), cwd=proj)
    return py


def parse_junit_counts(junit_path: Path) -> dict:
    """Lê o junit.xml gerado pelo pytest para contabilizar testes exatos, falhas, erros e pulados."""
    counts = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    if not junit_path.exists():
        return counts
    tree = ET.parse(junit_path)
    root = tree.getroot()
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    for s in suites:
        counts["tests"] += int(s.attrib.get("tests", 0))
        counts["failures"] += int(s.attrib.get("failures", 0))
        counts["errors"] += int(s.attrib.get("errors", 0))
        counts["skipped"] += int(s.attrib.get("skipped", 0))
    return counts


def run_tests(py, proj, meta):
    workers = int(os.environ.get("PYTEST_WORKERS") or 0) or (
        len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
    )
    workers = max(1, min(workers, 8))
    junit_path = TMP / "junit.xml"
    cmd = [
        str(py), "-m", "pytest", "-n", str(workers),
        *(f"--cov={target}" for target in EXPECTED_COV_TARGETS),
        "--cov-branch",
        f"--cov-fail-under={EXPECTED_MIN_COV}",
        "--cov-report=term-missing:skip-covered",
        f"--cov-report=xml:{TMP / 'coverage.xml'}",
        f"--junitxml={junit_path}",
        f"--maxfail={meta.get('maxfail', 50)}",
        "--strict-markers",
        "-o", "xfail_strict=true", "-p", "no:cacheprovider", "-q", "-ra", "--durations=15",
    ]
    env = {
        **os.environ,
        "PYTHONDONTWRITEBYTECODE": "1",
        "NO_COLOR": "1",
        "TMPDIR": str(TMP),
        "TMP": str(TMP),
        "TEMP": str(TMP),
        "FOLHA_PONTO_TMPDIR": str(TMP),
        "COVERAGE_FILE": str(TMP / "coverage.data"),
        **EXTRA_ENV,
    }
    print(f"$ {' '.join(cmd)}  (workers={workers})", flush=True)

    summary, cov = None, None
    with open(TMP / "pytest_output.txt", "w", encoding="utf-8") as log:
        p = subprocess.Popen(cmd, cwd=proj, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", bufsize=1)
        for line in p.stdout:
            if re.fullmatch(r"[.EFsxX ]+\[\s*\d+%\]", line.strip()):
                print(line.strip(), flush=True)
            log.write(line)
            clean = strip_ansi(line).strip()
            if re.search(r"\b\d+ (passed|failed|error|skipped)", clean):
                summary = clean.strip("=").strip()
            m = re.match(r"^TOTAL\b.*?(\d+(?:\.\d+)?)%\s*$", clean)
            if m:
                cov = float(m.group(1))
        rc = p.wait()

    counts = parse_junit_counts(junit_path)
    for key in ("xfailed", "xpassed", "deselected"):
        counts[key] = sum(int(n) for n in re.findall(r"(\d+) " + key + r"\b", summary or ""))
    if any(counts[k] for k in ("xfailed", "xpassed", "deselected", "failures", "errors")):
        rc = 5
    coverage_root = ET.parse(TMP / "coverage.xml").getroot()
    for field in ("lines", "branches"):
        valid = int(coverage_root.attrib[f"{field}-valid"])
        if valid <= 0 or int(coverage_root.attrib[f"{field}-covered"]) != valid:
            rc = 5
    cov = float(coverage_root.attrib["line-rate"]) * 100
    branch_cov = float(coverage_root.attrib["branch-rate"]) * 100
    if not (
        EXPECTED_MIN_COV <= cov <= 100
        and EXPECTED_MIN_COV <= branch_cov <= 100
    ):
        rc = 5
    skipped_in_summary = bool(summary and re.search(r"\b\d+ (skipped|xfailed)\b", summary))
    skip_violation = None
    if rc == 0:
        if counts["tests"] == 0:
            rc = 5
            skip_violation = "nenhum teste foi executado (0 tests)"
        elif counts["skipped"] > 0 or skipped_in_summary:
            rc = 5
            skip_violation = (
                f"REGRA VIOLADA: {counts['skipped']} teste(s) pulado(s) (skipped/xfailed). "
                "Nenhum teste pode ser pulado."
            )

    return rc, {
        "summary": summary,
        "coverage": cov,
        "branch_coverage": branch_cov,
        "workers": workers,
        "test_counts": counts,
        "skip_violation": skip_violation,
    }


def main():
    t0 = time.time()
    res = {"nonce": EXPECTED_NONCE, "commit": None, "ok": False, "pushed": False}
    proj = BASE / "project"
    code = 1
    try:
        WORK.mkdir(parents=True, exist_ok=True)
        TMP.mkdir(parents=True, exist_ok=True)
        print(f"Python {sys.version.split()[0]} | vCPUs: {os.cpu_count()}", flush=True)
        inp = find_input()
        meta = json.loads((inp / "meta.json").read_text(encoding="utf-8"))
        res["commit"] = meta["commit"]

        if meta.get("branch") != REQUIRED_BRANCH or meta.get("dirty") is not False:
            res["error"] = (
                f"REGRA VIOLADA: execução bloqueada na branch '{meta.get('branch')}'. "
                f"Use a branch '{REQUIRED_BRANCH}'."
            )
            print(res["error"])
            return 6
        validate_coverage_meta(meta)
        if REQUIRED_BRANCH != "teste" and not REQUIRED_BRANCH.startswith("test/"):
            raise RuntimeError("Branch inválida")
        if meta["offline_sha256"] != EXPECTED_OFFLINE_HASH:
            raise RuntimeError("SHA-256 offline divergente")
        extract_offline(inp / "offline.tar", OFFLINE, EXPECTED_OFFLINE_HASH)
        res["offline_sha256"] = EXPECTED_OFFLINE_HASH
        os.environ.clear()
        os.environ.update(
            PATH=f"{PY_ROOT}/python/bin:/usr/local/bin:/usr/bin:/bin", HOME=str(TMP),
            PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1", TMPDIR=str(TMP),
            FOLHA_PONTO_DISABLE_REDIS="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
        )

        if EXPECTED_NONCE.startswith("__") or EXPECTED_HASH.startswith("__"):
            raise RuntimeError("Runner sem nonce autorizado")
        elif meta["nonce"] != EXPECTED_NONCE:
            res.update(stale=True, error=f"dataset desatualizado (esperado {EXPECTED_NONCE}, veio {meta['nonce']})")
            print(res["error"])
            return 3
        print(f"commit testado: {meta['commit'][:10]} | branch: {meta['branch']} | dirty: {meta['dirty']}")

        shutil.rmtree(proj, ignore_errors=True)
        digest = hashlib.sha256((inp / "project.tar.gz").read_bytes()).hexdigest()
        if digest != EXPECTED_HASH or digest != meta["archive_sha256"]:
            raise RuntimeError("Hash divergente")
        res.update(archive_sha256=digest, branch=meta["branch"])
        extract(inp / "project.tar.gz", proj)
        py312 = ensure_python()
        py = install(py312, proj)
        ensure_models(proj)

        rc, info = run_tests(py, proj, meta)
        res.update(info, pytest_exit=rc, ok=(rc == 0))
        if info.get("skip_violation"):
            res["error"] = info["skip_violation"]
            print(res["error"])
        code = rc
        return code
    except subprocess.CalledProcessError as e:
        res["error"] = f"comando falhou (exit {e.returncode}): {' '.join(map(str, e.cmd))[:200]}"
        print(res["error"])
        return 2
    except Exception as e:                                   # noqa: BLE001
        res["error"] = repr(e)
        print("ERRO:", res["error"])
        return 2
    finally:
        res["duration_s"] = round(time.time() - t0)
        WORK.mkdir(parents=True, exist_ok=True)
        (WORK / "result.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        shutil.rmtree(proj, ignore_errors=True)
        shutil.rmtree(BASE, ignore_errors=True)
        print("\nRESULTADO:", json.dumps(res), flush=True)


if __name__ == "__main__":
    sys.exit(main())
