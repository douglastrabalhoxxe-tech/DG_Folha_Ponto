/**
 * Nucleo global do Folha Ponto.
 * - fetch com timeout, CSRF, retry GET e toasts de erro
 * - loadChartJs sob demanda
 * - auto data-label em tabelas mobile
 */
(function (window) {
    'use strict';

    const nativeFetch = window.fetch.bind(window);
    // JS-12: nao expor `window.__nativeFetch` — seria um fetch sem CSRF/timeout.
    let chartJsPromise = null;
    let lastErrorToastAt = 0;

    function escapeText(value) {
        // Mapa de caracteres (N-01): a variante textContent -> innerHTML nao
        // escapava aspas e era insegura dentro de atributos HTML.
        const map = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
        return String(value == null ? '' : value).replace(/[&<>"']/g, (char) => map[char]);
    }

    if (typeof window.showToast !== 'function') {
        window.showToast = function showToast(message, type, duration) {
            const kind = type || 'info';
            const icons = {
                success: 'bi-check-circle-fill',
                error: 'bi-exclamation-circle-fill',
                warning: 'bi-exclamation-triangle-fill',
                info: 'bi-info-circle-fill'
            };
            const toast = document.createElement('div');
            toast.className = `custom-toast toast-${kind}`;
            toast.setAttribute('role', kind === 'error' ? 'alert' : 'status');
            toast.setAttribute('aria-live', kind === 'error' ? 'assertive' : 'polite');
            toast.setAttribute('aria-atomic', 'true');
            toast.innerHTML = `
                <i class="bi ${icons[kind] || icons.info} toast-icon" aria-hidden="true"></i>
                <span>${escapeText(message)}</span>
                <button type="button" class="toast-close" aria-label="Fechar aviso">
                    <i class="bi bi-x-lg" aria-hidden="true"></i>
                </button>`;
            document.body.appendChild(toast);
            const arrange = function () {
                document.querySelectorAll('.custom-toast').forEach(function (item, index) {
                    item.style.top = `${20 + index * 70}px`;
                });
            };
            arrange();
            toast.querySelector('.toast-close').addEventListener('click', function () {
                toast.remove();
                arrange();
            });
            window.setTimeout(function () {
                toast.classList.add('hiding');
                window.setTimeout(function () {
                    toast.remove();
                    arrange();
                }, 200);
            }, Number(duration || 4000));
        };
    }

    if (typeof window.showConfirm !== 'function') {
        window.showConfirm = function showConfirm(message, title) {
            return new Promise(function (resolve) {
                const previousFocus = document.activeElement;
                const dialogId = `app-confirm-${Date.now()}`;
                const overlay = document.createElement('div');
                overlay.className = 'confirm-overlay';
                overlay.innerHTML = `
                    <div class="confirm-dialog" role="alertdialog" aria-modal="true"
                         aria-labelledby="${dialogId}-title" aria-describedby="${dialogId}-message">
                        <h5 id="${dialogId}-title">${escapeText(title || 'Confirmar')}</h5>
                        <p id="${dialogId}-message">${escapeText(message)}</p>
                        <div class="confirm-actions">
                            <button type="button" class="btn btn-outline-secondary" data-confirm="cancel">Cancelar</button>
                            <button type="button" class="btn btn-primary" data-confirm="ok">Confirmar</button>
                        </div>
                    </div>`;
                document.body.appendChild(overlay);
                const buttons = [...overlay.querySelectorAll('button')];
                const close = function (result) {
                    document.removeEventListener('keydown', onKeydown);
                    overlay.remove();
                    // JS-02: o elemento de origem pode ter saido do DOM enquanto o
                    // overlay estava aberto; nesse caso nao ha foco a devolver.
                    if (previousFocus && document.contains(previousFocus) && previousFocus.focus) {
                        previousFocus.focus();
                    }
                    resolve(result);
                };
                const onKeydown = function (event) {
                    if (event.key === 'Escape') close(false);
                    if (event.key === 'Tab') {
                        const current = buttons.indexOf(document.activeElement);
                        if (event.shiftKey && current <= 0) {
                            event.preventDefault();
                            buttons[buttons.length - 1].focus();
                        } else if (!event.shiftKey && current === buttons.length - 1) {
                            event.preventDefault();
                            buttons[0].focus();
                        }
                    }
                };
                overlay.querySelector('[data-confirm="cancel"]').addEventListener('click', function () { close(false); });
                overlay.querySelector('[data-confirm="ok"]').addEventListener('click', function () { close(true); });
                overlay.addEventListener('click', function (event) {
                    if (event.target === overlay) close(false);
                });
                document.addEventListener('keydown', onKeydown);
                buttons[buttons.length - 1].focus();
            });
        };
    }

    if (typeof window.showPrompt !== 'function') {
        window.showPrompt = function showPrompt(message, defaultValue, title) {
            return new Promise(function (resolve) {
                const previousFocus = document.activeElement;
                const dialogId = `app-prompt-${Date.now()}`;
                const overlay = document.createElement('div');
                overlay.className = 'confirm-overlay';
                overlay.innerHTML = `
                    <div class="confirm-dialog" role="dialog" aria-modal="true"
                         aria-labelledby="${dialogId}-title" aria-describedby="${dialogId}-message">
                        <h5 id="${dialogId}-title">${escapeText(title || 'Informar')}</h5>
                        <p id="${dialogId}-message">${escapeText(message)}</p>
                        <label class="visually-hidden" for="${dialogId}-input">${escapeText(message)}</label>
                        <textarea id="${dialogId}-input" class="form-control mb-3" rows="3"></textarea>
                        <div class="confirm-actions">
                            <button type="button" class="btn btn-outline-secondary" data-prompt="cancel">Cancelar</button>
                            <button type="button" class="btn btn-primary" data-prompt="ok">Continuar</button>
                        </div>
                    </div>`;
                document.body.appendChild(overlay);
                const input = overlay.querySelector('textarea');
                const focusables = [input, ...overlay.querySelectorAll('button')];
                input.value = String(defaultValue == null ? '' : defaultValue);
                const close = function (value) {
                    document.removeEventListener('keydown', onKeydown);
                    overlay.remove();
                    // JS-02: o elemento de origem pode ter saido do DOM enquanto o
                    // overlay estava aberto; nesse caso nao ha foco a devolver.
                    if (previousFocus && document.contains(previousFocus) && previousFocus.focus) {
                        previousFocus.focus();
                    }
                    resolve(value);
                };
                const onKeydown = function (event) {
                    if (event.key === 'Escape') close(null);
                    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
                        event.preventDefault();
                        close(input.value);
                    }
                    if (event.key === 'Tab') {
                        const current = focusables.indexOf(document.activeElement);
                        if (event.shiftKey && current <= 0) {
                            event.preventDefault();
                            focusables[focusables.length - 1].focus();
                        } else if (!event.shiftKey && current === focusables.length - 1) {
                            event.preventDefault();
                            focusables[0].focus();
                        }
                    }
                };
                overlay.querySelector('[data-prompt="cancel"]').addEventListener('click', function () { close(null); });
                overlay.querySelector('[data-prompt="ok"]').addEventListener('click', function () { close(input.value); });
                overlay.addEventListener('click', function (event) {
                    if (event.target === overlay) close(null);
                });
                document.addEventListener('keydown', onKeydown);
                input.focus();
                input.select();
            });
        };
    }

    function canToast() {
        return typeof window.showToast === 'function';
    }

    function toastOnce(message, type, duration) {
        if (!canToast()) return;
        const now = Date.now();
        // evita rajada de toasts em multiplos fetches falhando juntos
        if (now - lastErrorToastAt < 1200 && type === 'error') return;
        lastErrorToastAt = now;
        window.showToast(message, type, duration);
    }

    function methodOf(resource, init) {
        if (init && init.method) return String(init.method).toUpperCase();
        if (resource && typeof resource === 'object' && resource.method) {
            return String(resource.method).toUpperCase();
        }
        return 'GET';
    }

    function buildInit(resource, init) {
        const opts = Object.assign({}, init || {});
        const headers = new Headers(
            opts.headers || (resource && resource.headers) || undefined
        );
        const method = methodOf(resource, opts);
        if (
            window.csrfToken &&
            method !== 'GET' &&
            method !== 'HEAD' &&
            !headers.has('X-CSRFToken')
        ) {
            headers.set('X-CSRFToken', window.csrfToken);
        }
        opts.headers = headers;
        return { opts, method };
    }

    /**
     * Fetch robusto. Mantém semântica do fetch nativo (lança em falha de rede).
     * Opções extras: timeoutMs, retries, silent
     */
    async function robustFetch(resource, init) {
        const { opts, method } = buildInit(resource, init);
        const callerSignal = opts.signal;
        const timeoutMs = Number(
            opts.timeoutMs != null ? opts.timeoutMs : 20000
        );
        const silent = Boolean(opts.silent);
        const retries =
            method === 'GET' || method === 'HEAD'
                ? Number(opts.retries != null ? opts.retries : 1)
                : Number(opts.retries || 0);
        delete opts.timeoutMs;
        delete opts.silent;
        delete opts.retries;
        delete opts.signal;

        if (!navigator.onLine && !silent) {
            toastOnce(
                'Sem conexão. Tente novamente quando a rede voltar.',
                'warning',
                3500
            );
        }

        let lastError = null;
        let lastAttemptTimedOut = false;
        for (let attempt = 0; attempt <= retries; attempt++) {
            const controller =
                typeof AbortController !== 'undefined'
                    ? new AbortController()
                    : null;
            let attemptTimedOut = false;
            const abortFromCaller = function () {
                if (!controller || controller.signal.aborted) return;
                const reason = callerSignal && callerSignal.reason
                    ? callerSignal.reason
                    : new DOMException('Requisição cancelada.', 'AbortError');
                controller.abort(reason);
            };
            if (callerSignal && controller) {
                if (callerSignal.aborted) {
                    abortFromCaller();
                } else {
                    callerSignal.addEventListener('abort', abortFromCaller, {once: true});
                }
            }
            const timer = controller
                ? setTimeout(function () {
                      attemptTimedOut = true;
                      controller.abort(
                          new DOMException(
                              'A requisição excedeu o tempo limite.',
                              'TimeoutError'
                          )
                      );
                  }, timeoutMs)
                : null;
            try {
                const response = await nativeFetch(resource, Object.assign({}, opts, {
                    signal: controller ? controller.signal : callerSignal,
                }));

                if (!silent) {
                    if (response.status === 401) {
                        toastOnce(
                            'Sessão expirada. Faça login novamente.',
                            'warning',
                            6000
                        );
                    } else if (response.status === 403) {
                        toastOnce('Acesso negado para esta ação.', 'error');
                    } else if (response.status >= 500) {
                        toastOnce(
                            'Erro interno no servidor. Tente novamente.',
                            'error'
                        );
                    }
                }
                return response;
            } catch (err) {
                lastError = err;
                lastAttemptTimedOut = attemptTimedOut;
                const cancelledByCaller = Boolean(
                    callerSignal && callerSignal.aborted && !attemptTimedOut
                );
                if (attempt < retries && !cancelledByCaller) {
                    await new Promise(function (resolve) {
                        setTimeout(resolve, 400 * (attempt + 1));
                    });
                    continue;
                }
            } finally {
                if (timer !== null) clearTimeout(timer);
                if (callerSignal && controller) {
                    callerSignal.removeEventListener('abort', abortFromCaller);
                }
            }
        }

        if (!silent) {
            const aborted =
                lastAttemptTimedOut ||
                (lastError &&
                    (lastError.name === 'TimeoutError' ||
                        lastError.name === 'AbortError' ||
                        /abort/i.test(String(lastError))));
            toastOnce(
                aborted
                    ? 'A requisição demorou demais. Tente novamente.'
                    : 'Falha de rede. Verifique a conexão.',
                'error'
            );
        }
        throw lastError || new Error('Falha de rede');
    }

    // Patch global: todas as telas passam a usar fetch robusto.
    window.fetch = robustFetch;

    /**
     * Variante que devolve null em falha (útil em dashboards).
     */
    window.appFetch = async function appFetch(resource, init) {
        try {
            return await robustFetch(resource, init);
        } catch (_err) {
            return null;
        }
    };

    /**
     * Le JSON e normaliza mensagens de erro dos contratos legados e v1.
     */
    window.appReadJson = async function appReadJson(response) {
        if (!response) throw new Error('Sem resposta do servidor.');
        const payload = await response.json().catch(function () {
            return {};
        });
        if (!response.ok) {
            const error = payload && payload.error;
            const message =
                (error && typeof error === 'object' && error.message) ||
                (typeof error === 'string' && error) ||
                payload.message ||
                `Erro ${response.status}`;
            const exception = new Error(message);
            exception.code =
                (error && typeof error === 'object' && error.code) ||
                payload.code ||
                '';
            exception.status = response.status;
            exception.payload = payload;
            throw exception;
        }
        return payload;
    };

    window.loadChartJs = function loadChartJs() {
        if (window.Chart) return Promise.resolve(window.Chart);
        if (chartJsPromise) return chartJsPromise;
        const src = window.__CHART_JS_URL || '/static/vendor/chartjs/chart.umd.min.js';
        chartJsPromise = new Promise(function (resolve) {
            const script = document.createElement('script');
            script.src = src;
            script.async = true;
            script.onload = function () {
                resolve(window.Chart || null);
            };
            script.onerror = function () {
                chartJsPromise = null;
                resolve(null);
            };
            document.head.appendChild(script);
        });
        return chartJsPromise;
    };

    function isComplexRow(tr) {
        return Array.prototype.some.call(tr.children, function (cell) {
            const cs = Number(cell.getAttribute('colspan') || 1);
            const rs = Number(cell.getAttribute('rowspan') || 1);
            return cs > 1 || rs > 1;
        });
    }

    /**
     * Preenche data-label a partir do thead para cards mobile.
     */
    window.enhanceAppCardsTables = function enhanceAppCardsTables(root) {
        const scope = root || document;
        const tables = scope.querySelectorAll(
            'table.app-cards-table, .main-body .table-responsive > table:not(.no-mobile-cards):not(.funcionarios-table):not(.pt)'
        );
        tables.forEach(function (table) {
            if (!table.classList.contains('app-cards-table')) {
                table.classList.add('app-cards-table');
            }
            const headers = Array.prototype.map.call(
                table.querySelectorAll('thead th'),
                function (th) {
                    return (th.textContent || '').replace(/\s+/g, ' ').trim();
                }
            );
            if (!headers.length) return;

            table.querySelectorAll('tbody tr').forEach(function (tr) {
                if (isComplexRow(tr)) return;
                Array.prototype.forEach.call(tr.children, function (td, index) {
                    if (!td.hasAttribute('data-label') && headers[index]) {
                        td.setAttribute('data-label', headers[index]);
                    }
                    if (index === 0) {
                        td.classList.add('app-card-title');
                    }
                    const text = (headers[index] || '').toLowerCase();
                    if (
                        /a[cç][aã]o|a[cç][oõ]es|edit|del|imp|detalhe/.test(text) ||
                        td.querySelector('button, a.btn, .btn')
                    ) {
                        td.classList.add('app-card-actions');
                    }
                });
            });
        });
    };

    window.applyDataProgress = function applyDataProgress(root) {
        const scope = root || document;
        scope.querySelectorAll('[data-progress]').forEach(function (element) {
            const raw = Number(element.dataset.progress);
            const value = Number.isFinite(raw) ? Math.min(100, Math.max(0, raw)) : 0;
            element.style.width = `${value}%`;
            if (!element.hasAttribute('aria-valuenow')) {
                element.setAttribute('aria-valuenow', String(value));
            }
        });
    };

    /**
     * Complementa a semantica de controles dinamicos e legados sem substituir
     * rotulos explicitos definidos no template.
     */
    window.enhanceAppAccessibility = function enhanceAppAccessibility(root) {
        const scope = root || document;
        scope.querySelectorAll('button[title], a[title]').forEach(function (control) {
            if (!control.hasAttribute('aria-label')) {
                const visibleText = (control.textContent || '').replace(/\s+/g, ' ').trim();
                if (!visibleText) control.setAttribute('aria-label', control.title);
            }
        });
        scope.querySelectorAll('.modal[role="dialog"], [role="dialog"]').forEach(function (dialog) {
            if (!dialog.hasAttribute('aria-modal')) dialog.setAttribute('aria-modal', 'true');
        });
        scope.querySelectorAll('label:not([for])').forEach(function (label, index) {
            let control = label.querySelector('input, select, textarea');
            if (!control) {
                const group = label.closest(
                    '.form-group, .mb-2, .mb-3, .col, [class*="col-"]'
                );
                const candidates = group
                    ? group.querySelectorAll('input:not([type="hidden"]), select, textarea')
                    : [];
                if (candidates.length === 1) control = candidates[0];
            }
            if (!control) return;
            if (!control.id) control.id = `app-field-${index}`;
            label.setAttribute('for', control.id);
        });
        scope.querySelectorAll('canvas:not(.hidden-canvas)').forEach(function (canvas) {
            if (!canvas.hasAttribute('role')) canvas.setAttribute('role', 'img');
            if (!canvas.hasAttribute('aria-label')) {
                const container = canvas.closest('.card, section, article, .analytics-card');
                const heading = container && container.querySelector(
                    'h1, h2, h3, h4, h5, h6, .card-title, .analytics-title'
                );
                const title = heading
                    ? (heading.textContent || '').replace(/\s+/g, ' ').trim()
                    : 'Indicador analítico';
                canvas.setAttribute(
                    'aria-label',
                    `Gráfico: ${title}. Os valores detalhados permanecem disponíveis nos indicadores da mesma seção.`
                );
            }
        });
    };

    function bootTableEnhancer() {
        window.enhanceAppCardsTables(document);
        window.applyDataProgress(document);
        window.enhanceAppAccessibility(document);
        if (typeof MutationObserver === 'undefined') return;
        const observer = new MutationObserver(function (mutations) {
            for (let i = 0; i < mutations.length; i++) {
                const m = mutations[i];
                if (m.addedNodes && m.addedNodes.length) {
                    window.enhanceAppCardsTables(document);
                    window.applyDataProgress(document);
                    window.enhanceAppAccessibility(document);
                    break;
                }
            }
        });
        const target = document.querySelector('.main-body') || document.body;
        if (target) {
            observer.observe(target, { childList: true, subtree: true });
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', bootTableEnhancer);
    } else {
        bootTableEnhancer();
    }
})(window);
