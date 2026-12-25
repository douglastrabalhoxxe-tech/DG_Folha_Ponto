"""Registro de marcacoes do REP-P, comprovante, AFD e AEJ (Portaria MTP 671/2021).

Leiautes oficiais do gov.br (AFD versao 004, AEJ versao 002). Somente CLT entra
no registro e nos arquivos. O registro e so de inclusao: nada e alterado depois.
Arquivos e comprovantes saem SEM assinatura ICP-Brasil ate haver certificado.
"""

import configparser
import hashlib
import io
import re
from datetime import date, datetime
from typing import Any
from xml.sax.saxutils import escape

from modelos.empresa_model import get_empresa
from modelos.funcionarios_model import get_funcionario
from nucleo import paths
from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_text, encrypt_text
from nucleo.jornada import tem_cnpj_terceirizado
from nucleo.ponto_integrity import decrypt_ponto_row
from nucleo.time_utils import local_now, to_local
from servicos.tablet_piloto_db import get_tablet_conn

CAMPOS = ("entrada1", "saida1", "entrada2", "saida2", "entrada3", "saida3")
ASSINATURA = "ASSINATURA_DIGITAL_EM_ARQUIVO_P7S".ljust(100)
TITULO = "Comprovante de Registro de Ponto do Trabalhador"
PROGRAMA = "DG Folha Ponto"


def configuracao() -> dict[str, str]:
    """Secao [rep] do config.ini: dados que dependem de registro fora do codigo."""
    cfg = configparser.ConfigParser()
    cfg.read(paths.config_file(), encoding="utf-8")
    chaves = ("inpi", "desenvolvedor_documento", "desenvolvedor_nome",
              "desenvolvedor_email", "responsavel_cpf")
    return {chave: cfg.get("rep", chave, fallback="").strip() for chave in chaves}


def _digitos(valor: object) -> str:
    return re.sub(r"\D", "", str(valor or ""))


def _n(valor: object, tamanho: int) -> str:
    return _digitos(valor)[-tamanho:].rjust(tamanho, "0")


def _a(valor: object, tamanho: int) -> str:
    texto = " ".join(str(valor or "").split())
    return texto.encode("iso-8859-1", "replace").decode("iso-8859-1")[:tamanho].ljust(tamanho)


def crc16(texto: str) -> str:
    """CRC-16/KERMIT em 4 digitos hexadecimais."""
    crc = 0
    for byte in texto.encode("iso-8859-1"):
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return f"{crc:04X}"


def data_hora(valor: object) -> str:
    """AAAA-MM-ddThh:mm:00-0300 no fuso local."""
    momento = valor if isinstance(valor, datetime) else datetime.fromisoformat(
        str(valor).replace("Z", "+00:00")
    )
    local = to_local(momento) if momento.tzinfo else momento.astimezone()
    return local.strftime("%Y-%m-%dT%H:%M:00%z")


def _empregador() -> tuple[str, str, str, str]:
    empresa = dict(get_empresa() or {})
    documento = _digitos(empresa.get("cnpj"))
    tipo = "2" if len(documento) == 11 else "1"
    local = ", ".join(
        str(empresa.get(c) or "").strip()
        for c in ("endereco", "cidade", "estado")
        if str(empresa.get(c) or "").strip()
    )
    return tipo, documento, str(empresa.get("nome") or ""), local


def _funcionario(fid: int) -> dict[str, Any]:
    return dict(get_funcionario(fid, force_all=True, system_access=True) or {})


def _proximo_nsr(conn: Any) -> int:
    return int(conn.execute("SELECT COALESCE(MAX(nsr), 0) + 1 FROM rep_registros").fetchone()[0])


def _gravar(conn: Any, nsr: int, tipo: str, linha: str, *, fid: int = 0,
            uuid: str | None = None, marcado: str, chave: str = "", hash_: str = "") -> None:
    conn.execute(
        "INSERT INTO rep_registros (nsr, tipo, funcionario_id, uuid_batida, marcado_em, chave, hash, linha) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (nsr, tipo, fid, uuid, marcado, chave, hash_, encrypt_text(linha)),
    )


