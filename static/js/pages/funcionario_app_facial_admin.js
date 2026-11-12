(() => {
    const state = {
        employees: [],
        authorized: new Map(),
        biometrics: new Map(),
        selectedId: null,
        photo: null,
        stream: null,
        busy: false,
    };

    const els = {
        select: document.getElementById('facial-funcionario'),
        status: document.getElementById('facial-status'),
        camera: document.getElementById('facial-camera'),
        video: document.getElementById('facial-video'),
        preview: document.getElementById('facial-preview'),
        placeholder: document.getElementById('facial-placeholder'),
        btnOpen: document.getElementById('btn-abrir-camera'),
        btnCapture: document.getElementById('btn-tirar-foto'),
        btnRetake: document.getElementById('btn-nova-foto'),
        file: document.getElementById('facial-arquivo'),
        confirmWrap: document.getElementById('facial-confirm-wrap'),
        confirm: document.getElementById('facial-confirm'),
        message: document.getElementById('facial-message'),
        btnSave: document.getElementById('btn-salvar-facial'),
    };

    const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';

    function escapeHtml(value) {
        return String(value ?? '').replace(/[&<>"']/g, (char) => ({
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            '"': '&quot;',
            "'": '&#39;',
        }[char]));
    }

    function normalizedStatus(value) {
        return String(value || '').trim().toLowerCase();
    }

    async function request(url, options = {}) {
        const headers = new Headers(options.headers || {});
        headers.set('Accept', 'application/json');
        if (options.body && !headers.has('Content-Type')) {
            headers.set('Content-Type', 'application/json');
        }
        if (options.method && options.method !== 'GET') {
            headers.set('X-CSRFToken', csrfToken);
        }
        const response = await fetch(url, {
            ...options,
            headers,
            credentials: 'same-origin',
        });
        const envelope = await response.json().catch(() => ({}));
        if (!response.ok) {
            const error = envelope.error && typeof envelope.error === 'object'
                ? envelope.error
                : {};
            throw new Error(
                error.message
                || envelope.message
                || envelope.error
                || `Erro ${response.status}`
            );
        }
        return envelope.meta?.api_version === 'v1'
            ? (envelope.data ?? {})
            : envelope;
    }

    function showMessage(message, type = 'info') {
        els.message.textContent = message || '';
        els.message.className = `fa-facial-message is-${type}`;
    }

    function currentEmployee() {
        return state.employees.find((item) => Number(item.id) === state.selectedId) || null;
    }

    function isAuthorized(funcionarioId) {
        return state.authorized.has(Number(funcionarioId));
    }

    function hasBiometric(funcionarioId) {
        return isAuthorized(funcionarioId) && state.biometrics.has(Number(funcionarioId));
    }

    function updateSelection() {
        const employee = currentEmployee();
        if (!employee) {
            state.selectedId = null;
            els.status.textContent = state.employees.length
                ? 'Selecione o funcionário para cadastrar ou recadastrar a facial.'
                : 'Nenhum funcionário ativo encontrado.';
            els.confirmWrap.hidden = true;
            els.confirm.checked = false;
            updateSaveState();
            return;
        }

        const authorized = isAuthorized(employee.id);
        const biometric = hasBiometric(employee.id);
        const parts = [
            employee.nome || 'Funcionário',
            employee.cargo || 'Sem cargo',
        ];
        if (!authorized) {
            parts.push('não autorizado; será autorizado ao salvar');
        } else if (biometric) {
            parts.push('facial ativa');
        } else {
            parts.push('autorizado, sem facial');
        }
        els.status.textContent = parts.join(' · ');

        els.confirmWrap.hidden = !biometric;
        els.confirm.checked = biometric ? els.confirm.checked : false;
        els.btnSave.innerHTML = biometric
            ? '<i class="bi bi-person-check me-1" aria-hidden="true"></i>Recadastrar facial'
            : '<i class="bi bi-person-check me-1" aria-hidden="true"></i>Salvar cadastro facial';
        updateSaveState();
    }

    function updateSaveState() {
        const employee = currentEmployee();
        const biometric = employee ? hasBiometric(employee.id) : false;
        const needsConfirm = biometric && !els.confirm.checked;
        els.btnSave.disabled = state.busy || !employee || !state.photo || needsConfirm;
    }

    function renderOptions(preferredId = null) {
        const selected = preferredId ?? state.selectedId;
        if (!state.employees.length) {
            els.select.innerHTML = '<option value="">Nenhum funcionário ativo</option>';
            els.select.disabled = true;
            updateSelection();
            return;
        }

        els.select.innerHTML = [
            '<option value="">Selecione o funcionário</option>',
            ...state.employees.map((employee) => {
                const labels = [employee.nome || 'Sem nome', employee.cargo || 'Sem cargo'];
                if (!isAuthorized(employee.id)) {
                    labels.push('não autorizado');
                } else if (hasBiometric(employee.id)) {
                    labels.push('facial ativa');
                } else {
                    labels.push('sem facial');
                }
                return `<option value="${Number(employee.id)}">${escapeHtml(labels.join(' — '))}</option>`;
            }),
        ].join('');
        els.select.disabled = state.busy;

        const selectedExists = state.employees.some((item) => Number(item.id) === Number(selected));
        els.select.value = selectedExists ? String(selected) : '';
        state.selectedId = selectedExists ? Number(selected) : null;
        updateSelection();
    }

    async function loadEmployees(preferredId = null) {
        const [employeesRaw, authorizedRaw, biometricsRaw] = await Promise.all([
            request('/api/v1/funcionarios?todos=0'),
            request('/api/v1/dispositivos/funcionarios'),
            request('/api/v1/dispositivos/biometrias'),
        ]);

        const employees = Array.isArray(employeesRaw)
            ? employeesRaw
            : (employeesRaw.funcionarios || []);
        state.employees = employees
            .filter((item) => normalizedStatus(item.status) === 'ativo')
            .sort((a, b) => String(a.nome || '').localeCompare(String(b.nome || ''), 'pt-BR'));

        const authorizedItems = authorizedRaw.funcionarios || [];
        state.authorized = new Map(
            authorizedItems
                .filter((item) => Number(item.autorizado_piloto || 0) === 1)
                .filter((item) => normalizedStatus(item.status) === 'ativo')
                .map((item) => [Number(item.funcionario_id_sistema), item])
        );

        const biometricItems = biometricsRaw.biometrias || [];
        state.biometrics = new Map(
            biometricItems
                .filter((item) => normalizedStatus(item.status) === 'ativo')
                .map((item) => [Number(item.funcionario_id_sistema), item])
        );

        renderOptions(preferredId);
    }

    function stopCamera() {
        if (state.stream) {
            state.stream.getTracks().forEach((track) => track.stop());
            state.stream = null;
        }
        els.video.srcObject = null;
        els.video.hidden = true;
    }

    function resetPhoto() {
        stopCamera();
        state.photo = null;
        els.preview.removeAttribute('src');
        els.preview.hidden = true;
        els.placeholder.hidden = false;
        els.btnOpen.hidden = false;
        els.btnCapture.hidden = true;
        els.btnRetake.hidden = true;
        els.file.value = '';
        updateSaveState();
    }

    async function openCamera() {
        if (state.busy) return;
        if (!window.isSecureContext) {
            showMessage('A câmera exige uma conexão HTTPS.', 'warning');
            return;
        }
        if (!navigator.mediaDevices?.getUserMedia) {
            showMessage('Este navegador não permite abrir a câmera. Use uma foto salva.', 'warning');
            return;
        }

        resetPhoto();
        try {
            state.stream = await navigator.mediaDevices.getUserMedia({
                video: {
                    facingMode: 'user',
                    width: { ideal: 1280 },
                    height: { ideal: 720 },
                },
                audio: false,
            });
            els.video.srcObject = state.stream;
            els.video.hidden = false;
            els.placeholder.hidden = true;
            els.preview.hidden = true;
            els.btnOpen.hidden = true;
            els.btnCapture.hidden = false;
            els.btnRetake.hidden = true;
            await els.video.play().catch(() => {});
            showMessage('Enquadre o rosto e toque em Tirar foto.', 'info');
        } catch (error) {
            stopCamera();
            els.btnOpen.hidden = false;
            els.btnCapture.hidden = true;
            els.btnRetake.hidden = true;
            els.placeholder.hidden = false;
            const denied = error?.name === 'NotAllowedError' || error?.name === 'SecurityError';
            showMessage(
                denied
                    ? 'Permissão da câmera negada. Libere a câmera no navegador ou use uma foto salva.'
                    : 'Não foi possível abrir a câmera. Use uma foto salva.',
                'warning'
            );
        }
    }

    function capturePhoto() {
        if (state.busy || !state.stream) return;
        if (!els.video.videoWidth || !els.video.videoHeight) {
            showMessage('A câmera ainda está iniciando. Aguarde e tente novamente.', 'warning');
            return;
        }

        const maxSide = 960;
        const scale = Math.min(1, maxSide / Math.max(els.video.videoWidth, els.video.videoHeight));
        const canvas = document.createElement('canvas');
        canvas.width = Math.max(1, Math.round(els.video.videoWidth * scale));
        canvas.height = Math.max(1, Math.round(els.video.videoHeight * scale));
        const context = canvas.getContext('2d');
        context.translate(canvas.width, 0);
        context.scale(-1, 1);
        context.drawImage(els.video, 0, 0, canvas.width, canvas.height);
        state.photo = canvas.toDataURL('image/jpeg', 0.86);

        stopCamera();
        els.preview.src = state.photo;
        els.preview.hidden = false;
        els.placeholder.hidden = true;
        els.btnOpen.hidden = true;
        els.btnCapture.hidden = true;
        els.btnRetake.hidden = false;
        els.file.value = '';
        showMessage('Foto capturada. Confira o enquadramento e salve o cadastro.', 'success');
        updateSaveState();
    }

    function fileToDataUrl(file) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result);
            reader.onerror = () => reject(new Error('Não foi possível ler a imagem.'));
            reader.readAsDataURL(file);
        });
    }

    function compressDataUrl(dataUrl, maxSide = 960, quality = 0.86) {
        return new Promise((resolve) => {
            const image = new Image();
            image.onload = () => {
                try {
                    const scale = Math.min(1, maxSide / Math.max(image.width, image.height || 1));
                    const canvas = document.createElement('canvas');
                    canvas.width = Math.max(1, Math.round(image.width * scale));
                    canvas.height = Math.max(1, Math.round(image.height * scale));
                    canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height);
                    resolve(canvas.toDataURL('image/jpeg', quality));
                } catch (_error) {
                    resolve(dataUrl);
                }
            };
            image.onerror = () => resolve(dataUrl);
            image.src = dataUrl;
        });
    }

    async function useSelectedFile() {
        const file = els.file.files?.[0];
        if (!file) return;
        if (state.busy) return;
        try {
            const dataUrl = await fileToDataUrl(file);
            state.photo = await compressDataUrl(dataUrl);
            stopCamera();
            els.preview.src = state.photo;
            els.preview.hidden = false;
            els.placeholder.hidden = true;
            els.btnOpen.hidden = false;
            els.btnCapture.hidden = true;
            els.btnRetake.hidden = false;
            showMessage('Foto selecionada. Confira o rosto e salve o cadastro.', 'success');
            updateSaveState();
        } catch (error) {
            showMessage(error.message, 'danger');
        }
    }

    function setBusy(busy) {
        state.busy = busy;
        els.select.disabled = busy || !state.employees.length;
        els.btnOpen.disabled = busy;
        els.btnCapture.disabled = busy;
        els.btnRetake.disabled = busy;
        els.file.disabled = busy;
        els.confirm.disabled = busy;
        updateSaveState();
    }

    async function saveFacial() {
        const employee = currentEmployee();
        if (!employee || !state.photo || state.busy) return;
        const biometric = hasBiometric(employee.id);
        if (biometric && !els.confirm.checked) {
            showMessage('Confirme a substituição da foto facial atual.', 'warning');
            return;
        }

        setBusy(true);
        let authorizedNow = false;
        try {
            if (!isAuthorized(employee.id)) {
                showMessage('Autorizando funcionário no Ponto Facial...', 'info');
                await request('/api/v1/dispositivos/funcionarios', {
                    method: 'POST',
                    body: JSON.stringify({ funcionario_id: employee.id }),
                });
                authorizedNow = true;
            }

            showMessage('Validando a foto e salvando o cadastro facial...', 'info');
            await request('/api/v1/dispositivos/biometrias', {
                method: 'POST',
                body: JSON.stringify({
                    funcionario_id: employee.id,
                    foto_data_url: state.photo,
                }),
            });

            els.confirm.checked = false;
            resetPhoto();
            try {
                await loadEmployees(employee.id);
            } catch (_error) {
                showMessage(`Facial de ${employee.nome} salva. Atualize a página para conferir a lista.`, 'success');
                return;
            }
            showMessage(`Cadastro facial de ${employee.nome} salvo com sucesso.`, 'success');
        } catch (error) {
            showMessage(
                authorizedNow
                    ? `Funcionário autorizado, mas a facial não foi salva: ${error.message}`
                    : `Não foi possível salvar a facial: ${error.message}`,
                'danger'
            );
        } finally {
            setBusy(false);
        }
    }

    els.select.addEventListener('change', () => {
        state.selectedId = Number(els.select.value) || null;
        resetPhoto();
        updateSelection();
        showMessage('', 'info');
    });
    els.btnOpen.addEventListener('click', openCamera);
    els.btnCapture.addEventListener('click', capturePhoto);
    els.btnRetake.addEventListener('click', openCamera);
    els.file.addEventListener('change', useSelectedFile);
    els.confirm.addEventListener('change', updateSaveState);
    els.btnSave.addEventListener('click', saveFacial);
    window.addEventListener('pagehide', stopCamera);

    loadEmployees()
        .then(() => {
            if (!state.selectedId && state.employees.length === 1) {
                state.selectedId = Number(state.employees[0].id);
                els.select.value = String(state.selectedId);
                updateSelection();
            }
        })
        .catch((error) => {
            showMessage(`Não foi possível carregar os funcionários: ${error.message}`, 'danger');
            els.status.textContent = 'Falha ao carregar os dados do Ponto Facial.';
        });
})();
