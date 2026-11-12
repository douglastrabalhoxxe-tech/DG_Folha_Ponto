document.getElementById('offline-time').textContent = new Date().toLocaleString('pt-BR');
document.getElementById('offline-retry').addEventListener('click', () => window.location.reload());
window.addEventListener('online', () => window.location.reload());