def _garantir_cadastro(conn: Any, tipo: str, fid: int, corpo_sem_data: str, agora: str) -> None:
    """Registro 2 (empresa) ou 5 (empregado) quando os dados sao novos ou mudaram."""
    chave = hashlib.sha256(corpo_sem_data.encode("utf-8")).hexdigest()
    ultimo = conn.execute(
        "SELECT chave FROM rep_registros WHERE tipo=? AND funcionario_id=? ORDER BY nsr DESC LIMIT 1",
        (tipo, fid),
    ).fetchone()
    if ultimo and ultimo["chave"] == chave:
        return
    nsr = _proximo_nsr(conn)
    responsavel = configuracao()["responsavel_cpf"]
    if tipo == "2":
        corpo = f"{_n(nsr, 9)}2{agora}{_n(responsavel, 14)}{corpo_sem_data}"
    else:
        operacao = "A" if ultimo else "I"
        corpo = f"{_n(nsr, 9)}5{agora}{operacao}{corpo_sem_data}{_n(responsavel, 11)}"
    _gravar(conn, nsr, tipo, corpo + crc16(corpo), fid=fid, marcado=agora, chave=chave)


def sincronizar() -> int:
    """Leva ao registro as batidas originais de CLT que ainda nao estao nele."""
    # shortcut: le todas as batidas a cada chamada; filtrar por id quando pesar
    from servicos.tablet_piloto_service import init_tablet_piloto_db

    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        batidas = [
            dict(linha)
            for linha in conn.execute(
                "SELECT uuid_batida, funcionario_id_sistema, data_hora_local, data_hora_servidor, "
                "origem, modo FROM tablet_batidas WHERE funcionario_id_sistema IS NOT NULL "
                "AND COALESCE(status_revisao, '') <> 'rejeitada' ORDER BY data_hora_servidor, id"
            )
        ]
    with get_conn() as conn:
        feitas = {
            r[0] for r in conn.execute("SELECT uuid_batida FROM rep_registros WHERE uuid_batida IS NOT NULL")
        }
    novas = [b for b in batidas if b["uuid_batida"] not in feitas]
    if not novas:
        return 0
    pessoas = {fid: _funcionario(fid) for fid in {int(b["funcionario_id_sistema"]) for b in novas}}
    tipo_doc, documento, razao, local = _empregador()
    total = 0
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        for batida in novas:
            fid = int(batida["funcionario_id_sistema"])
            func = pessoas[fid]
            if not func or tem_cnpj_terceirizado(func) or conn.execute(
                "SELECT 1 FROM rep_registros WHERE uuid_batida=?", (batida["uuid_batida"],)
            ).fetchone():
                continue
            gravado = data_hora(batida["data_hora_servidor"] or local_now())
            marcado = data_hora(batida["data_hora_local"])
            cpf = _n(func.get("cpf"), 11)
            _garantir_cadastro(
                conn, "2", 0,
                f"{tipo_doc}{_a(documento, 14)}{_n('', 14)}{_a(razao, 150)}{_a(local, 100)}",
                gravado,
            )
            _garantir_cadastro(conn, "5", fid, f"{_a(cpf, 12)}{_a(func.get('nome'), 52)}{_a('', 4)}", gravado)
            nsr = _proximo_nsr(conn)
            anterior = conn.execute(
                "SELECT hash FROM rep_registros WHERE tipo='7' ORDER BY nsr DESC LIMIT 1"
            ).fetchone()
            coletor = "02" if str(batida["origem"] or "") == "portal" else "04"
            offline = "1" if str(batida["modo"] or "") == "offline" else "0"
            corpo = f"{_n(nsr, 9)}7{marcado}{_a(cpf, 12)}{gravado}{coletor}{offline}"
            resumo = hashlib.sha256(
                (corpo + (anterior["hash"] if anterior else "")).encode("iso-8859-1")
            ).hexdigest()
            _gravar(conn, nsr, "7", corpo + resumo, fid=fid, uuid=batida["uuid_batida"],
                    marcado=marcado, hash_=resumo)
            total += 1
        conn.commit()
    return total


def gerar_afd(inicio: str, fim: str) -> tuple[str, bytes]:
    date.fromisoformat(inicio), date.fromisoformat(fim)
    sincronizar()
    with get_conn() as conn:
        linhas = conn.execute(
            "SELECT tipo, linha FROM rep_registros WHERE substr(marcado_em, 1, 10) <= ? "
            "AND (tipo <> '7' OR substr(marcado_em, 1, 10) >= ?) ORDER BY nsr",
            (fim, inicio),
        ).fetchall()
    tipo_doc, documento, razao, _local = _empregador()
    cfg = configuracao()
    dev = _digitos(cfg["desenvolvedor_documento"])
    cabecalho = (
        f"{'0' * 9}1{tipo_doc}{_a(documento, 14)}{_n('', 14)}{_a(razao, 150)}{_n(cfg['inpi'], 17)}"
        f"{inicio}{fim}{data_hora(local_now())}004{'2' if len(dev) == 11 else '1'}{_a(dev, 14)}{_a('', 30)}"
    )
    corpo = [cabecalho + crc16(cabecalho)] + [decrypt_text(r["linha"]) for r in linhas]
    contagem = "".join(_n(sum(r["tipo"] == t for r in linhas), 9) for t in "234567")
    corpo += [f"{'9' * 9}{contagem}9", ASSINATURA]
    nome = f"AFD{_n(cfg['inpi'], 17)}{documento}REP_P.txt"
    return nome, ("\r\n".join(corpo) + "\r\n").encode("iso-8859-1")


