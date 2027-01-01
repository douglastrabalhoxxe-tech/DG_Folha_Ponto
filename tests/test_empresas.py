"""Empresas criadas só pelo nome: tela, fila, instalação, supervisor e isolamento."""

import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest
from werkzeug.security import generate_password_hash

from nucleo import identidade_empresa as identidade
from nucleo import paths
from nucleo.database import get_conn, init_db, set_db_path_for_testing
from nucleo.security_integrity import sign_user
from servicos.empresas import backup, configuracao, instalacao, pedidos, preparo, supervisor

CHAVE = "chave-sintetica-de-teste-com-mais-de-32-letras"


@pytest.fixture
def painel(tmp_path, monkeypatch):
    """Instalação principal sintética, com o supervisor ligado."""
    for nome in ("TENANT", "HOME", "EMPRESAS_DOMINIO", "EMPRESAS_CADDY", "EMPRESAS_HTTPS",
                 "EMPRESAS_BACKUP_DIR", "EMPRESAS_BACKUP_CHAVES_DIR"):
        monkeypatch.delenv(f"FOLHA_PONTO_{nome}", raising=False)
    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_DIR", str(tmp_path / "empresas"))
    monkeypatch.setattr(configuracao, "_arquivo_de_sinal", lambda: tmp_path / "dados" / "sinal.txt")
    set_db_path_for_testing(str(tmp_path / "painel.db"))
    init_db()
    configuracao.sinalizar_supervisor()
    return tmp_path


def _linha(empresa_id):
    return next(item for item in pedidos.listar() if item["id"] == empresa_id)


# --- nome e endereço --------------------------------------------------------


@pytest.mark.parametrize(
    ("nome", "esperado"),
    [
        ("Padaria do João LTDA", "padaria-do-joao"),
        ("Mercado Azul S/A", "mercado-azul"),
        ("Oficina & Cia. EIRELI ME", "oficina-cia"),
        ("ME", "me"),
        ("Con", "empresa-con"),
        ("www", "empresa-www"),
        ("../../etc", "etc"),
        ("a" * 80, "a" * 32),
    ],
)
def test_nome_vira_identificador(nome, esperado):
    assert configuracao.identificador_do_nome(nome) == esperado


def test_nome_sem_letras_e_recusado():
    with pytest.raises(ValueError, match="letras ou números"):
        configuracao.identificador_do_nome(" -- ")


def test_endereco_local_e_com_site(painel, monkeypatch):
    assert configuracao.endereco("azul", 5101) == "http://azul.localhost:5101"
    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_DOMINIO", "Exemplo.com.br")
    assert configuracao.endereco("azul", 5101) == "https://azul.exemplo.com.br"
    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_DOMINIO", "https://exemplo.com.br/x")
    with pytest.raises(ValueError, match="inválido"):
        configuracao.dominio()


def test_pasta_padrao_fica_fora_do_repositorio(monkeypatch):
    monkeypatch.delenv("FOLHA_PONTO_EMPRESAS_DIR", raising=False)
    assert configuracao.pasta_das_empresas().parent == paths.project_root().parent


def test_sinal_do_supervisor(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)
    assert configuracao.supervisor_ligado() is False
    configuracao.sinalizar_supervisor()
    assert configuracao.supervisor_ligado() is True
    (tmp_path / "empresas_supervisor.txt").write_text("1", encoding="ascii")
    assert configuracao.supervisor_ligado() is False


# --- fila -------------------------------------------------------------------


def test_criar_poe_na_fila_com_senha_cifrada(painel):
    empresa_id, senha = pedidos.criar("  Padaria   do João ", "douglas")
    linha = _linha(empresa_id)
    assert linha["empresa_nome"] == "Padaria do João"
    assert linha["status"] == pedidos.PENDENTE
    assert re.fullmatch(r"[a-z]{4}-[2-9]{4}-[a-z]{4}", senha)
    assert pedidos.senha_guardada(empresa_id) == senha
    with get_conn() as conn:
        bruto = conn.execute("SELECT admin_password_enc FROM tenant_provisioning_requests").fetchone()[0]
        auditoria = " ".join(
            str(tuple(item)) for item in conn.execute("SELECT * FROM auditoria_log").fetchall()
        )
    assert senha not in bruto
    assert "CRIAR_EMPRESA" in auditoria and senha not in auditoria


def test_criar_recusa_repetida_e_nome_longo(painel):
    pedidos.criar("Mercado Azul", "douglas")
    with pytest.raises(ValueError, match="Já existe"):
        pedidos.criar("mercado azul LTDA", "douglas")
    with pytest.raises(ValueError, match="no máximo"):
        pedidos.criar("a" * 121, "douglas")
    assert len(pedidos.listar()) == 1


def test_porta_pula_usada_e_ocupada(painel, monkeypatch):
    with socket.socket() as ocupada, socket.socket() as livre:
        ocupada.bind(("127.0.0.1", 0))
        ocupada.listen(1)
        livre.bind(("127.0.0.1", 0))
        porta_ocupada, porta_livre = ocupada.getsockname()[1], livre.getsockname()[1]
        livre.close()
        monkeypatch.setattr(configuracao, "PORTA_INICIAL", porta_livre)
        monkeypatch.setattr(configuracao, "PORTA_FINAL", porta_livre)
        primeira, _ = pedidos.criar("Um", "douglas")
        assert _linha(primeira)["port"] == porta_livre
        with pytest.raises(ValueError, match="mais espaço"):
            pedidos.criar("Dois", "douglas")
        monkeypatch.setattr(configuracao, "PORTA_INICIAL", porta_ocupada)
        monkeypatch.setattr(configuracao, "PORTA_FINAL", porta_ocupada)
        with pytest.raises(ValueError, match="mais espaço"):
            pedidos.criar("Três", "douglas")


def test_novo_acesso_conforme_a_situacao(painel):
    empresa_id, primeira = pedidos.criar("Azul", "douglas")
    with pytest.raises(ValueError, match="agora"):
        pedidos.novo_acesso(empresa_id, "douglas")
    with pytest.raises(ValueError, match="agora"):
        pedidos.novo_acesso(999, "douglas")
    pedidos.marcar(empresa_id, pedidos.ERRO, "falhou")
    assert pedidos.senha_guardada(empresa_id) == ""
    assert pedidos.novo_acesso(empresa_id, "douglas") != primeira
    assert _linha(empresa_id)["status"] == pedidos.PENDENTE
    pedidos.marcar(empresa_id, pedidos.CONCLUIDO)
    pedidos.novo_acesso(empresa_id, "douglas")
    assert _linha(empresa_id)["status"] == pedidos.NOVA_SENHA
    assert pedidos.senha_guardada(999) == ""


