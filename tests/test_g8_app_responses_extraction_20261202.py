"""G8 — reexport das respostas extraídas sem alterar hooks."""

import app as app_module
import nucleo.app_responses as app_responses


def test_app_reexporta_compressao_e_limite_sem_mudar_identidade():
    assert app_module._compress_static_response is app_responses._compress_static_response
    assert app_module._limit_response_body is app_responses._limit_response_body
