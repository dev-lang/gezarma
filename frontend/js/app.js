/**
 * app.js — Application entry point.
 * bindEvents() is called every time a new partial is injected into the DOM.
 * All handlers use optional chaining (?.) so missing elements are safe.
 * Los eventos de Administración y del detalle del ticket están en app-admin.js y app-detalle.js.
 */
const app = {
    currentPage: 0,
    pageSize: 50,
    _eventsController: null,   // AbortController — cancels ALL listeners on re-bind

    init() {
        auth.checkAuth();
    },

    // Called after every partial load.
    // AbortController ensures old listeners are removed before adding new ones,
    // preventing the N-submissions-per-click bug when modals persist in <body>.
    bindEvents() {
        if (this._eventsController) this._eventsController.abort();
        this._eventsController = new AbortController();
        const sig = { signal: this._eventsController.signal };
        window.Barra?.pintarMarca();      // nombre y logo del taller en la pantalla nueva (ingreso)
        window.Sesion?.explicar();
        window.Sesion?.revisar();

        // Selectores de idioma (barra superior, login y registro)
        document.querySelectorAll('[data-idioma-selector]:empty').forEach(el =>
            el.appendChild(I18N.selector(el.dataset.idiomaSelector || '')));

        const on = (id, event, handler) => {
            document.getElementById(id)?.addEventListener(event, handler, sig);
        };
        const onAll = (selector, event, handler) => {
            document.querySelectorAll(selector).forEach(el => el.addEventListener(event, handler, sig));
        };
        // ── Auth ──────────────────────────────────────────────────────────
        on('to-register', 'click', e => { e.preventDefault(); ui.showSection('register'); });
        on('to-login', 'click', e => { e.preventDefault(); ui.showSection('login'); });
        on('logout-btn', 'click', () => auth.logout({ aMano: true }));
        on('dark-toggle',  'click', () => ui.toggleDark());
        on('back-to-list', 'click', () => Nav.volver());
        on('back-to-dashboard-from-tickets', 'click', () => ui.initDashboard());
        on('tickets-btn', 'click', () => ui.abrirTickets());

        // ── Change password (forced after admin reset) ─────────────────────
        on('cp-submit-btn', 'click', async () => {
            const currentPw = document.getElementById('cp-current-password')?.value || '';
            const newPw     = document.getElementById('cp-new-password')?.value || '';
            const confirmPw = document.getElementById('cp-confirm-password')?.value || '';
            const errEl     = document.getElementById('cp-error');
            const btn       = document.getElementById('cp-submit-btn');

            const showErr = msg => {
                if (errEl) { errEl.textContent = msg; errEl.classList.remove('hidden'); }
                else toast.warning(msg);
            };
            if (errEl) errEl.classList.add('hidden');

            if (!currentPw)              { showErr('Ingresá tu contraseña actual.'); return; }
            if (newPw.length < 6)        { showErr('La contraseña debe tener al menos 6 caracteres.'); return; }
            if (newPw !== confirmPw)      { showErr('Las contraseñas no coinciden.'); return; }

            try {
                if (btn) { btn.disabled = true; btn.textContent = 'Guardando...'; }
                const res = await api.changePassword(currentPw, newPw);
                // Al cambiar la clave el servidor invalida los tokens anteriores y manda uno nuevo
                if (res?.access_token) localStorage.setItem('token', res.access_token);
                // Update local session so must_change_password is cleared
                const user = auth.getUser();
                if (user) {
                    user.must_change_password = false;
                    localStorage.setItem('user_info', JSON.stringify(user));
                }
                toast.success('Contraseña actualizada correctamente.');
                ui.initDashboard();
                if (window.Notif) window.Notif.init();
            } catch(err) {
                showErr(err.message || 'Error al cambiar la contraseña.');
            } finally {
                if (btn) { btn.disabled = false; btn.textContent = 'Establecer nueva contraseña'; }
            }
        });

        // Allow Enter key on confirm field to submit
        document.getElementById('cp-confirm-password')?.addEventListener('keydown', e => {
            if (e.key === 'Enter') document.getElementById('cp-submit-btn')?.click();
        }, sig);

        // ── Login ─────────────────────────────────────────────────────────
        on('login-form', 'submit', async e => {
            e.preventDefault();
            const userEl = document.getElementById('login-username');
            const passEl = document.getElementById('login-password');
            const errBanner = document.getElementById('login-error');
            const errMsg    = document.getElementById('login-error-msg');
            const userErr   = document.getElementById('login-username-err');
            const passErr   = document.getElementById('login-password-err');

            // Reset errors
            [userErr, passErr, errBanner].forEach(el => el?.classList.add('hidden'));

            let valid = true;
            if (!userEl?.value.trim()) { userErr?.classList.remove('hidden'); valid = false; }
            if (!passEl?.value)        { passErr?.classList.remove('hidden'); valid = false; }
            if (!valid) return;

            ui.setLoading('login-form-btn', true);
            try {
                const res = await api.login(userEl.value.trim(), passEl.value);
                auth.setSession(res);
                if (I18N.deLaCuenta(res.idioma)) return;   // la cuenta tiene otro idioma: recarga en ese
                if (res.must_change_password) {
                    ui.showSection('change-password');
                } else {
                    ui.initDashboard();
                    // Start notification polling
                    if (window.Notif) { window.Notif.init(); }
                }
            } catch (err) {
                if (errBanner && errMsg) {
                    errMsg.textContent = err.message;
                    errBanner.classList.remove('hidden');
                    userEl?.classList.add('border-red-400');
                    passEl?.classList.add('border-red-400');
                }
            } finally {
                ui.setLoading('login-form-btn', false);
            }
        });

        // Clear red borders on input
        on('login-username', 'input', () => {
            document.getElementById('login-username')?.classList.remove('border-red-400');
            document.getElementById('login-error')?.classList.add('hidden');
            document.getElementById('login-username-err')?.classList.add('hidden');
        });
        on('login-password', 'input', () => {
            document.getElementById('login-password')?.classList.remove('border-red-400');
            document.getElementById('login-error')?.classList.add('hidden');
            document.getElementById('login-password-err')?.classList.add('hidden');
        });

        // Password show/hide toggle
        on('toggle-password', 'click', () => {
            const input = document.getElementById('login-password');
            if (!input) return;
            input.type = input.type === 'password' ? 'text' : 'password';
            const icon = document.getElementById('eye-icon');
            if (icon) icon.style.opacity = input.type === 'text' ? '0.5' : '1';
        });

        // ── Register ──────────────────────────────────────────────────────
        on('register-form', 'submit', async e => {
            e.preventDefault();
            const nombre   = document.getElementById('reg-nombre').value.trim();
            const username = document.getElementById('reg-username').value.trim();
            const email    = document.getElementById('reg-email').value.trim();
            const password = document.getElementById('reg-password').value;

            if (!nombre || !username || !email || !password) {
                toast.warning('Todos los campos son obligatorios.');
                return;
            }
            if (password.length < 6) {
                toast.warning('La contraseña debe tener al menos 6 caracteres.');
                return;
            }
            if (!/^[a-zA-Z0-9._@+\-]+$/.test(username)) {
                toast.warning('El nombre de usuario solo puede contener letras, números y . _ @ + -');
                return;
            }

            const data = {
                nombre,
                username,
                email,
                tipo_cliente: document.getElementById('reg-tipo').value,
                password,
                idioma: I18N.codigo,
            };
            try {
                await api.register(data);
                toast.success('Registro exitoso. Ya podés iniciar sesión.');
                ui.showSection('login');
            } catch (err) {
                toast.error(err.message);
            }
        });

        // ── Dashboard: admin navigation ───────────────────────────────────
        on('favorites-nav-btn',   'click', () => ui.initFavorites());

        // ── Administración: usuarios, productos, repuestos… (js/app-admin.js) ──
        this._bindAdmin({ on, onAll, sig });

        // ── "Limpiar filtros" desde un estado vacío ──────────────────────────
        document.addEventListener('vacio:limpiar', e => {
            const en = id => e.target.closest(`#${id}`);
            const vaciar = ids => ids.forEach(id => { const c = document.getElementById(id); if (c) c.value = ''; });
            if (en('ticket-list-body')) {
                if (typeof Filtros !== 'undefined' && ui._esTaller()) Filtros.limpiar(true);
                else ui.loadTickets({ status: '' });
            }
            if (en('admin-product-list-body')) { vaciar(['admin-product-search', 'admin-product-filter-cat']); ui.adminRenderProducts(); }
            if (en('admin-user-list-body'))    { vaciar(['admin-user-filter-rol', 'admin-user-filter-activo']); ui.adminRenderUsers(); }
        }, sig);

        // ── Filters ───────────────────────────────────────────────────────

        // ── Ticket modal ──────────────────────────────────────────────────
        on('mostrador-btn', 'click', () => Recepcion.abrirMostrador());
        on('horas-btn', 'click', () => Horas.abrir());
        on('externos-btn', 'click', () => Envios.abrir());
        on('create-ticket-btn', 'click', () => {
            ui.loadProductsSelect();
            // La prioridad la decide el taller: para el cliente se calcula sola. Lo que carga el taller queda sin cliente
            const esCliente = (auth.getUser()?.role || '') === 'cliente';
            document.getElementById('tk-prioridad-wrap')?.classList.toggle('hidden', esCliente);
            document.getElementById('tk-sin-cliente')?.classList.toggle('hidden', esCliente);
            Object.keys(tkReglas).forEach(id => tkMarcar(id, ''));
            tkSerieConsultada = '';
            tkConsultarSerie();   // por si quedó cargada de antes
            document.getElementById('ticket-modal')?.classList.remove('hidden');
        });
        on('close-modal',    'click', () => app.confirmModalClose('ticket-modal'));
        on('cancel-ticket',  'click', () => app.confirmModalClose('ticket-modal'));
        on('tk-a-mostrador', 'click', async () => {
            await app.confirmModalClose('ticket-modal');
            if (document.getElementById('ticket-modal').classList.contains('hidden')) Recepcion.abrirMostrador();
        });
        app._modalDirty = false;
        app.trackModalDirty('ticket-form');
        document.getElementById('ticket-modal')?.addEventListener('click', e => {
            if (e.target.id === 'ticket-modal') app.confirmModalClose('ticket-modal');
        }, sig);
        document.getElementById('product-form-modal')?.addEventListener('click', e => {
            if (e.target.id === 'product-form-modal') e.target.classList.add('hidden');
        }, sig);
        document.getElementById('parts-form-modal')?.addEventListener('click', e => {
            if (e.target.id === 'parts-form-modal') e.target.classList.add('hidden');
        }, sig);
        document.getElementById('user-edit-modal')?.addEventListener('click', e => {
            if (e.target.id === 'user-edit-modal') e.target.classList.add('hidden');
        }, sig);

        // Mismas reglas que el ingreso en mostrador (recepcion.js): cada problema se marca en su campo
        const tk = id => document.getElementById(id);
        const TK_SERIE = /^[A-Za-z0-9][A-Za-z0-9 ._/\-#]{1,48}[A-Za-z0-9]$/;
        const tkSerie = () => tk('tk-serie').value.trim().replace(/\s+/g, ' ').toUpperCase();
        const tkHoy = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
        const tkReglas = {
            'tk-producto-id': () => tk('tk-producto-id').value ? '' : 'Elegí el producto.',
            'tk-serie': () => {
                const v = tkSerie();
                if (!v) return 'Falta el N° de serie.';
                if (v.length < 3) return 'El N° de serie es muy corto (mínimo 3 caracteres).';
                if (v.length > 50) return 'El N° de serie es muy largo (máximo 50 caracteres).';
                if (!TK_SERIE.test(v)) return 'Usá letras, números, espacios, puntos, guiones o barras (sin símbolos al principio o al final).';
                return '';
            },
            'tk-compra': () => {
                const v = tk('tk-compra').value;
                if (!v) return 'Falta la fecha de compra.';
                if (v > tkHoy()) return 'La fecha de compra no puede ser futura.';
                if (v < '1990-01-01') return 'La fecha de compra es demasiado vieja: revisala.';
                return '';
            },
            'tk-descripcion': () => {
                const v = tk('tk-descripcion').value.trim();
                if (!v) return 'Falta la descripción del problema.';
                if (v.length < 5) return 'Describí la falla con un poco más de detalle.';
                return '';
            },
        };
        const tkMarcar = (id, mensaje) => {
            const el = tk(id), p = tk(`${id}-error`);
            if (!el) return;
            ['border-red-500', 'ring-1', 'ring-red-500'].forEach(c => el.classList.toggle(c, !!mensaje));
            if (mensaje) el.setAttribute('aria-invalid', 'true'); else el.removeAttribute('aria-invalid');
            if (p) { p.textContent = mensaje ? I18N.t(mensaje) : ''; p.classList.toggle('hidden', !mensaje); }
        };
        // Lo que rechazó el servidor sigue marcado hasta que se cambie ese valor
        const tkRechazado = {};
        const tkRevisar = id => {
            let m = tkReglas[id]();
            const s = tkRechazado[id];
            if (!m && s) { if (tk(id).value === s.valor) m = s.mensaje; else delete tkRechazado[id]; }
            tkMarcar(id, m);
            return m;
        };
        const tkEnfocar = id => { tk(id)?.scrollIntoView({ block: 'center' }); tk(id)?.focus({ preventScroll: true }); };

        // Aviso (no frena el alta): el equipo ya tiene un ticket abierto. Solo para el taller.
        let tkSerieConsultada = '';
        const tkConsultarSerie = async () => {
            const aviso = tk('tk-serie-aviso');
            if (!aviso || (auth.getUser()?.role || 'cliente') === 'cliente') return;
            const v = tkSerie();
            if (v === tkSerieConsultada) return;
            tkSerieConsultada = v;
            aviso.classList.add('hidden');
            if (tkReglas['tk-serie']()) return;
            try {
                const lista = await api.request(`mostrador/serie?numero=${encodeURIComponent(v)}`);
                const t = lista.find(x => x.abierto);
                if (!t || v !== tkSerie()) return;
                aviso.textContent = I18N.t('Este equipo ya tiene un ticket abierto: {0} ({1}, de {2}).', t.numero_rma, I18N.t(t.estado), t.cliente || '—');
                aviso.classList.remove('hidden');
            } catch { /* el aviso es una ayuda: si falla, se sigue igual */ }
        };

        if (tk('ticket-form')) tk('ticket-form').noValidate = true;   // los errores se muestran en cada campo, no con el globo del navegador
        if (tk('tk-compra')) { tk('tk-compra').min = '1990-01-01'; tk('tk-compra').max = tkHoy(); }
        Object.keys(tkReglas).forEach(id => {
            // Un instante después de salir: si el error aparece antes, empuja el botón y el click se pierde.
            // Vacío no se marca hasta intentar crear.
            on(id, 'blur', () => setTimeout(() => { if (tk(id)?.value.trim() && !tk('ticket-modal')?.classList.contains('hidden')) tkRevisar(id); }, 200));
            on(id, 'input',  () => { if (tk(id).getAttribute('aria-invalid')) tkRevisar(id); });
            on(id, 'change', () => { if (tk(id).getAttribute('aria-invalid')) tkRevisar(id); });
        });
        on('tk-serie', 'input', () => { if (tkSerie() !== tkSerieConsultada) { tkSerieConsultada = ''; tk('tk-serie-aviso')?.classList.add('hidden'); } });
        on('tk-serie', 'blur', () => { tk('tk-serie').value = tkSerie(); tkConsultarSerie(); });

        on('ticket-form', 'submit', async e => {
            e.preventDefault();
            const errores = Object.keys(tkReglas).filter(id => tkRevisar(id));
            if (errores.length) { tkEnfocar(errores[0]); return; }
            const productSelect = tk('tk-producto-id');
            tk('tk-serie').value = tkSerie();
            const data = {
                producto_id: parseInt(productSelect.value),
                producto:    productSelect.options[productSelect.selectedIndex].text,
                numero_serie:tkSerie(),
                fecha_compra:tk('tk-compra').value + 'T00:00:00',
                prioridad:   tk('tk-prioridad').value,
                descripcion: tk('tk-descripcion').value.trim(),
            };
            ui.setLoading('ticket-form-btn', true);
            try {
                const creado = await api.createTicket(data);
                tk('ticket-modal')?.classList.add('hidden');
                app._avisarTicketCreado(creado);
                app._modalDirty = false;
                ui.refrescar();
                e.target.reset();
                tkSerieConsultada = '';
                tk('tk-serie-aviso')?.classList.add('hidden');
            } catch (err) {
                // `detail`: un texto, o la lista de FastAPI (422) con el nombre del campo en `loc`
                const donde = Array.isArray(err.detail) ? err.detail.map(d => d.loc?.at(-1)).join(' ') : String(err.detail || '');
                const campo = [[/serie/i, 'tk-serie'], [/fecha.de.compra|fecha_compra/i, 'tk-compra'],
                               [/descripci[oó]n|falla/i, 'tk-descripcion'], [/producto/i, 'tk-producto-id']].find(([rx]) => rx.test(donde))?.[1];
                if (campo) {
                    tkRechazado[campo] = { valor: tk(campo).value, mensaje: err.message };
                    tkRevisar(campo);
                    tkEnfocar(campo);
                } else toast.error(err.message);
            } finally {
                ui.setLoading('ticket-form-btn', false);
            }
        });

        // ── Detalle del ticket (js/app-detalle.js) ────────────────────────
        this._bindDetalle({ on, onAll, sig });

        // La búsqueda global de la barra superior se conecta una sola vez
        // (frontend/js/busqueda.js): el campo no se recrea al navegar.
        Busqueda.iniciar();
        Barra.iniciar();
        Atajos.iniciar();

        // ── Search page ────────────────────────────────────────────────────
        on('back-to-dashboard-from-search', 'click', () => ui.initDashboard());

        on('search-page-input', 'keydown', e => {
            if (e.key === 'Enter') {
                const q = e.target.value.trim();
                if (q.length >= 2) ui.runSearch(q);
            }
        });

        onAll('.search-filter-btn', 'click', e => {
            const btn = e.currentTarget;
            {
                document.querySelectorAll('.search-filter-btn').forEach(b => {
                    b.classList.remove('bg-blue-600','text-white','border-blue-600');
                    b.classList.add('bg-white','text-gray-600');
                });
                btn.classList.add('bg-blue-600','text-white','border-blue-600');
                btn.classList.remove('bg-white','text-gray-600');
                ui._searchFilter = btn.dataset.value;
                ui.renderSearchResults();
            }
        });
    },

    // ── Public actions ─────────────────────────────────────────────────────

    async viewTicket(id) {
        try {
            const ticket = await api.getTicket(id);
            ui.showTicketDetail(ticket);
        } catch (err) { toast.error(err.message); }
    },

    /** "Ticket creado" con un botón para abrirlo. Usa el aviso con acción de toast.js (dura un poco
     *  más que el común) y le cambia el botón: "Deshacer" acá no corresponde. */
    _avisarTicketCreado(ticket) {
        toast.accion(I18N.t('Ticket {0} creado.', ticket.numero_rma), 'Abrir', () => app.viewTicket(ticket.id));
    },

    async deleteUser(id) {
        const ok = await confirmDialog('¿Eliminar este usuario?', 'El usuario perderá acceso al sistema permanentemente.');
        if (!ok) return;
        try {
            await api.deleteUser(id);
            toast.success('Usuario eliminado.');
            if (document.getElementById('admin-section')) {
                const updated = await api.getUsers();
                ui._adminUsersCache = updated;
                document.getElementById('admin-user-count').textContent = updated.length;
                ui.adminRenderUsers();
            }
        } catch (err) { toast.error(err.message); }
    },

    async deletePart(id) {
        const ok = await confirmDialog('¿Eliminar este repuesto?', 'Si está en uso en algún ticket no podrá eliminarse.');
        if (!ok) return;
        try {
            await api.deletePart(id);
            toast.success('Repuesto eliminado.');
            // Desde Administración se queda en Administración (antes iba siempre a la pantalla vieja de Repuestos)
            if (document.getElementById('admin-section')) {
                await ui.recargarRepuestosAdmin();
                ui.adminCheckStockAlerts(ui._adminPartsCache);
            }
        } catch (err) { toast.error(err.message); }
    },

    async deleteProduct(id) {
        const ok = await confirmDialog('¿Eliminar este producto?', 'No podrá eliminarse si tiene tickets asociados.');
        if (!ok) return;
        try {
            await api.deleteProduct(id);
            toast.success('Producto eliminado.');
            if (document.getElementById('admin-section')) {
                const updated = await api.getProducts();
                ui._adminProductsCache = updated;
                document.getElementById('admin-product-count').textContent = updated.length;
                ui.adminBuildProductCats();
                ui.adminRenderProducts();
            }
        } catch (err) { toast.error(err.message); }
    },

    // ── Edit fields tag pills ─────────────────────────────────────────────────
    _renderEfTags(tags) {
        const cont = document.getElementById('ef-tags-container');
        if (!cont) return;
        cont.innerHTML = tags.map(t =>
            `<span class="ef-tag-pill color-propio flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold cursor-default"
                style="--c:${colorSeguro(t.color, '#6366f1')};background:${colorSeguro(t.color, '#6366f1')}20;color:${colorSeguro(t.color, '#6366f1')};border:1px solid ${colorSeguro(t.color, '#6366f1')}50"
                data-nombre="${esc(t.nombre)}">
                ${esc(t.nombre)}
                <button type="button" class="ef-tag-remove font-bold leading-none hover:opacity-70" data-nombre="${esc(t.nombre)}">×</button>
            </span>`
        ).join('');
        cont.querySelectorAll('.ef-tag-remove').forEach(btn => {
            btn.addEventListener('click', () => {
                const nombre    = btn.dataset.nombre;
                const remaining = [...document.querySelectorAll('.ef-tag-pill')]
                    .filter(p => p.dataset.nombre !== nombre)
                    .map(p => ({ nombre: p.dataset.nombre, color: p.style.color || '#6366f1' }));
                app._renderEfTags(remaining);
                // Mark tags as dirty
                const body = document.getElementById('edit-fields-body');
                if (body) body.dataset.tagsDirty = 'true';
            });
        });
    },


    // ── Reposición de Stock ───────────────────────────────────────────────────
    openReposicionModal() {
        const sel = document.getElementById('reposicion-part-id');
        if (!sel) return;
        sel.innerHTML = ui._adminPartsCache.map(p =>
            `<option value="${p.id}">${esc(p.nombre)} (stock: ${esc(p.stock)})</option>`
        ).join('');
        // Also populate the filter select
        const filterSel = document.getElementById('admin-stock-filter-part');
        if (filterSel && filterSel.options.length <= 1) {
            filterSel.innerHTML = '<option value="">Todos los repuestos</option>'
                + ui._adminPartsCache.map(p => `<option value="${p.id}">${esc(p.nombre)}</option>`).join('');
        }
        document.getElementById('reposicion-cantidad').value = '1';
        document.getElementById('reposicion-nota').value = '';
        document.getElementById('reposicion-modal').classList.remove('hidden');
    },

    async confirmarReposicion() {
        const partId   = parseInt(document.getElementById('reposicion-part-id')?.value);
        const cantidad = parseInt(document.getElementById('reposicion-cantidad')?.value);
        const nota     = document.getElementById('reposicion-nota')?.value || '';
        if (!partId || cantidad < 1) { toast.warning('Seleccioná un repuesto y una cantidad válida.'); return; }
        try {
            await api.reponerStock(partId, cantidad, nota);
            document.getElementById('reposicion-modal').classList.add('hidden');
            toast.success(`Stock actualizado: +${cantidad} unidades.`);
            // Refresh parts cache
            const updated = await api.getParts();
            ui._adminPartsCache = updated;
            document.getElementById('admin-parts-count').textContent = updated.length;
            ui.adminRenderParts();
            ui.adminCheckStockAlerts(updated);
            // Refresh stock history
            await ui.loadStockHistory();
        } catch(err) { toast.error(err.message); }
    },

    // ── Modal close confirm ───────────────────────────────────────────────────
    _modalDirty: false,
    trackModalDirty(formId) {
        const form = document.getElementById(formId);
        if (!form) return;
        form.querySelectorAll('input,textarea,select').forEach(el => {
            el.addEventListener('input',  () => { app._modalDirty = true; });
            el.addEventListener('change', () => { app._modalDirty = true; });
        });
    },
    async confirmModalClose(modalId) {
        if (!app._modalDirty) {
            document.getElementById(modalId)?.classList.add('hidden');
            return;
        }
        const ok = await confirmDialog('¿Descartar cambios?', 'Tenés cambios sin guardar. Si cerrás perderás la información ingresada.');
        if (ok) {
            document.getElementById(modalId)?.classList.add('hidden');
            app._modalDirty = false;
        }
    },
};

document.addEventListener('DOMContentLoaded', () => { ui.initDarkMode(); app.init(); });