# --- instalação ---------------------------------------------------------------


def _empresa(nome="Azul"):
    empresa_id, senha = pedidos.criar(nome, "douglas")
    return _linha(empresa_id), senha


def test_ambiente_nao_leva_nada_do_painel(painel, monkeypatch):
    empresa, senha = _empresa()
    monkeypatch.setattr(instalacao, "preparar", lambda *args: None)
    instalacao.instalar(empresa, senha)
    for nome in ("FOLHA_PONTO_SECRET", "FOLHA_PONTO_DB", "FOLHA_PONTO_VAPID_PRIVATE", "REDIS_URL"):
        monkeypatch.setenv(nome, "valor-do-painel")
    env = instalacao.ambiente(empresa)
    assert "valor-do-painel" not in env.values()
    assert env["FOLHA_PONTO_HOME"] == str(painel / "empresas" / "azul")
    assert not any(nome.startswith("FOLHA_PONTO_EMPRESAS_") for nome in env)
    assert instalacao.painel_instalado() is False
    instalacao.instalar_painel()
    assert instalacao.painel_instalado() is True
    do_painel = instalacao.ambiente(instalacao.PAINEL)
    assert "valor-do-painel" not in do_painel.values()
    assert do_painel["FOLHA_PONTO_EMPRESAS_DIR"] == str(painel / "empresas")
    assert do_painel["FOLHA_PONTO_FIELD_KEY"] != env["FOLHA_PONTO_FIELD_KEY"]
    assert env["FOLHA_PONTO_HOST"] == "127.0.0.1"
    assert env["FOLHA_PONTO_COOKIE_SECURE"] == "0"
    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_DOMINIO", "exemplo.com.br")
    env = instalacao.ambiente(empresa)
    assert env["FOLHA_PONTO_COOKIE_SECURE"] == env["FOLHA_PONTO_TRUST_PROXY"] == "1"
    assert env["FOLHA_PONTO_TRUSTED_HOSTS"] == "azul.exemplo.com.br"


def test_cada_empresa_tem_chaves_proprias(painel, monkeypatch):
    monkeypatch.setattr(instalacao, "preparar", lambda *args: None)
    valores = []
    for nome in ("Azul", "Verde"):
        empresa, senha = _empresa(nome)
        instalacao.instalar(empresa, senha)
        valores += [instalacao.ambiente(empresa)[chave] for chave in instalacao._CHAVES]
    assert len(set(valores)) == 2 * len(instalacao._CHAVES)


def test_chaves_incompletas_tem_mensagem_clara(painel, monkeypatch):
    monkeypatch.setattr(instalacao, "preparar", lambda *args: None)
    empresa, senha = _empresa()
    instalacao.instalar(empresa, senha)
    instalacao._arquivo_de_chaves(instalacao.pasta("azul")).write_text("{}", encoding="utf-8")
    with pytest.raises(instalacao.InstalacaoError, match="incompleto"):
        instalacao.ambiente(empresa)


def test_instalar_nao_mexe_em_pasta_existente(painel, monkeypatch):
    empresa, senha = _empresa()
    home = painel / "empresas" / "azul"
    home.mkdir(parents=True)
    (home / "dado.txt").write_text("importante", encoding="utf-8")
    with pytest.raises(instalacao.InstalacaoError, match="Nada foi alterado"):
        instalacao.instalar(empresa, senha)
    instalacao.desfazer(empresa)
    assert (home / "dado.txt").read_text(encoding="utf-8") == "importante"
    with pytest.raises(instalacao.InstalacaoError, match="Senha provisória ausente"):
        instalacao.instalar(empresa, "")


def test_instalar_refaz_sobra_de_queda(painel, monkeypatch):
    monkeypatch.setattr(instalacao, "preparar", lambda *args: None)
    # O chmod só existe fora do Windows; os dois caminhos precisam funcionar.
    monkeypatch.setattr(instalacao, "protect_private_directory", lambda _pasta: None)
    empresa, senha = _empresa()
    instalacao.instalar(empresa, senha)
    chaves = instalacao.ambiente(empresa)["FOLHA_PONTO_FIELD_KEY"]
    monkeypatch.setattr(instalacao, "os", SimpleNamespace(**{**vars(os), "name": "nt"}))
    instalacao.instalar(empresa, senha)
    assert instalacao.ambiente(empresa)["FOLHA_PONTO_FIELD_KEY"] != chaves
    instalacao.confirmar(empresa)
    instalacao.desfazer(empresa)
    assert instalacao.pasta("azul").is_dir()


def test_pasta_recusa_caminho_fora(painel):
    with pytest.raises(instalacao.InstalacaoError):
        instalacao.pasta("../fora")


def test_preparar_mostra_a_falha_e_esconde_a_senha(painel, monkeypatch):
    empresa, senha = _empresa()
    monkeypatch.setattr(instalacao, "ambiente", lambda _empresa: dict(os.environ))
    chamada = {}

    def _run(comando, **opcoes):
        chamada.update(comando=comando, **opcoes)
        return SimpleNamespace(returncode=chamada.get("codigo", 0), stderr="RuntimeError: disco cheio\n")

    monkeypatch.setattr(instalacao.subprocess, "run", _run)
    instalacao.preparar(empresa, senha, "senha")
    assert senha not in " ".join(chamada["comando"])
    assert json.loads(chamada["input"])["senha"] == senha
    monkeypatch.setattr(
        instalacao.subprocess, "run",
        lambda *a, **k: SimpleNamespace(returncode=1, stderr="RuntimeError: disco cheio\n"),
    )
    with pytest.raises(instalacao.InstalacaoError, match="disco cheio"):
        instalacao.preparar(empresa, senha, "criar")


# --- preparo e identidade, dentro do ambiente da empresa -----------------------


