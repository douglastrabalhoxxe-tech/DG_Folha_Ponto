"""Entrypoint do kernel Kaggle: bateria completa do DG Folha Ponto.

Este arquivo e copiado para o kernel como ``run_all_tests.py``. Ele nao contem
segredos: a credencial Kaggle fica fora do repositorio (variavel de ambiente
``KAGGLE_API_TOKEN`` ou ``~/.kaggle/access_token`` na maquina local).

Entrada de codigo-fonte (dentro do kernel):
- dataset privado montado em ``/kaggle/input/...`` contendo
  ``dg_folha_ponto_src.zip`` ou pasta extraida com ``app.py`` + ``tests/``;
- ou ``/kaggle/working/src`` ja preparado.

Saidas em ``/kaggle/working/artifacts``:
- ``pytest.xml``, ``coverage.json``, ``summary.json`` e ``logs/*.log``.

Nao usa dados reais, fotos pessoais, servicos operacionais ou credenciais.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path("/kaggle/working")
INPUT = Path("/kaggle/input")
ART = ROOT / "artifacts"
LOGS = ART / "logs"
# Fonte, Python e temporarios ficam fora de /kaggle/working para nao serem
# empacotados como saida do kernel (o download de artefatos fica pequeno).
BASE = Path("/tmp/dgfp-kaggle")
TMP = BASE / "tmp"
SRC = BASE / "src"
PY_ROOT = BASE / "py312"
NODE_ROOT = BASE / "node"

# Mesmo Python portatil 3.12.16 usado no CI (python-build-standalone x86_64).
# O Python do kernel Kaggle e 3.13 e o `venv`/`ensurepip` dele falha; usar o
# runtime pinado mantem paridade com o CI e evita depender de venv.
PY_BUILD_URL = (
    "https://github.com/astral-sh/python-build-standalone/releases/download/"
    "20261201/cpython-3.12.16%2B20261201-x86_64-unknown-linux-gnu-install_only.tar.gz"
)
PY_BUILD_SHA256 = "ed82eead6b80ced86c75b6c7ecaa204e2dc4cb5b780eea0475f68414595afe55"

MODEL_COMMITS = {
    "face_detection_yunet_2023mar.onnx": "f12e12798e8314f7c074a6656816c048dcc95b7a",
    "face_recognition_sface_2021dec.onnx": "ba91a3b91d00d76e86540d4013f944bd6b514e39",
}
MODEL_SHA256 = {
    "face_detection_yunet_2023mar.onnx": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "face_recognition_sface_2021dec.onnx": "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}
MODEL_SUBDIRS = {
    "face_detection_yunet_2023mar.onnx": "face_detection_yunet",
    "face_recognition_sface_2021dec.onnx": "face_recognition_sface",
}

# Ambiente sintetico, identico ao job pytest do .github/workflows/ci.yml, com
# raizes adicionais para os diretorios efemeros do Kaggle.
ENV = os.environ.copy()
ENV.update(
    {
        "FOLHA_PONTO_DISABLE_REDIS": "1",
        "FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD": "TempTest-2026-A9!",
        "FOLHA_PONTO_AUDIT_KEY": "test-audit-key-32-chars-minimum!!",
        "FOLHA_PONTO_ALLOW_PLAINTEXT_BACKUP": "1",
        "FOLHA_PONTO_ALLOWED_PATH_ROOTS": "/tmp,/kaggle/working,/kaggle/tmp",
        "FOLHA_PONTO_LOGIN_RATE": "100000 per minute",
        "FOLHA_PONTO_PORTAL_LOGIN_RATE": "100000 per minute",
        "FOLHA_PONTO_API_LOGIN_RATE": "100000 per minute",
        "TMPDIR": str(TMP),
        "TMP": str(TMP),
        "TEMP": str(TMP),
        "XDG_CACHE_HOME": str(TMP / "xdg"),
        "COVERAGE_FILE": str(TMP / "coverage.data"),
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PYTHONUNBUFFERED": "1",
    }
)
PY = Path(sys.executable)


def log(msg: str) -> None:
    print(f"[dgfp-kaggle] {msg}", flush=True)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, dest: Path, expected_sha256: str | None = None, retries: int = 3) -> None:
    """Download com retry e verificacao de SHA-256 (sem silent fallback)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None
    for tentativa in range(1, retries + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "dgfp-kaggle-runner/1.0"})
            with urllib.request.urlopen(request, timeout=300) as response, dest.open("wb") as handle:
                shutil.copyfileobj(response, handle)
            if expected_sha256:
                obtido = sha256_file(dest)
                if obtido.lower() != expected_sha256.lower():
                    raise RuntimeError(f"SHA-256 divergente: esperado {expected_sha256}, obtido {obtido}")
            return
        except Exception as exc:  # noqa: BLE001 - retry explicitamente registrado
            last_error = exc
            log(f"download falhou (tentativa {tentativa}/{retries}): {exc}")
            if dest.exists():
                dest.unlink()
    raise RuntimeError(f"Falha ao baixar {url}: {last_error}")