def _limpo(valor: object) -> str:
    return " ".join(str(valor or "").replace("|", " ").split())


def gerar_aej(inicio: str, fim: str) -> tuple[str, bytes]:
    """Jornada tratada: marcacoes originais, incluidas e desconsideradas."""
    from servicos.ponto_import_service import expected_schedule_config

    date.fromisoformat(inicio), date.fromisoformat(fim)
    sincronizar()
    tipo_doc, documento, razao, _local = _empregador()
    cfg = configuracao()
    previsto = expected_schedule_config()
    horario = [previsto[c].replace(":", "") for c in ("entrada1", "saida1", "entrada2", "saida2")]
    with get_conn() as conn:
        registros = [
            dict(decrypt_ponto_row(r))
            for r in conn.execute(
                "SELECT * FROM registros_ponto WHERE data >= ? AND data <= ? "
                "ORDER BY funcionario_id, data",
                (inicio, fim),
            )
        ]
        originais = conn.execute(
            "SELECT funcionario_id, marcado_em FROM rep_registros WHERE tipo='7' ORDER BY nsr"
        ).fetchall()
    pessoas = {fid: _funcionario(fid) for fid in sorted({int(r["funcionario_id"]) for r in registros})}
    pessoas = {f: p for f, p in pessoas.items() if p and not tem_cnpj_terceirizado(p)}
    vinculo = {fid: str(i) for i, fid in enumerate(pessoas, 1)}
    jornadas: dict[int, str] = {}
    for func in pessoas.values():
        jornadas.setdefault(int(float(func.get("carga_horaria") or 8) * 60), f"J{len(jornadas) + 1}")
    linhas: list[list[str]] = [[
        "01", tipo_doc, documento, "", "", _limpo(razao), inicio, fim, data_hora(local_now()), "002",
    ], ["02", "1", "3", _digitos(cfg["inpi"])]]
    linhas += [["03", vinculo[f], _n(p.get("cpf"), 11), _limpo(p.get("nome"))] for f, p in pessoas.items()]
    linhas += [["04", codigo, str(minutos), *horario] for minutos, codigo in jornadas.items()]
    marcas: dict[tuple[int, str], list[str]] = {}
    for linha in originais:
        marcas.setdefault((linha["funcionario_id"], linha["marcado_em"][:16]), []).append(linha["marcado_em"])
    usadas: set[tuple[int, str]] = set()
    ausencias: list[list[str]] = []
    tratados: list[list[str]] = []
    for registro in registros:
        fid = int(registro["funcionario_id"])
        if fid not in pessoas:
            continue
        codigo = jornadas[int(float(pessoas[fid].get("carga_horaria") or 8) * 60)]
        dia = date.fromisoformat(registro["data"])
        primeira = ""
        for indice, campo in enumerate(CAMPOS):
            hora = str(registro.get(campo) or "")[:5]
            if not re.fullmatch(r"\d\d:\d\d", hora):
                continue
            primeira = primeira or hora
            # horario menor que o da primeira batida pertence ao dia seguinte
            quando = date.fromordinal(dia.toordinal() + (hora < primeira))
            chave = (fid, f"{quando.isoformat()}T{hora}")
            original = marcas.get(chave)
            if original:
                usadas.add(chave)
            momento = original[0] if original else data_hora(f"{quando.isoformat()}T{hora}:00")
            tratados.append([
                "05", vinculo[fid], momento, "1" if original else "", "E" if indice % 2 == 0 else "S",
                f"{indice // 2 + 1:03d}", "O" if original else "I", codigo if indice == 0 else "",
                "" if original else _limpo(registro.get("observacao")) or "Ajuste manual",
            ])
        if str(registro.get("status_dia") or "") == "Falta":
            ausencias.append(["07", vinculo[fid], "2", registro["data"], "0", ""])
    for (fid, minuto), momentos in marcas.items():
        if fid in pessoas and inicio <= minuto[:10] <= fim and (fid, minuto) not in usadas:
            tratados.append([
                "05", vinculo[fid], momentos[0], "1", "D", "", "O", "",
                "Desconsiderada no tratamento do ponto",
            ])
    linhas += tratados + ausencias
    linhas.append(["08", PROGRAMA, _limpo(_versao()), "1", _digitos(cfg["desenvolvedor_documento"]),
                   _limpo(cfg["desenvolvedor_nome"]), _limpo(cfg["desenvolvedor_email"])])
    linhas.append(["99", *[str(sum(r[0] == f"{t:02d}" for r in linhas)) for t in range(1, 9)]])
    texto = "\r\n".join(["|".join(r) for r in linhas] + [ASSINATURA]) + "\r\n"
    return f"AEJ_{documento}_{inicio}_{fim}.txt", texto.encode("iso-8859-1", "replace")


