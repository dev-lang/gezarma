/**
 * ui.js — Section management, data loading, and DOM orchestration.
 * Render logic lives in js/ui/components.js
 * Administration lives in js/ui-admin.js (added to this same object)
 * Feedback (toasts, confirms, skeletons) live in js/ui/
 */
const ui = {
    // ── Dark mode ──────────────────────────────────────────────────────────────
    initDarkMode() {
        // 'gezatek-dark' es la clave anterior al cambio de nombre: se sigue leyendo
        const isDark = (localStorage.getItem('gezarma-dark') ?? localStorage.getItem('gezatek-dark')) === '1';
        document.documentElement.classList.toggle('dark', isDark);
        document.getElementById('icon-sun')?.classList.toggle('hidden', !isDark);
        document.getElementById('icon-moon')?.classList.toggle('hidden', isDark);
        this._textoModo(isDark);
    },
    /** El ítem del menú dice lo que hace al tocarlo: con modo oscuro activo, "Modo claro". */
    _textoModo(oscuro) {
        const el = document.getElementById('menu-dark-txt');
        if (el) el.textContent = window.I18N ? I18N.t(oscuro ? 'Modo claro' : 'Modo oscuro') : (oscuro ? 'Modo claro' : 'Modo oscuro');
    },
    toggleDark() {
        const html = document.documentElement;
        const nowDark = html.classList.toggle('dark');
        localStorage.setItem('gezarma-dark', nowDark ? '1' : '0');
        document.getElementById('icon-sun')?.classList.toggle('hidden', !nowDark);
        document.getElementById('icon-moon')?.classList.toggle('hidden', nowDark);
        this._textoModo(nowDark);
    },

    currentTicketId: null,
    _partsCache: [],   // local cache for editPartForm

    // ── Section / partial loading ──────────────────────────────────────────

    _partials: new Map(),   // nombre → HTML; dura hasta recargar la página

    async loadPartial(name) {
        if (this._partials.has(name)) return this._partials.get(name);
        // `pantalla`: si nadie muestra el error, sale un aviso (ver el final del archivo)
        const falla = texto => Object.assign(new Error(texto), { pantalla: true });
        let res, html;
        try {
            res = await fetch(`/partials/${name}.html`);
            html = await res.text();
        } catch {
            throw falla(I18N.t('No se pudo conectar con el servidor. Revisá la conexión y probá de nuevo.'));
        }
        // Sin esto, un 404/500 se inyectaba como si fuera la pantalla
        if (!res.ok) throw falla(`No se pudo cargar la pantalla (${res.status})`);
        this._partials.set(name, html);
        return html;
    },

    // ── Listas de los selects del detalle (repuestos, etiquetas, técnicos) ──
    // Se guardan un minuto para no bajarlas de nuevo en cada ticket.

    _listas: new Map(),   // clave → { hasta, promesa }

    _lista60s(clave, pedir) {
        const previa = this._listas.get(clave);
        if (previa && Date.now() < previa.hasta) return previa.promesa;
        const nueva = { hasta: Date.now() + 60000, promesa: pedir() };
        this._listas.set(clave, nueva);
        // Si falla no queda guardada: la próxima vez se vuelve a pedir
        nueva.promesa.catch(() => { if (this._listas.get(clave) === nueva) this._listas.delete(clave); });
        return nueva.promesa;
    },

    /** Olvida las listas guardadas (sin nombre, todas). */
    olvidarListas(clave) {
        if (clave) this._listas.delete(clave); else this._listas.clear();
    },

    async showSection(name) {
        // Fuera del panel, la lista y los tickets se editan repuestos, etiquetas y usuarios (Administración…)
        if (!['dashboard', 'tickets', 'detail'].includes(this._seccion)) this.olvidarListas();
        this._seccion = name;
        if (name !== 'detail') this.currentTicketId = null;
        window.Nav?.saliendo(name);   // las cargas pendientes del detalle se descartan
        // Al salir de la sección Tickets (salvo a un ticket) la dirección #lista se va: Atrás vuelve a la lista
        if (!['tickets', 'detail'].includes(name) && location.hash.startsWith('#lista') && !this._listaAlEntrar)
            history.pushState(null, '', location.pathname + location.search);
        const root = document.getElementById('app-root');
        const navbar = document.getElementById('navbar');

        const authlessPartials = ['login', 'register'];

        if (authlessPartials.includes(name)) {
            root.innerHTML = await this.loadPartial(name);
            navbar.classList.add('hidden');
        } else {
            root.innerHTML = await this.loadPartial(name);
            // Modals are shared — inject once into body
            if (!document.getElementById('ticket-modal')) {
                const modals = await this.loadPartial('modals');
                document.body.insertAdjacentHTML('beforeend', modals);
            }
            if (auth.isLoggedIn()) navbar.classList.remove('hidden');
        }

        // Re-bind all event listeners after injecting new HTML
        app.bindEvents();
    },

    // ── Dashboard ──────────────────────────────────────────────────────────

    // La sección de la que se salió a un ticket: «Volver» del detalle lleva ahí ('tickets' o 'dashboard')
    _volverA: 'dashboard',
    // Se entró con un link a la lista (#lista…): el taller va directo a la sección Tickets
    _listaAlEntrar: location.hash.startsWith('#lista'),

    /** Barra de arriba y botones de crear: lo mismo en el panel y en la sección Tickets. */
    async _prepararPantalla(user) {
        const ROLES = { cliente: 'Cliente', tecnico: 'Técnico', administrador: 'Administrador' };
        const quien = `${user.nombre || user.username || user.sub} (${I18N.t(ROLES[user.role] || user.role)})`;
        document.getElementById('user-info').innerText = quien;
        const enMenu = document.getElementById('user-info-menu');
        if (enMenu) enMenu.innerHTML = `<span translate="no">${esc(user.nombre || user.username || '')}</span>
            <span class="block text-xs font-normal text-gray-500"><span translate="no">${esc(user.username || '')}</span> · ${esc(I18N.t(ROLES[user.role] || user.role))}</span>`;
        const nombreBarra = document.getElementById('user-nombre-barra');
        if (nombreBarra) nombreBarra.textContent = user.nombre || user.username || '';
        const rolBarra = document.getElementById('user-rol-barra');
        if (rolBarra) rolBarra.textContent = I18N.t(ROLES[user.role] || user.role);
        const iniciales = document.getElementById('user-iniciales');
        if (iniciales) iniciales.textContent = (user.nombre || user.username || '?').split(/\s+/).slice(0, 2).map(p => p[0]).join('').toUpperCase();
        const badge = document.getElementById('role-badge');
        if (badge) badge.innerText = I18N.t('Rol: {0}', I18N.t(ROLES[user.role] || user.role));
        document.getElementById('search-container').classList.remove('hidden');

        const isAdmin    = user.role === 'administrador';
        const isTechOrAdmin = isAdmin || user.role === 'tecnico';
        // Administración está en el menú de usuario (barra.js)
        document.getElementById('menu-admin-wrap')?.classList.toggle('hidden', !isAdmin);
        document.getElementById('crear-wrap')?.classList.add('listo');   // "+" del celular (barra.js; solo < 640 px)
        document.getElementById('menu-horas')?.classList.toggle('hidden', !isTechOrAdmin);
        document.getElementById('menu-horas')?.classList.toggle('flex', isTechOrAdmin);
        // Los dos botones de crear: el cliente ve uno solo, "Nuevo Ticket", lleno; en el taller el
        // principal es el ingreso en mostrador y "Nuevo ticket" queda al lado, con borde.
        const mostradorBtn = document.getElementById('mostrador-btn');
        if (mostradorBtn) {
            mostradorBtn.classList.toggle('hidden', !isTechOrAdmin);
            mostradorBtn.classList.toggle('flex', isTechOrAdmin);
        }
        const nuevoBtn = document.getElementById('create-ticket-btn');
        if (nuevoBtn) {
            const LLENO = ['bg-blue-600', 'hover:bg-blue-700', 'text-white', 'shadow'];
            const BORDE = ['bg-white', 'hover:bg-blue-50', 'text-blue-700', 'border', 'border-blue-500'];
            nuevoBtn.classList.remove(...(isTechOrAdmin ? LLENO : BORDE));
            nuevoBtn.classList.add(...(isTechOrAdmin ? BORDE : LLENO));
            nuevoBtn.querySelector('span').textContent = I18N.t(isTechOrAdmin ? 'Nuevo ticket' : 'Nuevo Ticket');
        }
        try {
            const pub = await api.request('config/ajustes/publicos');
            components.setSlaAvisoHoras(pub.sla_aviso_horas);
            if (pub.retiro_estado) this._estadoRetiro = pub.retiro_estado;
        } catch { /* se usa el valor por defecto */ }
    },

    async initDashboard() {
        const user = auth.getUser();
        if (!user) return;
        const isAdmin    = user.role === 'administrador';
        const isTechOrAdmin = isAdmin || user.role === 'tecnico';
        if (isTechOrAdmin && this._listaAlEntrar) { this._listaAlEntrar = false; return this.abrirTickets({ historial: false }); }
        this._listaAlEntrar = false;
        this._volverA = 'dashboard';

        await this.showSection('dashboard');
        if (typeof Panel !== 'undefined') await Panel.aplicar();   // orden, ancho y ocultos de cada usuario
        await this._prepararPantalla(user);
        // Los gráficos: solo el administrador, y si los prendió en Personalizar (panel.js)
        document.querySelectorAll('[data-stat-admin]').forEach(el => el.classList.toggle('hidden', !isAdmin));
        // Accesos rápidos (Tickets · Favoritos · Horas · Fuera del taller): solo el taller
        document.getElementById('accesos')?.classList.toggle('hidden', !isTechOrAdmin);
        if (isTechOrAdmin && typeof Panel !== 'undefined') Panel.accesos();

        if (isAdmin) this.loadAdvancedStats();
        if (isAdmin && typeof Guia !== 'undefined') Guia.cargar();
        if (isAdmin && typeof Setup !== 'undefined') Setup.revisar();
        if (isTechOrAdmin && typeof Alertas !== 'undefined') Alertas.cargar();
        if (isTechOrAdmin && typeof Encuesta !== 'undefined') Encuesta.panel();
        if (user.role === 'cliente' && typeof Portal !== 'undefined') Portal.cargar();
        if (typeof Tiempo !== 'undefined') { Tiempo.chip(); if (isAdmin) Tiempo.panel(); }
        else { document.getElementById('alertas-panel')?.classList.add('hidden'); document.getElementById('parahoy-panel')?.classList.add('hidden'); }
        if (isTechOrAdmin) {
            // La lista está en la sección Tickets: el panel solo trae los totales (cada tarjeta lleva ahí)
            this._cargarResumen();
        } else {
            const cont = document.getElementById('panel-tickets');
            if (cont) cont.innerHTML = await this.loadPartial('lista-tickets');
            if (typeof Filtros !== 'undefined') Filtros.iniciar(false);
            this.loadTickets();
            if (typeof Kanban !== 'undefined') Kanban.iniciar(false);
        }
        if (typeof Documentos !== 'undefined') Documentos.abrirDesdeHash();
        if (isAdmin && typeof Nav !== 'undefined') Nav.abrirDesdeHash();
    },

    // Qué abre cada tarjeta del resumen en la sección Tickets (los mismos totales que la tarjeta)
    _RESUMEN_A_FILTRO: { total: '', nuevos: 'estado=Nuevo', proceso: 'rapido=en_proceso', cerrados: 'rapido=cerrados' },

    async _cargarResumen() {
        document.querySelectorAll('[data-stat]:empty').forEach(el => { el.innerHTML = skeleton.tarjeta(); });
        try { this.renderStats(await api.request('tickets/stats/resumen')); }
        catch { this._resumenNoCargo(() => this._cargarResumen()); return; }
        document.querySelectorAll('#panel-bloques [data-stat]').forEach(el => {
            const qs = this._RESUMEN_A_FILTRO[el.dataset.stat];
            if (qs == null || el.dataset.conectada) return;
            el.dataset.conectada = '1';
            el.setAttribute('role', 'link');
            el.tabIndex = 0;
            el.title = I18N.t('Ver en Tickets');
            el.classList.add('cursor-pointer', 'rounded-xl', 'transition', 'hover:shadow-md', 'focus-visible:outline', 'focus-visible:outline-2', 'focus-visible:outline-blue-500');
            const ir = () => { if (!document.getElementById('panel-bloques')?.classList.contains('panel-editando')) this.abrirTickets({ qs }); };
            el.addEventListener('click', ir);
            el.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); ir(); } });
        });
    },

    /** Las tarjetas que todavía no tienen número muestran «—» (nunca un 0) y cómo reintentar. */
    _resumenNoCargo(reintentar) {
        const ESPERANDO = '.skeleton, [data-sin-dato]';
        const faltan = [...document.querySelectorAll('[data-stat]')].filter(el => !el.children.length || el.querySelector(ESPERANDO));
        if (faltan.length) this.renderStats({ total: '—', nuevos: '—', en_proceso: '—', cerrados: '—' });
        faltan.forEach(el => {
            el.firstElementChild.dataset.sinDato = '';
            components.noCargo(el.firstElementChild, reintentar);
        });
    },

    /**
     * Sección Tickets (taller): la lista con vistas, filtros, buscador y tablero.
     *   qs        filtros a poner (texto de la dirección, '' = sin filtros). Sin qs: los últimos usados.
     *   tablero   abrir en el tablero
     *   historial false = no agrega un paso al botón Atrás (volver del detalle, F5, Atrás)
     */
    async abrirTickets({ qs, tablero = false, historial = true } = {}) {
        const user = auth.getUser();
        if (!user) return;
        if (!this._esTaller()) return this.initDashboard();
        this._volverA = 'tickets';
        // La dirección primero: Filtros y Vistas leen de ahí qué mostrar
        const base = location.pathname + location.search;
        const hash = qs != null ? '#lista?' + qs : (location.hash.startsWith('#lista') ? location.hash : '#lista');
        if (historial && !location.hash.startsWith('#lista')) history.pushState(null, '', base + hash);
        else history.replaceState(history.state, '', base + hash);

        await this.showSection('tickets');
        const cont = document.getElementById('tickets-lista');
        if (cont) cont.innerHTML = await this.loadPartial('lista-tickets');
        await this._prepararPantalla(user);
        this._lista.pagina = 0;
        if (typeof Filtros !== 'undefined') Filtros.iniciar(true);
        if (typeof Vistas !== 'undefined') await Vistas.iniciar(true).catch(() => {});
        this.loadTickets();
        if (typeof Kanban !== 'undefined') { Kanban.iniciar(true); if (tablero) Kanban.mostrar('tablero'); }
        window.scrollTo({ top: 0 });
    },

    /** «Volver» del detalle de un ticket: a la sección de la que se vino. */
    volver() {
        return this._volverA === 'tickets' && this._esTaller() ? this.abrirTickets({ historial: false }) : this.initDashboard();
    },

    /** Después de crear un ticket: refresca la pantalla en la que se está (la lista o el panel). */
    refrescar() {
        if (document.getElementById('tickets-section')) {
            this.loadTickets();
            if (typeof Kanban !== 'undefined' && Kanban.visible?.()) Kanban.cargar();
        } else if (document.getElementById('dashboard-section')) this.initDashboard();
    },

    /** Para los atajos que abren algo de la lista o del panel (crear, favoritos): si no hay ninguna, el panel. */
    async conLista() {
        if (!document.getElementById('dashboard-section') && !document.getElementById('tickets-section')) await this.initDashboard();
    },

    // ── Ticket list ────────────────────────────────────────────────────────

    // Estado de la lista: filtro por estado, orden, página y densidad (se conserva al volver al panel)
    _lista: { status: '', orden: 'fecha_desc', pagina: 0, porPagina: 50, total: 0 },
    _estadosOrden: null,

    _esTaller() { return ['administrador', 'tecnico'].includes(auth.getUser()?.role); },

    _columnasLista() {
        return ['administrador', 'tecnico'].includes(auth.getUser()?.role) ? components.COLS_TALLER : components.COLS_CLIENTE;
    },

    async loadTickets(filters) {
        const L = this._lista;
        if (filters && 'status' in filters) { L.status = filters.status || ''; L.pagina = 0; }
        const conFiltros = typeof Filtros !== 'undefined' && this._esTaller();
        if (conFiltros) L.status = Filtros.estado();
        const cols = this._columnasLista();
        this._bindLista();
        const head = document.getElementById('ticket-list-head');
        if (head) head.innerHTML = components.ticketHead(cols, L.orden);
        const tbody = document.getElementById('ticket-list-body');
        if (tbody?.querySelector('tr[data-ticket-id]')) tbody.classList.add('opacity-60');      // ordenar o paginar: sin parpadeo
        else skeleton.tableRows('ticket-list-body', 6, cols.length);
        document.querySelectorAll('[data-stat]:empty').forEach(el => { el.innerHTML = skeleton.tarjeta(); });
        try {
            const filtros = conFiltros ? Filtros.params() : (L.status ? { estado: L.status } : {});
            const params = { skip: L.pagina * L.porPagina, limit: L.porPagina, orden: L.orden, ...filtros };
            const { items, total } = await api.getTicketsPagina(params);
            L.total = total;
            if (!items.length && L.pagina > 0) { L.pagina = 0; return this.loadTickets(); }
            tbody?.classList.remove('opacity-60');
            this.renderTicketList(items, conFiltros ? Filtros.hayFiltros() : !!L.status);
            if (conFiltros && typeof Vistas !== 'undefined') Vistas.actualizar();
            this._renderPaginas();
            // Totales reales (no solo los de esta página): las tarjetas, de todo; los chips de estado,
            // con los demás filtros aplicados
            const sinEstado = { ...filtros }; delete sinEstado.estado;
            const conOtros = Object.keys(sinEstado).length > 0;
            Promise.all([api.request('tickets/stats/resumen'),
                         conOtros ? api.request('tickets/stats/resumen?' + new URLSearchParams(sinEstado)) : null])
                .then(([todo, filtrado]) => {
                    this.renderStats(todo);
                    this._renderChips(filtrado || todo);
                    if (conFiltros) Filtros.actualizarTotales(total, todo.total);
                }).catch(() => this._resumenNoCargo(() => this.loadTickets()));
        } catch (err) {
            this._resumenNoCargo(() => this.loadTickets());
            toast.error(I18N.t('Error al cargar los tickets.') + ' ' + err.message);
            console.error(err);
        }
    },

    renderTicketList(tickets, filtered = false) {
        const tbody = document.getElementById('ticket-list-body');
        if (!tbody) return;
        const cols = this._columnasLista();
        tbody.innerHTML = tickets.length
            ? tickets.map(t => components.ticketRow(t, cols)).join('')
            : components.ticketEmptyState(filtered);
    },

    async _renderChips(r) {
        const cont = document.getElementById('ticket-chips');
        if (!cont) return;
        if (!this._estadosOrden) {
            try { this._estadosOrden = (await api.getEstadosConfig()).sort((a, b) => a.orden - b.orden).map(e => e.valor); }
            catch { this._estadosOrden = []; }
        }
        const por = r.por_estado || {}, L = this._lista;
        const estados = [...this._estadosOrden, ...Object.keys(por).filter(e => !this._estadosOrden.includes(e))]
            .filter(e => por[e] || e === L.status);
        const chip = (valor, texto, n) => {
            const on = (L.status || '') === valor;
            return `<button type="button" data-estado="${esc(valor)}" aria-pressed="${on}"
                class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-sm font-medium border transition
                ${on ? 'bg-blue-600 text-white border-blue-600' : 'bg-white text-gray-600 border-gray-200 hover:border-gray-400'}">
                <span>${esc(texto)}</span><span class="text-xs tabular-nums ${on ? 'text-white' : 'text-gray-400'}">${n || 0}</span></button>`;
        };
        cont.innerHTML = chip('', 'Todos', r.total) + estados.map(e => chip(e, e, por[e])).join('');
    },

    _renderPaginas() {
        const el = document.getElementById('ticket-paginas');
        if (!el) return;
        const L = this._lista;
        if (L.total <= 25) { el.classList.add('hidden'); el.innerHTML = ''; return; }
        const desde = L.pagina * L.porPagina + 1, hasta = Math.min(L.total, (L.pagina + 1) * L.porPagina);
        const ultima = Math.max(0, Math.ceil(L.total / L.porPagina) - 1);
        const btn = (dir, texto, off) => `<button type="button" data-pagina="${dir}" ${off ? 'disabled' : ''}
            class="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-gray-200 bg-white font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-40 disabled:cursor-not-allowed">${texto}</button>`;
        el.innerHTML = `
            <span class="tabular-nums">${esc(I18N.t('Mostrando {0}–{1} de {2}', desde, hasta, L.total))}</span>
            <div class="flex items-center gap-2">
                <select data-por-pagina class="border border-gray-200 rounded-lg px-2 py-1.5 bg-white text-sm" aria-label="${esc(I18N.t('Tickets por página'))}">
                    ${[25, 50, 100].map(n => `<option value="${n}" ${n === L.porPagina ? 'selected' : ''}>${esc(I18N.t('{0} por página', n))}</option>`).join('')}
                </select>
                ${btn(-1, icono('abajo', 'w-4 h-4 rotate-90') + esc(I18N.t('Anterior')), L.pagina === 0)}
                ${btn(1, esc(I18N.t('Siguiente')) + icono('abajo', 'w-4 h-4 -rotate-90'), L.pagina >= ultima)}
            </div>`;
        el.classList.remove('hidden');
    },

    // Los controles de la lista se conectan una vez por cada vez que se dibuja el panel
    _bindLista() {
        const wrap = document.getElementById('ticket-list-wrap');
        if (!wrap || wrap.dataset.conectada) return;
        wrap.dataset.conectada = '1';
        const L = this._lista;
        const tabla = document.getElementById('ticket-tabla');
        let compacta = false;
        try { compacta = localStorage.getItem('gezarma-densidad') === 'compacta'; } catch { /* sin almacenamiento */ }
        const densidad = document.getElementById('ticket-densidad');
        const pintarDensidad = () => { tabla?.classList.toggle('compacta', compacta); densidad?.setAttribute('aria-pressed', String(compacta));
            densidad?.classList.toggle('text-blue-700', compacta); densidad?.classList.toggle('border-blue-300', compacta); };
        pintarDensidad();
        densidad?.addEventListener('click', () => {
            compacta = !compacta; pintarDensidad();
            try { localStorage.setItem('gezarma-densidad', compacta ? 'compacta' : 'normal'); } catch { /* sin almacenamiento */ }
        });
        document.getElementById('ticket-chips')?.addEventListener('click', e => {
            const b = e.target.closest('[data-estado]');
            if (!b) return;
            if (typeof Filtros !== 'undefined' && this._esTaller()) Filtros.ponerEstado(b.dataset.estado);
            else this.loadTickets({ status: b.dataset.estado });
        });
        wrap.addEventListener('click', e => {
            const orden = e.target.closest('[data-orden]');
            if (orden) {
                const campo = orden.dataset.orden, [actual, sentido] = L.orden.split('_');
                const porDefecto = ['fecha', 'dias', 'prioridad'].includes(campo) ? 'desc' : 'asc';
                L.orden = `${campo}_${campo === actual ? (sentido === 'asc' ? 'desc' : 'asc') : porDefecto}`;
                L.pagina = 0;
                return this.loadTickets();
            }
            const pag = e.target.closest('[data-pagina]');
            if (pag) { L.pagina = Math.max(0, L.pagina + Number(pag.dataset.pagina)); wrap.scrollIntoView({ block: 'start', behavior: 'smooth' }); return this.loadTickets(); }
            const fila = e.target.closest('tr[data-ticket-id]');
            if (fila && !e.target.closest('a,button,input,select')) app.viewTicket(Number(fila.dataset.ticketId));
        });
        wrap.addEventListener('change', e => {
            if (e.target.matches('[data-por-pagina]')) { L.porPagina = Number(e.target.value); L.pagina = 0; this.loadTickets(); }
        });
        wrap.addEventListener('keydown', e => {
            const fila = e.target.closest?.('tr[data-ticket-id]');
            if (fila && (e.key === 'Enter' || e.key === ' ') && e.target === fila) { e.preventDefault(); app.viewTicket(Number(fila.dataset.ticketId)); }
        });
    },

    renderStats(r) {
        // Cada tarjeta es un bloque del panel (se ordenan y ocultan por separado)
        const tarjetas = {
            total:    { label: 'Total Tickets', value: r.total,      color: 'blue',   icon: 'ticket' },
            nuevos:   { label: 'Nuevos',        value: r.nuevos,     color: 'amber',  icon: 'new'    },
            proceso:  { label: 'En Proceso',    value: r.en_proceso, color: 'indigo', icon: 'wrench' },
            cerrados: { label: 'Cerrados',      value: r.cerrados,   color: 'green',  icon: 'check'  },
        };
        document.querySelectorAll('[data-stat]').forEach(el => {
            const d = tarjetas[el.dataset.stat];
            if (d) el.innerHTML = components.statCard(d);
        });
    },

    _renderTicketTags(tags, removable = false) {
        const guardado = this._ticketCache[this.currentTicketId];
        if (guardado) guardado.tags = tags;   // «Editar campos» parte de estas etiquetas
        const el = document.getElementById('detail-tags');
        if (!el) return;
        if (!tags.length) {
            el.innerHTML = '<span class="text-[10px] text-gray-300 italic">Sin etiquetas</span>';
            return;
        }
        el.innerHTML = tags.map(t => components.tagBadge(t, removable)).join('');
        if (removable) {
            el.querySelectorAll('.tag-remove-btn').forEach(btn => {
                btn.addEventListener('click', async () => {
                    const ticketId = ui.currentTicketId, nombre = btn.dataset.nombre;
                    const refrescar = async () => {
                        if (ui.currentTicketId !== ticketId) return;
                        const updated = await api.getTicket(ticketId);
                        ui._renderTicketTags(updated.tags || [], true);
                    };
                    try {
                        await api.removeTag(ticketId, nombre);
                        await refrescar();
                        toast.deshacer('Etiqueta quitada.', async () => { await api.addTag(ticketId, nombre); await refrescar(); });
                    } catch(e) { toast.error(e.message); }
                });
            });
        }
    },

    // ── Detail: load tags into ef-add-tag ────────────────────────────────────
    async loadTagsIntoDetail() {
        try {
            const tags = await this._lista60s('etiquetas', () => api.getTags());
            const sel  = document.getElementById('ef-add-tag');
            if (sel) {
                sel.innerHTML = '<option value="">Agregar etiqueta...</option>' +
                    tags.map(t => `<option value="${esc(t.nombre)}" style="color:${colorSeguro(t.color)}">${esc(t.nombre)}</option>`).join('');
            }
        } catch {}
    },

    // ── Ticket detail ──────────────────────────────────────────────────────

    // El ticket abierto, por id: de acá salen los valores de «Editar campos» (gestion.js y ubicaciones.js lo actualizan)
    _ticketCache: {},
    _estadoRetiro: 'Reparado',   // el estado «listo para retirar» (Ajustes → Retiro)

    /** 'YYYY-MM-DD…' como fecha de calendario: sin pasar por UTC, que en Argentina mostraría el día anterior. */
    _dia(texto) {
        const [a, m, d] = String(texto || '').slice(0, 10).split('-').map(Number);
        return a && m && d ? new Date(a, m - 1, d).toLocaleDateString(I18N.locale) : '—';
    },

    /** Compra y garantía. `en_garantia` es del día del ingreso; `garantia_vence`, el último día cubierto. */
    _pintarGarantia(t) {
        const compra = document.getElementById('detail-compra'), garantia = document.getElementById('detail-garantia');
        if (compra) compra.innerText = this._dia(t.fecha_compra);
        if (!garantia) return;
        const cobertura = t.garantia_meses === 0 ? 'El producto no tiene garantía'
            : t.garantia_vence ? I18N.t('cubierto hasta el {0}', this._dia(t.garantia_vence)) : '';
        garantia.innerHTML = components.badge(t.en_garantia ? 'Ingresó en garantía' : 'Ingresó fuera de garantía',
            t.en_garantia ? 'bg-green-100 text-green-700' : 'bg-gray-100 text-gray-600') + `<span>${esc(cobertura)}</span>`;
    },

    /** Fecha de compra en «Editar campos»: no puede ser futura. El valor y el guardado van con los demás campos (app-detalle.js). */
    _conectarFechaCompra() {
        const campo = document.getElementById('ef-fecha_compra');
        if (!campo) return;
        const hoy = new Date();
        campo.max = [hoy.getFullYear(), hoy.getMonth() + 1, hoy.getDate()].map(n => String(n).padStart(2, '0')).join('-');
    },

    /** El ticket ya terminó: los estados marcados como finales, más Cerrado y Cancelado. */
    _esEstadoFinal(estado) {
        return ['Cerrado', 'Cancelado'].includes(estado) || !!this._estadosCache.find(e => e.valor === estado)?.es_final;
    },

    /** Botón de WhatsApp junto al teléfono del cliente (solo taller; whatsapp.js es opcional). */
    async _botonWhatsApp(ticket) {
        const caja = document.getElementById('client-whatsapp');
        if (!caja || !window.WhatsApp || !this._esTaller()) return;
        await WhatsApp.preparar();
        const texto = () => {
            const t = this._ticketCache[ticket.id] || ticket;
            const pres = window.Budget?.estadoDe(t.id);
            const cual = t.estado === this._estadoRetiro ? 'retiro'
                : pres === 'enviado' && !this._esEstadoFinal(t.estado) ? 'presupuesto' : 'saludo';
            return WhatsApp.mensajes[cual]({ ...t, sin_reparar: pres === 'rechazado' });
        };
        caja.innerHTML = WhatsApp.boton(ticket.usuario_telefono, texto());
        // El estado y el presupuesto cambian sin redibujar la pantalla: el mensaje se arma de nuevo al tocarlo
        const link = caja.querySelector('a');
        link?.addEventListener('click', () => { link.href = WhatsApp.link(ticket.usuario_telefono, texto()); });
    },

    /** Pestañas: la activa queda marcada y es la única a la que llega Tab; a la otra se va con las flechas. */
    _marcarPestana(btn, activa) {
        btn.setAttribute('aria-selected', String(activa));
        btn.tabIndex = activa ? 0 : -1;
    },
    _flechasPestanas(lista) {
        lista.addEventListener('keydown', e => {
            const tabs = [...lista.querySelectorAll('[role="tab"]')], i = tabs.indexOf(e.target);
            const destino = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: tabs.length - 1 }[e.key];
            if (i < 0 || destino === undefined || e.ctrlKey || e.altKey || e.metaKey) return;
            e.preventDefault();
            const tab = tabs[(destino + tabs.length) % tabs.length];
            tab.click();
            tab.focus();
        });
    },

    async showTicketDetail(ticket) {
        // El stock cambia al agregar repuestos o aprobar un presupuesto: siempre el actual
        this.olvidarListas('repuestos');
        this.currentTicketId = ticket.id;
        this._ticketCache = { [ticket.id]: ticket };
        await this.showSection('detail');
        if (this.currentTicketId !== ticket.id) return;   // se abrió otro mientras cargaba

        document.getElementById('detail-rma-id').innerText  = ticket.numero_rma;
        document.getElementById('detail-product').innerText = ticket.producto;
        document.getElementById('detail-serial').innerText  = ticket.numero_serie;
        this._pintarGarantia(ticket);
        document.getElementById('detail-priority').innerText = ticket.prioridad;
        document.getElementById('detail-tecnico').innerText = ticket.tecnico_nombre || 'Sin asignar';
        document.getElementById('detail-description').innerText = ticket.descripcion;

        // ── Favourite star ────────────────────────────────────────────────────
        const favBtn  = document.getElementById('fav-btn');
        const userRole = auth.getUser()?.role || '';
        if (favBtn && (userRole === 'administrador' || userRole === 'tecnico')) {
            favBtn.classList.remove('hidden');
            const setFavUI = isFav => {
                favBtn.innerHTML = icono('estrella', 'w-6 h-6', { relleno: isFav });
                favBtn.dataset.fav = isFav ? '1' : '';
                favBtn.title       = isFav ? 'Quitar de favoritos' : 'Marcar como favorito';
                favBtn.classList.toggle('text-yellow-400', isFav);
                favBtn.classList.toggle('text-gray-300',   !isFav);
            };
            setFavUI(!!ticket.es_favorito);
            favBtn.onclick = async () => {
                try {
                    const isFav = favBtn.dataset.fav === '1';
                    if (isFav) {
                        await api.removeFavorite(ticket.id);
                        setFavUI(false);
                        toast.success('Quitado de favoritos.');
                    } else {
                        await api.addFavorite(ticket.id);
                        setFavUI(true);
                        toast.success('Agregado a favoritos.');
                    }
                } catch (err) { toast.error(err.message); }
            };
        } else if (favBtn) {
            favBtn.classList.add('hidden');
        }

        // ── Two-tab: Datos del Ticket / Datos del Cliente ─────────────────────
        const switchDetailTab = (tab) => {
            const isTicket = tab === 'ticket';
            document.getElementById('ticket-data-panel')?.classList.toggle('hidden', !isTicket);
            document.getElementById('client-data-panel')?.classList.toggle('hidden', isTicket);
            const btnTicket = document.getElementById('tab-ticket-data');
            const btnClient = document.getElementById('tab-client-data');
            if (btnTicket) {
                btnTicket.classList.toggle('border-blue-600', isTicket);
                btnTicket.classList.toggle('text-blue-600',   isTicket);
                btnTicket.classList.toggle('font-bold',        isTicket);
                btnTicket.classList.toggle('border-transparent', !isTicket);
                btnTicket.classList.toggle('text-gray-500',    !isTicket);
                btnTicket.classList.toggle('font-normal',      !isTicket);
                this._marcarPestana(btnTicket, isTicket);
            }
            if (btnClient) {
                btnClient.classList.toggle('border-blue-600', !isTicket);
                btnClient.classList.toggle('text-blue-600',   !isTicket);
                btnClient.classList.toggle('font-bold',        !isTicket);
                btnClient.classList.toggle('border-transparent', isTicket);
                btnClient.classList.toggle('text-gray-500',    isTicket);
                btnClient.classList.toggle('font-normal',      isTicket);
                this._marcarPestana(btnClient, !isTicket);
            }
        };
        switchDetailTab('ticket');
        document.getElementById('tab-ticket-data')?.addEventListener('click', () => switchDetailTab('ticket'));
        document.getElementById('tab-client-data')?.addEventListener('click',  () => switchDetailTab('client'));
        document.querySelectorAll('#detail-section [role="tablist"]').forEach(lista => this._flechasPestanas(lista));

        // ── Populate client tab ────────────────────────────────────────────────
        const rolLabels = { cliente: 'Cliente', tecnico: 'Técnico', administrador: 'Administrador' };
        document.getElementById('client-nombre').innerText    = ticket.usuario_nombre   || '—';
        document.getElementById('client-email').innerText     = ticket.usuario_email    || '—';
        document.getElementById('client-telefono').innerText  = ticket.usuario_telefono || 'Sin registrar';
        document.getElementById('client-rol').innerText       = rolLabels[ticket.usuario_rol] || ticket.usuario_rol || '—';
        this._botonWhatsApp(ticket);

        // Tags
        const tagsEl = document.getElementById('detail-tags');
        const canEditTags = auth.getUser()?.role !== 'cliente';
        if (tagsEl) tagsEl.dataset.editable = canEditTags ? 'true' : 'false';
        this._renderTicketTags(ticket.tags || [], canEditTags);

        // Status badge
        const badge = document.getElementById('detail-status-badge');
        components.pintarEstado(badge, ticket.estado);

        // Shipping
        const shippingEl = document.getElementById('detail-shipping-container');
        if (ticket.tracking_number) {
            shippingEl.classList.remove('hidden');
            document.getElementById('detail-shipping-company').innerText = ticket.empresa_transporte || 'No especificada';
            document.getElementById('detail-tracking').innerText = ticket.tracking_number;
        } else {
            shippingEl.classList.add('hidden');
        }

        // Parts
        const partsEl = document.getElementById('detail-parts-container');
        if (ticket.repuestos_usados?.length) {
            partsEl.classList.remove('hidden');
            const userInfo = JSON.parse(localStorage.getItem('user_info') || '{}');
            const role = userInfo.role || '';
            const editable = role === 'administrador' || role === 'tecnico';
            const partsList = document.getElementById('detail-parts-list');
            partsList.dataset.ticketId = ticket.id;
            partsList.dataset.parts = JSON.stringify(ticket.repuestos_usados);
            partsList.innerHTML = ticket.repuestos_usados.map(p => components.partUsed(p, editable)).join('');
            const hint = document.getElementById('parts-edit-hint');
            if (hint) hint.classList.toggle('hidden', !editable);
        } else {
            partsEl.classList.add('hidden');
        }

        // ── Feature 6: Creator badge ──────────────────────────────────────────
        const creatorBadgeEl = document.getElementById('detail-creator-badge');
        if (creatorBadgeEl) {
            if (ticket.usuario_rol) {
                creatorBadgeEl.outerHTML = components.creatorBadge(ticket.usuario_rol);
            } else {
                creatorBadgeEl.classList.add('hidden');
            }
        }

        // ── Feature 11: Clone badge + related ticket ───────────────────────
        const cloneBadgeEl = document.getElementById('detail-clone-badge');
        if (cloneBadgeEl) {
            if (ticket.rma_clonado_de) {
                cloneBadgeEl.textContent = `⎘ Clonado de ${ticket.rma_clonado_de}`;
                cloneBadgeEl.classList.remove('hidden');
            } else { cloneBadgeEl.classList.add('hidden'); }
        }
        if (ticket.reingreso_garantia && cloneBadgeEl) {
            cloneBadgeEl.insertAdjacentHTML('beforebegin',
                `<span class="px-2.5 py-1 rounded-full text-xs font-bold bg-amber-100 text-amber-800" title="El mismo equipo volvió dentro de la garantía de la reparación">↩ Reingreso en garantía de ${ticket.rma_reingreso_de || 'una reparación anterior'}</span>`);
        }
        const relContainer = document.getElementById('detail-related-container');
        const relLink      = document.getElementById('related-ticket-link');
        const unlinkBtn    = document.getElementById('unlink-related-btn');
        if (relContainer) {
            if (ticket.rma_relacionado) {
                relContainer.classList.remove('hidden');
                if (relLink)   { relLink.textContent = ticket.rma_relacionado; relLink.dataset.rmaId = ticket.ticket_relacionado; }
                if (unlinkBtn) {
                    const canEdit = auth.getUser()?.role !== 'cliente';
                    unlinkBtn.classList.toggle('hidden', !canEdit);
                }
            } else { relContainer.classList.add('hidden'); }
        }

        // ── Feature 3: Edit fields card (tech/admin) ──────────────────────
        const editCard = document.getElementById('edit-fields-card');
        const clientPdf = document.getElementById('client-pdf-btn-wrap');

        // Management panel (tech/admin)
        const user = auth.getUser();
        const mgmtCard = document.getElementById('mgmt-card');
        if (user.role === 'tecnico' || user.role === 'administrador') {
            mgmtCard.classList.remove('hidden');
            if (editCard) { editCard.classList.remove('hidden'); if (clientPdf) clientPdf.classList.add('hidden'); }
            // Load dynamic plantillas for the template buttons
            if (this._plantillasCache.length) this._renderDiagTemplates(this._plantillasCache);
            else this.loadAdminPlantillas();
            // Load dynamic estados for the status select
            if (this._estadosCache.length) this._rebuildStatusSelect(this._estadosCache);
            else this.loadAdminEstados().then(() => {
                // El estado del ticket puede no estar entre las opciones de fábrica: se elige al llegar la lista
                const sel = document.getElementById('update-status');
                if (sel && this.currentTicketId === ticket.id) sel.value = mgmtCard.dataset.origEstado;
            });
            // Show edit description button for tech/admin
            document.getElementById('edit-description-btn')?.classList.remove('hidden');
            document.getElementById('update-status').value    = ticket.estado;
            document.getElementById('update-diagnostic').value = '';
            document.getElementById('update-tags').value       = '';
            // ── Store original values for dirty-checking on save ──────────────
            mgmtCard.dataset.origEstado  = ticket.estado;
            mgmtCard.dataset.origTecnico = ticket.tecnico_asignado ?? '';
            this._conectarFechaCompra(ticket);
            this.loadPartsSelect();   // sin esperar: los comentarios y el historial no dependen de los selects
            this.toggleShippingFields(null);   // se muestra al elegir "Enviado al cliente" (gestion.js)
            const techContainer = document.getElementById('assign-tech-container');
            if (user.role === 'administrador') {
                techContainer.classList.remove('hidden');
                this.loadTecnicosSelect(ticket.tecnico_asignado);
            } else {
                techContainer.classList.add('hidden');
            }
        } else {
            mgmtCard.classList.add('hidden');
            if (editCard) editCard.classList.add('hidden');
            if (clientPdf) clientPdf.classList.remove('hidden');
        }

        skeleton.list('comment-list', 3);
        skeleton.list('history-list', 2);
        this.loadComments(ticket.id);
        this.loadAttachments(ticket.id);
        this.loadHistory(ticket.id);
        this.switchTab('comments');

        // ── Budget card ──────────────────────────────────────────────────────
        if (typeof Budget !== 'undefined') {
            Budget.initPresupuestoCard(ticket.id, user.role, ticket.producto_id);
        }
        // ── Recepción: checklist, firmas y fotos de ingreso ──────────────────
        if (typeof Recepcion !== 'undefined') Recepcion.cargarDetalle(ticket);
        if (typeof Encuesta !== 'undefined') Encuesta.cargarDetalle(ticket);
        if (typeof Tiempo !== 'undefined') { Tiempo.cargarDetalle(ticket.id); Tiempo.chip(); }
        if (typeof Ubic !== 'undefined') Ubic.cargarDetalle(ticket);
        if (typeof Envios !== 'undefined') Envios.cargarDetalle(ticket);
    },

    // ── Comments / History / Attachments ───────────────────────────────────

    /** Una lista del detalle que no se pudo cargar: mensaje y botón para volver a pedirla. */
    _errorLista(listaId, ticketId, titulo, reintentar) {
        const el = document.getElementById(listaId);
        if (!el || this.currentTicketId != ticketId) return;
        el.innerHTML = components.vacio({ icono: 'alerta', titulo, chico: true, acciones: [{ texto: 'Reintentar' }] });
        el.querySelector('button').addEventListener('click', () => { skeleton.list(listaId, 2); reintentar(); });
    },

    async loadComments(ticketId) {
        try {
            const comments = await api.getComments(ticketId);
            if (ui.currentTicketId != ticketId) return;   // ya se navegó a otro ticket
            document.getElementById('comment-list').innerHTML = comments.length
                ? comments.map(components.comment).join('')
                : components.commentEmptyState();
        } catch (err) {
            console.error(err);
            this._errorLista('comment-list', ticketId, 'No se pudieron cargar los comentarios.', () => this.loadComments(ticketId));
        }
    },

    async loadHistory(ticketId) {
        try {
            const history = await api.getTicketHistory(ticketId);
            if (ui.currentTicketId != ticketId) return;
            document.getElementById('history-list').innerHTML = history.length
                ? history.map(components.historyEntry).join('')
                : '<p class="text-gray-400 italic text-sm py-4">Sin cambios registrados.</p>';
        } catch (err) {
            console.error(err);
            this._errorLista('history-list', ticketId, 'No se pudo cargar el historial.', () => this.loadHistory(ticketId));
        }
    },

    async loadAttachments(ticketId) {
        try {
            const res = await api.getAttachments(ticketId);
            if (ui.currentTicketId != ticketId) return;
            const atts    = Array.isArray(res) ? res : (res.adjuntos || []);
            const storage = res.storage || null;
            const user    = auth.getUser();
            const role    = user?.role || '';

            const listEl = document.getElementById('attachment-list');
            if (listEl) {
                listEl.innerHTML = atts.length
                    ? atts.map(a => components.attachmentItem(a, ticketId, role)).join('')
                    : '<p class="text-gray-400 italic text-sm py-2">Sin archivos adjuntos.</p>';

                // Wire download buttons
                listEl.querySelectorAll('.adj-download-btn').forEach(btn => {
                    btn.addEventListener('click', async () => {
                        try {
                            await api.downloadAttachment(ticketId, parseInt(btn.dataset.adjId), btn.dataset.filename);
                        } catch (err) { toast.error(err.message); }
                    });
                });

                // Wire delete buttons
                listEl.querySelectorAll('.adj-delete-btn').forEach(btn => {
                    btn.addEventListener('click', async () => {
                        const adjId = parseInt(btn.dataset.adjId);
                        const ok = await confirmDialog(
                            '¿Eliminar archivo?',
                            'El archivo será eliminado permanentemente.',
                            'Eliminar'
                        );
                        if (!ok) return;
                        try {
                            await api.deleteAttachment(ticketId, adjId);
                            toast.success('Archivo eliminado.');
                            this.loadAttachments(ticketId);
                        } catch (err) { toast.error(err.message); }
                    });
                });
            }

            // Update storage bar
            const barWrap = document.getElementById('attachment-storage-bar');
            if (barWrap) {
                barWrap.classList.remove('hidden');
                const used  = storage?.used_mb  ?? 0;
                const limit = storage?.limit_mb ?? 10;
                const pct   = Math.min(100, (used / limit) * 100);
                const labelEl = document.getElementById('attachment-storage-label');
                const fillEl  = document.getElementById('attachment-storage-fill');
                if (labelEl) labelEl.textContent = `${used.toLocaleString(I18N.locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} / ${limit.toLocaleString(I18N.locale)} MB`;
                if (fillEl) {
                    fillEl.style.width = pct + '%';
                    fillEl.className = 'h-1.5 rounded-full transition-all ' +
                        (pct > 80 ? 'bg-red-500' : pct > 50 ? 'bg-yellow-500' : 'bg-blue-500');
                }
            }
        } catch (err) {
            console.error('loadAttachments:', err);
            this._errorLista('attachment-list', ticketId, 'No se pudieron cargar los archivos adjuntos.', () => this.loadAttachments(ticketId));
        }
    },

    switchTab(tab) {
        ['comments', 'history'].forEach(k => {
            const isActive = k === tab;
            document.getElementById(`${k}-container`)?.classList.toggle('hidden', !isActive);
            const btn = document.getElementById(`tab-${k}`);
            if (btn) {
                btn.classList.toggle('border-blue-600', isActive);
                btn.classList.toggle('text-blue-600',   isActive);
                btn.classList.toggle('border-transparent', !isActive);
                btn.classList.toggle('text-gray-500',   !isActive);
                this._marcarPestana(btn, isActive);
            }
        });
    },

    // ── Selects ────────────────────────────────────────────────────────────

    async loadProductsSelect() {
        try {
            const products = await api.request('/products/');
            const select = document.getElementById('tk-producto-id');
            if (!select) return;
            select.innerHTML = '<option value="">Elegí un producto...</option>'
                + products.map(p => `<option value="${p.id}">${esc(p.marca)} ${esc(p.modelo)} (${esc(p.categoria)})</option>`).join('');
        } catch (err) { console.error(err); }
    },

    async loadPartsSelect() {
        // Se toman antes de esperar: si la pantalla se redibujó, una respuesta vieja no pisa a la nueva
        const partSelect = document.getElementById('update-part');
        const tagSelects = ['update-tags', 'ef-add-tag'].map(id => document.getElementById(id));
        try {
            const [parts, tags] = await Promise.all([
                this._lista60s('repuestos', () => api.getParts()),
                this._lista60s('etiquetas', () => api.getTags()),
            ]);
            if (partSelect) {
                partSelect.innerHTML = '<option value="">Ninguno / Sin repuestos</option>'
                    + parts.map(p => `<option value="${p.id}" ${p.stock <= 0 ? 'disabled' : ''}>${esc(p.nombre)} (${p.stock} disp.)</option>`).join('');
            }
            // Populate both tag selects from the same source
            tagSelects.forEach(sel => {
                if (!sel) return;
                sel.innerHTML = '<option value="">Elegí una etiqueta...</option>'
                    + tags.map(t => `<option value="${esc(t.nombre)}" style="color:${colorSeguro(t.color)}">${esc(t.nombre)}</option>`).join('');
            });
        } catch (err) { console.error(err); }
    },

    async loadTecnicosSelect(currentId) {
        const select = document.getElementById('assign-tech');
        try {
            const techs = await this._lista60s('tecnicos', () => api.getTecnicos());
            if (!select) return;
            select.innerHTML = '<option value="">Sin asignar</option>'
                + techs.map(t => `<option value="${t.id}" ${t.id === currentId ? 'selected' : ''}>${esc(t.nombre)}</option>`).join('');
        } catch (err) { console.error(err); }
    },

    /** Transporte y tracking: solo mientras se está por marcar "Enviado al cliente" (ver gestion.js). */
    toggleShippingFields(status) {
        document.getElementById('shipping-info-fields')?.classList.toggle('hidden', status !== 'Enviado al cliente');
    },

    // ── Users management ───────────────────────────────────────────────────

    _usersCache: [],

    async loadUsers() {
        await this.showSection('users');
        skeleton.tableRows('user-list-body', 4, 6);
        try {
            this._usersCache = await api.getUsers();
            this.renderUsers();
        } catch (err) { toast.error(err.message); }
    },

    renderUsers() {
        const rol    = document.getElementById('user-filter-rol')?.value || '';
        const activo = document.getElementById('user-filter-activo')?.value;
        let users = this._usersCache;
        if (rol)    users = users.filter(u => u.rol === rol);
        if (activo !== '' && activo !== undefined && activo !== null)
            users = users.filter(u => String(u.activo) === activo);
        const tbody = document.getElementById('user-list-body');
        if (tbody) tbody.innerHTML = users.length
            ? users.map(components.userRow).join('')
            : components.vacioFila(6, { icono: 'buscar', titulo: 'No hay usuarios con esos filtros.', chico: true, acciones: [{ texto: 'Limpiar filtros', limpiar: true }] });
    },

    // Los botones "Editar" pasan solo el id (antes iba el usuario entero como JSON
    // dentro del onclick: un nombre con comillas podía romperlo e inyectar código)
    openUserEditModalById(id) {
        const u = [...(this._adminUsersCache || []), ...(this._usersCache || [])].find(x => x.id === id);
        if (u) this.openUserEditModal(u);
    },

    openUserEditModal(u) {
        if (typeof u === 'string') u = JSON.parse(u);
        document.getElementById('user-edit-id').value       = u.id;
        document.getElementById('user-edit-avatar').textContent = u.nombre?.charAt(0)?.toUpperCase() || u.username?.charAt(0)?.toUpperCase();
        document.getElementById('user-edit-username').textContent   = u.username;
        document.getElementById('user-edit-email-display').textContent = u.email || 'Sin email';
        // Populate editable profile fields
        const nombreInput    = document.getElementById('user-edit-nombre');
        const emailInput     = document.getElementById('user-edit-email');
        const telefonoInput  = document.getElementById('user-edit-telefono');
        if (nombreInput)   nombreInput.value   = u.nombre   || '';
        if (emailInput)    emailInput.value    = u.email    || '';
        if (telefonoInput) telefonoInput.value = u.telefono || '';
        // Reset temp password display
        document.getElementById('temp-pw-display')?.classList.add('hidden');
        document.getElementById('temp-pw-value').textContent = '';

        // Set role radio
        const radios = document.querySelectorAll('input[name="user-rol"]');
        radios.forEach(r => { r.checked = r.value === u.rol; });
        this._updateRolDescription(u.rol);

        // Set activo toggle
        this._userEditActivo = u.activo !== false;
        this._updateActivoToggle();

        // Lock admin principal
        const isAdmin = u.username === 'admin';
        radios.forEach(r => r.disabled = isAdmin);
        document.getElementById('toggle-activo-btn').disabled = isAdmin;

        document.getElementById('user-edit-modal').classList.remove('hidden');
    },

    _userEditActivo: true,

    _updateActivoToggle() {
        const btn   = document.getElementById('toggle-activo-btn');
        const knob  = document.getElementById('toggle-activo-knob');
        const label = document.getElementById('activo-label');
        const sub   = document.getElementById('activo-sublabel');
        if (!btn) return;
        btn.setAttribute('aria-checked', String(!!this._userEditActivo));
        if (this._userEditActivo) {
            btn.className  = 'relative inline-flex h-6 w-11 items-center rounded-full transition-colors bg-green-500';
            knob.className = 'inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform translate-x-6';
            label.textContent = 'Cuenta habilitada';
            sub.textContent   = 'El usuario puede iniciar sesión';
        } else {
            btn.className  = 'relative inline-flex h-6 w-11 items-center rounded-full transition-colors bg-gray-300';
            knob.className = 'inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform translate-x-1';
            label.textContent = 'Cuenta deshabilitada';
            sub.textContent   = 'El usuario no puede iniciar sesión';
        }
    },

    _updateRolDescription(rol) {
        const descs = {
            cliente:       'Puede crear tickets y ver el estado de sus propias solicitudes.',
            tecnico:       'Puede gestionar tickets, cambiar estados y registrar diagnósticos.',
            administrador: 'Acceso total: gestión de usuarios, productos, repuestos y estadísticas.',
        };
        const el = document.getElementById('rol-description');
        if (el) el.textContent = descs[rol] || '';
    },

    // ── Parts management ───────────────────────────────────────────────────

    async loadPartsManagement() {
        await this.showSection('parts');
        skeleton.tableRows('parts-list-body', 4, 6);
        try {
            const parts = await api.getParts();
            this._partsCache = parts;
            document.getElementById('parts-list-body').innerHTML = parts.length
                ? parts.map(components.partRow).join('')
                : components.vacioFila(6, { icono: 'chip', titulo: 'No hay repuestos cargados',
                    texto: 'Cargá los repuestos que usás para descontarlos del stock y presupuestarlos.',
                    acciones: document.getElementById('new-part-btn') ? [{ texto: 'Nuevo repuesto', clic: 'new-part-btn' }] : [] });
        } catch (err) { toast.error(err.message); }
    },

    openNewPartForm() { this._abrirFormRepuesto(null); },

    /** Carga TODOS los campos del formulario (con `null`, vacíos): el que se saltea queda con lo del repuesto anterior. */
    _abrirFormRepuesto(part) {
        const poner = (campo, valor) => { const el = document.getElementById(`part-form-${campo}`); if (el) el.value = valor ?? ''; };
        poner('id', part?.id);
        poner('nombre', part?.nombre);
        poner('codigo', part?.codigo);
        poner('proveedor', part?.proveedor);
        poner('categoria', part?.categoria);
        poner('stock', part?.stock ?? 0);
        poner('stock-minimo', part?.stock_minimo ?? 0);
        poner('precio', part?.precio ?? 0);
        poner('motivo', '');
        document.getElementById('part-form-stock').dataset.visto = part ? part.stock : '';
        this.motivoDelStock();
        this._sugerirCategorias();
        document.getElementById('part-form-title').innerText = part ? 'Editar Repuesto' : 'Nuevo Repuesto';
        if (typeof Ubic !== 'undefined') Ubic.llenarSelect('part-form-ubicacion', part?.ubicacion_id ?? null);
        document.getElementById('parts-form-modal').classList.remove('hidden');
    },

    /** «¿Por qué cambia el stock?» aparece solo al editar y si se tocó el número. */
    motivoDelStock() {
        const stock = document.getElementById('part-form-stock');
        const cambio = stock.dataset.visto !== '' && stock.value !== '' && stock.value !== stock.dataset.visto;
        document.getElementById('part-form-motivo-caja').classList.toggle('hidden', !cambio);
    },

    /** Las categorías que ya usan los repuestos cargados. Sin ninguno, queda la lista de ejemplo. */
    _sugerirCategorias() {
        const lista = document.getElementById('part-categoria-list');
        const partes = [...this._partsCache, ...(this._adminPartsCache || [])];   // pantalla Repuestos y Administración
        const usadas = [...new Set(partes.map(p => (p.categoria || '').trim()).filter(Boolean))].sort((a, b) => a.localeCompare(b));
        if (usadas.length) lista.replaceChildren(...usadas.map(c => new Option(c, c)));
    },

    async openEditPartForm(id) {
        // Refresh cache if empty (e.g. user navigated directly to parts page)
        if (this._partsCache.length === 0) {
            try {
                this._partsCache = await api.getParts();
            } catch (err) {
                toast.error('No se pudo cargar el repuesto.');
                return;
            }
        }
        const part = this._partsCache.find(p => p.id === id);
        if (!part) {
            toast.error('Repuesto no encontrado.');
            return;
        }
        this._abrirFormRepuesto(part);
    },

    // ── Products management ───────────────────────────────────────────────────

    _productsCache: [],

    async loadProducts() {
        await this.showSection('products');
        skeleton.tableRows('product-list-body', 4, 5);
        skeleton.cards('product-category-cards', 4);
        try {
            this._productsCache = await api.getProducts();
            this._buildCategoryFilter();
            this.filterProducts();
        } catch (err) { toast.error(err.message); }
    },

    _buildCategoryFilter() {
        const cats = [...new Set(this._productsCache.map(p => p.categoria))].sort();
        const sel = document.getElementById('product-filter-categoria');
        if (!sel) return;
        sel.innerHTML = '<option value="">Todas las categorías</option>'
            + cats.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');

        const cards = document.getElementById('product-category-cards');
        if (!cards) return;
        const counts = {};
        this._productsCache.forEach(p => { counts[p.categoria] = (counts[p.categoria] || 0) + 1; });
        cards.innerHTML = cats.map(c => components.productCategoryCard(c, counts[c])).join('');
    },

    filterProducts() {
        const q    = (document.getElementById('product-search-input')?.value || '').toLowerCase();
        const cat  = document.getElementById('product-filter-categoria')?.value || '';
        let prods  = this._productsCache;
        if (q)   prods = prods.filter(p => `${p.marca} ${p.modelo} ${p.categoria}`.toLowerCase().includes(q));
        if (cat) prods = prods.filter(p => p.categoria === cat);
        const tbody = document.getElementById('product-list-body');
        if (tbody) tbody.innerHTML = prods.length
            ? prods.map(components.productRow).join('')
            : (this._productsCache?.length
                ? components.vacioFila(5, { icono: 'buscar', titulo: 'No hay productos con esos criterios.', acciones: [{ texto: 'Limpiar filtros', limpiar: true }] })
                : components.vacioFila(5, { icono: 'notebook', titulo: 'Todavía no hay productos', texto: 'Marca, modelo y garantía de lo que reparás.',
                                            acciones: [{ texto: 'Nuevo producto', clic: 'admin-new-product-btn' }] }));
    },

    openNewProductForm() {
        ['product-form-id','product-form-marca','product-form-modelo','product-form-categoria','product-form-nroparte'].forEach(id => {
            const el = document.getElementById(id);
            if (el) el.value = '';
        });
        const g = document.getElementById('product-form-garantia');
        if (g) g.value = '12';
        document.getElementById('product-form-title').textContent = 'Nuevo Producto';
        document.getElementById('product-form-modal').classList.remove('hidden');
    },

    async openEditProductForm(id) {
        if (this._productsCache.length === 0) {
            try { this._productsCache = await api.getProducts(); } catch (e) { toast.error(I18N.t('No se pudo cargar el producto.') + ' ' + e.message); return; }
        }
        const p = this._productsCache.find(x => x.id === id);
        if (!p) { toast.error('Producto no encontrado.'); return; }
        document.getElementById('product-form-id').value        = p.id;
        document.getElementById('product-form-marca').value     = p.marca;
        document.getElementById('product-form-modelo').value    = p.modelo;
        document.getElementById('product-form-categoria').value = p.categoria;
        document.getElementById('product-form-garantia').value  = p.periodo_garantia_meses;
        document.getElementById('product-form-nroparte').value  = p.numero_parte || '';
        document.getElementById('product-form-title').textContent = 'Editar Producto';
        document.getElementById('product-form-modal').classList.remove('hidden');
    },

    // ── Search page ────────────────────────────────────────────────────────────

    _searchQuery: '',
    _searchFilter: '',
    _searchResults: [],

    async initFavorites() {
        await this.showSection('favorites');
        const container = document.getElementById('fav-list-container');
        try {
            const tickets = await api.getFavorites();
            if (!tickets.length) {
                container.innerHTML = components.vacio({ icono: 'estrella', titulo: 'No tenés tickets favoritos todavía.',
                    texto: 'Marcá un ticket con la estrella para verlo aquí.', acciones: [{ texto: 'Volver al listado', clic: 'back-to-list' }] });
                return;
            }
            container.innerHTML = tickets.map(t => {
                return `
                <div class="bg-white rounded-xl border border-gray-100 shadow-sm p-5 flex items-center justify-between gap-4 hover:shadow-md transition cursor-pointer fav-ticket-row"
                     data-ticket-id="${t.id}">
                    <div class="flex-1 min-w-0">
                        <div class="flex items-center gap-2 flex-wrap">
                            <span class="font-mono font-bold text-blue-700">${esc(t.numero_rma)}</span>
                            ${components.statusBadge(t.estado)}
                        </div>
                        <p class="text-sm text-gray-700 mt-0.5 font-medium truncate">${esc(t.producto)}</p>
                        <p class="text-xs text-gray-400">${esc(t.usuario_nombre || '—')} · ${new Date(t.fecha_creacion).toLocaleDateString(I18N.locale)}</p>
                    </div>
                    <button type="button" class="fav-remove-btn shrink-0 text-yellow-400 hover:text-gray-300 text-2xl transition"
                        data-ticket-id="${t.id}" title="Quitar de favoritos">${icono('estrella', 'w-6 h-6', { relleno: true })}</button>
                </div>`;
            }).join('');

            container.querySelectorAll('.fav-ticket-row').forEach(row => {
                row.addEventListener('click', async e => {
                    if (e.target.closest('.fav-remove-btn')) return;
                    const id = parseInt(row.dataset.ticketId);
                    try {
                        const ticket = await api.getTicket(id);
                        await this.showTicketDetail(ticket);
                    } catch (e) { toast.error(I18N.t('No se pudo cargar el ticket.') + ' ' + e.message); }
                });
            });

            container.querySelectorAll('.fav-remove-btn').forEach(btn => {
                btn.addEventListener('click', async e => {
                    e.stopPropagation();
                    const id = parseInt(btn.dataset.ticketId);
                    try {
                        await api.removeFavorite(id);
                        await this.initFavorites();
                        toast.deshacer('Quitado de favoritos.', async () => { await api.addFavorite(id); await ui.initFavorites(); });
                    } catch (err) { toast.error(err.message); }
                });
            });
        } catch (err) {
            container.innerHTML = `<p class="text-red-400 text-sm text-center py-8">Error al cargar favoritos.</p>`;
        }
    },

    async loadSearchPage(query = '') {
        await this.showSection('search');
        const input = document.getElementById('search-page-input');
        if (input) input.value = query;
        this._searchQuery  = query;
        this._searchFilter = '';
        if (query) await this.runSearch(query);
    },

    async runSearch(q) {
        if (!q || q.length < 2) return;
        this._searchQuery = q;
        const container = document.getElementById('search-results-page');
        if (container) container.innerHTML = Array.from({length:4}).map(() =>
            `<div class="bg-white rounded-xl border p-5"><div class="skeleton h-4 w-48 rounded mb-3"></div><div class="skeleton h-5 w-64 rounded mb-2"></div><div class="skeleton h-3 w-32 rounded"></div></div>`
        ).join('');
        try {
            this._searchResults = await api.searchGlobal(q);
            this.renderSearchResults();
        } catch (err) { toast.error(err.message); }
    },

    renderSearchResults() {
        const f = this._searchFilter;
        const results = f ? this._searchResults.filter(t => t.estado === f) : this._searchResults;
        const count = document.getElementById('search-result-count');
        if (count) count.textContent = `${results.length} resultado${results.length !== 1 ? 's' : ''}`;
        const container = document.getElementById('search-results-page');
        if (!container) return;
        container.innerHTML = results.length
            ? results.map(components.searchResultRow).join('')
            : `<div class="text-center py-16 text-gray-400">
                <svg class="w-12 h-12 mx-auto mb-3 text-gray-200" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5" d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"/>
                </svg>
                <p class="font-semibold">Sin resultados para "${esc(this._searchQuery)}"</p>
                <p class="text-sm mt-1">Probá con otro término o eliminá el filtro de estado.</p>
               </div>`;
    },

    // ── Advanced stats ─────────────────────────────────────────────────────

    async loadAdvancedStats() {
        try {
            const [stats, estados] = await Promise.all([
                api.request('/tickets/stats/dashboard'),
                this._estadosCache.length ? this._estadosCache : api.getEstadosConfig().catch(() => []),
            ]);
            if (!stats) return;
            document.querySelectorAll('[data-stat-admin]').forEach(components.siCargo);
            if (!this._estadosCache.length) this._estadosCache = estados;
            const promedio = document.getElementById('avg-repair-time');
            promedio.innerText = stats.cerrados ? `${Number(stats.tiempo_promedio_reparacion_horas).toLocaleString(I18N.locale)}h` : '—';
            promedio.nextElementSibling.innerText = stats.cerrados ? 'Tiempo prom. reparación' : 'Todavía no hay reparaciones cerradas';
            // Sin datos: un mensaje en lugar del gráfico vacío
            const vacio = (id, texto) => {
                const caja = document.getElementById(id)?.parentElement;
                if (caja) caja.innerHTML = `<div class="h-full flex items-center justify-center text-center text-sm text-gray-400 px-4">${texto}</div>`;
            };

            ['myChart1','myChart2','myChart3'].forEach(k => {
                if (window[k] instanceof Chart) window[k].destroy();
            });

            const opts = { responsive: true, maintainAspectRatio: false, animation: false };
            // Leyenda a la derecha, con puntos: entra entera en la tarjeta (abajo se cortaba)
            // Nombres largos: recortados con "…" (el nombre completo queda en el tooltip)
            const corto = (s, n = 16) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
            const leyenda = { position: 'right', labels: { usePointStyle: true, pointStyle: 'circle', boxWidth: 7, boxHeight: 7, padding: 8, font: { size: 11 },
                generateLabels: ch => Chart.overrides.doughnut.plugins.legend.labels.generateLabels(ch).map(l => ({ ...l, text: corto(l.text, 15) })) } };

            // Los colores son los de Administración → Estados; estos quedan de respaldo
            const colorEstado = Object.fromEntries(this._estadosCache.map(e => [e.valor, e.color]));
            const stateColors = {
                'Nuevo': '#3b82f6', 'En revisión': '#f59e0b', 'Aprobado para RMA': '#10b981',
                'Equipo recibido': '#6366f1', 'En diagnóstico': '#06b6d4', 'En reparación': '#8b5cf6',
                'Esperando repuestos': '#f97316', 'Reparado': '#14b8a6',
                'Enviado al cliente': '#0ea5e9', 'Cerrado': '#6b7280', 'Cancelado': '#ef4444',
            };
            const stateLabels = Object.keys(stats.tickets_por_estado);
            const stateData   = Object.values(stats.tickets_por_estado);
            const stateBgs    = stateLabels.map(l => colorEstado[l] || stateColors[l] || '#94a3b8');
            if (!stateData.length) vacio('chart-states', 'Todavía no hay tickets');
            else {
            window.myChart1 = new Chart(document.getElementById('chart-states').getContext('2d'), {
                type: 'doughnut',
                data: {
                    labels: stateLabels.map(l => I18N.tr(l)),
                    datasets: [{ data: stateData, backgroundColor: stateBgs, borderWidth: 2 }]
                },
                options: { ...opts, cutout: '62%', plugins: { legend: leyenda } },
            });
            }
            if (!Object.keys(stats.fallas_por_producto).length) vacio('chart-products', 'Sin fallas registradas');
            else {
            window.myChart2 = new Chart(document.getElementById('chart-products').getContext('2d'), {
                type: 'bar',
                data: { labels: Object.keys(stats.fallas_por_producto).map(l => l === 'Otros' || l === 'Sin producto' ? I18N.tr(l) : l), datasets: [{ label: I18N.tr('Fallas'), data: Object.values(stats.fallas_por_producto), backgroundColor: '#3b82f6', borderRadius: 4, maxBarThickness: 18 }] },
                options: { ...opts, indexAxis: 'y', plugins: { legend: { display: false } },
                    scales: { y: { grid: { display: false }, ticks: { font: { size: 11 }, callback(v) { return corto(this.getLabelForValue(v)); } } },
                              x: { beginAtZero: true, ticks: { precision: 0, font: { size: 10 } }, grid: { color: 'rgba(148,163,184,.2)' } } } },
            });
            }
            if (!Object.keys(stats.tickets_por_tecnico).length) vacio('chart-techs', 'Ningún ticket asignado a un técnico todavía');
            else {
            window.myChart3 = new Chart(document.getElementById('chart-techs').getContext('2d'), {
                type: 'doughnut',
                data: { labels: Object.keys(stats.tickets_por_tecnico), datasets: [{ data: Object.values(stats.tickets_por_tecnico), backgroundColor: ['#f59e0b','#10b981','#3b82f6','#8b5cf6','#ef4444'], borderWidth: 2 }] },
                options: { ...opts, cutout: '62%', plugins: { legend: leyenda } },
            });
            }
        } catch (err) {
            console.error(err);
            document.querySelectorAll('[data-stat-admin]').forEach(el => components.noCargo(el, () => this.loadAdvancedStats()));
        }
    },

    // ── Helpers ────────────────────────────────────────────────────────────

    setLoading(btnId, isLoading) {
        const btn = document.getElementById(btnId);
        if (!btn) return;
        if (isLoading) {
            btn.dataset.original = btn.innerText;
            btn.innerText = 'Cargando...';
            btn.disabled  = true;
            btn.classList.add('opacity-50', 'cursor-not-allowed');
        } else {
            btn.innerText = btn.dataset.original || 'Enviar';
            btn.disabled  = false;
            btn.classList.remove('opacity-50', 'cursor-not-allowed');
        }
    },
};

// Botón Atrás/Adelante entre el panel y la sección Tickets (#lista…)
window.addEventListener('popstate', () => {
    if (!auth.isLoggedIn() || !ui._esTaller()) return;
    const enLista = location.hash.startsWith('#lista');
    if (enLista && !document.getElementById('tickets-section') && !document.getElementById('detail-section')) ui.abrirTickets({ historial: false });
    else if (!enLista && document.getElementById('tickets-section')) ui.initDashboard();
});

// Una pantalla que no se pudo cargar y que nadie avisó (los botones del menú no esperan el resultado)
window.addEventListener('unhandledrejection', e => {
    if (!e.reason?.pantalla) return;
    e.preventDefault();
    toast.error(e.reason.message);
});
