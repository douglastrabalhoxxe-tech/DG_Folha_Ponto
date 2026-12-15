"""Prepara somente dependências públicas para a execução privada no Kaggle."""
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from kaggle_runner import BUILD, MODEL_COMMITS, PYTHON_SHA256, PYTHON_URL, SOURCES, sha256_file

ROOT = Path(__file__).resolve().parents[2]
TEMP = Path("D:/temp")


def wheel_command(dest: Path) -> list[str]:
    cmd = [
        sys.executable, "-m", "pip", "--isolated", "download", "--disable-pip-version-check",
        "--no-cache-dir", "--no-deps", "--only-binary=:all:", "--require-hashes",
        "--python-version", "3.12", "--implementation", "cp", "--abi", "cp312",
        "--abi", "abi3", "--abi", "none", "--dest", str(dest), "-r", str(dest.parent / "binary.lock"),
    ]
    for minor in range(35, 16, -1):
        cmd.extend(["--platform", f"manylinux_2_{minor}_x86_64"])
    return [*cmd, "--platform", "manylinux2014_x86_64"]


def download(url, path, digest):
    path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=300) as source, path.open("xb") as target:
        shutil.copyfileobj(source, target)
    if sha256_file(path) != digest:
        raise RuntimeError(f"SHA-256 divergente em {path.name}")


def fetch_package(name, wheels, hashes):
    pkg, version = name.removesuffix(".tar.gz").split("-")[:2]
    with urllib.request.urlopen(f"https://pypi.org/pypi/{pkg}/{version}/json", timeout=60) as response:
        items = json.load(response)["urls"]
    for item in items:
        digest = item["digests"]["sha256"]
        if item["filename"] == name and digest in hashes and item["url"].startswith("https://files.pythonhosted.org/"):
            download(item["url"], wheels / name, digest)
            return
    raise RuntimeError(f"Arquivo sem hash aprovado para {name}")


def prepare_bundle(dest: Path) -> Path:
    if not dest.resolve().is_relative_to(TEMP.resolve()) or dest.resolve() == TEMP.resolve():
        raise ValueError("Use uma subpasta exclusiva em D:/temp")
    dest.mkdir(parents=True, exist_ok=True)
    output = dest / "offline.tar"
    with tempfile.TemporaryDirectory(dir=dest) as folder:
        stage = Path(folder)
        wheels = stage / "wheels"
        wheels.mkdir()
        binary = []
        direct = {*SOURCES, "http_ece-1.2.2-py2.py3-none-any.whl"}
        lock = (ROOT / "requirements.lock").read_text(encoding="utf-8")
        for entry in re.split(r"(?m)^(?=[a-zA-Z0-9])", lock):
            if not entry.strip():
                continue
            pin = entry.split()[0]
            hashes = re.findall(r"--hash=sha256:([0-9a-f]{64})", entry)
            if not hashes or not re.fullmatch(r"[a-zA-Z0-9_.-]+==[a-zA-Z0-9_.+-]+", pin):
                raise ValueError("Entrada inesperada no lock")
            prefix = pin.replace("-", "_").replace("==", "-")
            filename = next((name for name in direct if name.startswith(prefix)), None)
            if filename:
                fetch_package(filename, wheels, hashes)
            else:
                binary.append(pin + "".join(f" --hash=sha256:{digest}" for digest in hashes))
        (stage / "binary.lock").write_text("\n".join(binary) + "\n", encoding="utf-8")
        env = dict(os.environ, TMP=str(stage), TEMP=str(stage), TMPDIR=str(stage), PIP_CONFIG_FILE=os.devnull)
        subprocess.run(wheel_command(wheels), cwd=stage, check=True, env=env)
        for name, digest in BUILD.items():
            fetch_package(name, wheels, [digest])
        download(PYTHON_URL, stage / "python.tar.gz", PYTHON_SHA256)
        for name, (subdir, commit, digest) in MODEL_COMMITS.items():
            base = "https://media.githubusercontent.com/media/opencv/opencv_zoo"
            download(f"{base}/{commit}/models/{subdir}/{name}", stage / "modelos" / name, digest)
        archive = stage / "offline.tar"
        with tarfile.open(archive, "x:") as tar:
            for path in [stage / "python.tar.gz", *sorted(wheels.iterdir()), *sorted((stage / "modelos").iterdir())]:
                tar.add(path, arcname=path.relative_to(stage).as_posix(), recursive=False)
        if output.exists():
            raise FileExistsError(output)
        archive.rename(output)
    return output


if __name__ == "__main__":
    TEMP.mkdir(exist_ok=True)
    print(prepare_bundle(Path(tempfile.mkdtemp(dir=TEMP, prefix="dg-offline-"))))
