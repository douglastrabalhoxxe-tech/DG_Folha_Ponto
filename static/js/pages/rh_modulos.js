// Formularios dos modulos de RH: envia por fetch, recarrega a tela e mostra a resposta.
(() => {
    'use strict';

    const CHAVE = 'rh-mensagem';

    function localizar() {
        return new Promise((resolve, reject) => {
            if (!navigator.geolocation) return reject(new Error('Este aparelho não informa a localização.'));
            navigator.geolocation.getCurrentPosition(
                ({ coords }) => resolve({ latitude: coords.latitude, longitude: coords.longitude, precisao: coords.accuracy }),
                () => reject(new Error('Permita o acesso à localização para continuar.')),
                { enableHighAccuracy: true, timeout: 15000 }
            );
        });
    }

    function corpoDe(form) {
        const dados = new FormData(form);
        if (form.enctype === 'multipart/form-data') return dados;
        const corpo = Object.fromEntries(dados);
        form.querySelectorAll('select[multiple]').forEach((campo) => {
            corpo[campo.name] = dados.getAll(campo.name);
        });
        return corpo;
    }

    async function enviar(form) {
        const corpo = corpoDe(form);
        if (form.dataset.rh === 'prova') {
            corpo.foto = await window.capturarFotoFacialAceite({
                title: 'Recebimento de equipamento',
                subtitle: 'Foto do rosto para o recibo'
            });
            Object.assign(corpo, await localizar());
        }
        const arquivo = corpo instanceof FormData;
        const resposta = await fetch(form.action, {
            method: 'POST',
            headers: arquivo ? {} : { 'Content-Type': 'application/json' },
            body: arquivo ? corpo : JSON.stringify(corpo),
            timeoutMs: 60000
        });
        return (await appReadJson(resposta)).message;
    }

    document.addEventListener('submit', async (evento) => {
        const form = evento.target.closest('form[data-rh]');
        if (!form) return;
        evento.preventDefault();
        if (form.dataset.confirma && !await window.showConfirm(form.dataset.confirma)) return;
        const botao = form.querySelector('button');
        botao.disabled = true;
        try {
            sessionStorage.setItem(CHAVE, await enviar(form));
            if (form.dataset.destino) location.assign(form.dataset.destino);
            else location.reload();
        } catch (erro) {
            window.showToast(erro.message, 'error', 8000);
            botao.disabled = false;
        }
    });

    const mensagem = sessionStorage.getItem(CHAVE);
    if (mensagem) {
        sessionStorage.removeItem(CHAVE);
        window.showToast(mensagem, mensagem.includes('Atenção') ? 'warning' : 'success', 10000);
    }
})();