def download_text(url: str, retries: int = 3) -> str:
    last_error: Exception | None = None
    for tentativa in range(1, retries + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "dgfp-kaggle-runner/1.0"})
            with urllib.request.urlopen(request, timeout=120) as response:
                return response.read().decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            log(f"download de texto falhou (tentativa {tentativa}/{retries}): {exc}")
    raise RuntimeError(f"Falha ao baixar {url}: {last_error}")


def run(
    cmd: list[str],
    name: str,
    cwd: Path,
    *,
    check: bool = False,
    timeout: int | None = None,
    env: dict[str, str] | None = None,
) -> dict:
    LOGS.mkdir(parents=True, exist_ok=True)
    log_path = LOGS / f"{name}.log"
    started = time.time()
    log(f"START {name}: {' '.join(cmd)}")
    with log_path.open("w", encoding="utf-8", errors="replace") as handle:
        handle.write(f"$ {' '.join(cmd)}\nCWD={cwd}\n\n")
        handle.flush()
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env or ENV,
            stdout=handle,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
        )
    elapsed = round(time.time() - started, 2)
    result = {
        "name": name,
        "cmd": cmd,
        "exit_code": proc.returncode,
        "seconds": elapsed,
        "log": str(log_path),
    }
    log(f"END   {name}: exit={proc.returncode} elapsed={elapsed}s")
    if check and proc.returncode != 0:
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-6000:]
        print(tail, flush=True)
        raise SystemExit(proc.returncode)
    return result


def find_source_zip() -> Path | None:
    preferidas = sorted(INPUT.rglob("dg_folha_ponto_src.zip"))
    if preferidas:
        return preferidas[0]
    candidatas = sorted(INPUT.rglob("*.zip"))
    for candidata in candidatas:
        nome = candidata.name.lower()
        if "dg" in nome and "folha" in nome and "ponto" in nome:
            return candidata
    return candidatas[0] if len(candidatas) == 1 else None


def prepare_source() -> Path:
    if SRC.exists() and (SRC / "app.py").exists():
        log(f"Usando fonte existente em {SRC}")
        return SRC
    SRC.mkdir(parents=True, exist_ok=True)

    for marker in INPUT.rglob("app.py"):
        if (marker.parent / "tests").exists() and (marker.parent / "nucleo").exists():
            log(f"Copiando fonte extraida de {marker.parent}")
            for item in marker.parent.iterdir():
                dest = SRC / item.name
                if dest.exists():
                    continue
                if item.is_dir():
                    shutil.copytree(item, dest)
                else:
                    shutil.copy2(item, dest)
            return SRC

    origem = find_source_zip()
    if origem is None:
        raise FileNotFoundError(
            "Fonte nao encontrada. Anexe o dataset dg-folha-ponto-src "
            "(dg_folha_ponto_src.zip) ou uma pasta com app.py/tests/nucleo."
        )
    log(f"Extraindo {origem}")
    with zipfile.ZipFile(origem) as arquivo:
        arquivo.extractall(SRC)
    entradas = [p for p in SRC.iterdir() if p.name != "__MACOSX"]
    if len(entradas) == 1 and entradas[0].is_dir() and (entradas[0] / "app.py").exists():
        interna = entradas[0]
        for item in interna.iterdir():
            dest = SRC / item.name
            if dest.exists():
                if dest.is_dir():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
            shutil.move(str(item), str(dest))
        interna.rmdir()
    return SRC


