if (window.location.search) {
        sessionStorage.setItem('analytics:lastQuery', window.location.search);
    }

    function construirUrlAnalytics(basePath = window.location.pathname) {
        const periodo = document.getElementById('periodo').value;
        const [ano, mes] = periodo.split('-');
        const params = new URLSearchParams();

        if (mes) params.set('mes', parseInt(mes, 10));
        if (ano) params.set('ano', parseInt(ano, 10));

        const departamento = document.getElementById('filtro-departamento').value;
        const turno = document.getElementById('filtro-turno').value;
        const funcionarioId = document.getElementById('filtro-funcionario').value;

        if (departamento) params.set('departamento', departamento);
        if (turno) params.set('turno', turno);
        if (funcionarioId) params.set('funcionario_id', funcionarioId);

        return `${basePath}?${params.toString()}`;
    }

    function aplicarFiltrosAnalytics(basePath = window.location.pathname) {
        const destino = construirUrlAnalytics(basePath);
        sessionStorage.setItem('analytics:lastQuery', destino.includes('?') ? destino.slice(destino.indexOf('?')) : '');
        window.location.href = destino;
    }

    function limparFiltrosAnalytics(basePath = window.location.pathname) {
        const periodo = document.getElementById('periodo').value;
        const [ano, mes] = periodo.split('-');
        window.location.href = `${basePath}?mes=${parseInt(mes, 10)}&ano=${parseInt(ano, 10)}`;
    }

    document.querySelectorAll('a[href^="/analytics/"]').forEach(link => {
        if (link.dataset.preserveFilters === 'off') return;
        link.addEventListener('click', function(event) {
            const href = this.getAttribute('href') || '';
            if (!href.startsWith('/analytics/')) return;
            event.preventDefault();
            const destino = construirUrlAnalytics(href.split('?')[0]);
            const url = new URL(destino, window.location.origin);
            const original = new URL(href, window.location.origin);
            original.searchParams.forEach((value, key) => url.searchParams.set(key, value));
            window.location.href = `${url.pathname}?${url.searchParams.toString()}`;
        });
    });