@pytest.fixture
def empresa_isolada(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_TENANT", "azul")
    monkeypatch.setenv("FOLHA_PONTO_FIELD_KEY", CHAVE)
    # O preparo apaga esta variável; registrar aqui faz o pytest devolvê-la.
    monkeypatch.setenv("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", os.environ["FOLHA_PONTO_SENHA_TESTE"])
    monkeypatch.setenv("FOLHA_PONTO_SIGNATURE_PHOTO_KEY_FILE", str(tmp_path / "fotos.json"))
    monkeypatch.setenv("FOLHA_PONTO_SIGNATURE_PHOTO_DIR", str(tmp_path / "fotos"))
    monkeypatch.setenv("FOLHA_PONTO_TABLET_DATA_KEY_FILE", str(tmp_path / "tablet.json"))
    banco = tmp_path / "azul.db"
    set_db_path_for_testing(str(banco))
    return banco


def test_preparo_cria_empresa_e_troca_senha(empresa_isolada, tmp_path, monkeypatch):
    from werkzeug.security import check_password_hash

    preparo.executar({"acao": "criar", "nome": "Azul", "senha": "abcd-2345-efgh"})
    assert "FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD" not in os.environ
    assert (tmp_path / "fotos.json").exists() and (tmp_path / "tablet.json").exists()
    identidade.conferir_identidade()
    preparo.executar({"acao": "senha", "nome": "Azul", "senha": "hjkm-6789-npqr"})
    with get_conn() as conn:
        assert conn.execute("SELECT nome FROM empresa").fetchone()[0] == "Azul"
        usuario = conn.execute("SELECT * FROM usuarios WHERE username='admin'").fetchone()
        assert check_password_hash(usuario["password"], "hjkm-6789-npqr")
        assert usuario["must_change_password"] == 1
        conn.execute("DELETE FROM usuarios")
        conn.commit()
    with pytest.raises(RuntimeError, match="admin não encontrado"):
        preparo.trocar_senha("hjkm-6789-npqr")
    preparo.executar({"acao": "conferir", "nome": "Azul", "senha": ""})

    class _Danificado:
        def __enter__(self):
            return SimpleNamespace(execute=lambda _sql: SimpleNamespace(fetchone=lambda: ["erro"]))

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("nucleo.database.get_conn", _Danificado)
    with pytest.raises(RuntimeError, match="danificado"):
        preparo.conferir()


def test_preparo_so_roda_em_empresa(monkeypatch):
    monkeypatch.delenv("FOLHA_PONTO_TENANT", raising=False)
    with pytest.raises(RuntimeError, match="ambiente de uma empresa"):
        preparo.executar({"acao": "criar"})
    assert identidade.conferir_identidade("nao-existe.db") is None


def test_identidade_recusa_banco_errado(empresa_isolada, monkeypatch, tmp_path):
    with pytest.raises(identidade.IdentidadeEmpresaError, match="não encontrado"):
        identidade.conferir_identidade()
    sem_marca = tmp_path / "sem_marca.db"
    sqlite3.connect(sem_marca).close()
    with pytest.raises(identidade.IdentidadeEmpresaError, match="não tem a identidade"):
        identidade.conferir_identidade(sem_marca)
    with sqlite3.connect(empresa_isolada) as conn:
        identidade.gravar_identidade(conn, "azul")
    conn.close()
    identidade.conferir_identidade(empresa_isolada)
    monkeypatch.setenv("FOLHA_PONTO_TENANT", "verde")
    with pytest.raises(identidade.IdentidadeEmpresaError, match="não pertence"):
        identidade.conferir_identidade(empresa_isolada)
    monkeypatch.setenv("FOLHA_PONTO_TENANT", "azul")
    monkeypatch.setenv("FOLHA_PONTO_FIELD_KEY", CHAVE + "outra")
    with pytest.raises(identidade.IdentidadeEmpresaError, match="não pertence"):
        identidade.conferir_identidade(empresa_isolada)
    monkeypatch.delenv("FOLHA_PONTO_FIELD_KEY")
    with pytest.raises(identidade.IdentidadeEmpresaError, match="ausente"):
        identidade.conferir_identidade(empresa_isolada)


def test_backup_de_outra_empresa_e_recusado(empresa_isolada, monkeypatch):
    from servicos import backup_service

    init_db()
    with get_conn() as conn:
        identidade.gravar_identidade(conn, "azul")
        conn.commit()
    assert backup_service.validate_backup(str(empresa_isolada))["ok"] is True
    monkeypatch.setenv("FOLHA_PONTO_TENANT", "verde")
    with pytest.raises(identidade.IdentidadeEmpresaError):
        backup_service.validate_backup(str(empresa_isolada))


def test_runtime_e_env_da_empresa(tmp_path, monkeypatch):
    import app as app_module

    base = tmp_path / "codigo"
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(tmp_path / "azul"))
    monkeypatch.delenv("FOLHA_PONTO_TENANT", raising=False)
    assert paths.runtime_dir(base) == base / "runtime"
    monkeypatch.setenv("FOLHA_PONTO_TENANT", "azul")
    assert paths.runtime_dir(base) == (tmp_path / "azul" / "runtime").resolve()
    monkeypatch.setattr("builtins.open", lambda *a, **k: pytest.fail("leu o .env do painel"))
    app_module._load_local_env()


# --- supervisor -----------------------------------------------------------------


class _Processo:
    def __init__(self, *_args, **opcoes):
        self.opcoes = opcoes
        self.codigo = None
        self.travado = False

    def poll(self):
        return self.codigo

    def terminate(self):
        if not self.travado:
            self.codigo = 0

    def kill(self):
        self.codigo = -9

    def wait(self, timeout=None):
        if self.codigo is None:
            raise subprocess.TimeoutExpired("x", timeout)
        return self.codigo


@pytest.fixture
def relogio(monkeypatch):
    agora = SimpleNamespace(valor=1000.0)

    def dormir(segundos):
        agora.valor += segundos

    monkeypatch.setattr(
        supervisor, "time", SimpleNamespace(monotonic=lambda: agora.valor, sleep=dormir)
    )
    return agora


@pytest.fixture
def sup(painel, monkeypatch, relogio):
    monkeypatch.setattr(instalacao, "preparar", lambda *args: None)
    monkeypatch.setattr(
        supervisor, "subprocess",
        SimpleNamespace(**{**vars(subprocess), "Popen": _Processo}),
    )
    monkeypatch.setattr(supervisor, "respondendo", lambda _porta: True)
    monkeypatch.setattr(supervisor, "porta_ocupada", lambda _porta: False)
    instalacao.instalar_painel()
    return supervisor.Supervisor()


def test_ciclo_cria_e_mantem(sup, painel):
    empresa, _ = _empresa()
    sup.ciclo()
    linha = _linha(empresa["id"])
    assert (linha["status"], linha["message"]) == (pedidos.CONCLUIDO, "")
    assert pedidos.senha_guardada(empresa["id"]) == ""
    assert not (painel / "empresas" / "azul" / ".em_instalacao").exists()
    primeiro = sup.instancias["azul"].processo
    sup.ciclo()
    assert sup.instancias["azul"].processo is primeiro
    (painel / "empresas" / "azul" / "runtime" / "restart_requested").touch()
    sup.ciclo()
    assert sup.instancias["azul"].processo is not primeiro
    sup.parar()
    assert sup.instancias["azul"].processo is None
    sup.desligar("azul")
    sup.desligar("nunca-existiu")