def _versao() -> str:
    from pathlib import Path

    arquivo = Path(__file__).resolve().parents[1] / "VERSION"
    return arquivo.read_text(encoding="utf-8").strip() if arquivo.exists() else ""


def listar_comprovantes(funcionario_id: int, limite: int = 100) -> list[dict[str, Any]]:
    """Batidas do funcionario; CLT tem NSR e hash, PJ tem registro interno."""
    from servicos.tablet_piloto_service import init_tablet_piloto_db

    sincronizar()
    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        batidas = conn.execute(
            "SELECT uuid_batida, data_hora_local, modo FROM tablet_batidas "
            "WHERE funcionario_id_sistema=? AND COALESCE(status_revisao, '') <> 'rejeitada' "
            "ORDER BY data_hora_local DESC, id DESC LIMIT ?",
            (funcionario_id, limite),
        ).fetchall()
    with get_conn() as conn:
        registro = {
            r["uuid_batida"]: r
            for r in conn.execute(
                "SELECT uuid_batida, nsr, hash FROM rep_registros WHERE funcionario_id=? AND tipo='7'",
                (funcionario_id,),
            )
        }
    return [
        {
            "uuid_batida": b["uuid_batida"],
            "quando": data_hora(b["data_hora_local"]),
            "offline": str(b["modo"] or "") == "offline",
            "nsr": registro[b["uuid_batida"]]["nsr"] if b["uuid_batida"] in registro else None,
            "hash": registro[b["uuid_batida"]]["hash"] if b["uuid_batida"] in registro else "",
        }
        for b in batidas
    ]


def gerar_comprovante_pdf(funcionario_id: int, uuid_batida: str) -> bytes | None:
    from reportlab.lib.pagesizes import A6
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    item = next(
        (i for i in listar_comprovantes(funcionario_id, 100_000) if i["uuid_batida"] == uuid_batida),
        None,
    )
    if not item:
        return None
    func = _funcionario(funcionario_id)
    _tipo, documento, razao, local = _empregador()
    quando = datetime.fromisoformat(item["quando"][:19])
    clt = item["nsr"] is not None
    campos = [
        ("Empregador", f"{razao} - CNPJ/CPF {documento}"),
        ("Local", local or "-"),
        ("Trabalhador", f"{func.get('nome', '')} - CPF {_digitos(func.get('cpf'))}"),
        ("Data e hora", quando.strftime("%d/%m/%Y %H:%M")),
        ("Marcação", "off-line" if item["offline"] else "on-line"),
    ]
    if clt:
        campos = [("NSR", _n(item["nsr"], 9)), *campos,
                  ("Registro INPI", configuracao()["inpi"] or "pendente de registro"),
                  ("Código hash (SHA-256)", item["hash"])]
    estilos = getSampleStyleSheet()
    saida = io.BytesIO()
    titulo = TITULO if clt else "Registro interno de ponto (prestador de serviço)"
    historia = [Paragraph(titulo, estilos["Heading3"])]
    historia += [Paragraph(f"<b>{rotulo}:</b> {escape(str(valor))}", estilos["BodyText"])
                 for rotulo, valor in campos]
    historia.append(Paragraph("Documento sem assinatura digital ICP-Brasil.", estilos["Italic"]))
    SimpleDocTemplate(saida, pagesize=A6, leftMargin=18, rightMargin=18, topMargin=18,
                      bottomMargin=18, title=titulo).build(historia)
    return saida.getvalue()

