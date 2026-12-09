const __page_context_relatorio_unified__context1 = JSON.parse(document.getElementById('js-context-relatorio_unified-1').dataset.values);
const __context_value_relatorio_unified__context1 = (index) => __page_context_relatorio_unified__context1[index];

const csrfToken = __context_value_relatorio_unified__context1(0);
const fechamentoFuncionarioId = __context_value_relatorio_unified__context1(1);
const fechamentoMes = __context_value_relatorio_unified__context1(2);
const fechamentoAno = __context_value_relatorio_unified__context1(3);
const destinoMes = __context_value_relatorio_unified__context1(4);
const destinoAno = __context_value_relatorio_unified__context1(5);
        function reportConfirm(message) {
            if (typeof window.showConfirm === 'function') {
                return window.showConfirm(message);
            }
            return Promise.resolve(window.confirm(message));
        }

        function localToast(message, type = 'success') {
            if (typeof window.showToast === 'function') {
                window.showToast(message, type);
                return;
            }
            if (type === 'error') {
                console.error(message);
            }
        }

        function notifyReport(message, type = 'success') {
            const toastTarget = window.parent && window.parent !== window && window.parent.showToast
                ? window.parent
                : (window.opener && !window.opener.closed && window.opener.showToast ? window.opener : null);
            if (toastTarget) {
                toastTarget.showToast(message, type);
                return;
            }
            localToast(message, type);
        }

        async function postFechamento(url, sucesso) {
            const response = await fetch(url, {
                method: 'POST',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrfToken},
                body: JSON.stringify({})
            });
            const envelope = await response.json().catch(() => ({}));
            if (!response.ok || !envelope.ok) {
                const error = envelope.error || {};
                notifyReport(error.message || 'Nao foi possivel concluir a acao.', 'error');
                return;
            }
            notifyReport(sucesso, 'success');
            window.location.reload();
        }

        async function marcarPago() {
            const MESES_PT = ['janeiro', 'fevereiro', 'marco', 'abril', 'maio', 'junho',
                'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'];
            const mesNome = MESES_PT[(Number(fechamentoMes) || 0) - 1] || `mes ${fechamentoMes}`;
            const funcNome = (document.title.replace(/^Relatório\s*-\s*/, '').trim()
                || `funcionario #${fechamentoFuncionarioId}`);
            const confirmou = await reportConfirm(
                `Confirmar PAGAMENTO de ${funcNome} referente a ${mesNome} de ${fechamentoAno}?\n\n`
                + `Esta acao marca o mes como PAGO no fechamento financeiro e nao pode ser desfeita automaticamente. `
                + `Confirma somente se este mes realmente ja foi pago.`
            );
            if (!confirmou) return;
            await postFechamento(
                `/api/v1/relatorios/${fechamentoFuncionarioId}/${fechamentoMes}/${fechamentoAno}/fechamento/pago`,
                'Fechamento marcado como pago.'
            );
        }

        async function liberarAceite() {
            if (!await reportConfirm('Liberar este espelho para aceite do funcionário?')) return;
            await postFechamento(
                `/api/v1/relatorios/${fechamentoFuncionarioId}/${fechamentoMes}/${fechamentoAno}/fechamento/liberacao-aceite`,
                'Espelho liberado para aceite do funcionário.'
            );
        }

        async function revogarAceite() {
            if (!await reportConfirm('Desfazer a liberação deste espelho? O funcionário não poderá aceitá-lo até uma nova liberação.')) return;
            await postFechamento(
                `/api/v1/relatorios/${fechamentoFuncionarioId}/${fechamentoMes}/${fechamentoAno}/fechamento/revogacao-aceite`,
                'Liberação do espelho desfeita.'
            );
        }

        async function transferirProximoMes() {
            if (!await reportConfirm(`Transferir o liquido deste mes para ${destinoMes}/${destinoAno}?`)) return;
            await postFechamento(
                `/api/v1/relatorios/${fechamentoFuncionarioId}/${fechamentoMes}/${fechamentoAno}/fechamento/transferencia`,
                `Saldo transferido para ${destinoMes}/${destinoAno}.`
            );
        }

        function baixarPDF() {
            window.print();
        }

        window.onload = function() {
            const params = new URLSearchParams(window.location.search);
            const action = params.get('action');
            const isMono = params.get('mono') === '1';
            const autoAceitar = __context_value_relatorio_unified__context1(11);

            if (isMono) {
                document.body.classList.add('mono');
            }

            if (action === 'print') {
                setTimeout(() => { window.print(); }, 500);
            }
            else if (action === 'pdf') {
                baixarPDF();
            }
            // Nao forca o aceite automatico: o funcionario confere o PDF primeiro.
            if (autoAceitar && document.getElementById('btn-aceitar-espelho')) {
                // Apenas destaca o botao; o aceite so roda se o usuario clicar.
                document.getElementById('btn-aceitar-espelho').style.boxShadow = '0 0 0 3px rgba(25,135,84,.45)';
            }
        };