def test_empresa_que_cai_volta_com_espera(sup, relogio, painel):
    empresa, _ = _empresa()
    sup.ciclo()
    instancia = sup.instancias["azul"]
    instancia.processo.codigo = 1
    sup.manter(empresa)
    assert instancia.processo is None and instancia.falhas == 1
    relogio.valor += 11
    log = painel / "empresas" / "azul" / "runtime" / "servico.log"
    with log.open("wb") as arquivo:
        arquivo.truncate(supervisor.LOG_MAXIMO + 1)
    sup.manter(empresa)
    assert instancia.processo is not None
    assert log.with_suffix(".log.1").exists()
    instancia.processo.codigo = 1
    sup.manter(empresa)
    assert instancia.falhas == 2
    relogio.valor += 21
    sup.manter(empresa)
    relogio.valor += 1000
    instancia.processo.codigo = 1
    sup.manter(empresa)
    assert instancia.falhas == 1


def test_porta_tomada_nao_derruba_o_supervisor(sup, monkeypatch, relogio):
    empresa, _ = _empresa()
    sup.ciclo()
    sup.desligar("azul")
    monkeypatch.setattr(supervisor, "porta_ocupada", lambda _porta: True)
    sup.manter(empresa)
    assert sup.instancias["azul"].processo is None
    assert sup.instancias["azul"].proxima_tentativa == relogio.valor + 60


@pytest.mark.parametrize("morreu", [True, False])
def test_criacao_que_falha_e_desfeita(sup, monkeypatch, painel, morreu):
    empresa, _ = _empresa()
    monkeypatch.setattr(supervisor, "respondendo", lambda _porta: False)
    if morreu:
        ligar = sup.ligar

        def _ligar(item):
            ligar(item)
            sup.instancias["azul"].processo.codigo = 1

        monkeypatch.setattr(sup, "ligar", _ligar)
    sup.ciclo()
    linha = _linha(empresa["id"])
    assert linha["status"] == pedidos.ERRO
    assert "não ligou" in linha["message"]
    assert not (painel / "empresas" / "azul").exists()


def test_erro_interno_nao_vaza_na_tela(sup, monkeypatch):
    empresa, _ = _empresa()

    def _falhar(*_args):
        raise OSError("/caminho/secreto")

    monkeypatch.setattr(instalacao, "instalar", _falhar)
    sup.ciclo()
    assert "secreto" not in _linha(empresa["id"])["message"]


def test_nova_senha(sup, monkeypatch):
    empresa, _ = _empresa()
    sup.ciclo()
    senha = pedidos.novo_acesso(empresa["id"], "douglas")
    recebidas = []
    monkeypatch.setattr(instalacao, "preparar", lambda *args: recebidas.append(args[1:]))
    sup.ciclo()
    assert recebidas == [(senha, "senha")]
    assert _linha(empresa["id"])["status"] == pedidos.CONCLUIDO
    pedidos.novo_acesso(empresa["id"], "douglas")

    def _falhar(*_args):
        raise instalacao.InstalacaoError("banco ocupado")

    monkeypatch.setattr(instalacao, "preparar", _falhar)
    sup.ciclo()
    assert "banco ocupado" in _linha(empresa["id"])["message"]


def test_suspensa_sai_do_ar_e_volta(sup, painel):
    empresa, _ = _empresa()
    sup.ciclo()
    pedidos.suspender(empresa["id"], "admin")
    sup.ciclo()
    assert sup.instancias["azul"].processo is None
    assert (painel / "empresas" / "azul" / "config" / "chaves.json").is_file()
    sup.ciclo()
    assert sup.instancias["azul"].processo is None
    pedidos.reativar(empresa["id"], "admin")
    sup.ciclo()
    assert sup.instancias["azul"].processo is not None


def test_supervisor_faz_um_backup_por_vez(sup, monkeypatch, relogio):
    _empresa()
    _empresa("Verde")
    feitos, falhar = [], [True]
    monkeypatch.setattr(
        backup, "precisa", lambda identificador: (identificador not in feitos)
    )

    def _criar(empresa):
        if empresa["tenant"] == "azul" and falhar:
            raise OSError("disco cheio")
        feitos.append(empresa["tenant"])

    monkeypatch.setattr(backup, "criar", _criar)
    sup.ciclo()
    sup.copia.join()
    sup.copiar()
    sup.copia.join()
    sup.copiar()  # a que falhou espera uma hora; a outra já foi copiada
    assert feitos == ["verde"]
    falhar.clear()
    relogio.valor += 3601
    sup.copiar()
    sup.copia.join()
    assert feitos == ["verde", "azul"]
    monkeypatch.setattr(sup, "copia", SimpleNamespace(is_alive=lambda: True, join=lambda timeout: None))
    sup.copiar()
    sup.parar()


# --- backup e restauração ----------------------------------------------------------


@pytest.fixture
def com_dados(painel, monkeypatch):
    """Empresa instalada com banco, foto, documento e chaves de exemplo."""
    monkeypatch.setattr(instalacao, "preparar", lambda *args: None)
    empresa, senha = _empresa()
    instalacao.instalar(empresa, senha)
    instalacao.confirmar(empresa)
    home = instalacao.pasta("azul")
    with sqlite3.connect(home / "dados" / "folha_ponto.db") as conn:
        conn.execute("CREATE TABLE pessoa (nome TEXT)")
        conn.execute("INSERT INTO pessoa VALUES ('Fulana de Teste')")
    conn.close()
    for nome in ("dados/funcionarios_fotos/1.jpg", "documentacao/contrato.pdf", "config.ini",
                 "dados/vapid_keys.json", "config/segredos/fotos.keys.json", "dados/backup/velho.db.enc"):
        (home / nome).parent.mkdir(parents=True, exist_ok=True)
        (home / nome).write_bytes(f"conteudo de {nome}".encode())
    (home / "dados" / "atalho").symlink_to(painel / "painel.db")
    return empresa, home


def _dados_e_chaves(nome):
    return backup._par("azul", nome)


