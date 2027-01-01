import base64
import configparser
import contextlib
import hashlib
import hmac
import json
import logging
import os
import sqlite3
import unicodedata
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import cast

from cryptography.fernet import Fernet, InvalidToken

from nucleo import paths

logger = logging.getLogger(__name__)

ENC_PREFIX = "enc:v1:"
# Texto livre e localizacao que podem revelar saude ou rotina da pessoa.
CAMPOS_TEXTO = {
    "justificativas_ponto": ("descricao", "latitude", "longitude"),
    "ponto_ajuste_aceites": ("motivo", "resposta", "latitude", "longitude"),
    "ponto_marcacao_historico": ("justificativa",),
}

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CONFIG_PATH = str(paths.config_file())
_fernet_instance: Fernet | None = None
_key_bytes_cache: bytes | None = None
_hmac_key_cache: tuple[bytes, bytes] | None = None

_FIELD_KEY_MIN_LENGTH = 32
_PLACEHOLDER_FIELD_KEYS = frozenset({
    "changeme",
    "change-me",
    "troque-esta-chave-antes-de-subir",
    "sua_chave_secreta_aqui",
    "sua-chave-secreta-aqui",
    "sua_chave_aqui",
    "gere-uma-chave",
    "gere-uma-chave-estavel",
    "placeholder",
    "your-key-here",
    "your-secret-key",
})


def _validated_field_material(candidate: object) -> bytes | None:
    """Validate a dedicated key: >=32 chars, no placeholders/template text."""
    material = str(candidate or "").strip()
    if not material:
        return None
    if material.casefold() in _PLACEHOLDER_FIELD_KEYS:
        return None
    # Texto de template, ex.: "<gere-uma-chave-estavel-aqui>".
    if "<" in material or ">" in material:
        return None
    if len(material) < _FIELD_KEY_MIN_LENGTH:
        return None
    return material.encode("utf-8")


def _load_key_material() -> bytes:
    """Carrega exclusivamente a chave de campos (nunca secret/backup)."""
    config_field_key = ""
    if os.path.exists(_CONFIG_PATH):
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        config_field_key = cfg.get("server", "field_key", fallback="")

    for candidate in (os.getenv("FOLHA_PONTO_FIELD_KEY"), config_field_key):
        material = _validated_field_material(candidate)
        if material is not None:
            return material

    raise RuntimeError(
        "FOLHA_PONTO_FIELD_KEY nao configurada ou invalida: use uma chave "
        "estavel e dedicada, com pelo menos 32 caracteres e sem placeholders."
    )


def _key_bytes() -> bytes:
    global _key_bytes_cache
    if _key_bytes_cache is None:
        _key_bytes_cache = hashlib.sha256(_load_key_material()).digest()
    return _key_bytes_cache


def _fernet() -> Fernet:
    global _fernet_instance
    if _fernet_instance is None:
        key = base64.urlsafe_b64encode(_key_bytes())
        _fernet_instance = Fernet(key)
    return _fernet_instance


def _dedicated_hmac_material() -> str:
    config_hmac_key = ""
    if os.path.exists(_CONFIG_PATH):
        cfg = configparser.ConfigParser()
        cfg.read(_CONFIG_PATH, encoding="utf-8")
        config_hmac_key = cfg.get("server", "hmac_key", fallback="")
    return (os.getenv("FOLHA_PONTO_HMAC_KEY") or "").strip() or config_hmac_key.strip()


def _hmac_key_bytes() -> bytes:
    """Chave HMAC opcional e dedicada; por padrão reusa a chave de campos.

    O cache é associado à chave de campos vigente para que uma reconfiguração
    de ``FOLHA_PONTO_FIELD_KEY`` não reaproveite um HMAC derivado da antiga.
    """
    global _hmac_key_cache
    base = _key_bytes()
    # Sem invalidação ao vivo de propósito: a mesma chave assina a integridade de
    # usuários e de ponto; trocá-la no processo invalidaria essas assinaturas.
    # Trocar FOLHA_PONTO_HMAC_KEY exige reinício.
    if _hmac_key_cache is not None and _hmac_key_cache[0] == base:
        return _hmac_key_cache[1]
    material = _dedicated_hmac_material()
    if material:
        validated = _validated_field_material(material)
        if validated is None:
            raise RuntimeError(
                "FOLHA_PONTO_HMAC_KEY invalida: use pelo menos 32 caracteres "
                "e sem placeholders."
            )
        derived = hashlib.sha256(validated).digest()
    else:
        derived = base
    _hmac_key_cache = (base, derived)
    return derived


