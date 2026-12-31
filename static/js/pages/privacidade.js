const botaoCiente = document.getElementById('privacidade-ciente');
if (botaoCiente) {
    botaoCiente.addEventListener('click', async () => {
        const mensagem = document.getElementById('privacidade-mensagem');
        botaoCiente.disabled = true;
        try {
            const resposta = await fetch(botaoCiente.dataset.url, {
                method: 'POST',
                headers: {'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content},
            });
            if (!resposta.ok) throw new Error();
            botaoCiente.hidden = true;
            mensagem.textContent = 'Leitura confirmada.';
        } catch {
            botaoCiente.disabled = false;
            mensagem.textContent = 'Não foi possível registrar agora. Tente novamente.';
        }
    });
}