def test_backup_vai_e_volta(com_dados, monkeypatch):
    empresa, home = com_dados
    assert backup.tem_codigo() is False and backup.precisa("azul") is False
    with pytest.raises(backup.BackupError, match="Gere o código"):
        backup.criar(empresa)
    codigo = backup.gerar_codigo()
    assert backup.precisa("azul") is True and backup.ultimo("azul") is None
    dados, chaves = _dados_e_chaves(backup.criar(empresa))
    assert backup.precisa("azul") is False and backup.ultimo("azul") is not None

    # Nada legível, e as chaves não estão no arquivo de dados.
    assert dados.parent != chaves.parent
    for arquivo in (dados, chaves):
        assert b"conteudo de" not in arquivo.read_bytes()
        assert b"Fulana" not in arquivo.read_bytes()
    assert codigo not in "".join(
        item.read_text(errors="ignore") for item in backup.pasta_das_chaves().rglob("*") if item.is_file()
    )

    lida = backup.restaurar(dados, chaves, codigo.lower().replace("-", " "))
    nova = lida["home"]
    for nome in ("dados/funcionarios_fotos/1.jpg", "documentacao/contrato.pdf", "config.ini",
                 "dados/vapid_keys.json", "config/segredos/fotos.keys.json", "config/chaves.json"):
        assert (nova / nome).read_bytes() == (home / nome).read_bytes()
    assert not (nova / "dados" / "atalho").exists() and not (nova / "dados" / "backup").exists()
    conn = sqlite3.connect(nova / "dados" / "folha_ponto.db")
    assert conn.execute("SELECT nome FROM pessoa").fetchone()[0] == "Fulana de Teste"
    conn.close()

    anterior = instalacao.recolocar(empresa, nova)
    assert (anterior / "dados" / "backup" / "velho.db.enc").is_file()
    assert (home / "config" / "chaves.json").is_file()


def test_backup_recusa_codigo_errado_e_arquivo_alterado(com_dados, monkeypatch, tmp_path):
    empresa, _ = com_dados
    codigo = backup.gerar_codigo()
    dados, chaves = _dados_e_chaves(backup.criar(empresa))
    outro = backup.gerar_codigo()
    assert backup.precisa("azul") is True  # código novo pede backup novo
    casos = [
        (dados, chaves, "abc!", "inválido"),
        (dados, chaves, outro, "outro código"),
        (dados, dados, codigo, "não é um backup"),
    ]
    alterado = tmp_path / "alterado"
    alterado.write_bytes(chaves.read_bytes()[:-1] + bytes([chaves.read_bytes()[-1] ^ 1]))
    casos.append((dados, alterado, codigo, "danificado"))
    casos.append((alterado, chaves, codigo, "não é o par"))
    for arquivo, chave, tentativa, motivo in casos:
        with pytest.raises(backup.BackupError, match=motivo):
            backup.restaurar(arquivo, chave, tentativa)
    assert not list(configuracao.pasta_das_empresas().glob("_restaurando_*"))


@pytest.mark.parametrize(("nome", "tipo"), [("../fora", tarfile.REGTYPE), ("pasta", tarfile.DIRTYPE)])
def test_backup_adulterado_por_dentro_e_recusado(com_dados, monkeypatch, nome, tipo):
    empresa, _ = com_dados
    codigo = backup.gerar_codigo()

    def _empacotar(_home, area):
        pacote = area / "dados.tar.gz"
        with tarfile.open(pacote, "w:gz") as tar:
            item = tarfile.TarInfo(nome)
            item.type = tipo
            tar.addfile(item)
        return pacote

    monkeypatch.setattr(backup, "_empacotar", _empacotar)
    dados, chaves = _dados_e_chaves(backup.criar(empresa))
    with pytest.raises(backup.BackupError):
        backup.restaurar(dados, chaves, codigo)
    assert not list(configuracao.pasta_das_empresas().glob("_restaurando_*"))


def test_backup_guarda_os_ultimos_e_limpa_sobras(com_dados, monkeypatch, tmp_path):
    empresa, home = com_dados
    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_BACKUP_DIR", str(tmp_path / "outro_disco"))
    backup.gerar_codigo()
    dados, chaves = _dados_e_chaves("20200101T000000Z")
    for dia in range(1, backup.QUANTIDADE + 1):
        for arquivo in _dados_e_chaves(f"2020010{dia}T000000Z"):
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_bytes(b"antigo")
    sobras = [dados.with_name("x.parcial"), chaves.with_name("x.parcial"),
              chaves.with_name("20190101T000000Z.chaves")]
    for sobra in sobras:
        sobra.write_bytes(b"")
    assert backup.precisa("azul") is True  # o último tem mais de um dia
    (home / "config.ini").unlink()
    (home / "dados" / "vapid_keys.json").unlink()
    adicionar = tarfile.TarFile.add

    def _some_no_meio(tar, nome, **opcoes):
        if str(nome).endswith("1.jpg"):
            raise FileNotFoundError(nome)
        return adicionar(tar, nome, **opcoes)

    monkeypatch.setattr(tarfile.TarFile, "add", _some_no_meio)
    backup.criar(empresa)
    assert len(backup._completos("azul")) == backup.QUANTIDADE
    assert not dados.exists() and not chaves.exists()
    assert not any(sobra.exists() for sobra in sobras)


def test_restauracao_reprovada_devolve_a_pasta_anterior(com_dados, monkeypatch, tmp_path):
    empresa, home = com_dados

    def _reprovar(*_args):
        raise instalacao.InstalacaoError("banco danificado")

    monkeypatch.setattr(instalacao, "preparar", _reprovar)
    nova = tmp_path / "empresas" / "_restaurando_x"
    nova.mkdir()
    with pytest.raises(instalacao.InstalacaoError):
        instalacao.recolocar(empresa, nova)
    assert (home / "documentacao" / "contrato.pdf").is_file()
    home.rename(tmp_path / "guardada")
    nova.mkdir()
    with pytest.raises(instalacao.InstalacaoError):
        instalacao.recolocar(empresa, nova)
    assert not home.exists() and not nova.exists()


def test_restaurar_exige_empresa_suspensa(painel):
    empresa, _ = _empresa()
    with pytest.raises(ValueError, match="Suspenda"):
        pedidos.reservar_restaurada("azul", "Azul")
    pedidos.marcar(empresa["id"], pedidos.SUSPENSA)
    assert pedidos.reservar_restaurada("azul", "Azul")["id"] == empresa["id"]
    nova = pedidos.reservar_restaurada("verde", "Verde")
    assert (nova["status"], nova["empresa_nome"]) == (pedidos.SUSPENSA, "Verde")


