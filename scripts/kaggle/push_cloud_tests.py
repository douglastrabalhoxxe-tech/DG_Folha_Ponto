"""Empacota o projeto, publica no Kaggle e dispara a bateria completa.

Uso (PowerShell, na raiz do projeto):

```powershell
$env:KAGGLE_API_TOKEN = "SEU_TOKEN"   # ou configure ~/.kaggle/access_token
python scripts/kaggle/push_cloud_tests.py
```

Flags uteis:
- ``--no-push``: apenas prepara zip/metadata em %TEMP% (dry run local).
- ``--no-wait``: publica e dispara o kernel, mas nao acompanha a execucao.
- ``--no-push`` com execucao anterior: acompanha/baixa artefatos do kernel.

Nunca grava token no repositorio. Nao envia dados reais, `.env`, bancos,
backups, fotos ou artefatos operacionais.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import shutil
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

from kaggle.api.kaggle_api_extended import KaggleApi

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_DIR = Path(__file__).resolve().parent
DATASET_SLUG = "dg-folha-ponto-src"
KERNEL_SLUG = "dg-folha-ponto-tests"
KERNEL_CODE_FILE = "run_all_tests.py"

EXCLUDE_DIR_NAMES = {
    ".git",
    ".venv",
    ".ci-venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    "dados",
    "runtime",
    "logs",
    "log",
    "dist",
    "build",
    "tmp",
    "temp",
    "artifacts",
    "folha_pagamento_app",
}
EXCLUDE_DIR_PATHS = {
    ".opencode/safety",
    "tools/kaggle",
}
EXCLUDE_FILE_PATTERNS = (
    ".env",
    ".env.local",
    ".env.*.local",
    "config.ini",
    "config.local.ini",
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite",
    "*.sqlite3",
    "*.pyc",
    "*.pyo",
    "*.log",
    "*.pem",
    "*.key",
    "id_rsa*",
    "kaggle.json",
    "access_token",
    "service.json",
    "auth.json",
)

TERMINAL_STATUSES = {
    "completed",
    "complete",
    "success",
    "succeeded",
    "failed",
    "error",
    "errored",
    "cancelled",
    "canceled",
}


def log(msg: str) -> None:
    print(f"[kaggle-flow] {msg}", flush=True)


def write_json(path: Path, payload: dict) -> None:
    """JSON sem BOM (o Kaggle rejeita UTF-8 BOM)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def relpath(path: Path) -> str:
    return path.relative_to(REPO_ROOT).as_posix()


def dir_excluded(rel: str) -> bool:
    partes = rel.split("/")
    if any(parte in EXCLUDE_DIR_NAMES for parte in partes):
        return True
    return any(rel == alvo or rel.startswith(alvo + "/") for alvo in EXCLUDE_DIR_PATHS)


def file_excluded(name: str, rel: str) -> bool:
    if any(fnmatch.fnmatch(name, padrao) for padrao in EXCLUDE_FILE_PATTERNS):
        return True
    return dir_excluded(rel)


def package_source(destino: Path) -> tuple[int, int]:
    destino.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as arquivo:
        for diretorio, subdirs, arquivos in os.walk(REPO_ROOT):
            base = Path(diretorio)
            rel_dir = relpath(base) if base != REPO_ROOT else ""
            subdirs[:] = sorted(
                nome
                for nome in subdirs
                if not dir_excluded(f"{rel_dir}/{nome}".lstrip("/"))
            )
            for nome in sorted(arquivos):
                rel = f"{rel_dir}/{nome}".lstrip("/")
                if file_excluded(nome, rel):
                    continue
                arquivo.write(base / nome, rel)
                total += 1
    return total, destino.stat().st_size


def check_zip_secrets(zip_path: Path) -> list[str]:
    padroes = (
        ".env",
        "config.ini",
        "kaggle.json",
        "access_token",
        "id_rsa",
        ".pem",
        ".key",
        "dados/",
        "runtime/",
        "folha_ponto.db",
        ".opencode/safety",
    )
    with zipfile.ZipFile(zip_path) as arquivo:
        nomes = arquivo.namelist()
    suspeitos = [nome for nome in nomes if any(p in nome.lower() for p in padroes)]
    # Exemplos nao sao segredos.
    return [nome for nome in suspeitos if ".example" not in nome.lower()]


