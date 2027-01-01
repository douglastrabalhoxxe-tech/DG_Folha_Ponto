"""LGPD no sistema: aviso de privacidade, ciencia, copia dos dados e descarte tecnico.

Guarda e descarte dos registros de ponto nao sao decididos aqui: dependem dos
prazos aprovados pela empresa.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from modelos.auditoria_model import log_acao
from nucleo.database import get_conn
from nucleo.field_crypto import abrir_textos, decrypt_decimal, decrypt_text
from nucleo.time_utils import local_today, utc_now_iso

logger = logging.getLogger(__name__)

# Aumente a versao sempre que o texto de templates/privacidade.html mudar.
AVISO_VERSAO = "1.1"
AVISO_DATA = "2026-12-31"
# Prazo das acoes trabalhistas (Constituicao, art. 7, XXIX; CLT, art. 11).
ANOS_GUARDA_PONTO = 5


def ciencia_do_aviso(funcionario_id: int) -> str:
    """Quando a pessoa confirmou a versao atual do aviso; vazio se ainda nao confirmou."""
    with get_conn() as conn:
        linha = conn.execute(
            "SELECT ciente_em FROM privacidade_ciencias WHERE funcionario_id=? AND versao=?",
            (int(funcionario_id), AVISO_VERSAO),
        ).fetchone()
    return str(linha["ciente_em"]) if linha else ""


def registrar_ciencia(funcionario_id: int, *, usuario: str) -> str:
    with get_conn() as conn:
        cursor = conn.execute(
            "INSERT OR IGNORE INTO privacidade_ciencias (funcionario_id, versao, ciente_em) VALUES (?, ?, ?)",
            (int(funcionario_id), AVISO_VERSAO, utc_now_iso()),
        )
        if cursor.rowcount:
            log_acao(
                usuario, "CIENCIA_AVISO_PRIVACIDADE", "privacidade_ciencias",
                registro_id=int(funcionario_id), detalhes={"versao": AVISO_VERSAO}, conn=conn,
            )
        conn.commit()
    return ciencia_do_aviso(funcionario_id)


def exigir_exclusao_permitida(conn: Any, funcionario_id: int) -> None:
    """Impede apagar de vez quem ainda tem ponto, vale ou folha dentro do prazo de guarda."""
    hoje = local_today()
    corte = f"{hoje.year - ANOS_GUARDA_PONTO:04d}-{hoje:%m-%d}"
    for tabela, campo in (("registros_ponto", "data"), ("vales", "data"), ("folha_calculos", "data_pagamento")):
        if conn.execute(
            f"SELECT 1 FROM {tabela} WHERE funcionario_id=? AND {campo}>=? LIMIT 1",
            (int(funcionario_id), corte),
        ).fetchone():
            raise ValueError(
                "Este funcionário tem registros que a empresa precisa guardar por "
                f"{ANOS_GUARDA_PONTO} anos. Use a opção de inativar."
            )


def copia_dos_dados(funcionario_id: int) -> dict[str, Any]:
    """Dados da propria pessoa, em formato aberto (LGPD, arts. 18 e 19)."""
    from servicos.folha.privacidade import copia_da_folha
    from servicos.portal_solicitacoes_service import (
        get_employee_contact_data,
        list_profile_requests,
    )

    fid = int(funcionario_id)
    with get_conn() as conn:
        def linhas(sql: str) -> list[dict[str, Any]]:
            return [dict(linha) for linha in conn.execute(sql, (fid,)).fetchall()]

        cadastro = linhas(
            "SELECT nome, cpf, cnpj_terceirizado, pix, cargo, departamento, data_admissao, status, "
            "tipo_pagamento, abrir_valor(valor_hora) AS valor_hora, abrir_valor(salario_mensal) AS salario_mensal, "
            "carga_horaria, foto_path<>'' AS tem_foto "
            "FROM funcionarios WHERE id=?"
        )[0]
        for campo in ("nome", "cpf", "cnpj_terceirizado", "pix"):
            cadastro[campo] = decrypt_text(cadastro[campo])
        cadastro["tem_foto"] = bool(cadastro["tem_foto"])
        ponto = linhas(
            "SELECT data, entrada1, saida1, entrada2, saida2, entrada3, saida3, total_horas, status_dia, "
            "horas_extras, horas_extras_100, horas_falta, observacao FROM registros_ponto "
            "WHERE funcionario_id=? ORDER BY data"
        )
        vales = linhas("SELECT data, valor, descricao FROM vales WHERE funcionario_id=? ORDER BY data")
        for vale in vales:
            vale["valor"] = float(decrypt_decimal(vale["valor"]))
            vale["descricao"] = decrypt_text(vale["descricao"])
        justificativas = linhas(
            "SELECT data, tipo, descricao, status, anexo_path<>'' AS tem_anexo, criado_em "
            "FROM justificativas_ponto WHERE funcionario_id=? ORDER BY data"
        )
        justificativas = [abrir_textos("justificativas_ponto", item) for item in justificativas]
        aceites = linhas(
            "SELECT mes, ano, assinado_em, autenticacao_metodo, ip_address, user_agent "
            "FROM assinaturas_espelho_ponto WHERE funcionario_id=? ORDER BY ano, mes"
        )
        acessos = linhas(
            "SELECT created_at, last_seen_at, ip, user_agent, channel FROM sessoes_ativas "
            "WHERE funcionario_id=? ORDER BY created_at"
        )
        horarios = linhas(
            "SELECT inicio, dias_semana, hora_entrada, saida1, entrada2, hora_saida, ativo "
            "FROM escalas_funcionarios WHERE funcionario_id=? ORDER BY inicio, id"
        )
    contatos = get_employee_contact_data(fid)
    return {
        "gerado_em": utc_now_iso(),
        "aviso_privacidade_versao": AVISO_VERSAO,
        "cadastro": cadastro,
        "contatos": {c: contatos[c] for c in ("telefone", "email", "endereco", "contato_emergencia")},
        "horarios": horarios,
        "ponto": ponto,
        "vales": vales,
        "justificativas": justificativas,
        "aceites_do_espelho": aceites,
        "folha": copia_da_folha(fid),
        "acessos": acessos,
        "solicitacoes": list_profile_requests(fid),
        "observacao": (
            "Fotos, cadastro facial, localização das batidas e anexos não vão neste arquivo. "
            "Peça ao RH pelo portal, em Pedido sobre meus dados (LGPD)."
        ),
    }


def descartar_referencias_faciais_antigas() -> int:
    """Apaga a copia do rosto de pacotes offline vencidos ou substituidos ha mais de 30 dias.

    O gatilho ``trg_tablet_offline_snapshot_immutable_delete`` aplica o mesmo
    limite e recusa a exclusao de um pacote que ainda pode receber batidas.
    """
    from servicos.tablet_piloto_db import get_tablet_conn, init_tablet_piloto_db

    init_tablet_piloto_db()
    with get_tablet_conn() as conn:
        cursor = conn.execute(
            """
            DELETE FROM tablet_offline_referencias_snapshot
            WHERE provision_id IN (
                SELECT p.provision_id FROM tablet_offline_provisionamentos p
                WHERE datetime(p.expira_em) < datetime('now', '-30 days')
                   OR EXISTS (
                       SELECT 1 FROM tablet_offline_provisionamentos n
                       WHERE n.dispositivo_id=p.dispositivo_id AND n.id > p.id
                         AND datetime(n.emitido_em) < datetime('now', '-30 days')
                   )
            )
            """
        )
        total = max(0, int(cursor.rowcount))
    # Fora da conexao acima: a auditoria grava no mesmo banco e esperaria por ela.
    if total:
        log_acao(
            "system", "DESCARTE_REFERENCIA_FACIAL", "tablet_offline_referencias_snapshot",
            detalhes={"quantidade": total},
        )
    return total


def cifrar_anexos_antigos(raiz: Path) -> int:
    """Cifra os atestados gravados antes da cifra. Pode ser repetida sem efeito."""
    from nucleo.anexos_seguranca import cifrar_anexo

    with get_conn() as conn:
        caminhos = [
            str(linha["anexo_path"])
            for linha in conn.execute(
                "SELECT DISTINCT anexo_path FROM justificativas_ponto WHERE anexo_path<>''"
            ).fetchall()
        ]
    raiz = raiz.resolve()
    base = Path(__file__).resolve().parents[1]
    total = 0
    for caminho in caminhos:
        arquivo = (base / caminho).resolve()
        if arquivo.is_relative_to(raiz) and arquivo.is_file():
            total += cifrar_anexo(arquivo)
    return total