def ensure_models(project: Path) -> dict:
    modelos = project / "dados" / "modelos_face"
    modelos.mkdir(parents=True, exist_ok=True)
    detalhes: dict[str, str] = {}
    for nome, commit in MODEL_COMMITS.items():
        destino = modelos / nome
        url = (
            "https://media.githubusercontent.com/media/opencv/opencv_zoo/"
            f"{commit}/models/{MODEL_SUBDIRS[nome]}/{nome}"
        )
        if destino.exists():
            digest = sha256_file(destino)
            if digest.lower() == MODEL_SHA256[nome].lower():
                log(f"Modelo OK: {nome} ({destino.stat().st_size} bytes)")
                detalhes[nome] = digest
                continue
            log(f"Modelo existente com SHA divergente; refazendo download: {nome}")
            destino.unlink()
        log(f"Baixando modelo {nome} ...")
        download(url, destino, MODEL_SHA256[nome])
        detalhes[nome] = MODEL_SHA256[nome]
        log(f"Modelo verificado: {nome} ({destino.stat().st_size} bytes)")
    return detalhes


def ensure_python(results: list[dict]) -> None:
    """Instala o Python 3.12.16 portatil pinado, identico ao CI."""
    global PY
    candidato = PY_ROOT / "python" / "bin" / "python3"
    if not candidato.exists():
        PY_ROOT.mkdir(parents=True, exist_ok=True)
        arquivo = TMP / "cpython-3.12.16-linux-x86_64.tar.gz"
        log("Baixando Python 3.12.16 portatil pinado ...")
        download(PY_BUILD_URL, arquivo, PY_BUILD_SHA256)
        log(f"Python portatil verificado (SHA-256 {PY_BUILD_SHA256})")
        with tarfile.open(arquivo, "r:gz") as pacote:
            try:
                pacote.extractall(PY_ROOT, filter="data")
            except TypeError:  # Python < 3.12
                pacote.extractall(PY_ROOT)
    if not candidato.exists():
        raise FileNotFoundError(f"Python portatil nao encontrado em {candidato}")
    PY = candidato
    bin_dir = candidato.parent
    ENV["PATH"] = f"{bin_dir}{os.pathsep}{ENV.get('PATH', '')}"
    os.environ["PATH"] = ENV["PATH"]
    results.append(run([str(PY), "--version"], "python-version", cwd=ROOT, check=True))
    results.append(run([str(PY), "-m", "pip", "--version"], "pip-version", cwd=ROOT, check=True))
    log(f"Python 3.12 portatil: {PY}")


def install_dependencies(project: Path, results: list[dict]) -> None:
    results.append(
        run(
            [str(PY), "-m", "pip", "install", "--no-cache-dir", "--upgrade", "pip"],
            "pip-upgrade",
            cwd=project,
            check=True,
        )
    )
    requisitos = [project / "requirements.txt", project / "requirements-dev.txt"]
    faltando = [str(p) for p in requisitos if not p.exists()]
    if faltando:
        raise FileNotFoundError(f"Arquivos de requisitos ausentes: {faltando}")
    results.append(
        run(
            [str(PY), "-m", "pip", "install", "--no-cache-dir", "-r", str(requisitos[0]), "-r", str(requisitos[1])],
            "pip-install-pinned",
            cwd=project,
            check=True,
        )
    )
    results.append(run([str(PY), "-m", "pip", "check"], "pip-check", cwd=project, check=True))


