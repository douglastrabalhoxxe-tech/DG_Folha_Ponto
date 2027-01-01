"""Programa que mantém no ar o painel e as empresas, e cria as pedidas nele.

É um serviço à parte, um por servidor: ``python scripts/empresas.py servir``.
Cada empresa roda em processo próprio, ligado só no próprio servidor
(127.0.0.1); quem entrega os endereços públicos é o Caddy.
"""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

from nucleo import paths
from servicos.empresas import backup, configuracao, instalacao, pedidos

logger = logging.getLogger("folha_ponto.empresas")

ESPERA_PARA_LIGAR = 120
ESPERA_MAXIMA_ENTRE_TENTATIVAS = 300
LOG_MAXIMO = 10 * 1024 * 1024


@dataclass
class _Instancia:
    processo: subprocess.Popen[bytes] | None = None
    falhas: int = 0
    proxima_tentativa: float = 0.0
    ligado_em: float = field(default=0.0)


def respondendo(porta: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/health", timeout=5) as resposta:
            return resposta.status == 200
    except urllib.error.HTTPError as exc:
        return exc.code == 503  # no ar, com algum aviso de saúde
    except OSError:
        return False


def _encerrar(processo: subprocess.Popen[bytes]) -> None:
    processo.terminate()
    try:
        processo.wait(timeout=20)
    except subprocess.TimeoutExpired:
        processo.kill()
        processo.wait()


def porta_ocupada(porta: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as teste:
        teste.settimeout(1)
        return teste.connect_ex(("127.0.0.1", porta)) == 0


_SUSPENSA = 'respond "Este acesso está suspenso. Fale com o responsável pelo sistema." 503'


def caddyfile(empresas: list[dict[str, Any]]) -> str:
    """Um endereço por empresa, apontando para a porta dela; a suspensa só avisa."""
    pelo_tunel = os.getenv("FOLHA_PONTO_EMPRESAS_HTTPS", "tunel").strip().lower() != "caddy"
    blocos = ["# Gerado pelo supervisor de empresas. Não edite.\n"]
    for empresa in empresas:
        host = configuracao.host(empresa["tenant"])
        if empresa["status"] == pedidos.SUSPENSA:
            endereco = f"http://{host}:{configuracao.PORTA_DO_TUNEL}" if pelo_tunel else host
            bind = "\tbind 127.0.0.1\n" if pelo_tunel else ""
            blocos.append(
                f"{endereco} {{\n{bind}\theader Content-Type \"text/plain; charset=utf-8\"\n"
                f"\t{_SUSPENSA}\n}}\n"
            )
        elif pelo_tunel:
            # O Cloudflare já entregou o HTTPS; aqui só chega pelo próprio servidor.
            blocos.append(
                f"http://{host}:{configuracao.PORTA_DO_TUNEL} {{\n"
                "\tbind 127.0.0.1\n"
                f"\treverse_proxy 127.0.0.1:{empresa['port']} {{\n"
                "\t\theader_up X-Forwarded-Proto https\n"
                "\t\theader_up X-Forwarded-For {http.request.header.CF-Connecting-IP}\n"
                "\t}\n}\n"
            )
        else:
            blocos.append(f"{host} {{\n\treverse_proxy 127.0.0.1:{empresa['port']}\n}}\n")
    if pelo_tunel:
        blocos.append(f"http://:{configuracao.PORTA_DO_TUNEL} {{\n\tbind 127.0.0.1\n\trespond 404\n}}\n")
    return "\n".join(blocos)


class Supervisor:
    def __init__(self) -> None:
        self.instancias: dict[str, _Instancia] = {}
        self.caddy: subprocess.Popen[bytes] | None = None
        self.enderecos = ""
        self.proximo_caddy = 0.0
        self.copia: threading.Thread | None = None
        self.proxima_copia: dict[str, float] = {}

    # --- processos das empresas -------------------------------------------

    def ligar(self, empresa: dict[str, Any]) -> None:
        if porta_ocupada(empresa["port"]):
            raise instalacao.InstalacaoError(f"A porta {empresa['port']} está em uso por outro programa.")
        log = instalacao.pasta(empresa["tenant"]) / "runtime" / "servico.log"
        if log.exists() and log.stat().st_size > LOG_MAXIMO:
            log.replace(log.with_suffix(".log.1"))
        with log.open("ab") as saida:
            processo = subprocess.Popen(
                [sys.executable, str(paths.project_root() / "app.py")],
                cwd=paths.project_root(),
                env=instalacao.ambiente(empresa),
                stdin=subprocess.DEVNULL,
                stdout=saida,
                stderr=saida,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        instancia = self.instancias.setdefault(empresa["tenant"], _Instancia())
        instancia.processo = processo
        instancia.ligado_em = time.monotonic()
        logger.info("Empresa %s ligada na porta %s.", empresa["tenant"], empresa["port"])

    def desligar(self, identificador: str) -> None:
        instancia = self.instancias.get(identificador)
        if instancia is None or instancia.processo is None:
            return
        _encerrar(instancia.processo)
        instancia.processo = None

    def aguardar(self, empresa: dict[str, Any]) -> None:
        processo = self.instancias[empresa["tenant"]].processo
        limite = time.monotonic() + ESPERA_PARA_LIGAR
        while time.monotonic() < limite:
            if processo is None or processo.poll() is not None:
                break
            if respondendo(empresa["port"]):
                return
            time.sleep(0.5)
        raise instalacao.InstalacaoError("O sistema da empresa não ligou. Clique em Tentar de novo.")

    def manter(self, empresa: dict[str, Any]) -> None:
        """Liga o que caiu, com espera crescente, e atende pedido de reinício."""
        instancia = self.instancias.setdefault(empresa["tenant"], _Instancia())
        if instancia.processo is not None and instancia.processo.poll() is None:
            pedido = instalacao.pasta(empresa["tenant"]) / "runtime" / "restart_requested"
            if not pedido.exists():
                return
            pedido.unlink()
            self.desligar(empresa["tenant"])
            instancia.falhas = 0
        elif instancia.processo is not None:
            ficou_no_ar = time.monotonic() - instancia.ligado_em > ESPERA_MAXIMA_ENTRE_TENTATIVAS
            instancia.falhas = 1 if ficou_no_ar else instancia.falhas + 1
            espera = min(5 * 2**instancia.falhas, ESPERA_MAXIMA_ENTRE_TENTATIVAS)
            instancia.proxima_tentativa = time.monotonic() + espera
            instancia.processo = None
            logger.warning("Empresa %s caiu; nova tentativa em %s s.", empresa["tenant"], espera)
        if time.monotonic() < instancia.proxima_tentativa:
            return
        try:
            self.ligar(empresa)
        except (OSError, ValueError, KeyError, RuntimeError) as exc:
            instancia.falhas += 1
            instancia.proxima_tentativa = time.monotonic() + 60
            logger.error("Empresa %s não ligou: %s", empresa["tenant"], exc)

    # --- pedidos da tela ---------------------------------------------------

    def criar(self, empresa: dict[str, Any]) -> None:
        pedidos.marcar(empresa["id"], pedidos.PROCESSANDO)
        try:
            instalacao.instalar(empresa, pedidos.senha_guardada(empresa["id"]))
            self.ligar(empresa)
            self.aguardar(empresa)
            pedidos.marcar(empresa["id"], pedidos.CONCLUIDO)
        except Exception as exc:
            logger.exception("Falha ao criar a empresa %s", empresa["tenant"])
            self.desligar(empresa["tenant"])
            instalacao.desfazer(empresa)
            pedidos.marcar(empresa["id"], pedidos.ERRO, self._mensagem(exc))
            return
        instalacao.confirmar(empresa)

    def trocar_senha(self, empresa: dict[str, Any]) -> None:
        try:
            instalacao.preparar(empresa, pedidos.senha_guardada(empresa["id"]), "senha")
        except Exception as exc:
            logger.exception("Falha ao trocar a senha da empresa %s", empresa["tenant"])
            pedidos.marcar(
                empresa["id"], pedidos.CONCLUIDO,
                f"A nova senha não foi gravada. Gere outra. {self._mensagem(exc)}",
            )
            return
        pedidos.marcar(empresa["id"], pedidos.CONCLUIDO)

    @staticmethod
    def _mensagem(exc: Exception) -> str:
        if isinstance(exc, instalacao.InstalacaoError):
            return str(exc)
        return "Erro interno; o detalhe está no log do supervisor."

    def publicar(self) -> None:
        """Mantém o Caddy ligado e atualiza os endereços sem derrubar ninguém."""
        programa = os.getenv("FOLHA_PONTO_EMPRESAS_CADDY", "").strip()
        empresas = pedidos.listar(*pedidos.INSTALADAS, pedidos.SUSPENSA)
        if not configuracao.dominio() or not programa:
            return
        novo = caddyfile([{**instalacao.PAINEL, "status": pedidos.CONCLUIDO}, *empresas])
        ligado = self.caddy is not None and self.caddy.poll() is None
        if (ligado and novo == self.enderecos) or time.monotonic() < self.proximo_caddy:
            return
        raiz = configuracao.pasta_das_empresas()
        arquivo = raiz / "Caddyfile"
        arquivo.write_text(novo, encoding="utf-8")
        opcoes = ["--adapter", "caddyfile", "--config", str(arquivo)]
        # Os certificados ficam junto das empresas; "_" nunca é nome de empresa.
        env = {**instalacao.ambiente_limpo(), "XDG_DATA_HOME": str(raiz / "_caddy"),
               "XDG_CONFIG_HOME": str(raiz / "_caddy")}
        self.proximo_caddy = time.monotonic() + 30
        try:
            if ligado:
                resultado = subprocess.run(
                    [programa, "reload", *opcoes], env=env, capture_output=True,
                    text=True, errors="replace", timeout=30, check=False,
                )
                if resultado.returncode != 0:
                    logger.error("O Caddy recusou os endereços: %s", resultado.stderr.strip()[-500:])
                    return
            else:
                with (raiz / "caddy.log").open("wb") as saida:
                    self.caddy = subprocess.Popen(
                        [programa, "run", *opcoes], env=env, stdin=subprocess.DEVNULL,
                        stdout=saida, stderr=saida,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
        except (OSError, subprocess.TimeoutExpired) as exc:
            logger.error("O Caddy não respondeu: %s", exc)
            return
        self.enderecos = novo
        self.proximo_caddy = 0.0 if ligado else time.monotonic() + 5
        logger.info("Endereços publicados: %s.", len(empresas) + 1)

    # --- backup ------------------------------------------------------------

    def copiar(self) -> None:
        """Um backup por vez, em paralelo, para não atrasar as outras empresas."""
        if self.copia is not None and self.copia.is_alive():
            return
        for empresa in pedidos.listar(*pedidos.INSTALADAS, pedidos.SUSPENSA):
            identificador = empresa["tenant"]
            if time.monotonic() < self.proxima_copia.get(identificador, 0.0):
                continue
            if not instalacao.pasta(identificador).is_dir() or not backup.precisa(identificador):
                continue
            # Se falhar, tenta de novo em uma hora.
            self.proxima_copia[identificador] = time.monotonic() + 3600
            self.copia = threading.Thread(target=self._copiar, args=(empresa,), daemon=True)
            self.copia.start()
            return

    def _copiar(self, empresa: dict[str, Any]) -> None:
        try:
            backup.criar(empresa)
        except Exception:
            logger.exception("Falha no backup da empresa %s", empresa["tenant"])
        else:
            del self.proxima_copia[empresa["tenant"]]

    # --- ciclo -------------------------------------------------------------

    def ciclo(self) -> None:
        configuracao.sinalizar_supervisor()
        self.manter(instalacao.PAINEL)
        for empresa in pedidos.listar(*pedidos.INSTALADAS):
            self.manter(empresa)
        for empresa in pedidos.listar(pedidos.SUSPENSA):
            self.desligar(empresa["tenant"])
        # PROCESSANDO aqui é sobra de uma queda no meio da criação.
        for empresa in pedidos.listar(pedidos.PENDENTE, pedidos.PROCESSANDO):
            self.criar(empresa)
            configuracao.sinalizar_supervisor()
        for empresa in pedidos.listar(pedidos.NOVA_SENHA):
            self.trocar_senha(empresa)
        self.publicar()
        self.copiar()

    def parar(self) -> None:
        if self.copia is not None:
            self.copia.join(timeout=30)
        if self.caddy is not None:
            _encerrar(self.caddy)
        for identificador in list(self.instancias):
            self.desligar(identificador)
