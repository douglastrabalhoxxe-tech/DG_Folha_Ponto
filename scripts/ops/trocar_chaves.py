"""Troca as chaves de uma instalacao recifrando banco e arquivos, com volta atras.

Uso (nenhum valor de chave e impresso):

    python scripts/ops/trocar_chaves.py ensaiar --raiz C:/app --area D:/cofre/troca
    python scripts/ops/trocar_chaves.py aplicar --raiz C:/app --area D:/cofre/troca
    python scripts/ops/trocar_chaves.py voltar  --raiz C:/app --area D:/cofre/troca

``ensaiar`` trabalha numa copia e pode rodar com o sistema no ar. ``aplicar`` exige
o servico parado: recifra outra copia, confere tudo e so entao troca os arquivos.
Antes de trocar, guarda em ``<area>/backup`` uma copia completa e prova que ela
restaura. Os originais, inclusive as chaves antigas, ficam em ``<area>/antes`` e o que
a chave ja nao abria e listado em ``<area>/ilegiveis.json``, sem ser alterado. ``voltar``
guarda antes o estado atual em ``<area>/desfeito-*``, com as batidas feitas depois da troca.
A area precisa ficar fora do repositorio, em pasta que so o administrador leia.
"""
from __future__ import annotations

import argparse
import configparser
import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from modelos import auditoria_model  # noqa: E402
from nucleo import field_crypto, ponto_integrity, security_integrity, tablet_data_crypto  # noqa: E402

TOKEN = re.compile(r"(?<!tablet:)enc:v1:[A-Za-z0-9_\-=]+")
ASSINATURA = re.compile(r"hmac:v1:[0-9a-f]{64}")
ANEXO = b"enc:v1:"
INDICES = {
    "funcionarios": {"nome_hash", "cpf_hash", "cnpj_terceirizado_hash", "pix_hash"},
    "empresa": {"cnpj_hash", "telefone_hash", "email_hash"},
    "vales": {"valor_hash", "descricao_hash"},
}
DO_TABLET = (
    ("tablet_dispositivos", "CAST(id AS TEXT)", "dados_sensiveis"),
    ("tablet_batidas", "COALESCE(NULLIF(uuid_batida, ''), CAST(id AS TEXT))", "dados_sensiveis"),
    ("tablet_auditoria", "CAST(id AS TEXT)", "detalhes"),
    ("tablet_diagnosticos", "CAST(dispositivo_id AS TEXT) || ':' || evento_id", "detalhes"),
    ("tablet_sync_log", "CAST(id AS TEXT)", "detalhes"),
)
CADEIA_PONTO = (
    "previous_chain_hash", "registro_ponto_id", "funcionario_id", "data", "acao", "usuario",
    "hash_anterior", "hash_novo", "payload_anterior", "payload_novo", "created_at",
)
CONFIG = {
    "FOLHA_PONTO_SECRET": "secret_key",
    "FOLHA_PONTO_FIELD_KEY": "field_key",
    "FOLHA_PONTO_HMAC_KEY": "hmac_key",
    "FOLHA_PONTO_BACKUP_KEY": "backup_key",
}
# Tudo o que a instalacao precisa para voltar; o codigo fica no Git.
PASTAS = ("dados", "documentação", "config")
Ilegiveis = dict[str, dict[str, Any]]


class TrocaError(RuntimeError):
    """A troca parou sem alterar a instalacao."""


@contextlib.contextmanager
def chaves(field: str, hmac_key: str) -> Iterator[Fernet]:
    """Faz os modulos do sistema usarem um par de chaves durante o bloco."""
    nomes = {"FOLHA_PONTO_FIELD_KEY": field, "FOLHA_PONTO_HMAC_KEY": hmac_key}
    antes = {nome: os.environ.get(nome) for nome in nomes}
    config = field_crypto._CONFIG_PATH

    def usar(valores: dict[str, str | None]) -> None:
        for nome, valor in valores.items():
            if valor:
                os.environ[nome] = valor
            else:
                os.environ.pop(nome, None)
        field_crypto._key_bytes_cache = None
        field_crypto._fernet_instance = None
        field_crypto._hmac_key_cache = None

    # O config.ini da pasta de onde a ferramenta roda nao pode completar o par.
    field_crypto._CONFIG_PATH = os.devnull
    usar(dict(nomes))
    try:
        yield field_crypto._fernet()
    finally:
        field_crypto._CONFIG_PATH = config
        usar(antes)


