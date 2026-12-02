"""Regressões do sublote F4 (T-06/T-08) — desempenho dos testes sem perder cenário.

Sublote F4 do lote paralelo de 2026-12-01. Nenhuma regra de negócio alterada;
dados sintéticos em ``tmp_path``; banco isolado por teste.

O que estas regressões provam sobre as otimizações aplicadas em
``tests/test_lote14_residuais.py`` e ``tests/test_connection_pool.py``:

1. ``test_close_all_quebrado_seria_detectado_pela_assertiva_nova``: a asserção
   acrescentada (``results["fechou_minha"] is False``) tem poder de detecção —
   um ``close_all_connections`` que fechasse a conexão de thread viva (o
   comportamento que o contrato proíbe) muda o resultado para ``True`` e faria
   o teste de pool falhar. A asserção não é vacua.

2. ``test_conclusao_antes_do_roubo_completaria_o_job``: controle negativo do
   cenário de lease. Um job que conclui ANTES do roubo do ``claimed_by`` é
   completado normalmente (status ``completed``). Isso demonstra que o evento
   ``lease_roubado`` injetado no teste de lease é o que garante que o roubo
   ocorra DURANTE a execução — a otimização remove tempo real de espera sem
   esvaziar o cenário.
"""

import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

os.environ.setdefault("FOLHA_PONTO_DEFAULT_ADMIN_PASSWORD", "TempTest-2026-A9!")
os.environ.setdefault("FOLHA_PONTO_AUDIT_KEY", "test-audit-key-32-chars-minimum!!")
os.environ.setdefault("FOLHA_PONTO_DISABLE_REDIS", "1")

from nucleo.database import (  # noqa: E402
    _thread_local_connections,
    _thread_local_lock,
    close_all_connections,
    get_conn,
    init_db,
    set_db_path_for_testing,
)


@pytest.fixture
def db_isolado(tmp_path, sqlite_test_directory):
    """Banco sintético isolado por teste (mesmo contrato do pool de conexões)."""
    sqlite_test_directory(tmp_path)
    db = tmp_path / "t.db"
    set_db_path_for_testing(str(db))
    init_db()
    yield db
    close_all_connections()


def test_close_all_quebrado_seria_detectado_pela_assertiva_nova(db_isolado):
    """A asserção nova do teste de pool detecta a violação do contrato.

    Simula o comportamento proibido (fechar conexão de thread viva) e confirma
    que ``results["fechou_minha"]`` passaria a ``True`` — isto é, a afirmação
    ``is False`` do teste otimizado falharia. Nenhum arquivo de aplicação é
    alterado: a versão hostil é construída aqui, sobre o pool real.
    """
    observado = {"fechou_minha": None}
    conexao_aberta = threading.Event()
    pode_encerrar = threading.Event()

    def outra_thread():
        with get_conn() as conn:
            conn.execute("SELECT 1")
            conexao_aberta.set()
            assert pode_encerrar.wait(timeout=5)
            observado["fechou_minha"] = conn.closed

    t = threading.Thread(target=outra_thread, name="thread-viva-regressao")
    t.start()
    assert conexao_aberta.wait(timeout=5), "thread não abriu a conexão"

    # Versão hostil (equivale ao defeito que o contrato proíbe): fecha TODAS as
    # conexões registradas, inclusive de threads vivas.
    with _thread_local_lock:
        donos = list(_thread_local_connections.items())
        for dono, _ in donos:
            _thread_local_connections.pop(dono, None)
    for _, (_caminho, conn) in donos:
        conn.close()

    # Libera a thread para ler ``conn.closed`` e só então avalia o resultado.
    pode_encerrar.set()
    t.join(timeout=5)
    # A conexão da thread viva foi fechada: a assertiva nova do teste de pool
    # (``results["fechou_minha"] is False``) falharia neste estado.
    observado["detectado"] = observado["fechou_minha"] is True
    assert observado["detectado"] is True


def test_conclusao_antes_do_roubo_completaria_o_job(db_isolado):
    """Controle negativo: sem o evento, o roubo tardio não exercita o contrato.

    Reproduz o cenário de lease com o job concluindo ANTES do roubo. O resultado
    ``completed`` comprova que a sincronização por evento no teste de lease
    (``lease_roubado.wait``) é necessária para que o roubo ocorra durante a
    execução — a otimização do F4 encurtou o tempo sem esvaziar o cenário.
    """
    with get_conn() as conn:
        conn.execute("DELETE FROM job_queue")
        conn.commit()

    import servicos.jobs_service as js

    class JobRapido(js.JobsService):
        def __init__(self):
            super().__init__()
            self.lease_seconds = 3
            self.enabled = True

        def _execute_job(self, job_type, payload):
            # Sem esperar o roubo: conclui imediatamente.
            return {"done": True}

    worker = JobRapido()
    job_id = int(
        worker.enqueue("backup.generate", {"source": "manual"}, created_by="teste")
    )

    def roubo_tardio():
        time.sleep(0.3)  # depois da conclusão
        with get_conn() as conn:
            conn.execute(
                """UPDATE job_queue SET claimed_by='outro-worker'
                   WHERE id=? AND status='running'""",
                (job_id,),
            )
            conn.commit()

    kid = threading.Thread(target=roubo_tardio, daemon=True)
    kid.start()
    resultado = worker.process_next_job()
    kid.join()

    with get_conn() as conn:
        row = conn.execute(
            "SELECT status, claimed_by FROM job_queue WHERE id=?",
            (job_id,),
        ).fetchone()

    # O job foi concluído pelo próprio worker: o roubo não aconteceu durante a
    # execução. É exatamente o que o teste de lease (com evento) evita.
    assert resultado == job_id
    assert row["status"] == "completed"