def ensure_node(results: list[dict]) -> None:
    """Garante Node 22 (CI usa setup-node). Instala localmente se ausente."""
    node = shutil.which("node")
    npm = shutil.which("npm")
    if node and npm:
        log(f"Node ja disponivel: {node} / {npm}")
        results.append(run([node, "--version"], "node-version", cwd=ROOT))
        return

    log("Node ausente; instalando Node 22 localmente no kernel ...")
    base = "https://nodejs.org/dist/latest-v22.x/"
    somas = download_text(base + "SHASUMS256.txt")
    linha = None
    for item in somas.splitlines():
        match = re.match(r"^([0-9a-fA-F]{64})\s+(node-v22\.\d+\.\d+-linux-x64\.tar\.xz)$", item.strip())
        if match:
            linha = match
            break
    if linha is None:
        raise RuntimeError("Nao foi possivel localizar o tarball Node 22 linux-x64 em SHASUMS256.txt")

    esperado, nome_arquivo = linha.group(1), linha.group(2)
    destino = TMP / nome_arquivo
    download(base + nome_arquivo, destino, esperado)
    NODE_ROOT.mkdir(parents=True, exist_ok=True)
    with tarfile.open(destino, "r:xz") as arquivo:
        try:
            arquivo.extractall(NODE_ROOT, filter="data")
        except TypeError:  # Python < 3.12
            arquivo.extractall(NODE_ROOT)
    pasta = next((p for p in NODE_ROOT.iterdir() if p.is_dir() and (p / "bin" / "node").exists()), None)
    if pasta is None:
        raise RuntimeError("Pasta do Node instalada nao contem bin/node")
    bin_dir = pasta / "bin"
    ENV["PATH"] = f"{bin_dir}{os.pathsep}{ENV.get('PATH', '')}"
    os.environ["PATH"] = ENV["PATH"]
    results.append(run(["node", "--version"], "node-version", cwd=ROOT))
    results.append(run(["npm", "--version"], "npm-version", cwd=ROOT))


def coverage_gate(caminho: Path) -> dict:
    started = time.time()
    log_path = LOGS / "coverage-gate.log"
    mensagem = ""
    codigo = 0
    try:
        relatorio = json.loads(caminho.read_text(encoding="utf-8"))
        totais = relatorio["totals"]
        linhas = int(totais["num_statements"])
        cobertas_linhas = int(totais["covered_lines"])
        branches = int(totais["num_branches"])
        cobertas_branches = int(totais["covered_branches"])
        faltam_linhas = int(totais["missing_lines"])
        faltam_branches = int(totais["missing_branches"])
        mensagem = (
            f"linhas {cobertas_linhas}/{linhas} (faltam {faltam_linhas}); "
            f"branches {cobertas_branches}/{branches} (faltam {faltam_branches})"
        )
        log(mensagem)
        if faltam_linhas or faltam_branches or cobertas_linhas != linhas or cobertas_branches != branches:
            codigo = 1
            pendencias = [
                (arquivo, info)
                for arquivo, info in relatorio.get("files", {}).items()
                if info.get("missing_lines") or info.get("missing_branches")
            ]
            pendencias.sort(
                key=lambda par: -(len(par[1].get("missing_lines", [])) + len(par[1].get("missing_branches", [])))
            )
            mensagem += f"\nFALHA: cobertura incompleta em {len(pendencias)} arquivo(s)"
            for arquivo, info in pendencias[:60]:
                mensagem += (
                    f"\n  {arquivo}: linhas {info.get('missing_lines')}; "
                    f"branches {[list(a) for a in info.get('missing_branches', [])]}"
                )
        else:
            mensagem += "\nOK: 100% de linhas e 100% de branches"
    except Exception as exc:  # noqa: BLE001
        codigo = 1
        mensagem = f"FALHA ao ler/validar coverage.json: {exc}"
        log(mensagem)
    log_path.write_text(mensagem + "\n", encoding="utf-8")
    return {
        "name": "coverage-gate",
        "cmd": ["python", "-", str(caminho)],
        "exit_code": codigo,
        "seconds": round(time.time() - started, 2),
        "log": str(log_path),
    }


