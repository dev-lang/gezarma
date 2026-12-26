/**
 * ui-admin.js — Pantalla de Administración: pestañas, usuarios, productos, repuestos,
 * plantillas, estados, etiquetas, movimientos de stock y seguridad.
 * Se suma al objeto `ui` (js/ui.js, que se carga antes): `this` sigue siendo `ui`.
 */
Object.assign(ui, {
    // ── Admin panel ────────────────────────────────────────────────────────────

    _adminUsersCache:   [],
    _adminPartsCache:   [],
    _adminProductsCache:[],
    _adminActiveTab: 'users',

    // Cada pestaña pide sus datos la primera vez que se abre. Lo ya pedido se anota acá mientras
    // dure la visita: al volver a entrar a Administración se empieza de cero.
    _adminPedidos: new Map(),   // dato → promesa

    // Qué datos usa cada pestaña (las que no están se cargan solas: ver adminSwitchTab)
    _adminDatosDe: {
        users: ['users'], products: ['products'], parts: ['parts'],
        stock: ['stock', 'parts'],   // los repuestos llenan los filtros y la reposición
        tags: ['tags'], plantillas: ['plantillas'], estados: ['estados'], seguridad: ['seguridad'],
    },

    // Cómo se trae cada dato y dónde se pinta (columnas: es una tabla). Devolver false = no se pudo.
    _adminDatos: {
        users: { lista: 'admin-user-list-body', columnas: 8, async traer() {
            ui._adminUsersCache = await api.getUsers();
            ui._adminContador('admin-user-count', ui._adminUsersCache);
            ui.adminRenderUsers();
        } },
        products: { lista: 'admin-product-list-body', columnas: 5, async traer() {
            ui._adminProductsCache = await api.getProducts();
            ui._adminContador('admin-product-count', ui._adminProductsCache);
            ui.adminBuildProductCats();
            ui.adminRenderProducts();
        } },
        parts: { lista: 'admin-parts-list-body', columnas: 8, async traer() {
            ui._adminPartsCache = await api.getParts();
            ui._adminContador('admin-parts-count', ui._adminPartsCache);
            ui.adminRenderParts();
            ui.adminCheckStockAlerts(ui._adminPartsCache);
            ui.populateStockFilters();
        } },
        stock: { lista: 'admin-stock-list-body', columnas: 9, async traer() {
            ui._stockHistoryCache = await api.getStockHistory();
            ui.renderStockHistory(ui._stockHistoryCache);
        } },
        tags:       { lista: 'admin-tags-list',       traer: () => ui.loadAdminTags() },
        plantillas: { lista: 'admin-plantillas-list', traer: () => ui.loadAdminPlantillas() },
        estados:    { lista: 'admin-estados-list',    traer: () => ui.loadAdminEstados() },
        seguridad:  { traer: () => ui.loadAdminSeguridad() },   // avisa sola si algo falla
    },

    _adminContador(id, lista) {
        const el = document.getElementById(id);   // puede no estar: se salió antes de que llegara
        if (el) el.textContent = lista.length;
    },

    /** Pide un dato una sola vez por visita. Nunca rechaza: si falla, se avisa en su lista y se puede reintentar. */
    _adminPedir(dato) {
        const pedidos = this._adminPedidos;
        if (pedidos.has(dato)) return pedidos.get(dato);
        const { lista, columnas, traer } = this._adminDatos[dato];
        if (columnas) skeleton.tableRows(lista, 4, columnas);
        else if (lista) skeleton.list(lista, 3);
        const promesa = traer().catch(e => { console.warn(`Administración (${dato}):`, e); return false; }).then(ok => {
            if (ok !== false || pedidos.get(dato) !== promesa) return;
            pedidos.delete(dato);   // la próxima vez que se abra la pestaña se vuelve a pedir
            if (pedidos === this._adminPedidos) this._adminError(dato);
        });
        pedidos.set(dato, promesa);
        return promesa;
    },

    _adminError(dato) {
        const { lista, columnas } = this._adminDatos[dato];
        // Se reintenta la pestaña abierta: Stock, además de lo suyo, usa los repuestos
        components.noCargo(document.getElementById(lista), () => this._adminCargarPestana(this._adminActiveTab),
            'No se pudo cargar la lista.', { columnas, entero: true });
    },

    _adminCargarPestana(tab) {
        return Promise.all((this._adminDatosDe[tab] || []).map(dato => this._adminPedir(dato)));
    },

    /** Entra a Administración. Termina cuando la pestaña tiene sus datos (lo esperan guia.js y navegacion.js). */
    async loadAdminPanel(tab = 'users') {
        await this.showSection('admin');
        this._adminPedidos = new Map();
        // El número del menú aparece al abrir su pestaña; hasta entonces no se ve la pastilla vacía
        ['admin-user-count', 'admin-product-count', 'admin-parts-count'].forEach(id =>
            document.getElementById(id)?.classList.add('empty:invisible'));
        await this.adminSwitchTab(tab);
    },

    /** Muestra una pestaña y pide sus datos si es la primera vez. Devuelve la promesa de esa carga. */
    adminSwitchTab(tab, { historial = true } = {}) {
        this._adminActiveTab = tab;
        toast.pantalla(`admin ${tab}`);
        if (historial && typeof Nav !== 'undefined') Nav.seccionAbierta(tab);
        if (typeof Nav !== 'undefined') Nav.marcarLetras();
        document.querySelectorAll('.admin-tab-btn').forEach(btn => {
            const isActive = btn.dataset.tab === tab;
            btn.classList.toggle('active-tab', isActive);
            if (isActive) btn.setAttribute('aria-current', 'page'); else btn.removeAttribute('aria-current');
            if (isActive && window.innerWidth < 1024) btn.scrollIntoView({ block: 'nearest', inline: 'center' });
        });
        document.querySelectorAll('.admin-tab-content').forEach(el => {
            el.classList.toggle('hidden', !el.id.endsWith(tab));
        });
        const cargas = [this._adminCargarPestana(tab)];
        // Estas pestañas se cargan solas, cada vez que se abren
        if (tab === 'plantillas-presupuesto' && typeof Budget !== 'undefined') {
            Budget.initPlantillasPresupuesto();
        }
        if (tab === 'finanzas' && typeof Budget !== 'undefined') {
            Budget.initFinancialStats();
        }
        if (tab === 'ajustes' && typeof Ajustes !== 'undefined') {
            cargas.push(Ajustes.cargar());
        }
        if (tab === 'proveedores' && typeof Proveedores !== 'undefined') Proveedores.cargar();
        if (tab === 'bi' && typeof BI !== 'undefined') BI.cargar();
        if (tab === 'pedidos' && typeof Pedidos !== 'undefined') {
            Pedidos.cargar();
        }
        if (tab === 'ubicaciones' && typeof Ubic !== 'undefined') Ubic.cargarAdmin();
        if (tab === 'parts' && typeof Ubic !== 'undefined') { Ubic.conectarRepuestos(); Ubic.filtroRepuestos(); }
        if (tab === 'backups' && typeof Backups !== 'undefined') Backups.cargar();
        if (tab === 'registro' && typeof Auditoria !== 'undefined') cargas.push(Auditoria.cargar());
        return Promise.all(cargas);
    },

    // ── Admin: Users ──────────────────────────────────────────────────────────

    adminRenderUsers() {
        const rol    = document.getElementById('admin-user-filter-rol')?.value || '';
        const activo = document.getElementById('admin-user-filter-activo')?.value;
        let users = this._adminUsersCache;
        if (rol)    users = users.filter(u => u.rol === rol);
        if (activo !== '' && activo !== undefined && activo !== null)
            users = users.filter(u => String(u.activo) === activo);
        const tbody = document.getElementById('admin-user-list-body');
        if (!tbody) return;
        tbody.innerHTML = users.length
            ? users.map(u => components.adminUserRow(u)).join('')
            : components.vacioFila(8, { icono: 'buscar', titulo: 'No hay usuarios con esos filtros.', acciones: [{ texto: 'Limpiar filtros', limpiar: true }] });
    },

    // ── Admin: Products ───────────────────────────────────────────────────────

    adminBuildProductCats() {
        const cats = {};
        this._adminProductsCache.forEach(p => { cats[p.categoria] = (cats[p.categoria]||0)+1; });
        // Sugerencias del formulario: las del rubro (Ajustes → Taller) y las que ya se usan
        api.request('config/ajustes/publicos').then(pub => {
            const dl = document.getElementById('categoria-list');
            const todas = [...new Set([...(pub.producto_categorias || []), ...Object.keys(cats)])];
            if (dl && todas.length) dl.innerHTML = todas.map(c => `<option value="${esc(c)}">`).join('');
        }).catch(() => {});
        const sel = document.getElementById('admin-product-filter-cat');
        if (sel) {
            sel.innerHTML = '<option value="">Todas las categorías</option>'
                + Object.keys(cats).sort().map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
        }
        const pills = document.getElementById('admin-product-cats');
        if (pills) {
            pills.innerHTML = Object.entries(cats).sort().map(([c,n]) =>
                `<button data-cat="${esc(c)}" onclick="document.getElementById('admin-product-filter-cat').value=this.dataset.cat; ui.adminRenderProducts();"
                    class="px-3 py-1 rounded-full text-xs font-semibold bg-green-50 text-green-700 hover:bg-green-100 transition border border-green-200">
                    ${esc(c)} <span class="opacity-60">${n}</span>
                </button>`
            ).join('') || '<span class="text-xs text-gray-400 italic">Sin categorías</span>';
        }
    },

    adminRenderProducts() {
        const q   = (document.getElementById('admin-product-search')?.value || '').toLowerCase();
        const cat = document.getElementById('admin-product-filter-cat')?.value || '';
        let prods = this._adminProductsCache;
        if (q)   prods = prods.filter(p => `${p.marca} ${p.modelo} ${p.categoria}`.toLowerCase().includes(q));
        if (cat) prods = prods.filter(p => p.categoria === cat);
        const tbody = document.getElementById('admin-product-list-body');
        if (!tbody) return;
        tbody.innerHTML = prods.length
            ? prods.map(p => components.adminProductRow(p)).join('')
            : (this._adminProductsCache?.length
                ? components.vacioFila(5, { icono: 'buscar', titulo: 'Sin resultados.', chico: true, acciones: [{ texto: 'Limpiar filtros', limpiar: true }] })
                : components.vacioFila(5, { icono: 'notebook', titulo: 'Todavía no hay productos', texto: 'Marca, modelo y garantía de lo que reparás.',
                                            chico: true, acciones: [{ texto: 'Nuevo producto', clic: 'admin-new-product-btn' }] }));
    },

    openAdminEditProduct(id) {
        const p = this._adminProductsCache.find(x => x.id === id);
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

    // ── Admin: Parts ──────────────────────────────────────────────────────────

    adminRenderParts() {
        const q = (document.getElementById('admin-parts-search')?.value || '').toLowerCase();
        let parts = this._adminPartsCache;
        if (q) parts = parts.filter(p => `${p.codigo} ${p.nombre} ${p.proveedor} ${p.ubicacion_ruta || ''}`.toLowerCase().includes(q));
        if (typeof Ubic !== 'undefined') parts = Ubic.filtrar(parts);
        const tbody = document.getElementById('admin-parts-list-body');
        if (!tbody) return;
        tbody.innerHTML = parts.length
            ? parts.map(p => components.adminPartRow(p)).join('')
            : `<tr><td colspan="8" class="px-5 py-10 text-center text-gray-400 italic text-sm">Sin resultados.</td></tr>`;
        if (typeof Ubic !== 'undefined') Ubic.pintarSeleccion();
    },

    /** Vuelve a pedir los repuestos (después de un cambio en lote) */
    async recargarRepuestosAdmin() {
        this._adminPartsCache = await api.getParts();
        document.getElementById('admin-parts-count').textContent = this._adminPartsCache.length;
        this.adminRenderParts();
    },

    adminCheckStockAlerts(parts) {
        const low = parts.filter(p => p.stock <= 3);
        const alertBox = document.getElementById('admin-parts-alerts');
        const alertMsg = document.getElementById('admin-parts-alert-msg');
        if (!alertBox || !alertMsg) return;
        if (low.length > 0) {
            alertMsg.textContent = `${low.length} repuesto${low.length>1?'s':''} con stock bajo (≤3 unidades): ${low.map(p=>p.nombre).join(', ')}`;
            alertBox.classList.remove('hidden');
        } else {
            alertBox.classList.add('hidden');
        }
    },

    openAdminEditPart(id) {
        const part = this._adminPartsCache.find(p => p.id === id);
        if (!part) { toast.error('Repuesto no encontrado.'); return; }
        this._abrirFormRepuesto(part);
    },

    // ── Admin: Plantillas CRUD ───────────────────────────────────────────────

    _plantillasCache: [],

    async loadAdminPlantillas() {
        try {
            const list = await api.getPlantillas();
            this._plantillasCache = list;
            this.renderAdminPlantillas(list);
            // Also refresh diagnosis template buttons in any open detail
            this._renderDiagTemplates(list);
        } catch(e) { console.warn('Error cargando plantillas:', e); return false; }
    },

    renderAdminPlantillas(list) {
        const el = document.getElementById('admin-plantillas-list');
        if (!el) return;
        el.innerHTML = list.length
            ? list.map(p => components.plantillaRow(p)).join('')
            : components.vacio({ icono: 'documento', titulo: 'No hay plantillas definidas.', texto: 'Textos de diagnóstico que se cargan con un click.', chico: true,
                                 acciones: [{ texto: 'Nueva plantilla', clic: 'admin-new-plantilla-btn' }] });
        el.querySelectorAll('.plantilla-edit-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                document.getElementById('plantilla-form-id').value     = btn.dataset.id;
                document.getElementById('plantilla-form-nombre').value = btn.dataset.nombre;
                document.getElementById('plantilla-form-texto').value  = btn.dataset.texto;
                document.getElementById('plantilla-form-orden').value  = btn.dataset.orden;
                document.getElementById('plantilla-form-container').classList.remove('hidden');
            });
        });
        el.querySelectorAll('.plantilla-del-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                confirmDialog(`¿Eliminar plantilla "${btn.dataset.nombre}"?`, '', 'Eliminar')
                    .then(ok => { if (ok) ui._deletePlantilla(parseInt(btn.dataset.id)); });
            });
        });
    },

    _renderDiagTemplates(list) {
        const cont = document.getElementById('diag-templates-container');
        if (!cont) return;
        // Keep the label span, replace the rest
        cont.innerHTML = '<span class="text-[10px] text-gray-400 font-semibold uppercase mr-1 self-center">Plantillas:</span>'
            + list.map(p => components.plantillaBtn(p)).join('');
        cont.querySelectorAll('.diag-template').forEach(btn => {
            btn.addEventListener('click', () => {
                const f = document.getElementById('update-diagnostic');
                if (!f) return;
                f.value = f.value.trim() ? f.value.trim() + '\n\n' + btn.dataset.text : btn.dataset.text;
                f.dispatchEvent(new Event('input', { bubbles: true }));   // habilita "Guardar diagnóstico"
                f.focus();
            });
        });
    },

    async _deletePlantilla(id) {
        try { await api.deletePlantilla(id); await this.loadAdminPlantillas(); toast.success('Plantilla eliminada.'); }
        catch(e) { toast.error(e.message); }
    },

    // ── Admin: Estados CRUD ──────────────────────────────────────────────────

    _estadosCache: [],

    async loadAdminEstados() {
        try {
            const list = await api.getEstadosConfig();
            this._estadosCache = list;
            this.renderAdminEstados(list);
            // Rebuild the status select in the ticket detail
            this._rebuildStatusSelect(list);
        } catch(e) { console.warn('Error cargando estados:', e); return false; }
    },

    renderAdminEstados(list) {
        const el = document.getElementById('admin-estados-list');
        if (!el) return;
        el.innerHTML = list.length
            ? list.map(s => components.estadoRow(s)).join('')
            : '<p class="px-5 py-8 text-gray-400 italic text-sm">No hay estados configurados.</p>';
        el.querySelectorAll('.estado-edit-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                document.getElementById('estado-form-id').value       = btn.dataset.id;
                document.getElementById('estado-form-valor').value    = btn.dataset.valor;
                document.getElementById('estado-form-etiqueta').value = btn.dataset.etiqueta;
                document.getElementById('estado-form-color').value    = btn.dataset.color;
                document.getElementById('estado-form-orden').value    = btn.dataset.orden;
                document.getElementById('estado-form-activo').checked = btn.dataset.activo === 'true';
                document.getElementById('estado-form-final').checked  = btn.dataset.final === 'true';
                document.getElementById('estado-form-container').classList.remove('hidden');
            });
        });
        el.querySelectorAll('.estado-del-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                confirmDialog(`¿Eliminar estado "${btn.dataset.etiqueta}"?`,
                    'Solo se puede eliminar si no hay tickets con este estado.', 'Eliminar')
                    .then(ok => { if (ok) ui._deleteEstado(parseInt(btn.dataset.id)); });
            });
        });
    },

    _rebuildStatusSelect(list) {
        const sel = document.getElementById('update-status');
        if (!sel) return;
        const current = sel.value;
        const active = list.filter(s => s.activo);
        sel.innerHTML = active.map(s =>
            `<option value="${esc(s.valor)}" ${s.valor === current ? 'selected' : ''}>${esc(s.etiqueta)}</option>`
        ).join('');
    },

    async _deleteEstado(id) {
        try { await api.deleteEstado(id); await this.loadAdminEstados(); toast.success('Estado eliminado.'); }
        catch(e) { toast.error(e.message); }
    },

    // ── Admin: Tags CRUD ──────────────────────────────────────────────────────

    _tagsCache: [],

    async loadAdminTags() {
        try {
            const tags = await api.getTags();
            this._tagsCache = tags;
            this.renderAdminTags(tags);
            // Also update ef-add-tag in detail view if present
            const efSel = document.getElementById('ef-add-tag');
            if (efSel) {
                efSel.innerHTML = '<option value="">Agregar etiqueta...</option>' +
                    tags.map(t => `<option value="${esc(t.nombre)}">${esc(t.nombre)}</option>`).join('');
            }
        } catch(e) { console.warn('Error cargando etiquetas:', e); return false; }
    },

    renderAdminTags(tags) {
        const container = document.getElementById('admin-tags-list');
        if (!container) return;
        container.innerHTML = tags.length
            ? tags.map(t => components.tagCard(t)).join('')
            : `<div class="col-span-3">${components.vacio({ icono: 'etiqueta', titulo: 'No hay etiquetas definidas.', chico: true,
                                                         acciones: [{ texto: 'Nueva etiqueta', clic: 'admin-new-tag-btn' }] })}</div>`;
        container.querySelectorAll('.tag-edit-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                document.getElementById('tag-form-id').value     = btn.dataset.id;
                document.getElementById('tag-form-nombre').value = btn.dataset.nombre;
                document.getElementById('tag-form-color').value  = btn.dataset.color;
                document.getElementById('tag-form-container').classList.remove('hidden');
                document.getElementById('tag-form-nombre').focus();
            });
        });
        container.querySelectorAll('.tag-del-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                confirmDialog(`¿Eliminar etiqueta "${btn.dataset.nombre}"?`,
                    'Se eliminará de todos los tickets que la tengan asignada.')
                    .then(ok => { if (ok) ui._deleteTag(parseInt(btn.dataset.id)); });
            });
        });
    },

    async _deleteTag(id) {
        try { await api.deleteTag(id); await this.loadAdminTags(); toast.success('Etiqueta eliminada.'); }
        catch(e) { toast.error(e.message); }
    },

    // ── Admin: Stock History ─────────────────────────────────────────────────

    _stockHistoryCache: [],

    async loadStockHistory(repuestoId = null) {
        try {
            const data = await api.getStockHistory(repuestoId ? repuestoId : null);
            this._stockHistoryCache = data;
            // Apply categoria client-side filter if selected
            const catSel  = document.getElementById('admin-stock-filter-cat');
            const cat     = catSel?.value || null;
            const parts   = this._adminPartsCache || [];
            let filtered  = data;
            if (cat) {
                const ids = new Set(parts.filter(p => (p.categoria || 'General') === cat).map(p => p.id));
                filtered = data.filter(m => ids.has(m.repuesto_id));
            }
            this.renderStockHistory(filtered);
        } catch(e) { toast.error(I18N.t('No se pudo cargar el historial.') + ' ' + e.message); }
    },

    async populateStockFilters() {
        const parts = this._adminPartsCache || [];
        const partSel = document.getElementById('admin-stock-filter-part');
        if (partSel) {
            partSel.innerHTML = '<option value="">Todos los repuestos</option>'
                + parts.map(p => `<option value="${p.id}">${esc(p.nombre)}</option>`).join('');
        }
        const catSel = document.getElementById('admin-stock-filter-cat');
        if (catSel) {
            const cats = [...new Set(parts.map(p => p.categoria || 'General'))].sort();
            catSel.innerHTML = '<option value="">Todas las categorías</option>'
                + cats.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
        }
    },

    renderStockHistory(movs) {
        const tbody = document.getElementById('admin-stock-list-body');
        if (!tbody) return;
        if (!movs.length) {
            tbody.innerHTML = `<tr><td colspan="9" class="px-4 py-10 text-center text-gray-400 italic text-sm">Sin movimientos registrados.</td></tr>`;
            return;
        }
        tbody.innerHTML = movs.map(m => components.stockMovRow(m)).join('');
        tbody.querySelectorAll('.stock-edit-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
                const nota = btn.dataset.nota || '';
                const id   = parseInt(btn.dataset.id);
                const newNota = await promptDialog('Editar nota del movimiento', nota);
                if (newNota !== null) ui._updateStockMov(id, newNota);
            });
        });
        tbody.querySelectorAll('.stock-del-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const id = parseInt(btn.dataset.id);
                confirmDialog('¿Anular este movimiento?', 'Se registra un movimiento inverso y, si era de un ticket o un pedido, se corrige también ahí.', 'Anular')
                    .then(ok => { if (ok) ui._deleteStockMov(id); });
            });
        });
    },

    async _updateStockMov(id, nota) {
        try { await api.updateStockMovimiento(id, nota); await this.loadStockHistory(); toast.success('Nota actualizada.'); }
        catch(e) { toast.error(e.message); }
    },

    async _deleteStockMov(id) {
        try {
            const { precio_catalogo: p } = await api.deleteStockMovimiento(id);
            if (p && await confirmDialog(I18N.t('¿Corregir también el precio de compra?'),
                I18N.t('El catálogo todavía tiene {0}, el precio de la recepción que anulaste. El anterior era {1}.', precioARS(p.actual), precioARS(p.sugerido)),
                I18N.t('Volver a {0}', precioARS(p.sugerido)), { peligro: false, cancelLabel: I18N.t('Dejarlo así') })) await api.corregirPrecio(p.repuesto_id, p.sugerido);
            const updated = await api.getParts();
            this._adminPartsCache = updated;
            this.adminRenderParts(); this.adminCheckStockAlerts(updated);
            await this.loadStockHistory();
            toast.success('Movimiento anulado y stock corregido.');
        } catch(e) { toast.error(e.message); }
    },

    // ── Admin: Seguridad / Rate limit ──────────────────────────────────────────
    async loadAdminSeguridad() {
        try {
            const configs = await api.getConfigSistema();
            const container = document.getElementById('rate-limit-config-cards');
            if (!container) return;
            container.innerHTML = configs.map(c => `
                <div class="bg-white border border-gray-100 shadow rounded-xl p-5">
                    <p class="text-[10px] font-bold text-gray-400 uppercase mb-1">${esc(c.label)}</p>
                    <div class="flex items-center gap-2 mt-2">
                        <input type="number" min="1"
                            id="rl-${c.clave}"
                            value="${esc(c.valor)}"
                            class="w-full px-3 py-2 border rounded-md text-sm focus:ring-2 focus:ring-blue-500 outline-none">
                        <button type="button"
                            data-clave="${c.clave}"
                            class="rl-save-btn flex-shrink-0 px-3 py-2 bg-blue-600 text-white rounded-md text-xs font-bold hover:bg-blue-700 transition">
                            Guardar
                        </button>
                    </div>
                    <p class="text-[10px] text-gray-400 mt-1">Default: ${c.default}</p>
                </div>
            `).join('');

            // Attach save handlers
            container.querySelectorAll('.rl-save-btn').forEach(btn => {
                btn.addEventListener('click', async () => {
                    const clave = btn.dataset.clave;
                    const val   = document.getElementById(`rl-${clave}`)?.value;
                    try {
                        await api.updateConfigSistema(clave, val);
                        toast.success('Configuración guardada.');
                    } catch(e) { toast.error(e.message); }
                });
            });
        } catch(e) { console.warn('Error cargando config seguridad:', e); }

        // Load attempts
        await this._loadLoginAttempts();

        // Bind buttons
        const refreshBtn = document.getElementById('refresh-attempts-btn');
        if (refreshBtn) refreshBtn.addEventListener('click', () => this._loadLoginAttempts());
        const clearAllBtn = document.getElementById('clear-all-attempts-btn');
        if (clearAllBtn) clearAllBtn.addEventListener('click', async () => {
            if (!await confirmDialog('¿Limpiar todos los intentos fallidos?', 'Se borra el registro de intentos de ingreso.', 'Limpiar')) return;
            await api.clearLoginAttempts();
            await this._loadLoginAttempts();
            toast.success('Intentos fallidos borrados.');
        });
    },

    async _loadLoginAttempts() {
        const list = document.getElementById('login-attempts-list');
        if (!list) return;
        try {
            const rows = await api.getLoginAttempts();
            if (!rows.length) {
                list.innerHTML = '<p class="text-gray-400 italic">Sin intentos fallidos recientes.</p>';
                return;
            }
            // Por conexión y usuario; una cuenta o una conexión entera aparecen solo si están bloqueadas
            const quien = r => {
                const u = r.usuario ? `<span translate="no">${esc(r.usuario)}</span>` : esc(I18N.t('usuario que no existe'));
                if (r.tipo === 'cuenta') return `${u} <span class="font-normal text-xs">· ${esc(I18N.t('desde cualquier conexión'))}</span>`;
                if (r.tipo === 'conexion') return `<span class="font-mono" translate="no">${esc(r.ip)}</span> <span class="font-normal text-xs">· ${esc(I18N.t('con cualquier usuario'))}</span>`;
                return `${u} <span class="font-mono font-normal text-xs" translate="no">· ${esc(r.ip)}</span>`;
            };
            list.innerHTML = rows.map((r, i) => `
                <div class="flex items-center justify-between gap-3 bg-red-50 border border-red-100 px-4 py-2 rounded-lg">
                    <div class="min-w-0 break-words">
                        <span class="font-bold text-red-700">${quien(r)}</span>
                        <span class="block text-xs text-red-700">${esc(I18N.t('Intentos fallidos: {0}', r.intentos))}${r.bloqueado
                            ? ` · <strong>${esc(I18N.t('bloqueado {0} min más', Math.ceil(r.restante / 60)))}</strong>` : ''}</span>
                    </div>
                    <button type="button" data-fila="${i}"
                        class="unblock-ip-btn text-xs text-red-600 hover:text-red-800 font-semibold border border-red-200 px-2 py-1 rounded hover:bg-red-100 transition">
                        ${esc(I18N.t(r.bloqueado ? 'Desbloquear' : 'Limpiar'))}
                    </button>
                </div>
            `).join('');
            list.querySelectorAll('.unblock-ip-btn').forEach(btn => {
                btn.addEventListener('click', async () => {
                    const { ip, clave, bloqueado } = rows[btn.dataset.fila];
                    try { await api.clearLoginAttempts({ ip, usuario: clave }); } catch (err) { toast.error(err.message); return; }
                    await this._loadLoginAttempts();
                    toast.success(I18N.t(bloqueado ? 'Desbloqueado: ya puede probar de nuevo.' : 'Intentos fallidos borrados.'));
                });
            });
        } catch(e) { list.innerHTML = '<p class="text-red-600 italic">Error cargando datos.</p>'; }
    },
});