def test_encerrar_forca_processo_travado():
    processo = _Processo()
    processo.travado = True
    processo.wait = lambda timeout=None: (
        (_ for _ in ()).throw(subprocess.TimeoutExpired("x", 1)) if processo.codigo is None else 0
    )
    supervisor._encerrar(processo)
    assert processo.codigo == -9


def test_caddy_liga_recarrega_e_se_recupera(sup, monkeypatch, painel, relogio):
    _empresa()
    sup.ciclo()
    assert sup.caddy is None  # sem site configurado nada é publicado
    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_DOMINIO", "exemplo.com.br")
    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_CADDY", "caddy")
    recargas = []

    def _run(comando, **_opcoes):
        recargas.append(comando[1])
        return SimpleNamespace(returncode=len(recargas) % 2, stderr="recusado")

    monkeypatch.setattr(supervisor.subprocess, "run", _run)
    sup.publicar()
    caddy = sup.caddy
    texto = (painel / "empresas" / "Caddyfile").read_text(encoding="utf-8")
    assert "http://azul.exemplo.com.br:5100" in texto and "respond 404" in texto
    sup.publicar()
    assert recargas == []
    _empresa("Verde")
    relogio.valor += 10
    sup.ciclo()  # primeira recarga recusada: tenta de novo depois
    assert "verde" not in sup.enderecos
    relogio.valor += 31
    sup.publicar()
    assert "verde" in sup.enderecos and recargas == ["reload", "reload"]
    assert sup.caddy is caddy

    caddy.codigo = 1

    def _sem_programa(*_args, **_opcoes):
        raise FileNotFoundError("caddy")

    monkeypatch.setattr(supervisor.subprocess, "Popen", _sem_programa)
    relogio.valor += 31
    sup.publicar()
    assert sup.caddy is caddy
    monkeypatch.setattr(supervisor.subprocess, "Popen", _Processo)
    relogio.valor += 31
    sup.publicar()
    assert sup.caddy is not caddy
    sup.parar()
    assert sup.caddy.codigo == 0


def test_caddyfile_para_servidor_na_nuvem(painel, monkeypatch):
    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_DOMINIO", "exemplo.com.br")
    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_HTTPS", "caddy")
    texto = supervisor.caddyfile(
        [
            {"tenant": "azul", "port": 5101, "status": pedidos.CONCLUIDO},
            {"tenant": "verde", "port": 5102, "status": pedidos.SUSPENSA},
        ]
    )
    assert "azul.exemplo.com.br {\n\treverse_proxy 127.0.0.1:5101\n}" in texto
    assert "http://" not in texto
    assert "verde.exemplo.com.br {" in texto and "suspenso" in texto and "5102" not in texto


def test_respondendo_eporta_ocupada(monkeypatch):
    with socket.socket() as servidor:
        servidor.bind(("127.0.0.1", 0))
        porta = servidor.getsockname()[1]
        servidor.listen(1)
        assert supervisor.porta_ocupada(porta) is True
    assert supervisor.porta_ocupada(porta) is False
    assert supervisor.respondendo(porta) is False

    class _Resposta:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: _Resposta())
    assert supervisor.respondendo(porta) is True

    def _aviso(*_args, **_opcoes):
        raise urllib.error.HTTPError("http://x", 503, "aviso", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", _aviso)
    assert supervisor.respondendo(porta) is True


# --- tela -------------------------------------------------------------------------


def _csrf(pagina):
    return re.search(r'name="csrf_token" value="([^"]+)"', pagina).group(1)


@pytest.fixture
def no_painel(painel, monkeypatch):
    """O processo do painel, com o banco sintético no lugar do dele."""
    monkeypatch.setenv("FOLHA_PONTO_TENANT", configuracao.PAINEL)
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(painel / "empresas" / configuracao.PAINEL))
    monkeypatch.setattr("app.conferir_identidade", lambda: None)
    return painel


def _cliente(usuario="admin", papel="admin"):
    from app import create_app
    from modelos import usuarios_model

    app = create_app({"TESTING": True})
    with app.app_context():
        if usuario == "admin":
            with get_conn() as conn:
                linha = conn.execute("SELECT id FROM usuarios WHERE username = 'admin'").fetchone()
                conn.execute(
                    "UPDATE usuarios SET password = ?, must_change_password = 0 WHERE id = ?",
                    (generate_password_hash(os.environ["FOLHA_PONTO_SENHA_TESTE"]), linha["id"]),
                )
                sign_user(conn, linha["id"])
                conn.commit()
        else:
            usuarios_model.add_usuario(usuario, os.environ["FOLHA_PONTO_SENHA_TESTE"], papel)
            usuarios_model.grant_permission(usuario, "portal.view")
    cliente = app.test_client()
    cliente.post(
        "/login",
        data={
            "username": usuario,
            "password": os.environ["FOLHA_PONTO_SENHA_TESTE"],
            "csrf_token": _csrf(cliente.get("/login").get_data(as_text=True)),
        },
    )
    return cliente


def test_tela_cria_so_com_o_nome(no_painel, monkeypatch):
    monkeypatch.setattr("rotas.empresas_rotas.respondendo", lambda porta: porta != 0)
    cliente = _cliente()
    vazia = cliente.get("/", follow_redirects=True).get_data(as_text=True)
    assert "Nenhuma empresa criada" in vazia and "ainda não foi configurado" in vazia
    token = _csrf(vazia)
    resposta = cliente.post("/admin/empresas", data={"csrf_token": token, "nome": "Padaria do João"})
    pagina = resposta.get_data(as_text=True)
    assert resposta.status_code == 200
    assert "no-store" in resposta.headers["Cache-Control"]
    senha = re.search(r'id="senha-provisoria">([^<]+)<', pagina).group(1)
    assert "http://padaria-do-joao.localhost" in pagina
    assert senha not in cliente.get("/admin/empresas").get_data(as_text=True)

    assert len(re.search(r'id="codigo-recuperacao">([^<]+)<', pagina).group(1)) == 64
    assert "codigo-recuperacao" not in cliente.get("/admin/empresas").get_data(as_text=True)
    outro = cliente.post("/admin/empresas/codigo", data={"csrf_token": token})
    assert "codigo-recuperacao" in outro.get_data(as_text=True)

    empresa_id = pedidos.listar()[0]["id"]
    situacoes = {}
    for estado in (pedidos.PENDENTE, pedidos.ERRO, pedidos.NOVA_SENHA, pedidos.CONCLUIDO):
        pedidos.marcar(empresa_id, estado)
        situacoes[estado] = cliente.get("/admin/empresas/situacao").get_json()[0]["situacao"]
    monkeypatch.setattr("rotas.empresas_rotas.respondendo", lambda _porta: False)
    assert cliente.get("/admin/empresas/situacao").get_json()[0]["situacao"] == "Fora do ar"
    assert list(situacoes.values()) == ["Preparando", "Não foi criada", "Trocando a senha", "No ar"]

    url = f"/admin/empresas/{empresa_id}/acesso"
    outra = cliente.post(url, data={"csrf_token": token}).get_data(as_text=True)
    assert re.search(r'id="senha-provisoria">([^<]+)<', outra).group(1) != senha
    aviso = cliente.post(url, data={"csrf_token": token}, follow_redirects=True)
    assert "não pode receber nova senha" in aviso.get_data(as_text=True)


