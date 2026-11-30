from typing import Any

from nucleo.database import get_conn
from nucleo.field_crypto import decrypt_empresa, encrypt_empresa_payload


def get_empresa():
    try:
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM empresa WHERE id=1").fetchone()
            return decrypt_empresa(row) if row else {}
    except RuntimeError:
        # Falha na descriptografia (FIELD_KEY divergente) - retorna vazio para não quebrar login
        return {}

def save_empresa(nome: Any, cnpj: Any, endereco: Any, cidade: Any, estado: Any, cep: Any, telefone: Any, email: Any, logo_path: Any,
                 cor_cabecalho: Any='#1A252F', tamanho_fonte: Any=11,
                 cor_texto_cabecalho: Any='#FFFFFF', tamanho_fonte_cabecalho: Any=20,
                 cor_fundo_paineis: Any='#F8F9FA', cor_texto_paineis: Any='#1A252F',
                 cor_borda_paineis: Any='#2C3E50', tamanho_fonte_paineis: Any=11,
                 cor_texto_assinaturas: Any='#333333', cor_linha_assinaturas: Any='#333333',
                 tamanho_fonte_assinaturas: Any=11, tamanho_fonte_sub_cabecalho: Any=11,
                 cor_texto_sub_cabecalho: Any='#FFFFFF', cor_texto_periodo: Any='#F39C12',
                 dominio: Any=''):
    with get_conn() as conn:
        sensitive = encrypt_empresa_payload(cnpj, telefone, email)
        conn.execute("""
            INSERT OR REPLACE INTO empresa
                (id, nome, cnpj, cnpj_hash, endereco, cidade, estado, cep,
                 telefone, telefone_hash, email, email_hash, logo_path,
                 cor_cabecalho, tamanho_fonte, cor_texto_cabecalho, tamanho_fonte_cabecalho,
                 cor_fundo_paineis, cor_texto_paineis, cor_borda_paineis, tamanho_fonte_paineis,
                 cor_texto_assinaturas, cor_linha_assinaturas, tamanho_fonte_assinaturas, tamanho_fonte_sub_cabecalho, cor_texto_sub_cabecalho, cor_texto_periodo, dominio)
            VALUES (1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (nome, sensitive["cnpj"], sensitive["cnpj_hash"], endereco, cidade, estado, cep,
              sensitive["telefone"], sensitive["telefone_hash"], sensitive["email"], sensitive["email_hash"],
              logo_path, cor_cabecalho, tamanho_fonte, cor_texto_cabecalho, tamanho_fonte_cabecalho,
              cor_fundo_paineis, cor_texto_paineis, cor_borda_paineis, tamanho_fonte_paineis,
              cor_texto_assinaturas, cor_linha_assinaturas, tamanho_fonte_assinaturas,
              tamanho_fonte_sub_cabecalho, cor_texto_sub_cabecalho, cor_texto_periodo, dominio))
        conn.commit()
