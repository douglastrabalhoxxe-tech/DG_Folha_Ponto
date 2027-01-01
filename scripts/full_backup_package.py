"""Backup completo cifrado; a chave AES-256-GCM fica fora do pacote."""
from __future__ import annotations

import argparse
import base64
import io
import os
import shutil
import sqlite3
import tarfile
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC = b"FPFULL1\0"
CHUNK = 1024 * 1024
FILES = (
    "config.ini", ".env", "config/segredos", "config/cloudflared",
    "dados/funcionarios_fotos", "dados/tablet_biometria",
    "dados/modelos_face", "dados/assinaturas_espelho", "dados/vapid_keys.json",
    "runtime/apk", "runtime/keys",
    "app.py", "VERSION", "requirements.txt", "README.md", "CHANGELOG.md",
    "AGENTS.md", ".env.example", "config.ini.example", ".dockerignore",
    "config/android_assetlinks.json",
    "Dockerfile", "docker-compose.yml", "pyproject.toml", "pyrightconfig.json",
    "docs", "nucleo", "rotas", "servicos", "modelos", "templates", "static",
    "scripts", "android", "typings",
)
# Pastas que podem ficar fora da base. No pacote, sempre com o nome padrao.
PASTAS_CONFIGURAVEIS = {
    "documentação": "FOLHA_PONTO_DOCUMENTACAO_DIR",
    "branding": "FOLHA_PONTO_BRANDING_DIR",
}
DATABASES = ("dados/folha_ponto.db", "dados/ponto_tablet_piloto.db")
TRANSIENT_PARTS = {"__pycache__", ".pytest_cache", ".gradle", "build", "node_modules"}


def _valor_do_env(arquivo: Path, nome: str) -> str:
    """Ultimo valor de ``nome`` no .env; linha de comando e servico nao o carregam."""
    if not arquivo.is_file():
        return ""
    valor = ""
    for linha in arquivo.read_text(encoding="utf-8-sig").splitlines():
        chave, separador, conteudo = linha.partition("=")
        if separador and chave.strip() == nome:
            valor = conteudo.strip().strip('"').strip("'")
    return valor


def pasta_configuravel(base_dir: Path, relative: str) -> Path:
    """Onde a instalacao guarda a pasta: ambiente, .env da base ou o padrao."""
    nome = PASTAS_CONFIGURAVEIS[relative]
    valor = os.environ.get(nome, "").strip() or _valor_do_env(base_dir / ".env", nome)
    return (base_dir / (valor or relative)).resolve()


