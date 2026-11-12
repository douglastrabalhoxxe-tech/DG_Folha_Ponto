document.addEventListener("DOMContentLoaded", () => {
    const t = new Date();
    document.getElementById('sel-mes').value = t.getMonth() + 1;
    document.getElementById('inp-ano').value = t.getFullYear();
    filtrarFuncionarios();
});

function filtrarFuncionarios() {
    const statusFiltro = document.getElementById('filtroStatus').value;
    const selectFunc = document.getElementById('sel-func');

    Array.from(selectFunc.options).forEach(option => {
        if (!option.value) return; // Ignora o placeholder "-- Selecione --"

        const isInativo = option.text.includes('(Inativo)');
        const statusDoFuncionario = isInativo ? 'Inativo' : 'Ativo';

        if (statusFiltro === 'Todos' || statusFiltro === statusDoFuncionario) {
            option.hidden = false;
            option.disabled = false;
        } else {
            option.hidden = true;
            option.disabled = true;
        }
    });

    selectFunc.value = '';
    loadPreview();
}

function getRelatorioUrl(action = null) {
    const fid = document.getElementById('sel-func').value;
    const mes = document.getElementById('sel-mes').value;
    const ano = document.getElementById('inp-ano').value;
    if (!fid || !mes || !ano) return null;

    let url = `/relatorio/imprimir/${fid}/${mes}/${ano}`;
    const params = new URLSearchParams();
    if (action) params.append('action', action);

    const qs = params.toString();
    return qs ? `${url}?${qs}` : url;
}

function loadPreview() {
    const url = getRelatorioUrl();
    const iframe = document.getElementById('iframe-preview');
    const empty = document.getElementById('report-empty-state');
    if (url) {
        empty.classList.add('d-none');
        iframe.classList.remove('d-none');
        iframe.src = url;
    } else {
        iframe.classList.add('d-none');
        empty.classList.remove('d-none');
        iframe.src = 'about:blank';
    }
}

function imprimirRelatorio() {
    const url = getRelatorioUrl('print');
    if (!url) {
        showToast('Por favor, selecione um funcionário primeiro.', 'warning');
        return;
    }
    window.open(url, '_blank');
}

function salvarPdf() {
    const url = getRelatorioUrl('pdf');
    if (!url) {
        showToast('Por favor, selecione um funcionário primeiro.', 'warning');
        return;
    }
    window.open(url, '_blank');
}

function baixarPacoteFechamento() {
    const mes = document.getElementById('sel-mes').value;
    const ano = document.getElementById('inp-ano').value;
    if (!mes || !ano) {
        showToast('Informe mês e ano para gerar o pacote.', 'warning');
        return;
    }
    window.open(`/api/v1/relatorios/fechamentos/pacote?mes=${encodeURIComponent(mes)}&ano=${encodeURIComponent(ano)}`, '_blank', 'noopener');
}

function abrirFechamentoGuiado() {
    const mes = document.getElementById('sel-mes').value;
    const ano = document.getElementById('inp-ano').value;
    if (!mes || !ano) {
        showToast('Informe mês e ano para abrir o fechamento guiado.', 'warning');
        return;
    }
    window.location.href = `/relatorios/fechamento?mes=${encodeURIComponent(mes)}&ano=${encodeURIComponent(ano)}`;
}
