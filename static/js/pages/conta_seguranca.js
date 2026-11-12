document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('password-form').addEventListener('submit', async event => {
        event.preventDefault();
        const current = document.getElementById('current-password').value;
        const next = document.getElementById('new-password').value;
        const confirm = document.getElementById('confirm-password').value;
        if (next !== confirm) {
            showToast('A confirmação não corresponde à nova senha.', 'warning');
            return;
        }
        const button = document.getElementById('password-submit');
        button.disabled = true;
        try {
            const response = await fetch('/api/v1/conta/senha', {
                method: 'PUT',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': window.csrfToken},
                body: JSON.stringify({senha_atual: current, nova_senha: next}),
            });
            await appReadJson(response);
            showToast('Senha alterada. Os outros aparelhos foram desconectados.', 'success');
            window.setTimeout(() => { window.location.href = '/'; }, 700);
        } catch (error) {
            showToast(error.message || 'Não foi possível alterar a senha.', 'error');
        } finally {
            button.disabled = false;
        }
    });
});