def ref_do_dataset(item: object) -> str | None:
    if isinstance(item, dict):
        return item.get("ref") or item.get("id")
    return getattr(item, "ref", None) or getattr(item, "id", None)


def dataset_existe(api: KaggleApi, username: str, slug: str) -> bool:
    alvo = f"{username}/{slug}"
    itens = api.dataset_list(user=username, search=slug, page=1) or []
    return any(ref_do_dataset(item) == alvo for item in itens)


def url_do_kernel(resposta: object, kernel_id: str) -> str:
    valor = resposta.get("url") if isinstance(resposta, dict) else getattr(resposta, "url", None)
    return str(valor) if valor else f"https://www.kaggle.com/code/{kernel_id}"


def status_valor(obj: object) -> str:
    if isinstance(obj, dict):
        for chave in ("status", "state", "statusString", "status_string"):
            valor = obj.get(chave)
            if isinstance(valor, str):
                return valor.strip().lower()
        return ""
    for atributo in ("status", "state", "status_string", "statusString"):
        valor = getattr(obj, atributo, None)
        if isinstance(valor, str):
            return valor.strip().lower()
    return ""


def chamar_com_retry(
    descricao: str,
    funcao: Callable[..., object],
    *args: object,
    tentativas: int = 6,
    espera: int = 20,
    **kwargs: object,
) -> object:
    """Repete chamadas da API do Kaggle em 429/timeout sem esconder o erro."""
    ultimo: Exception | None = None
    for tentativa in range(1, tentativas + 1):
        try:
            return funcao(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - retry explicito e registrado
            ultimo = exc
            if tentativa == tentativas:
                break
            pausa = espera * tentativa
            log(f"{descricao} falhou (tentativa {tentativa}/{tentativas}): {exc}; aguardando {pausa}s")
            time.sleep(pausa)
    raise RuntimeError(f"{descricao} falhou apos {tentativas} tentativas: {ultimo}")


def aguardar_kernel(api: KaggleApi, slug: str, timeout: int, intervalo: int) -> tuple[str, object]:
    limite = time.time() + timeout
    ultimo = ""
    while time.time() < limite:
        estado = chamar_com_retry("kernels_status", api.kernels_status, slug)
        valor = status_valor(estado)
        if valor != ultimo:
            log(f"status={valor or 'desconhecido'} detalhe={str(estado)[:400]}")
            ultimo = valor
        if valor in TERMINAL_STATUSES:
            return valor, estado
        time.sleep(intervalo)
    raise TimeoutError(f"Kernel {slug} nao terminou em {timeout}s")


def baixar_artefatos(api: KaggleApi, slug: str, destino: Path) -> list[str]:
    destino.mkdir(parents=True, exist_ok=True)
    arquivos, proxima = chamar_com_retry(
        "kernels_output",
        api.kernels_output,
        slug,
        path=str(destino),
        force=True,
        quiet=True,
        tentativas=8,
        espera=30,
    )
    log(f"artefatos baixados em {destino}: {len(arquivos or [])} arquivo(s); proxima_pagina={bool(proxima)}")
    return list(arquivos or [])


def main() -> int:
    parser = argparse.ArgumentParser(description="Publica e executa os testes no Kaggle")
    parser.add_argument("--dataset-slug", default=DATASET_SLUG)
    parser.add_argument("--kernel-slug", default=KERNEL_SLUG)
    parser.add_argument("--work-dir", default=str(Path(os.environ.get("TEMP", "/tmp")) / "dgfp-kaggle"))
    parser.add_argument("--no-push", action="store_true", help="Nao publica; apenas prepara/acompanha")
    parser.add_argument("--skip-dataset-push", action="store_true", help="Reaproveita a versao atual do dataset")
    parser.add_argument("--skip-kernel-push", action="store_true", help="Nao reenvia o kernel")
    parser.add_argument("--no-wait", action="store_true", help="Publica/dispara e nao acompanha")
    parser.add_argument("--timeout", type=int, default=6 * 60 * 60, help="Timeout do acompanhamento (s)")
    parser.add_argument("--poll-interval", type=int, default=30)
    args = parser.parse_args()

    api = KaggleApi()
    api.authenticate()
    username = api.get_config_value("username")
    if not username:
        raise RuntimeError("Nao foi possivel determinar o username Kaggle")
    log(f"Kaggle autenticado como {username}")

    work = Path(args.work_dir).expanduser()
    if work.exists():
        shutil.rmtree(work)
    dataset_dir = work / "dataset"
    kernel_dir = work / "kernel"
    artifacts_dir = work / "artifacts"
    for pasta in (dataset_dir, kernel_dir, artifacts_dir):
        pasta.mkdir(parents=True, exist_ok=True)

    zip_path = dataset_dir / "dg_folha_ponto_src.zip"
    total, tamanho = package_source(zip_path)
    suspeitos = check_zip_secrets(zip_path)
    if suspeitos:
        raise RuntimeError(f"Zip contem possiveis segredos/dados: {suspeitos[:20]}")
    log(f"Fonte empacotada: {total} arquivos, {tamanho / (1024 * 1024):.1f} MiB")

    dataset_id = f"{username}/{args.dataset_slug}"
    kernel_id = f"{username}/{args.kernel_slug}"
    write_json(
        dataset_dir / "dataset-metadata.json",
        {
            "title": "DG Folha Ponto - source para testes",
            "id": dataset_id,
            "licenses": [{"name": "CC0-1.0"}],
        },
    )
    write_json(
        kernel_dir / "kernel-metadata.json",
        {
            "id": kernel_id,
            "title": args.kernel_slug,
            "code_file": KERNEL_CODE_FILE,
            "language": "python",
            "kernel_type": "script",
            "is_private": True,
            "enable_gpu": False,
            "enable_tpu": False,
            "enable_internet": True,
            "dataset_sources": [dataset_id],
            "competition_sources": [],
            "kernel_sources": [],
            "model_sources": [],
        },
    )
    shutil.copy2(SCRIPT_DIR / "kaggle_runner.py", kernel_dir / KERNEL_CODE_FILE)
    log(f"Pasta de trabalho: {work}")

    url_final = f"https://www.kaggle.com/code/{kernel_id}"
    if args.no_push:
        log("Push pulado (--no-push).")
    else:
        if args.skip_dataset_push:
            log(f"Dataset {dataset_id} reaproveitado (--skip-dataset-push).")
        else:
            ja_existe = dataset_existe(api, username, args.dataset_slug)
            if ja_existe:
                log(f"Dataset {dataset_id} existe; criando nova versao ...")
                resposta = api.dataset_create_version(
                    str(dataset_dir),
                    "Atualizacao automatica da fonte para bateria de testes",
                    quiet=True,
                    convert_to_csv=False,
                    dir_mode="zip",
                )
            else:
                log(f"Criando dataset privado {dataset_id} ...")
                resposta = api.dataset_create_new(
                    str(dataset_dir),
                    public=False,
                    quiet=True,
                    convert_to_csv=False,
                    dir_mode="zip",
                )
            log(f"Dataset publicado: {str(resposta)[:400]}")

        if args.skip_kernel_push:
            log(f"Kernel {kernel_id} reaproveitado (--skip-kernel-push).")
        else:
            log(f"Publicando/disparando kernel {kernel_id} ...")
            resposta_kernel = api.kernels_push(str(kernel_dir))
            log(f"Kernel publicado: {str(resposta_kernel)[:400]}")
            url_final = url_do_kernel(resposta_kernel, kernel_id)

    if args.no_wait:
        log(f"Acompanhe em {url_final}")
        return 0

    status, detalhe = aguardar_kernel(api, kernel_id, args.timeout, args.poll_interval)
    log(f"Status final: {status} -- {str(detalhe)[:600]}")
    arquivos = baixar_artefatos(api, kernel_id, artifacts_dir)
    resumo = artifacts_dir / "summary.json"
    if resumo.exists():
        dados = json.loads(resumo.read_text(encoding="utf-8"))
        log(f"all_ok={dados.get('all_ok')} falhas={dados.get('failed_steps')}")
    log(f"Artefatos: {artifacts_dir} ({len(arquivos)} arquivo(s))")
    return 0 if status in {"completed", "complete", "success", "succeeded"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