def test_tela_suspende_reativa_e_descarta(no_painel, monkeypatch):
    ligada = []
    monkeypatch.setattr("rotas.empresas_rotas.respondendo", lambda _porta: bool(ligada))
    empresa_id, _ = pedidos.criar("Azul", "admin")
    pedidos.marcar(empresa_id, pedidos.CONCLUIDO)
    falhou, _ = pedidos.criar("Verde", "admin")
    pedidos.marcar(falhou, pedidos.ERRO)
    cliente = _cliente()
    pagina = cliente.get("/admin/empresas").get_data(as_text=True)
    assert "Não foi criada" in pagina and "Ainda sem backup" in pagina
    token = _csrf(pagina)

    def _acao(numero, acao):
        return cliente.post(
            f"/admin/empresas/{numero}/{acao}", data={"csrf_token": token}, follow_redirects=True
        ).get_data(as_text=True)

    recusada = cliente.post(f"/admin/empresas/{empresa_id}/apagar", data={"csrf_token": token})
    assert recusada.status_code == 404
    assert "Empresa suspensa" in _acao(empresa_id, "suspender")
    assert "Só dá para suspender" in _acao(empresa_id, "suspender")
    ligada.append(True)
    item = cliente.get("/admin/empresas/situacao").get_json()[0]
    assert item["situacao"] == "Suspendendo"
    ligada.clear()
    item = cliente.get("/admin/empresas/situacao").get_json()[0]
    assert (item["situacao"], item["acoes"]) == ("Suspensa", ["reativar"])
    assert "Empresa reativada" in _acao(empresa_id, "reativar")
    assert "não está suspensa" in _acao(empresa_id, "reativar")
    assert "Só dá para descartar" in _acao(empresa_id, "descartar")
    assert "Pedido descartado" in _acao(falhou, "descartar")
    assert [item["id"] for item in pedidos.listar()] == [empresa_id]


def test_tela_avisa_erro_e_servico_desligado(no_painel, monkeypatch):
    cliente = _cliente()
    token = _csrf(cliente.get("/admin/empresas").get_data(as_text=True))
    resposta = cliente.post(
        "/admin/empresas", data={"csrf_token": token, "nome": "--"}, follow_redirects=True
    )
    assert "letras ou números" in resposta.get_data(as_text=True)
    monkeypatch.setattr(configuracao, "supervisor_ligado", lambda: False)
    assert "desligada neste servidor" in cliente.get("/admin/empresas").get_data(as_text=True)
    cliente.post("/admin/empresas", data={"csrf_token": token, "nome": "Azul"})
    assert pedidos.listar() == []


def test_painel_so_tem_as_telas_de_empresas(no_painel):
    outro = _cliente("outra.admin", "admin")
    assert outro.get("/admin/empresas").status_code == 403
    dono = _cliente()
    assert dono.get("/dashboard").location == "/admin/empresas"
    for url in ("/ponto", "/funcionarios", "/configuracoes", "/usuarios", "/api/usuarios_list",
                "/admin/tenants", "/tablet/ponto", "/nao-existe"):
        assert dono.get(url).status_code == 404, url
    conta = dono.get("/conta/seguranca").get_data(as_text=True)
    assert "Painel de empresas" in conta and "/ponto" not in conta
    assert dono.get("/health").status_code in (200, 503)


def test_sistema_principal_so_aponta_para_o_painel(painel, monkeypatch):
    dono = _cliente()
    assert dono.get("/admin/empresas").status_code == 404
    assert dono.get("/admin/tenants").status_code == 404
    endereco = "http://painel.localhost:5098"
    assert endereco not in dono.get("/configuracoes").get_data(as_text=True)
    monkeypatch.setattr(instalacao, "preparar", lambda *args: None)
    instalacao.instalar_painel()
    assert endereco in dono.get("/configuracoes").get_data(as_text=True)
    assert dono.get("/admin/tenants").location == endereco
    outro = _cliente("outra.admin", "admin")
    assert outro.get("/admin/tenants").status_code == 403
    assert endereco not in outro.get("/configuracoes").get_data(as_text=True)


def test_empresa_nao_cria_empresas_nem_mexe_no_servidor(painel, monkeypatch):
    # TESTING pula a conferência de identidade do banco sintético do painel.
    monkeypatch.setenv("FOLHA_PONTO_TENANT", "azul")
    monkeypatch.setenv("FOLHA_PONTO_HOME", str(painel / "azul"))
    monkeypatch.setattr("app.conferir_identidade", lambda: None)
    cliente = _cliente()
    assert cliente.get("/admin/empresas").status_code == 404
    assert cliente.get("/admin/tenants").status_code == 404
    (painel / "empresas" / configuracao.PAINEL).mkdir(parents=True)
    assert "painel.localhost" not in cliente.get("/configuracoes").get_data(as_text=True)
    monkeypatch.setitem(cliente.application.config, "WTF_CSRF_ENABLED", False)
    for url in ("/api/v1/configuracao/full-backup/create", "/api/v1/configuracao/full-backup/restore"):
        resposta = cliente.post(url, json={})
        assert resposta.status_code == 403
        assert "servidor" in resposta.get_json()["error"]["message"]


# --- de ponta a ponta, com processos reais -------------------------------------------


