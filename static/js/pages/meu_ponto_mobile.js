function setActiveTab(name) {
    document.querySelectorAll('.fa-section').forEach(section => {
        section.classList.toggle('active', section.id === `tab-${name}`);
    });
    document.querySelectorAll('.fa-tab').forEach(tab => {
        tab.classList.toggle('active', tab.dataset.tabTarget === name);
    });
}

document.querySelectorAll('[data-tab-target]').forEach(control => {
    control.addEventListener('click', () => setActiveTab(control.dataset.tabTarget));
});

function updateRegisterClock() {
    const target = document.getElementById('mp-register-clock');
    if (!target) return;
    target.textContent = new Date()
        .toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit', second: '2-digit'})
        .replaceAll(':', ' : ');
}

async function updateCoords() {
    const status = document.getElementById('coord-status');
    const map = document.getElementById('mp-map');
    if (!navigator.geolocation) {
        status.textContent = 'Este navegador não oferece geolocalização.';
        return;
    }
    status.textContent = 'Buscando coordenadas...';

    if (navigator.permissions && navigator.permissions.query) {
        try {
            const permission = await navigator.permissions.query({name: 'geolocation'});
            if (permission.state === 'denied') {
                status.textContent = 'Permissão de localização negada no navegador.';
                return;
            }
        } catch (ignore) {
            // permissions API não suportada
        }
    }

    navigator.geolocation.getCurrentPosition(
        position => {
            const lat = position.coords.latitude.toFixed(6);
            const lon = position.coords.longitude.toFixed(6);
            status.textContent = `Coordenadas atuais: ${lat}, ${lon}`;
            // As coordenadas so vao ao Google se a pessoa tocar no link.
            const link = document.createElement('a');
            link.href = `https://www.google.com/maps/search/?api=1&query=${lat},${lon}`;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.textContent = 'Ver no Google Maps';
            map.replaceChildren(link);
        },
        error => {
            const code = Number(error?.code || 0);
            if (code === 1) {
                status.textContent = 'Permissão de localização negada.';
            } else if (code === 3) {
                status.textContent = 'Tempo esgotado para obter GPS. Tente novamente.';
            } else {
                status.textContent = error.message || 'Não foi possível obter coordenadas. O navegador pode exigir HTTPS.';
            }
        },
        {enableHighAccuracy: true, timeout: 30000, maximumAge: 0}
    );
}

document.getElementById('btn-update-coords').addEventListener('click', updateCoords);
updateRegisterClock();
setInterval(updateRegisterClock, 1000);