def _hkdf_sha256(ikm: bytes, info: bytes) -> bytes:
    """HKDF-SHA256 (RFC 5869) com salt vazio e saida de 32 bytes."""
    prk = hmac.new(b"\x00" * 32, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()


def _blind_index_key_bytes() -> bytes:
    """SA-11: sem chave HMAC dedicada, o indice nao reusa a chave do Fernet.

    ``keyed_hmac`` sem ``key`` continua com ``_hmac_key_bytes`` para nao
    invalidar as assinaturas de integridade de ponto/usuarios ja gravadas.
    """
    key = _hmac_key_bytes()
    if not hmac.compare_digest(key, _key_bytes()):
        return key
    return _hkdf_sha256(key, b"blind-index-v2")


def is_encrypted(value: object) -> bool:
    return isinstance(value, str) and value.startswith(ENC_PREFIX)


def encrypt_text(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    if text == "" or is_encrypted(text):
        return text
    token = _fernet().encrypt(text.encode("utf-8")).decode("ascii")
    return ENC_PREFIX + token


def _keep_or_encrypt_text(value: object) -> str:
    return str(value) if is_encrypted(value) else encrypt_text(value)


def _keep_or_encrypt_decimal(value: object) -> str:
    return str(value) if is_encrypted(value) else encrypt_decimal(value)


def decrypt_text(value: object) -> str:
    if value is None:
        return ""
    text = str(value)
    if not is_encrypted(text):
        return text
    token_text = text[len(ENC_PREFIX):]
    # Alguns consumidores compatíveis com base64url omitem o preenchimento
    # final. Restaurá-lo não altera o conteúdo nem ignora a assinatura Fernet;
    # apenas normaliza a representação antes da validação criptográfica.
    token_text += "=" * (-len(token_text) % 4)
    token = token_text.encode("ascii")
    try:
        return _fernet().decrypt(token).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError(
            "Nao foi possivel descriptografar campo sensivel. "
            "Verifique FOLHA_PONTO_FIELD_KEY."
        ) from exc


def _decimal_text(value: object) -> str:
    try:
        number = Decimal(str(value or "0").replace(",", "."))
    except (InvalidOperation, ValueError):
        number = Decimal("0")
    return format(number.quantize(Decimal("0.01")), "f")


def encrypt_decimal(value: object) -> str:
    if is_encrypted(value):
        return str(value)
    return encrypt_text(_decimal_text(value))


def decrypt_decimal(value: object) -> float:
    text = decrypt_text(value)
    try:
        return float(Decimal(str(text or "0").replace(",", ".")))
    except (InvalidOperation, ValueError):
        return 0.0


def normalize_for_hash(value: object, kind: str = "text") -> str:
    text = decrypt_text(value).strip() if value is not None else ""
    if kind in {"cpf", "cnpj", "phone"}:
        return "".join(ch for ch in text if ch.isdigit())
    if kind in {"email", "pix", "name"}:
        return text.lower()
    if kind == "money":
        return _decimal_text(text)
    return text


def blind_index(value: object, kind: str = "text") -> str:
    normalized = normalize_for_hash(value, kind)
    if normalized == "":
        return ""
    return keyed_hmac(normalized, kind, key=_blind_index_key_bytes())


def keyed_hmac(value: object, kind: str = "text", *, key: bytes | None = None) -> str:
    text = "" if value is None else str(value)
    digest = hmac.new(
        key if key is not None else _hmac_key_bytes(),
        f"{kind}:{text}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"hmac:v1:{digest}"


def encrypt_json(value: object) -> str | None:
    if value in (None, ""):
        return None
    if is_encrypted(value):
        return str(value)
    payload = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True)
    return encrypt_text(payload)


def decrypt_json_text(value: object) -> str | None:
    if value in (None, ""):
        return None
    return decrypt_text(value)


def decrypt_json(value: object, default: object = None) -> object:
    text = decrypt_json_text(value)
    if not text:
        return {} if default is None else default
    try:
        return cast(object, json.loads(text))
    except (TypeError, json.JSONDecodeError):
        return {} if default is None else default


def decrypt_funcionario(
    row: sqlite3.Row | Mapping[str, object] | None,
) -> dict[str, object] | None:
    data = cast(dict[str, object], dict(row)) if row is not None else None
    if not data:
        return data
    for field in ("nome", "cpf", "cnpj_terceirizado", "pix"):
        if field in data:
            data[field] = decrypt_text(data[field])
    for field in ("valor_hora", "salario_mensal"):
        if is_encrypted(data.get(field)):
            data[field] = decrypt_decimal(data[field])
            if f"{field}_centavos" in data:
                data[f"{field}_centavos"] = round(decrypt_decimal(data[field]) * 100)
    return data


def abrir_textos(tabela: str, row: sqlite3.Row | Mapping[str, object]) -> dict[str, object]:
    """Linha com os campos de ``CAMPOS_TEXTO`` da tabela em claro."""
    data = cast(dict[str, object], dict(row))
    for field in CAMPOS_TEXTO[tabela]:
        if field in data:
            data[field] = decrypt_text(data[field])
    return data


@lru_cache(maxsize=4096)
def _abrir_valor(value: str, _chave: bytes) -> float:
    return decrypt_decimal(value)


def abrir_valor(value: object) -> object:
    """Funcao SQL ``abrir_valor(coluna)``; numero ainda sem cifra passa direto.

    O cache existe porque o painel repete o salario em cada dia de ponto.
    """
    return _abrir_valor(str(value), _key_bytes()) if is_encrypted(value) else value


def ordem_nome(value: object) -> str:
    """Chave alfabetica do nome, sem acento nem maiuscula; tambem e funcao SQL.

    O texto cifrado muda a cada gravacao: ordenar por ele embaralha a lista.
    """
    try:
        nome = decrypt_text(value)
    except (RuntimeError, ValueError):
        return ""
    letras = unicodedata.normalize("NFKD", nome)
    return "".join(letra for letra in letras if not unicodedata.combining(letra)).strip().casefold()


def encrypt_funcionario_payload(
    nome: object,
    cpf: object,
    cnpj_terceirizado: object,
    pix: object,
) -> dict[str, str]:
    return {
        "nome": encrypt_text(nome),
        "cpf": encrypt_text(cpf),
        "cnpj_terceirizado": encrypt_text(cnpj_terceirizado),
        "pix": encrypt_text(pix),
        "nome_hash": blind_index(nome, "name"),
        "cpf_hash": blind_index(cpf, "cpf"),
        "cnpj_terceirizado_hash": blind_index(cnpj_terceirizado, "cnpj"),
        "pix_hash": blind_index(pix, "pix"),
    }


def decrypt_empresa(
    row: sqlite3.Row | Mapping[str, object] | None,
) -> dict[str, object]:
    data = cast(dict[str, object], dict(row)) if row is not None else {}
    for field in ("cnpj", "telefone", "email"):
        if field in data:
            data[field] = decrypt_text(data[field])
    return data


def encrypt_empresa_payload(
    cnpj: object, telefone: object, email: object
) -> dict[str, str]:
    return {
        "cnpj": encrypt_text(cnpj),
        "telefone": encrypt_text(telefone),
        "email": encrypt_text(email),
        "cnpj_hash": blind_index(cnpj, "cnpj"),
        "telefone_hash": blind_index(telefone, "phone"),
        "email_hash": blind_index(email, "email"),
    }


def decrypt_vale(
    row: sqlite3.Row | Mapping[str, object] | None,
) -> dict[str, object] | None:
    data = cast(dict[str, object], dict(row)) if row is not None else None
    if not data:
        return data
    if "valor" in data:
        data["valor"] = decrypt_decimal(data["valor"])
    if "descricao" in data:
        data["descricao"] = decrypt_text(data["descricao"])
    for field in ("func_nome", "func_cpf", "func_cnpj"):
        if field in data:
            data[field] = decrypt_text(data[field])
    return data


def encrypt_vale_payload(valor: object, descricao: object) -> dict[str, str]:
    return {
        "valor": encrypt_decimal(valor),
        "descricao": encrypt_text(descricao),
        "valor_hash": blind_index(valor, "money"),
        "descricao_hash": blind_index(descricao, "text"),
    }


def migrate_sensitive_fields(conn: sqlite3.Connection) -> None:
    for migrate in (
        _migrate_funcionarios,
        _migrate_empresa,
        _migrate_vales,
        _migrate_fato_vales,
        _migrate_audit_logs,
    ):
        with contextlib.suppress(sqlite3.DatabaseError):
            migrate(conn)


def rehash_blind_indexes(conn: sqlite3.Connection) -> None:
    """Recalcula todos os ``*_hash`` sem engolir erros: o chamador desfaz tudo.

    Tabela ausente (esquema legado) e pulada, pois nao ha indice gravado nela.
    Tabela presente com colunas faltando e pulada com aviso no log: seus outros
    hashes continuam na chave antiga e precisam de reparo manual. Falha de
    decifragem propaga e aborta a migracao inteira.
    """
    from nucleo.database import validate_sql_identifier

    for table, columns, migrate in (
        ("funcionarios", {"nome", "cpf", "cnpj_terceirizado", "pix", "nome_hash",
                          "cpf_hash", "cnpj_terceirizado_hash", "pix_hash"}, _migrate_funcionarios),
        ("empresa", {"cnpj", "telefone", "email", "cnpj_hash", "telefone_hash",
                     "email_hash"}, _migrate_empresa),
        ("vales", {"valor", "descricao", "valor_hash", "descricao_hash"}, _migrate_vales),
    ):
        safe_table = validate_sql_identifier(table, kind="table")
        present = {str(row[1]) for row in conn.execute(f"PRAGMA table_info({safe_table})")}
        if columns <= present:
            migrate(conn)
        elif present & columns:
            logger.warning(
                "blind_index_v2: tabela %s com colunas ausentes %s; hashes nao recalculados",
                table, sorted(columns - present),
            )


def _migrate_funcionarios(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT id, nome, cpf, cnpj_terceirizado, pix
        FROM funcionarios
        """
    ).fetchall()
    for row in rows:
        nome = decrypt_text(row["nome"])
        cpf = decrypt_text(row["cpf"])
        cnpj = decrypt_text(row["cnpj_terceirizado"])
        pix = decrypt_text(row["pix"])
        conn.execute(
            """
            UPDATE funcionarios
            SET nome=?,
                cpf=?,
                cnpj_terceirizado=?,
                pix=?,
                nome_hash=?,
                cpf_hash=?,
                cnpj_terceirizado_hash=?,
                pix_hash=?
            WHERE id=?
            """,
            (
                _keep_or_encrypt_text(row["nome"]),
                _keep_or_encrypt_text(row["cpf"]),
                _keep_or_encrypt_text(row["cnpj_terceirizado"]),
                _keep_or_encrypt_text(row["pix"]),
                blind_index(nome, "name"),
                blind_index(cpf, "cpf"),
                blind_index(cnpj, "cnpj"),
                blind_index(pix, "pix"),
                row["id"],
            ),
        )


def _migrate_empresa(conn: sqlite3.Connection) -> None:
    rows = conn.execute("SELECT id, cnpj, telefone, email FROM empresa").fetchall()
    for row in rows:
        cnpj = decrypt_text(row["cnpj"])
        telefone = decrypt_text(row["telefone"])
        email = decrypt_text(row["email"])
        conn.execute(
            """
            UPDATE empresa
            SET cnpj=?,
                telefone=?,
                email=?,
                cnpj_hash=?,
                telefone_hash=?,
                email_hash=?
            WHERE id=?
            """,
            (
                _keep_or_encrypt_text(row["cnpj"]),
                _keep_or_encrypt_text(row["telefone"]),
                _keep_or_encrypt_text(row["email"]),
                blind_index(cnpj, "cnpj"),
                blind_index(telefone, "phone"),
                blind_index(email, "email"),
                row["id"],
            ),
        )


def _migrate_vales(conn: sqlite3.Connection) -> None:
    rows = conn.execute("SELECT id, valor, descricao FROM vales").fetchall()
    for row in rows:
        valor = decrypt_decimal(row["valor"])
        descricao = decrypt_text(row["descricao"])
        conn.execute(
            """
            UPDATE vales
            SET valor=?,
                descricao=?,
                valor_hash=?,
                descricao_hash=?
            WHERE id=?
            """,
            (
                _keep_or_encrypt_decimal(row["valor"]),
                _keep_or_encrypt_text(row["descricao"]),
                blind_index(valor, "money"),
                blind_index(descricao, "text"),
                row["id"],
            ),
        )


def _migrate_fato_vales(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT id, valor_concedido, valor_utilizado, saldo_restante
        FROM fato_vales
        """
    ).fetchall()
    for row in rows:
        conn.execute(
            """
            UPDATE fato_vales
            SET valor_concedido=?,
                valor_utilizado=?,
                saldo_restante=?
            WHERE id=?
            """,
            (
                _keep_or_encrypt_decimal(row["valor_concedido"]),
                _keep_or_encrypt_decimal(row["valor_utilizado"]),
                _keep_or_encrypt_decimal(row["saldo_restante"]),
                row["id"],
            ),
        )


def _migrate_audit_logs(conn: sqlite3.Connection) -> None:
    from nucleo.database import validate_sql_identifier

    for table, column in (("auditoria_log", "detalhes"), ("logs_auditoria", "details")):
        safe_table = validate_sql_identifier(table, kind="table")
        safe_column = validate_sql_identifier(column, kind="column")
        rows = conn.execute(
            f"SELECT id, {safe_column} FROM {safe_table} WHERE {safe_column} IS NOT NULL AND {safe_column} != ''"
        ).fetchall()
        for row in rows:
            if is_encrypted(row[column]):
                continue
            conn.execute(
                f"UPDATE {safe_table} SET {safe_column}=? WHERE id=?",
                (encrypt_json(row[column]), row["id"]),
            )