def ler_env(caminho: Path) -> dict[str, str]:
    valores: dict[str, str] = {}
    if caminho.is_file():
        for linha in caminho.read_text(encoding="utf-8").splitlines():
            if "=" in linha and not linha.lstrip().startswith("#"):
                nome, valor = linha.split("=", 1)
                valores.setdefault(nome.strip(), valor.strip().strip('"').strip("'"))
    return valores


def chaves_em_uso(raiz: Path, env: Path) -> dict[str, str]:
    """Mesma ordem do sistema: arquivo de ambiente e, na falta, ``config.ini``."""
    config = configparser.ConfigParser(interpolation=None)
    config.read(raiz / "config.ini", encoding="utf-8")
    valores = ler_env(env)
    for nome, opcao in CONFIG.items():
        if not valores.get(nome):
            valores[nome] = config.get("server", opcao, fallback="").strip()
    for nome in ("FOLHA_PONTO_SECRET", "FOLHA_PONTO_FIELD_KEY", "FOLHA_PONTO_AUDIT_KEY"):
        if not valores.get(nome):
            raise TrocaError(f"{nome} não encontrada na instalação.")
    return valores


def gerar_chaves() -> dict[str, str]:
    novas = {nome: secrets.token_urlsafe(48) for nome in CONFIG}
    novas["FOLHA_PONTO_BACKUP_KEY"] = Fernet.generate_key().decode()
    return novas


def _tabelas(conn: sqlite3.Connection) -> list[tuple[str, list[str]]]:
    nomes = [
        str(linha[0])
        for linha in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    ]
    return [(nome, [str(c[1]) for c in conn.execute(f'PRAGMA table_info("{nome}")')]) for nome in nomes]


def _abrir(
    texto: str, fernet: Fernet, trocar: Callable[[str], str], ilegivel: Callable[[], None] = lambda: None,
) -> str:
    """Substitui cada token pelo resultado de ``trocar`` sobre o texto claro.

    Token que a chave nao abre (gravado com outra chave, ja ilegivel antes) fica como esta.
    """
    def um(achado: re.Match[str]) -> str:
        token = achado.group()[len("enc:v1:"):]
        token += "=" * (-len(token) % 4)
        try:
            claro = fernet.decrypt(token.encode()).decode()
        except InvalidToken:
            ilegivel()
            return achado.group()
        return trocar(_abrir(claro, fernet, trocar, ilegivel))

    return TOKEN.sub(um, texto)


def _mapa_de_assinaturas(conn: sqlite3.Connection, velha: tuple[str, str], nova: tuple[str, str]) -> dict[str, str]:
    """Liga cada assinatura valida antiga a nova; adulterada fica de fora."""
    conn.row_factory = sqlite3.Row
    itens: list[tuple[Callable[[Any], str], dict[str, Any]]] = []
    with chaves(*velha):
        for linha in conn.execute("SELECT * FROM registros_ponto"):
            dado = dict(linha)
            try:
                dado["observacao"] = field_crypto.decrypt_text(dado["observacao"])
            except RuntimeError:
                continue
            itens.append((ponto_integrity.calculate_ponto_hash, dado))
        for coluna in ("payload_anterior", "payload_novo"):
            for linha in conn.execute(f"SELECT {coluna} FROM ponto_integridade_log WHERE {coluna}<>''"):
                try:
                    dado = field_crypto.decrypt_json(linha[0])
                except RuntimeError:
                    continue
                if isinstance(dado, dict):
                    itens.append((ponto_integrity.calculate_ponto_hash, dado))
        itens += [(security_integrity.calculate_user_hash, dict(r)) for r in conn.execute("SELECT * FROM usuarios")]
        itens += [
            (security_integrity.calculate_permission_hash, dict(r))
            for r in conn.execute("SELECT * FROM usuario_permissoes")
        ]
        validos = [(calc, dado) for calc, dado in itens if dado.get("integridade_hash") == calc(dado)]
    with chaves(*nova):
        return {str(dado["integridade_hash"]): calc(dado) for calc, dado in validos}


