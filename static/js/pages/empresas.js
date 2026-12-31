(function () {
    'use strict';

    const lista = document.querySelector('[data-empresas-url]');

    document.querySelectorAll('[data-copiar]').forEach((copiar) => {
        copiar.addEventListener('click', async () => {
            try {
                await navigator.clipboard.writeText(copiar.dataset.copiar);
                window.showToast('Copiado.', 'success');
            } catch {
                window.showToast('Não foi possível copiar. Selecione o texto na tela.', 'error');
            }
        });
    });

    document.querySelectorAll('form[data-pergunta]').forEach((formulario) => {
        formulario.addEventListener('submit', async (evento) => {
            evento.preventDefault();
            if (await window.showConfirm(formulario.dataset.pergunta, formulario.dataset.titulo)) formulario.submit();
        });
    });

    function mostrar(item) {
        document.querySelectorAll(`[data-situacao-de="${item.id}"]`).forEach((selo) => {
            selo.textContent = item.situacao;
            selo.className = `badge text-bg-${item.cor}`;
        });
        const mensagem = document.querySelector(`[data-mensagem-de="${item.id}"]`);
        if (mensagem) mensagem.textContent = item.mensagem;
        const backup = document.querySelector(`[data-backup-de="${item.id}"]`);
        if (backup) backup.textContent = item.backup;
        document.querySelectorAll(`[data-acao-de="${item.id}"]`).forEach((botao) => {
            botao.classList.toggle('d-none', !item.acoes.includes(botao.dataset.acao));
        });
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
