(function () {
    'use strict';

    const lista = document.querySelector('[data-empresas-url]');
    const copiar = document.querySelector('[data-copiar-acesso]');

    if (copiar) {
        copiar.addEventListener('click', async () => {
            try {
                await navigator.clipboard.writeText(copiar.dataset.copiarAcesso);
                window.showToast('Acesso copiado.', 'success');
            } catch {
                window.showToast('Não foi possível copiar. Selecione a senha na tela.', 'error');
            }
        });
    }

    function mostrar(item) {
        document.querySelectorAll(`[data-situacao-de="${item.id}"]`).forEach((selo) => {
            selo.textContent = item.situacao;
            selo.className = `badge text-bg-${item.cor}`;
        });
        const mensagem = document.querySelector(`[data-mensagem-de="${item.id}"]`);
        if (mensagem) mensagem.textContent = item.mensagem;
        const abrir = document.querySelector(`[data-abrir-de="${item.id}"]`);
        if (abrir) abrir.classList.toggle('d-none', !item.criada);
        const acao = document.querySelector(`[data-acao-de="${item.id}"]`);
        if (acao) {
            acao.classList.toggle('d-none', !item.pode_gerar_senha);
            acao.querySelector('[data-texto-acao]').textContent = item.falhou ? 'Tentar de novo' : 'Nova senha';
        }
    }

    const emAndamento = () => lista && lista.querySelector('.text-bg-warning');

    // Atualiza só a situação: recarregar a página apagaria a senha da tela.
    // Para quando nada está em andamento, para não segurar a sessão aberta.
    async function atualizar() {
        try {
            const resposta = await fetch(lista.dataset.empresasUrl);
            if (resposta.ok) (await resposta.json()).forEach(mostrar);
        } catch {
            // Sem rede: tenta de novo no próximo intervalo.
        }
        if (emAndamento()) setTimeout(atualizar, 3000);
    }

    if (emAndamento()) setTimeout(atualizar, 3000);
}());