def _conferir_anexos(base_dir: Path, pasta: Path) -> None:
    """Recusa o pacote se o banco cita anexos e a pasta deles nao existe."""
    if pasta.is_dir():
        return
    consultas = {
        "justificativa_anexos": "SELECT COUNT(*) FROM justificativa_anexos",
        "documentos_solicitados": "SELECT COUNT(*) FROM documentos_solicitados WHERE COALESCE(arquivo, '') <> ''",
    }
    conn = sqlite3.connect(str(base_dir / DATABASES[0]), timeout=20)
    try:
        conn.execute("PRAGMA query_only=ON")
        tabelas = {linha[0] for linha in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        citados = sum(conn.execute(sql).fetchone()[0] for nome, sql in consultas.items() if nome in tabelas)
    finally:
        conn.close()
    if citados:
        raise RuntimeError("Pasta de anexos dos funcionarios nao encontrada; backup completo bloqueado.")


def protect_private_directory(path: Path) -> None:
    if os.name == "nt":
        try:
            import ntsecuritycon
            import win32api
            import win32security

            token = win32security.OpenProcessToken(
                win32api.GetCurrentProcess(), win32security.TOKEN_QUERY
            )
            sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
            acl = win32security.ACL()
            acl.AddAccessAllowedAce(
                win32security.ACL_REVISION, ntsecuritycon.FILE_ALL_ACCESS, sid
            )
            win32security.SetNamedSecurityInfo(
                str(path), win32security.SE_FILE_OBJECT,
                win32security.DACL_SECURITY_INFORMATION |
                win32security.PROTECTED_DACL_SECURITY_INFORMATION,
                None, None, acl, None,
            )
            applied = win32security.GetNamedSecurityInfo(
                str(path), win32security.SE_FILE_OBJECT,
                win32security.DACL_SECURITY_INFORMATION,
            ).GetSecurityDescriptorDacl()
            if applied is None or applied.GetAceCount() != 1 or applied.GetAce(0)[2] != sid:
                raise RuntimeError("ACL privada do staging nao foi confirmada.")
        except Exception as exc:
            raise RuntimeError("Nao foi possivel proteger o staging temporario.") from exc
    else:
        path.chmod(0o700)
        if path.stat().st_mode & 0o077:
            raise RuntimeError("Staging temporario nao e privado.")


@contextmanager
def private_temp_dir(prefix: str):
    with tempfile.TemporaryDirectory(prefix=prefix) as raw:
        path = Path(raw)
        protect_private_directory(path)
        yield path


def key_from_environment() -> bytes:
    raw = os.environ.get("FOLHA_PONTO_FULL_BACKUP_KEY", "").strip()
    try:
        key = base64.b64decode(raw, altchars=b"-_", validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise ValueError("Chave invalida: forneca 32 bytes em base64 URL-safe.") from exc
    if len(key) != 32:
        raise ValueError("Chave invalida: forneca 32 bytes em base64 URL-safe.")
    return key


def snapshot_sqlite(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Caminhos UNC do Windows nao sao aceitos por todas as variantes da URI
    # SQLite; a existencia foi conferida antes e a conexao fica somente leitura.
    src = sqlite3.connect(str(source), timeout=20)
    try:
        src.execute("PRAGMA query_only=ON")
        dst = sqlite3.connect(destination, timeout=20)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def regular_only(member: tarfile.TarInfo) -> tarfile.TarInfo | None:
    if not (member.isfile() or member.isdir()):
        return None
    if any(part in TRANSIENT_PARTS for part in Path(member.name).parts):
        return None
    member.mode = 0o600 if member.isfile() else 0o700
    return member


def encrypt_archive(source: Path, destination: Path, key: bytes) -> None:
    nonce = os.urandom(12)
    cipher = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    with source.open("rb") as plain, destination.open("xb") as encrypted:
        encrypted.write(MAGIC + nonce)
        while chunk := plain.read(CHUNK):
            encrypted.write(cipher.update(chunk))
        encrypted.write(cipher.finalize() + cipher.tag)
        encrypted.flush()
        os.fsync(encrypted.fileno())


def decrypt_archive(source: Path, destination: Path, key: bytes) -> None:
    size = source.stat().st_size
    if size < len(MAGIC) + 12 + 16:
        raise ValueError("Pacote incompleto.")
    with source.open("rb") as encrypted:
        if encrypted.read(len(MAGIC)) != MAGIC:
            raise ValueError("Formato de pacote desconhecido.")
        nonce = encrypted.read(12)
        encrypted.seek(-16, os.SEEK_END)
        tag = encrypted.read(16)
        encrypted.seek(len(MAGIC) + 12)
        remaining = size - len(MAGIC) - 12 - 16
        cipher = Cipher(algorithms.AES(key), modes.GCM(nonce, tag)).decryptor()
        with destination.open("xb") as plain:
            while remaining:
                chunk = encrypted.read(min(CHUNK, remaining))
                if not chunk:
                    raise ValueError("Pacote truncado.")
                plain.write(cipher.update(chunk))
                remaining -= len(chunk)
            plain.write(cipher.finalize())


def create(base_dir: Path, output_dir: Path) -> Path:
    key = key_from_environment()  # Falhar antes de criar saida legivel.
    base_dir = base_dir.resolve(strict=True)
    if not base_dir.is_dir():
        raise ValueError("Origem invalida.")
    if not (base_dir / DATABASES[0]).is_file():
        raise FileNotFoundError("Banco principal nao encontrado para backup completo.")
    facial_root = base_dir / "dados/assinaturas_espelho"
    facial_keyring = base_dir / "config/segredos/fotos_faciais.keys.json"
    if facial_root.is_dir() and any(facial_root.rglob("*.fpae")) and not facial_keyring.is_file():
        raise RuntimeError("Fotos faciais cifradas sem keyring; backup completo bloqueado.")
    pastas = {relative: pasta_configuravel(base_dir, relative) for relative in PASTAS_CONFIGURAVEIS}
    _conferir_anexos(base_dir, pastas["documentação"])
    output_dir = output_dir.resolve(strict=False)
    output_dir.mkdir(parents=True, exist_ok=True)
    name = f"backup_sistema_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex}.tar.gz.aesgcm"
    final = output_dir / name
    partial = output_dir / f".{name}.partial"
    with private_temp_dir("fp_full_backup_") as private:
        archive = private / "package.tar.gz"
        try:
            with tarfile.open(archive, "w:gz", dereference=False) as tar:
                for relative in DATABASES:
                    source = base_dir / relative
                    if source.is_file() and not source.is_symlink():
                        snapshot = private / relative
                        snapshot_sqlite(source, snapshot)
                        tar.add(snapshot, arcname=relative, recursive=False, filter=regular_only)
                for relative in FILES:
                    source = base_dir / relative
                    if source.exists() and not source.is_symlink():
                        tar.add(source, arcname=relative, filter=regular_only)
                for relative, source in pastas.items():
                    if source.is_dir():
                        tar.add(source, arcname=relative, filter=regular_only)
                content = b"Backup completo cifrado. Chave externa ao pacote.\n"
                info = tarfile.TarInfo("MANIFESTO.txt")
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
            encrypt_archive(archive, partial, key)
            os.replace(partial, final)
            # Regra de retencao vale para toda criacao (UI, job diario e CLI).
            enforce_retention(output_dir)
            return final
        finally:
            if partial.exists():
                partial.unlink()


def restore(package: Path, destination: Path) -> Path:
    key = key_from_environment()
    package = package.resolve(strict=True)
    destination = destination.resolve(strict=False)
    if destination.exists():
        raise FileExistsError("Destino de restauracao ja existe.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with private_temp_dir("fp_full_restore_") as private:
        archive = private / "package.tar.gz"
        decrypt_archive(package, archive, key)
        staging = destination.parent / f".restore_{uuid.uuid4().hex}"
        staging.mkdir(mode=0o700)
        try:
            protect_private_directory(staging)
            with tarfile.open(archive, "r:gz") as tar:
                for member in tar:
                    relative = Path(member.name)
                    if relative.is_absolute() or ".." in relative.parts or not regular_only(member):
                        raise ValueError("Entrada insegura no pacote.")
                    target = (staging / relative).resolve(strict=False)
                    if staging.resolve() not in target.parents and target != staging.resolve():
                        raise ValueError("Caminho fora do destino.")
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        source = tar.extractfile(member)
                        if source is None:
                            raise ValueError("Arquivo ausente no pacote.")
                        with source, target.open("xb") as output:
                            shutil.copyfileobj(source, output, CHUNK)
            os.replace(staging, destination)
            return destination
        finally:
            if staging.exists():
                shutil.rmtree(staging)


def active_db_is_default(base_dir: Path) -> bool:
    """True quando o banco ativo e' o padrao da base (producao/dev real).

    O pacote completo inclui dados/ e configs da base; se o banco ativo for
    outro (teste com base em diretorio temporario), gerar o pacote leria
    arquivos de producao indevidamente. Nesse caso a criacao e' recusada.
    """
    from nucleo.database import get_current_db_path

    try:
        ativo = Path(get_current_db_path()).resolve()
        esperado = (Path(base_dir) / "dados" / "folha_ponto.db").resolve()
        return ativo == esperado
    except Exception:  # noqa: BLE001 - na duvida, nao gerar o pacote
        return False


FULL_BACKUP_RETENTION_COUNT = max(
    1, int(os.getenv("FOLHA_PONTO_BACKUP_RETENTION_COUNT", "3"))
)
FULL_BACKUP_RETENTION_DAYS = max(
    1, int(os.getenv("FOLHA_PONTO_BACKUP_RETENTION_DAYS", "3"))
)


def enforce_retention(output_dir: Path) -> list[str]:
    """Mantem apenas os pacotes recentes: no maximo N arquivos e D dias.

    Mesma regra do backup simples: evita encher o disco com pacotes grandes.
    So' considera arquivos gerados pelo proprio sistema; envios do operador
    ficam em outra pasta e nao sao apagados aqui.
    """
    directory = Path(output_dir)
    if not directory.is_dir():
        return []
    cutoff = datetime.now().timestamp() - FULL_BACKUP_RETENTION_DAYS * 86400
    candidates = []
    for item in directory.glob("backup_sistema_*.tar.gz.aesgcm"):
        try:
            candidates.append((item, item.stat().st_mtime))
        except OSError:
            continue
    candidates.sort(key=lambda entry: entry[1], reverse=True)

    removed: list[str] = []
    for index, (item, mtime) in enumerate(candidates):
        if index == 0:
            continue  # nunca fica sem nenhum pacote, mesmo vencido
        if index < FULL_BACKUP_RETENTION_COUNT and mtime >= cutoff:
            continue
        try:
            item.unlink()
            removed.append(item.name)
        except OSError:
            continue
    return removed


PENDING_RESTORE_DIRNAME = "restore_pending"

# A restauracao cobre apenas DADOS e SEGREDOS. Codigo de aplicacao
# (nucleo, rotas, servicos, modelos, templates, static, scripts, app.py...)
# nunca e' sobrescrito: um pacote antigo nao pode reverter correcoes ja
# instaladas nem reintroduzir a incompatibilidade de chaves que derrubou o
# sistema no passado.
RESTORE_ROOTS = (
    "dados",
    "config/segredos",
    "config/cloudflared",
    "config/android_assetlinks.json",
    "runtime/apk",
    "runtime/keys",
    ".env",
    "config.ini",
)
# Raizes de seguranca: copiadas antes de qualquer sobrescrita para permitir
# voltar atras manualmente se algo der errado.
SAFETY_ROOTS = RESTORE_ROOTS


def _copy_tree(source: Path, destination: Path) -> None:
    if source.is_dir():
        shutil.copytree(source, destination, dirs_exist_ok=True)
    elif source.is_file():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)


def pending_restore_dir(base_dir: Path) -> Path:
    return Path(base_dir).resolve(strict=False) / "runtime" / PENDING_RESTORE_DIRNAME


def stage_restore(package: Path, base_dir: Path) -> Path:
    """Extrai o pacote para runtime/restore_pending sem tocar na base viva.

    A extracao e validada pelo mesmo caminho de ``restore`` (destino novo,
    protecao contra traversal e arquivos especiais). A aplicacao efetiva fica
    para o proximo start do servico, quando nenhuma conexao SQLite esta aberta.
    """
    key_from_environment()  # falha cedo se a chave estiver ausente/invalida
    base = Path(base_dir).resolve(strict=True)
    pending = pending_restore_dir(base)
    runtime = pending.parent
    runtime.mkdir(parents=True, exist_ok=True)
    if pending.exists():
        shutil.rmtree(pending)
    staging_parent = runtime / "restore_staging"
    staging_parent.mkdir(parents=True, exist_ok=True)
    staging = staging_parent / f"restore_{uuid.uuid4().hex}"
    try:
        restore(package, staging)
        os.replace(staging, pending)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return pending


def discard_pending_restore(base_dir: Path) -> bool:
    """Cancela uma restauracao preparada, antes de ela ser aplicada.

    Sem este caminho, um pacote preparado por engano seria aplicado na
    proxima reinicializacao do servico. Retorna True se havia algo para
    descartar. Nao toca no banco nem em nenhum dado vivo.
    """
    base = Path(base_dir).resolve(strict=False)
    pending = pending_restore_dir(base)
    staging = base / "runtime" / "restore_staging"
    discarded = False
    for path in (pending, staging):
        if path.exists():
            shutil.rmtree(path, ignore_errors=False)
            discarded = True
    return discarded


def pending_restore_info(base_dir: Path) -> dict[str, object] | None:
    """Descreve a restauracao pendente para a UI, se houver."""
    pending = pending_restore_dir(base_dir)
    if not pending.is_dir():
        return None
    info: dict[str, object] = {
        "path": str(pending),
        "created": datetime.fromtimestamp(pending.stat().st_mtime).isoformat(),
    }
    try:
        info["databases"] = [
            relative for relative in DATABASES if (pending / relative).is_file()
        ]
        info["env"] = (pending / ".env").is_file()
    except OSError:
        # ACL privada: quem consulta pode nao ter acesso ao conteudo.
        info["databases"] = []
    return info


def apply_pending_restore(base_dir: Path) -> Path | None:
    """Aplica um restore preparado. Deve rodar antes de abrir o banco.

    Somente dados e segredos (``RESTORE_ROOTS``) sao aplicados; o codigo da
    aplicacao permanece o da versao instalada. O estado atual dos mesmos itens
    e' copiado para ``runtime/restore_safety/<timestamp>/`` antes de qualquer
    sobrescrita. Retorna o diretorio de seguranca criado, ou ``None`` se nao
    havia restauracao pendente.
    """
    base = Path(base_dir).resolve(strict=False)
    pending = pending_restore_dir(base)
    if not pending.is_dir():
        return None

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safety = base / "runtime" / "restore_safety" / stamp
    safety.mkdir(parents=True, exist_ok=True)

    for relative in SAFETY_ROOTS:
        source = base / relative
        if source.exists():
            _copy_tree(source, safety / relative)

    for relative in RESTORE_ROOTS:
        source = pending / relative
        if source.exists():
            _copy_tree(source, base / relative)

    # So depois do .env restaurado: e ele que diz onde o sistema vai procurar.
    for relative in PASTAS_CONFIGURAVEIS:
        source = pending / relative
        if source.exists():
            destino = pasta_configuravel(base, relative)
            if destino.exists():
                _copy_tree(destino, safety / relative)
            _copy_tree(source, destino)

    # Banco restaurado e um snapshot consistente: WAL/SHM antigos nao valem.
    for relative in DATABASES:
        for suffix in ("-wal", "-shm"):
            stale = base / f"{relative}{suffix}"
            if stale.exists():
                stale.unlink()

    shutil.rmtree(pending)
    return safety


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    create_cmd = sub.add_parser("create")
    create_cmd.add_argument("--base-dir", type=Path, required=True)
    create_cmd.add_argument("--output-dir", type=Path, required=True)
    restore_cmd = sub.add_parser("restore")
    restore_cmd.add_argument("--package", type=Path, required=True)
    restore_cmd.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    result = create(args.base_dir, args.output_dir) if args.command == "create" else restore(args.package, args.destination)
    print(result)


if __name__ == "__main__":
    main()