def salvar_resumo(summary: dict) -> None:
    ART.mkdir(parents=True, exist_ok=True)
    (ART / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def main() -> int:
    ART.mkdir(parents=True, exist_ok=True)
    LOGS.mkdir(parents=True, exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    resultados: list[dict] = []
    iniciado = time.time()

    try:
        project = prepare_source()
        log(f"Fonte: {project}")
        log(f"Python do kernel (apenas bootstrap): {sys.version}")

        ensure_python(resultados)
        install_dependencies(project, resultados)

        modelos = ensure_models(project)
        resultados.append(
            {
                "name": "face-models",
                "cmd": [],
                "exit_code": 0,
                "seconds": 0,
                "log": json.dumps(modelos, ensure_ascii=False),
            }
        )

        resultados.append(
            run(
                [str(PY), "-m", "ruff", "check", "app.py", "nucleo", "modelos", "servicos", "rotas", "tests"],
                "ruff",
                cwd=project,
            )
        )
        resultados.append(
            run(
                [str(PY), "-m", "compileall", "-q", "app.py", "nucleo", "modelos", "servicos", "rotas", "tests"],
                "compileall",
                cwd=project,
            )
        )
        resultados.append(
            run(
                [str(PY), "-m", "pip_audit", "-r", "requirements.txt", "--progress-spinner", "off"],
                "pip-audit",
                cwd=project,
            )
        )
        resultados.append(
            run(
                [
                    str(PY),
                    "-m",
                    "bandit",
                    "-c",
                    "bandit.yml",
                    "-r",
                    "app.py",
                    "nucleo",
                    "modelos",
                    "servicos",
                    "rotas",
                    "-lll",
                ],
                "bandit",
                cwd=project,
            )
        )

        ensure_node(resultados)
        if (project / "package.json").exists():
            resultados.append(run(["npm", "ci"], "npm-ci", cwd=project))
            resultados.append(run(["npm", "run", "lint:js:errors"], "eslint-errors", cwd=project))
        else:
            raise FileNotFoundError("package.json ausente; nao e possivel rodar o portao ESLint")

        # Regenera golden do snapshot_app (precisa Python 3.12 para type hints)
        resultados.append(
            run(
                [str(PY), "tools/snapshot_app.py", "app:create_app", "tests/_app_snapshot.json"],
                "regenerate-snapshot",
                cwd=project,
            )
        )

        junit = ART / "pytest.xml"
        cov_json = ART / "coverage.json"
        (TMP / "basetemp").mkdir(parents=True, exist_ok=True)
        pytest_cmd = [
            str(PY),
            "-m",
            "pytest",
            "-q",
            "-o",
            "addopts=-v --tb=short",
            "--basetemp",
            str(TMP / "basetemp"),
            "-o",
            f"cache_dir={TMP / 'pytest-cache'}",
            "--cov=app",
            "--cov=nucleo",
            "--cov=servicos",
            "--cov=modelos",
            "--cov=rotas",
            "--cov-branch",
            f"--cov-report=json:{cov_json}",
            f"--junitxml={junit}",
            "--durations=30",
        ]
        resultados.append(run(pytest_cmd, "pytest-full", cwd=project, timeout=60 * 60 * 5))
        resultados.append(coverage_gate(cov_json))
    except Exception as exc:  # noqa: BLE001
        log(f"ERRO FATAL: {exc}")
        resultados.append(
            {
                "name": "fatal",
                "cmd": [],
                "exit_code": 1,
                "seconds": 0,
                "log": str(exc),
            }
        )

    decorrido = round(time.time() - iniciado, 2)
    falhas = [item["name"] for item in resultados if item.get("exit_code") != 0]
    summary = {
        "project": str(SRC),
        "python": str(PY),
        "python_kernel_bootstrap": sys.version,
        "elapsed_seconds": decorrido,
        "results": resultados,
        "failed_steps": falhas,
        "all_ok": not falhas,
    }
    salvar_resumo(summary)

    print("\n=== RESUMO ===", flush=True)
    for item in resultados:
        print(f"{item['name']}: exit={item.get('exit_code')} seconds={item.get('seconds')}", flush=True)
    print(f"ALL_OK={summary['all_ok']} TOTAL_SECONDS={decorrido}", flush=True)
    print(f"Artifacts: {ART}", flush=True)
    return 0 if summary["all_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
