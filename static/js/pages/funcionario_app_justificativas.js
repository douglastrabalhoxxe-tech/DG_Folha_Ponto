(() => {
    const el = (id) => document.getElementById(id);
    const contexto = el('aj-contexto');
    if (!contexto) return;
    const periodo = `mes=${contexto.dataset.mes}&ano=${contexto.dataset.ano}`;
    let foto = '';
    let camera = null;

    const csrf = () => ({ 'X-CSRFToken': window.csrfToken || '' });
    const chamar = async (url, opcoes) => (await window.appReadJson(await fetch(url, opcoes))).data || {};
    const enviarJson = (url, corpo) => chamar(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...csrf() },
        body: JSON.stringify(corpo)
    });

    function criar(tag, classe, texto) {
        const item = document.createElement(tag);
        if (classe) item.className = classe;
        if (texto) item.textContent = texto;
        return item;
    }

    function botao(texto, classe, acao) {
        const item = criar('button', `btn btn-sm ${classe} me-2 mt-1`, texto);
        item.type = 'button';
        item.addEventListener('click', acao);
        return item;
    }

    function preencher(id, itens, vazio, montar) {
        const caixa = el(id);
        caixa.replaceChildren(...(itens.length ? itens.map(montar) : [criar('p', 'small text-muted mb-0', vazio)]));
    }

    const dataBr = (iso) => String(iso || '').split('-').reverse().join('/');
    const horarios = (lista) => lista.filter(Boolean).join(' · ') || 'sem marcações';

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

    async function prova() {
        if (!foto) throw new Error('Tire a foto do rosto antes (no alto desta tela).');
        return { foto, ...(await localizar()) };
    }

    async function abrirCamera() {
        try {
            camera = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' }, audio: false });
        } catch (_) {
            el('aj-identificacao').textContent = 'Não foi possível abrir a câmera.';
            return;
        }
        el('aj-video').srcObject = camera;
        el('aj-video').hidden = false;
        el('aj-capturar').hidden = false;
        el('aj-foto').hidden = true;
    }

    function capturar() {
        const video = el('aj-video');
        const tela = document.createElement('canvas');
        const escala = Math.min(1, 960 / (video.videoWidth || 960));
        tela.width = Math.round(video.videoWidth * escala);
        tela.height = Math.round(video.videoHeight * escala);
        tela.getContext('2d').drawImage(video, 0, 0, tela.width, tela.height);
        foto = tela.toDataURL('image/jpeg', 0.85);
        camera.getTracks().forEach((faixa) => faixa.stop());
        video.hidden = true;
        el('aj-capturar').hidden = true;
        el('aj-foto').src = foto;
        el('aj-foto').hidden = false;
        el('aj-identificacao').textContent = 'Foto pronta. A localização é lida no envio.';
    }

    async function responder(aceiteId, aceito) {
        const resposta = aceito ? '' : (window.prompt('Por que você não concorda com o ajuste?') || '');
        if (!aceito && !resposta) return;
        try {
            const corpo = { ...(await prova()), aceito, resposta };
            await enviarJson(`/api/v1/portal/ponto/aceites/${aceiteId}`, corpo);
            window.showToast('Resposta registrada.', 'success');
            carregarAceites();
        } catch (erro) {
            window.showToast(erro.message, 'error');
        }
    }

    async function carregarAceites() {
        const dados = await chamar('/api/v1/portal/ponto/aceites');
        preencher('aj-aceites', dados.aceites || [], 'Nada esperando o seu aceite.', (item) => {
            const caixa = criar('div', 'fa-mes-list-item mb-2');
            caixa.append(criar('strong', '', `${dataBr(item.data)} · ${item.status}`));
            caixa.append(criar('div', 'small', `Antes: ${horarios(item.antes)}`));
            caixa.append(criar('div', 'small', `Depois: ${horarios(item.depois)}`));
            caixa.append(criar('div', 'small text-muted', `Motivo: ${item.motivo || '-'}`));
            if (item.status === 'pendente') {
                caixa.append(botao('Aceito', 'btn-success', () => responder(item.id, true)));
                caixa.append(botao('Não concordo', 'btn-outline-danger', () => responder(item.id, false)));
            } else {
                caixa.append(criar('div', 'small text-muted', `Comprovante: ${String(item.comprovante_hash || '').slice(0, 16)}`));
            }
            return caixa;
        });
    }

    function corrigir(aviso) {
        el('aj-tipo').value = 'esquecimento';
        el('aj-data').value = aviso.data;
        ['entrada1', 'saida1', 'entrada2', 'saida2', 'entrada3', 'saida3'].forEach((campo, i) => {
            el(`aj-${campo}`).value = aviso.marcacoes[i] || '';
        });
        el('aj-desc').focus();
    }

    async function carregarAvisos() {
        const dados = await chamar(`/api/v1/portal/ponto/avisos?${periodo}`);
        preencher('aj-avisos', dados.avisos || [], 'Nenhum aviso neste mês.', (aviso) => {
            const caixa = criar('div', 'alert alert-warning py-2');
            caixa.append(criar('strong', '', `${dataBr(aviso.data)} · ${horarios(aviso.marcacoes)}`));
            aviso.avisos.forEach((texto) => caixa.append(criar('div', 'small', texto)));
            caixa.append(botao('Está correto', 'btn-outline-success', async () => {
                try {
                    await enviarJson('/api/v1/portal/ponto/avisos', { data: aviso.data });
                    carregarAvisos();
                } catch (erro) {
                    window.showToast(erro.message, 'error');
                }
            }));
            caixa.append(botao('Pedir correção', 'btn-outline-primary', () => corrigir(aviso)));
            return caixa;
        });
    }

    async function carregarPedidos() {
        const dados = await chamar(`/api/v1/portal/justificativas?${periodo}`);
        preencher('aj-lista', dados.justificativas || [], 'Nenhum pedido neste mês.', (item) => {
            const caixa = criar('div', 'fa-mes-list-item mb-2');
            caixa.append(criar('strong', '', `${dataBr(item.data)} · ${item.tipo} · ${item.status}`));
            caixa.append(criar('div', 'small', item.descricao || ''));
            return caixa;
        });
    }

    async function enviarPedido(evento) {
        evento.preventDefault();
        const msg = el('aj-msg');
        const botaoEnviar = evento.target.querySelector('[type="submit"]');
        botaoEnviar.disabled = true;
        try {
            const corpo = new FormData(evento.target);
            if (['esquecimento', 'ajuste_saude'].includes(corpo.get('tipo'))) {
                Object.entries(await prova()).forEach(([chave, valor]) => corpo.append(chave, valor));
            }
            await chamar('/api/v1/portal/justificativas', { method: 'POST', headers: csrf(), body: corpo });
            evento.target.reset();
            msg.textContent = 'Enviado. O ponto muda quando o gestor aprovar.';
            carregarPedidos();
        } catch (erro) {
            msg.textContent = erro.message;
        } finally {
            botaoEnviar.disabled = false;
        }
    }

    el('aj-data').value = new URLSearchParams(window.location.search).get('data') || '';
    el('aj-camera').addEventListener('click', abrirCamera);
    el('aj-capturar').addEventListener('click', capturar);
    el('aj-form').addEventListener('submit', enviarPedido);
    for (const [carregar, id] of [[carregarAceites, 'aj-aceites'], [carregarAvisos, 'aj-avisos'], [carregarPedidos, 'aj-lista']]) {
        carregar().catch((erro) => { el(id).textContent = erro.message; });
    }
})();