def _hash_cadeia_ponto(linha: sqlite3.Row) -> str:
    texto = json.dumps(
        {campo: linha[campo] for campo in CADEIA_PONTO}, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    return field_crypto.keyed_hmac(texto, "ponto_integrity_log:v1")


def _hash_auditoria(linha: sqlite3.Row, segredo: bytes) -> str:
    texto = auditoria_model._audit_row_canonical(linha, str(linha["hash_anterior"] or ""))
    return hmac.new(segredo, texto.encode(), hashlib.sha256).hexdigest()


def _refazer_cadeia(
    conn: sqlite3.Connection, validos: dict[int, str], tabela: str, anterior: str, atual: str,
    calcular: Callable[[sqlite3.Row], str],
) -> None:
    """Refaz os elos que eram validos; elo quebrado continua quebrado."""
    mapa: dict[str, str] = {}
    for (rid,) in conn.execute(f"SELECT id FROM {tabela} ORDER BY id").fetchall():
        linha = conn.execute(f"SELECT * FROM {tabela} WHERE id=?", (rid,)).fetchone()
        conn.execute(
            f"UPDATE {tabela} SET {anterior}=? WHERE id=?",
            (mapa.get(str(linha[anterior] or ""), linha[anterior]), rid),
        )
        if rid in validos:
            linha = conn.execute(f"SELECT * FROM {tabela} WHERE id=?", (rid,)).fetchone()
            novo = calcular(linha)
            mapa[validos[rid]] = novo
            conn.execute(f"UPDATE {tabela} SET {atual}=? WHERE id=?", (novo, rid))


def _anotar(ilegiveis: Ilegiveis, onde: str, rid: int | str) -> None:
    item = ilegiveis.setdefault(onde, {"quantos": 0, "ids": []})
    item["quantos"] += 1
    item["ids"].append(rid)


def recifrar_banco(
    origem: Path, destino: Path, velha: tuple[str, str], nova: tuple[str, str], segredo_auditoria: bytes,
) -> tuple[int, Ilegiveis]:
    """Copia ``origem`` e recifra a copia. Devolve as celulas trocadas e as ilegiveis."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(origem)) as fonte, contextlib.closing(sqlite3.connect(destino)) as copia:
        fonte.backup(copia)
    trocadas = 0
    ilegiveis: Ilegiveis = {}
    with contextlib.closing(sqlite3.connect(destino)) as conn:
        conn.isolation_level = None
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("BEGIN IMMEDIATE")
        mapa = _mapa_de_assinaturas(conn, velha, nova)
        with chaves(*velha):
            cadeia = {
                r["id"]: r["chain_hash"] for r in conn.execute("SELECT * FROM ponto_integridade_log")
                if _hash_cadeia_ponto(r) == r["chain_hash"]
            }
            fernet_velha = field_crypto._fernet()
        trilha = {
            r["id"]: r["hash_registro"]
            for r in conn.execute("SELECT * FROM auditoria_log WHERE COALESCE(hash_registro,'')<>''")
            if _hash_auditoria(r, segredo_auditoria) == r["hash_registro"]
        }
        gatilhos = conn.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger'").fetchall()
        for nome, _sql in gatilhos:
            conn.execute(f'DROP TRIGGER "{nome}"')
        with chaves(*nova) as fernet_nova:
            def assinar(texto: str) -> str:
                return ASSINATURA.sub(lambda m: mapa.get(m.group(), m.group()), texto)

            def cifrar(claro: str) -> str:
                return "enc:v1:" + fernet_nova.encrypt(assinar(claro).encode()).decode()

            for tabela, colunas in _tabelas(conn):
                for linha in conn.execute(f'SELECT rowid AS _rid, * FROM "{tabela}"').fetchall():
                    for posicao, coluna in enumerate(colunas, 1):
                        valor = linha[posicao]
                        if isinstance(valor, bytes) and ANEXO in valor:
                            raise TrocaError(f"{tabela}.{coluna} guarda dado cifrado em formato não previsto.")
                        if not isinstance(valor, str) or ("enc:v1:" not in valor and "hmac:v1:" not in valor):
                            continue
                        falhas: list[None] = []
                        novo = assinar(_abrir(valor, fernet_velha, cifrar, lambda f=falhas: f.append(None)))
                        if falhas:
                            _anotar(ilegiveis, f"{tabela}.{coluna}", int(linha[0]))
                        if novo != valor:
                            conn.execute(f'UPDATE "{tabela}" SET "{coluna}"=? WHERE rowid=?', (novo, linha[0]))
                            trocadas += 1
            field_crypto.rehash_blind_indexes(conn)
            _refazer_cadeia(
                conn, cadeia, "ponto_integridade_log", "previous_chain_hash", "chain_hash", _hash_cadeia_ponto,
            )
        _refazer_cadeia(
            conn, trilha, "auditoria_log", "hash_anterior", "hash_registro",
            lambda linha: _hash_auditoria(linha, segredo_auditoria),
        )
        for _nome, sql in gatilhos:
            conn.execute(sql)
        conn.execute("COMMIT")
    return trocadas, ilegiveis


def _situacao(conn: sqlite3.Connection, segredo_auditoria: bytes) -> dict[str, object]:
    """Resultado de cada conferencia de integridade, com a chave do momento."""
    conn.row_factory = sqlite3.Row
    return {
        "ponto": [
            ponto_integrity.verify_ponto_integrity(r)["status"]
            for r in conn.execute("SELECT * FROM registros_ponto ORDER BY id")
        ],
        "usuarios": [
            security_integrity.verify_user_integrity(r)["status"] for r in conn.execute("SELECT * FROM usuarios ORDER BY id")
        ],
        "permissoes": [
            security_integrity.verify_permission_integrity(r)["status"]
            for r in conn.execute("SELECT * FROM usuario_permissoes ORDER BY id")
        ],
        "historico_do_ponto": [
            _hash_cadeia_ponto(r) == r["chain_hash"] for r in conn.execute("SELECT * FROM ponto_integridade_log ORDER BY id")
        ],
        "auditoria": [
            _hash_auditoria(r, segredo_auditoria) == r["hash_registro"]
            for r in conn.execute("SELECT * FROM auditoria_log ORDER BY id")
        ],
        "gatilhos": [tuple(r) for r in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger' ORDER BY name")],
    }


def _em_claro(conn: sqlite3.Connection, fernet: Fernet) -> Iterator[tuple[object, ...]]:
    ignorar = {"chain_hash", "previous_chain_hash", "hash_anterior", "hash_registro"}
    for tabela, colunas in _tabelas(conn):
        fora = INDICES.get(tabela, set()) | (ignorar if tabela in {"auditoria_log", "ponto_integridade_log"} else set())
        yield tabela, *colunas
        for linha in conn.execute(f'SELECT rowid AS _rid, * FROM "{tabela}" ORDER BY rowid'):
            yield tabela, linha[0], *(
                None if coluna in fora
                else ASSINATURA.sub("hmac", _abrir(valor, fernet, str)) if isinstance(valor, str)
                else valor
                for coluna, valor in zip(colunas, tuple(linha)[1:], strict=True)
            )


def conferir_banco(
    antes: Path, depois: Path, velha: tuple[str, str], nova: tuple[str, str], segredo_auditoria: bytes,
) -> dict[str, int]:
    """Prova que o conteudo em claro e as conferencias nao mudaram."""
    with contextlib.closing(sqlite3.connect(antes)) as a, contextlib.closing(sqlite3.connect(depois)) as b:
        with chaves(*velha) as fernet_velha:
            situacao = _situacao(a, segredo_auditoria)
        with chaves(*nova) as fernet_nova:
            if _situacao(b, segredo_auditoria) != situacao:
                raise TrocaError("A conferência de integridade mudou depois da troca.")
        linhas = 0
        for esquerda, direita in zip(_em_claro(a, fernet_velha), _em_claro(b, fernet_nova), strict=True):
            if esquerda != direita:
                raise TrocaError(f"Conteúdo diferente depois da troca na tabela {esquerda[0]}.")
            linhas += 1
        if b.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise TrocaError("O banco novo não passou na verificação do SQLite.")
        return {
            "linhas": linhas,
            **{
                nome: len(valor) for nome, valor in situacao.items() if isinstance(valor, list) and nome != "gatilhos"
            },
        }


def _entrada_nova(modulo: Any) -> dict[str, str]:
    material = secrets.token_bytes(32)
    return {
        "algorithm": "AES-256-GCM",
        "material": modulo._b64encode(material),
        "check": modulo._b64encode(modulo._key_check(material)),
    }


def _chaveiro_com_nova(origem: Path, modulo: Any, prefixo: str) -> tuple[dict[str, Any], str]:
    chaveiro = json.loads(origem.read_text(encoding="utf-8"))
    kid = f"{prefixo}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}-{secrets.token_hex(4)}"
    chaveiro["keys"][kid] = _entrada_nova(modulo)
    chaveiro["active_key_id"] = kid
    return chaveiro, kid


def _gravar(caminho: Path, conteudo: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(conteudo, encoding="utf-8")
    with contextlib.suppress(OSError):
        caminho.chmod(0o600)


def recifrar_tablet(
    banco: Path, chaveiro_antigo: Path, chaveiro_novo: Path, ilegiveis: Ilegiveis,
) -> int:
    """Passa os dados do tablet para uma chave nova e deixa so ela no chaveiro."""
    dados, kid = _chaveiro_com_nova(chaveiro_antigo, tablet_data_crypto, "tablet")
    _gravar(chaveiro_novo, json.dumps(dados, indent=2, sort_keys=True) + "\n")
    trocadas = 0
    with contextlib.closing(sqlite3.connect(banco)) as conn:
        existentes = dict(_tabelas(conn))
        for tabela, registro, campo in DO_TABLET:
            coluna = f"{campo}_criptografados"
            if coluna not in existentes.get(tabela, []):
                continue
            for rid, record, token in conn.execute(
                f"SELECT rowid, {registro}, {coluna} FROM {tabela} WHERE COALESCE({coluna},'')<>''"
            ).fetchall():
                contexto = {"table": tabela, "record": record, "field": campo}
                try:
                    claro = tablet_data_crypto.decrypt_tablet_json(token, **contexto, keyring_path=chaveiro_antigo)
                except tablet_data_crypto.TabletDataError:
                    _anotar(ilegiveis, f"{tabela}.{coluna}", int(rid))
                    continue
                novo = tablet_data_crypto.encrypt_tablet_json(claro, **contexto, keyring_path=chaveiro_novo)
                if tablet_data_crypto.decrypt_tablet_json(novo, **contexto, keyring_path=chaveiro_novo) != claro:
                    raise TrocaError("Dado do tablet diferente depois da troca.")
                conn.execute(f"UPDATE {tabela} SET {coluna}=? WHERE rowid=?", (novo, rid))
                trocadas += 1
        conn.commit()
    dados["keys"] = {kid: dados["keys"][kid]}
    _gravar(chaveiro_novo, json.dumps(dados, indent=2, sort_keys=True) + "\n")
    return trocadas


def _tablet_em_claro(banco: Path, chaveiro: Path) -> list[tuple[object, ...]]:
    """Conteudo aberto do tablet; o que nao abre entra como esta gravado."""
    saida: list[tuple[object, ...]] = []
    with contextlib.closing(sqlite3.connect(banco)) as conn:
        existentes = dict(_tabelas(conn))
        for tabela, registro, campo in DO_TABLET:
            coluna = f"{campo}_criptografados"
            if coluna not in existentes.get(tabela, []):
                continue
            for rid, record, token in conn.execute(f"SELECT rowid, {registro}, {coluna} FROM {tabela} ORDER BY rowid"):
                valor: object = token
                if token:
                    with contextlib.suppress(tablet_data_crypto.TabletDataError):
                        valor = tablet_data_crypto.decrypt_tablet_json(
                            token, table=tabela, record=record, field=campo, keyring_path=chaveiro,
                        )
                saida.append((tabela, rid, valor))
    return saida


def recifrar_arquivos(
    raiz: Path, pastas: list[Path], destino: Path, velha: Fernet, nova: Fernet, ilegiveis: Ilegiveis,
) -> int:
    """Recifra fotos e anexos; so entram arquivos que comecam com o prefixo."""
    total = 0
    for pasta in pastas:
        for arquivo in sorted(pasta.rglob("*")) if pasta.is_dir() else []:
            if not arquivo.is_file() or arquivo.is_symlink():
                continue
            with arquivo.open("rb") as aberto:
                if aberto.read(len(ANEXO)) != ANEXO:
                    continue
            try:
                claro = velha.decrypt(arquivo.read_bytes().strip()[len(ANEXO):])
            except InvalidToken:
                _anotar(ilegiveis, "arquivos", arquivo.relative_to(raiz).as_posix())
                continue
            novo = ANEXO + nova.encrypt(claro)
            if nova.decrypt(novo[len(ANEXO):]) != claro:
                raise TrocaError("Arquivo diferente depois da troca.")
            alvo = destino / arquivo.relative_to(raiz)
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_bytes(novo)
            total += 1
    return total


def dependem_da_chave_antiga(raiz: Path, banco: Path, velha: Fernet) -> list[str]:
    """Copias e exportacoes com dado cifrado no meio: ficam como estao e pedem a chave antiga."""
    achados = []
    for arquivo in _da_instalacao(raiz, banco):
        conteudo = b"" if arquivo == banco else arquivo.read_bytes()
        if conteudo.startswith(ANEXO):
            continue
        for token in re.finditer(rb"(?<!tablet:)enc:v1:([A-Za-z0-9_\-=]+)", conteudo):
            with contextlib.suppress(InvalidToken):
                velha.decrypt(token[1])
                achados.append(arquivo.relative_to(raiz).as_posix())
                break
    return achados


def _env_novo(texto: str, novas: dict[str, str]) -> str:
    linhas = [
        linha for linha in texto.splitlines() if linha.split("=", 1)[0].strip() not in novas
    ]
    return "\n".join([*linhas, *(f"{nome}={valor}" for nome, valor in novas.items())]) + "\n"


def _config_novo(texto: str) -> str:
    """Tira do ``config.ini`` as chaves que agora vivem so no arquivo de ambiente."""
    opcoes = "|".join(CONFIG.values())
    return re.sub(rf"(?im)^[ \t]*(?:{opcoes})[ \t]*[=:].*(?:\r?\n|$)", "", texto)


def preparar(raiz: Path, env: Path, banco: Path, novo: Path, *, preservar_ilegiveis: bool = False) -> dict[str, Any]:
    """Monta em ``novo`` a instalacao recifrada, sem tocar nos originais."""
    usadas = chaves_em_uso(raiz, env)
    novas = gerar_chaves()
    velha = (usadas["FOLHA_PONTO_FIELD_KEY"], usadas["FOLHA_PONTO_HMAC_KEY"])
    nova = (novas["FOLHA_PONTO_FIELD_KEY"], novas["FOLHA_PONTO_HMAC_KEY"])
    auditoria = usadas["FOLHA_PONTO_AUDIT_KEY"].encode()
    copia = novo / banco.relative_to(raiz)
    original = novo.parent / "original.db"
    novo.mkdir(parents=True)
    with (
        contextlib.closing(sqlite3.connect(f"{banco.as_uri()}?mode=ro", uri=True)) as fonte,
        contextlib.closing(sqlite3.connect(original)) as destino,
    ):
        fonte.backup(destino)
    celulas, ilegiveis = recifrar_banco(original, copia, velha, nova, auditoria)
    resumo: dict[str, Any] = {"celulas": celulas, "ilegiveis": ilegiveis}
    resumo["conferido"] = conferir_banco(original, copia, velha, nova, auditoria)
    segredos = raiz / "config" / "segredos"
    if (segredos / "tablet_dados.keys.json").is_file():
        resumo["dados_do_tablet"] = recifrar_tablet(
            copia, segredos / "tablet_dados.keys.json", novo / "config/segredos/tablet_dados.keys.json",
            ilegiveis,
        )
        if _tablet_em_claro(original, segredos / "tablet_dados.keys.json") != _tablet_em_claro(
            copia, novo / "config/segredos/tablet_dados.keys.json"
        ):
            raise TrocaError("Dado do tablet diferente depois da troca.")
    if (segredos / "fotos_faciais.keys.json").is_file():
        from nucleo import signature_photo_crypto

        dados, kid = _chaveiro_com_nova(segredos / "fotos_faciais.keys.json", signature_photo_crypto, "face")
        # Foto de assinatura ja gravada depende da chave antiga: nesse caso ela fica so para leitura.
        if not any((raiz / "dados").rglob("*.fpae")):
            dados["keys"] = {kid: dados["keys"][kid]}
        _gravar(novo / "config/segredos/fotos_faciais.keys.json", json.dumps(dados, indent=2, sort_keys=True) + "\n")
        resumo["chaves_de_fotos"] = len(dados["keys"])
    with chaves(*velha) as fernet_velha:
        pass
    with chaves(*nova) as fernet_nova:
        pass
    pastas = [raiz / "dados", raiz / "documentação"]
    resumo["arquivos"] = recifrar_arquivos(raiz, pastas, novo, fernet_velha, fernet_nova, ilegiveis)
    resumo["dependem_da_chave_antiga"] = dependem_da_chave_antiga(raiz, banco, fernet_velha)
    if ilegiveis and not preservar_ilegiveis:
        raise TrocaError(
            "Há dados que a chave atual já não abre. Confira e repita com --preservar-ilegiveis para "
            f"mantê-los como estão: {json.dumps(_contagem(ilegiveis), ensure_ascii=False)}"
        )
    if not usadas.get("FOLHA_PONTO_PAIRING_KEY"):
        # Sem ela o sistema recusa parear aparelhos; nao ha codigo gravado que dependa dela.
        novas["FOLHA_PONTO_PAIRING_KEY"] = secrets.token_urlsafe(48)
    novas["FOLHA_PONTO_SECRET_ANTERIOR"] = usadas["FOLHA_PONTO_SECRET"]
    texto = env.read_text(encoding="utf-8") if env.is_file() else ""
    _gravar(novo.parent / "env.novo", _env_novo(texto, novas))
    if (raiz / "config.ini").is_file():
        _gravar(novo / "config.ini", _config_novo((raiz / "config.ini").read_text(encoding="utf-8")))
    return resumo


def _contagem(ilegiveis: Ilegiveis) -> dict[str, int]:
    return {onde: int(item["quantos"]) for onde, item in ilegiveis.items()}


def _sha(caminho: Path) -> str:
    with caminho.open("rb") as aberto:
        return hashlib.file_digest(aberto, "sha256").hexdigest()


def _copiar_conferindo(origem: Path, destino: Path) -> str:
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(origem, destino)
    digest = _sha(origem)
    if _sha(destino) != digest:
        raise TrocaError("Uma cópia de segurança saiu diferente do original.")
    return digest


def _da_instalacao(raiz: Path, banco: Path) -> list[Path]:
    """Banco, fotos, anexos, chaveiros e configuracao; sem o codigo."""
    achados = {banco}
    for nome in PASTAS:
        achados |= {a for a in (raiz / nome).rglob("*") if a.is_file() and not a.is_symlink()}
    if (raiz / "config.ini").is_file():
        achados.add(raiz / "config.ini")
    return sorted(achados - set(_sidecars(banco)))


def guardar_backup(raiz: Path, env: Path, banco: Path, destino: Path) -> int:
    """Copia tudo e prova a volta: restaura em outra pasta e confere arquivo por arquivo."""
    digests = {
        a.relative_to(raiz).as_posix(): _copiar_conferindo(a, destino / "raiz" / a.relative_to(raiz))
        for a in _da_instalacao(raiz, banco)
    }
    if env.is_file():
        _copiar_conferindo(env, destino / "env")
    _gravar(destino / "sha256.json", json.dumps(digests, indent=2, ensure_ascii=False) + "\n")
    prova = destino / "prova"
    try:
        for nome, digest in digests.items():
            if _copiar_conferindo(destino / "raiz" / nome, prova / nome) != digest:
                raise TrocaError("O backup restaurado saiu diferente do original.")
        usadas = chaves_em_uso(destino / "raiz", destino / "env")
        par = (usadas["FOLHA_PONTO_FIELD_KEY"], usadas["FOLHA_PONTO_HMAC_KEY"])
        conferir_banco(banco, prova / banco.relative_to(raiz), par, par, usadas["FOLHA_PONTO_AUDIT_KEY"].encode())
    finally:
        shutil.rmtree(prova, ignore_errors=True)
    return len(digests)


def _sidecars(banco: Path) -> list[Path]:
    return [Path(f"{banco}{fim}") for fim in ("-wal", "-shm") if Path(f"{banco}{fim}").exists()]


def _exigir_parado(banco: Path) -> None:
    try:
        with contextlib.closing(sqlite3.connect(banco, timeout=1)) as conn:
            conn.execute("PRAGMA locking_mode=EXCLUSIVE")
            if conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]:
                raise TrocaError("O banco está em uso. Pare o serviço antes de aplicar.")
            conn.execute("BEGIN EXCLUSIVE")
            conn.execute("ROLLBACK")
    except sqlite3.OperationalError as exc:
        raise TrocaError("O banco está em uso. Pare o serviço antes de aplicar.") from exc


def restaurar(raiz: Path, env: Path, banco: Path, antes: Path) -> int:
    """Devolve os originais guardados, sem as batidas feitas depois da troca."""
    arquivos = [a for a in (antes / "raiz").rglob("*") if a.is_file()]
    if not arquivos or not (antes / "env").is_file():
        raise TrocaError("Não há originais guardados nesta área.")
    for lateral in _sidecars(banco):
        lateral.unlink()
    for arquivo in arquivos:
        shutil.copy2(arquivo, raiz / arquivo.relative_to(antes / "raiz"))
    shutil.copy2(antes / "env", env)
    return len(arquivos)


def aplicar(raiz: Path, env: Path, banco: Path, area: Path, *, preservar_ilegiveis: bool = False) -> dict[str, Any]:
    antes = area / "antes"
    if antes.exists() or (area / "backup").exists():
        raise TrocaError("Esta área já guarda uma troca anterior. Use outra pasta.")
    _exigir_parado(banco)
    try:
        guardados = guardar_backup(raiz, env, banco, area / "backup")
    except BaseException:
        shutil.rmtree(area / "backup", ignore_errors=True)
        raise
    trabalho = area / "aplicacao"
    novo = trabalho / "novo"
    try:
        resumo = preparar(raiz, env, banco, novo, preservar_ilegiveis=preservar_ilegiveis)
    except BaseException:
        # Nada foi trocado: sem o backup desta tentativa, a area pode ser usada de novo.
        shutil.rmtree(trabalho, ignore_errors=True)
        shutil.rmtree(area / "backup", ignore_errors=True)
        raise
    resumo["backup_restaurado_e_conferido"] = guardados
    _gravar(area / "ilegiveis.json", json.dumps(resumo["ilegiveis"], indent=2, ensure_ascii=False) + "\n")
    arquivos = [a for a in novo.rglob("*") if a.is_file()]
    for arquivo in arquivos:
        relativo = arquivo.relative_to(novo)
        _copiar_conferindo(raiz / relativo, antes / "raiz" / relativo)
    if env.is_file():
        shutil.copy2(env, antes / "env")
    else:
        (antes / "env").write_text("", encoding="utf-8")
    _exigir_parado(banco)
    try:
        for lateral in _sidecars(banco):
            lateral.unlink()
        for arquivo in arquivos:
            destino = raiz / arquivo.relative_to(novo)
            # copyfile preserva as permissoes que o servico ja tem no destino.
            shutil.copyfile(arquivo, destino)
            if _sha(destino) != _sha(arquivo):
                raise TrocaError("Um arquivo gravado saiu diferente do conferido. Tudo foi devolvido.")
        shutil.copyfile(trabalho / "env.novo", env)
    except BaseException:
        restaurar(raiz, env, banco, antes)
        raise
    shutil.rmtree(trabalho)
    return resumo


def main(argumentos: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Troca as chaves da instalação com volta atrás.")
    parser.add_argument("acao", choices=("ensaiar", "aplicar", "voltar"))
    parser.add_argument("--raiz", type=Path, required=True)
    parser.add_argument("--area", type=Path, required=True)
    parser.add_argument("--env", type=Path, help="padrão: <raiz>/.env")
    parser.add_argument("--banco", type=Path, help="padrão: <raiz>/dados/folha_ponto.db")
    parser.add_argument("--preservar-ilegiveis", action="store_true", help="mantém o que a chave atual já não abre")
    args = parser.parse_args(argumentos)
    raiz, area = args.raiz.resolve(), args.area.resolve()
    env = (args.env or raiz / ".env").resolve()
    banco = (args.banco or raiz / "dados" / "folha_ponto.db").resolve()
    try:
        if area == raiz or raiz in area.parents:
            raise TrocaError("A área precisa ficar fora da pasta da instalação.")
        if not banco.is_file():
            raise TrocaError("Banco da instalação não encontrado.")
        if args.acao == "voltar":
            _exigir_parado(banco)
            desfeito = area / f"desfeito-{datetime.now(UTC):%Y%m%dT%H%M%S%f}"
            for arquivo in _da_instalacao(raiz, banco):
                _copiar_conferindo(arquivo, desfeito / "raiz" / arquivo.relative_to(raiz))
            if env.is_file():
                _copiar_conferindo(env, desfeito / "env")
            resultado: dict[str, Any] = {"restaurados": restaurar(raiz, env, banco, area / "antes")}
        elif args.acao == "aplicar":
            resultado = aplicar(raiz, env, banco, area, preservar_ilegiveis=args.preservar_ilegiveis)
        else:
            ensaio = area / "ensaio"
            try:
                resultado = preparar(
                    raiz, env, banco, ensaio / "novo", preservar_ilegiveis=args.preservar_ilegiveis,
                )
            finally:
                shutil.rmtree(ensaio, ignore_errors=True)
    except TrocaError as exc:
        print(f"PAROU: {exc}")
        return 1
    if "ilegiveis" in resultado:
        resultado["ilegiveis"] = _contagem(resultado["ilegiveis"])
    print(json.dumps({"acao": args.acao, "ok": True, **resultado}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