_FOTO = """
import hashlib
from nucleo.field_crypto import decrypt_text, encrypt_text
from nucleo.signature_photo_crypto import (
    decrypt_signature_photo_envelope, encrypt_signature_photo, signature_photo_storage_root,
)
foto = b"\\xff\\xd8\\xff" + b"foto de exemplo"
dono = dict(funcionario_id=1, mes=1, ano=2030, logical_path="1.fpae",
            foto_hash=hashlib.sha256(foto).hexdigest())
raiz = signature_photo_storage_root()
"""
_GRAVAR_FOTO = _FOTO + """
raiz.mkdir(parents=True, exist_ok=True)
(raiz / "1.fpae").write_bytes(encrypt_signature_photo(foto, mimetype="image/jpeg", **dono))
(raiz / "campo.txt").write_text(encrypt_text("dado de exemplo"))
"""
_LER_FOTO = _FOTO + """
assert decrypt_signature_photo_envelope((raiz / "1.fpae").read_bytes(), **dono).data == foto
assert decrypt_text((raiz / "campo.txt").read_text()) == "dado de exemplo"
print("foto de exemplo")
"""


def test_empresa_real_criada_restaurada_e_no_ar(painel, monkeypatch):
    with socket.socket() as livre, socket.socket() as outra_livre:
        livre.bind(("127.0.0.1", 0))
        outra_livre.bind(("127.0.0.1", 0))
        porta, porta_do_painel = livre.getsockname()[1], outra_livre.getsockname()[1]
    monkeypatch.setattr(configuracao, "PORTA_INICIAL", porta)
    monkeypatch.setattr(configuracao, "PORTA_FINAL", porta)
    empresa, _ = _empresa("Padaria do João LTDA")
    sup = supervisor.Supervisor()
    try:
        sup.ciclo()
        linha = _linha(empresa["id"])
        assert linha["status"] == pedidos.CONCLUIDO, linha["message"]
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/login", timeout=10) as resposta:
            assert resposta.status == 200
        home = painel / "empresas" / "padaria-do-joao"
        assert (home / "dados" / "folha_ponto.db").is_file()

        # O mesmo banco, com as chaves de outra empresa, não liga.
        env = instalacao.ambiente(empresa)
        env["FOLHA_PONTO_FIELD_KEY"] = CHAVE
        env["FOLHA_PONTO_PORT"] = "0"
        trocada = subprocess.run(
            [sys.executable, "app.py"], cwd=paths.project_root(), env=env,
            capture_output=True, text=True, errors="replace", timeout=60, check=False,
        )
        assert trocada.returncode != 0
        assert "IdentidadeEmpresaError" in trocada.stderr

        # Foto cifrada pela própria empresa e backup completo com ela no ar.
        def _na_empresa(codigo_python, item):
            return subprocess.run(
                [sys.executable, "-c", codigo_python], cwd=paths.project_root(),
                env=instalacao.ambiente(item), capture_output=True, text=True,
                errors="replace", timeout=60, check=False,
            )

        gravada = _na_empresa(_GRAVAR_FOTO, empresa)
        assert gravada.returncode == 0, gravada.stderr
        codigo = backup.gerar_codigo()
        nome = backup.criar(empresa)
        dados, chaves = backup._par("padaria-do-joao", nome)
    finally:
        sup.parar()

    # Servidor novo: outra pasta, outro painel, só os dois arquivos e o código.
    script = str(paths.project_root() / "scripts" / "empresas.py")
    env_novo = {**os.environ, "FOLHA_PONTO_EMPRESAS_DIR": str(painel / "servidor_novo")}

    def _comando(*partes):
        return subprocess.run(
            [sys.executable, script, *partes], env=env_novo, capture_output=True,
            text=True, errors="replace", timeout=120, check=False,
        )

    assert "ainda não foi instalado" in _comando("listar").stderr
    instalado = _comando("painel")
    assert instalado.returncode == 0, instalado.stderr
    primeira = re.search(r"Senha: +(\S+)", instalado.stdout).group(1)
    assert "já está instalado" in _comando("painel").stdout
    trocada = re.search(r"Senha: +(\S+)", _comando("nova-senha").stdout).group(1)
    assert trocada != primeira

    def _restaurar(tentativa):
        return subprocess.run(
            [sys.executable, script, "restaurar", str(dados), str(chaves)], input=tentativa,
            env=env_novo, capture_output=True, text=True, errors="replace", timeout=120, check=False,
        )

    errado = _restaurar("AAAA")
    assert errado.returncode == 1 and "Nada foi alterado" in errado.stderr
    certo = _restaurar(codigo)
    assert certo.returncode == 0, certo.stderr
    assert "está suspensa" in certo.stdout

    monkeypatch.setenv("FOLHA_PONTO_EMPRESAS_DIR", str(painel / "servidor_novo"))
    ambiente_do_painel = instalacao.ambiente(instalacao.PAINEL)
    monkeypatch.setenv("FOLHA_PONTO_FIELD_KEY", ambiente_do_painel["FOLHA_PONTO_FIELD_KEY"])
    monkeypatch.setenv("FOLHA_PONTO_AUDIT_KEY", ambiente_do_painel["FOLHA_PONTO_AUDIT_KEY"])
    set_db_path_for_testing(
        str(painel / "servidor_novo" / configuracao.PAINEL / "dados" / "folha_ponto.db")
    )
    (voltou,) = pedidos.listar()
    assert (voltou["tenant"], voltou["status"]) == ("padaria-do-joao", pedidos.SUSPENSA)
    pedidos.reativar(voltou["id"], "admin")
    monkeypatch.setitem(instalacao.PAINEL, "port", porta_do_painel)
    sup = supervisor.Supervisor()
    try:
        sup.ciclo()
        sup.aguardar(voltou)
        sup.aguardar(instalacao.PAINEL)
        with urllib.request.urlopen(f"http://127.0.0.1:{porta_do_painel}/login", timeout=10) as resposta:
            assert "PAINEL DE EMPRESAS" in resposta.read().decode()
        lida = _na_empresa(_LER_FOTO, voltou)
        assert lida.returncode == 0, lida.stderr
        assert "foto de exemplo" in lida.stdout
    finally:
        sup.parar()
    limite = time.monotonic() + 10
    while supervisor.porta_ocupada(porta) and time.monotonic() < limite:
        time.sleep(0.1)
    assert not supervisor.porta_ocupada(porta)


def test_comandos_do_script(painel):
    script = str(Path(paths.project_root()) / "scripts" / "empresas.py")
    ajuda = subprocess.run([sys.executable, script], capture_output=True, text=True, errors="replace", check=False)
    assert ajuda.returncode == 2 and "servir" in ajuda.stdout
    env = {nome: valor for nome, valor in os.environ.items() if nome != "FOLHA_PONTO_TENANT"}
    recusado = subprocess.run(
        [sys.executable, script, "preparar"], input="{}", env=env,
        capture_output=True, text=True, errors="replace", check=False,
    )
    assert recusado.returncode == 1 and "ambiente de uma empresa" in recusado.stderr
