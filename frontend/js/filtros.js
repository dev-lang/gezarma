/**
 * filtros.js — Filtros de la lista de tickets (y del tablero), para el taller.
 *
 *   «Rápidos · N»  menú con casillas: filtros con nombre que se combinan entre sí,
 *                  con su contador (GET tickets/filtros/rapidos, con los demás filtros).
 *   «Filtros · N»  panel desplegable con técnico, prioridad, cliente, categoría,
 *                  producto, garantía, fecha de ingreso, días en el taller, ubicación
 *                  y etiqueta; se aplican solos.
 *   Fila de chips  lo que está aplicado, cada uno con su ✕, «4 de 175», Limpiar y Exportar.
 *
 * El estado se guarda en la dirección (#lista?prioridad=Alta&rapido=mios; sección Tickets) para poder
 * pasar el link, y en el navegador para volver a la misma lista. Los filtros los aplica
 * el servidor (services/filtros.py): la lista, los chips de estado, el tablero y la
 * exportación usan los mismos.
 */
const Filtros = (() => {
    const $ = id => document.getElementById(id);
    const T = s => esc(I18N.t(s));
    const CLAVE = 'gezarma-filtros';
    const LISTAS = ['prioridad', 'rapido'];
    const CAMPOS = ['estado', 'tecnico', 'prioridad', 'cliente', 'categoria', 'producto', 'garantia', 'etiqueta',
                    'ubicacion', 'ingreso', 'desde', 'hasta', 'dias_min', 'rapido', 'q'];
    const vacio = () => ({ estado: '', tecnico: '', prioridad: [], cliente: '', categoria: '', producto: '', garantia: '',
                           etiqueta: '', ubicacion: '', ingreso: '', desde: '', hasta: '', dias_min: '', rapido: [], q: '' });
    let F = vacio();
    let activo = false;              // solo el taller (el cliente ve sus tickets sin estos filtros)
    let opciones = null, rapidos = [], rapidosFallo = false, menuAbierto = false, panelAbierto = false, conFechas = false;
    let totalGeneral = null, totalFiltrado = null;

    // ── Estado ↔ parámetros / dirección / navegador ──────────────────────────
    function params({ sin = [] } = {}) {
        const p = {};
        for (const k of CAMPOS) {
            if (sin.includes(k)) continue;
            const v = F[k];
            if (Array.isArray(v) ? v.length : v !== '' && v != null) p[k] = Array.isArray(v) ? v.join(',') : v;
        }
        return p;
    }
    const hayFiltros = () => Object.keys(params()).length > 0;
    const cantidadPanel = () => Object.keys(params({ sin: ['estado', 'rapido', 'q'] }))
        .filter(k => !(k === 'hasta' && F.desde)).length;      // desde + hasta cuentan como uno

    function desdeTexto(qs) {
        const u = new URLSearchParams(qs), f = vacio();
        for (const k of CAMPOS) {
            const v = u.get(k);
            if (v == null) continue;
            f[k] = LISTAS.includes(k) ? v.split(',').filter(Boolean) : v;
        }
        return f;
    }

    function guardar() {
        const qs = new URLSearchParams(params()).toString();
        try { localStorage.setItem(CLAVE, qs); } catch { /* sin almacenamiento */ }
        // La dirección (#lista o #lista?filtros) es la de la sección Tickets: F5 o un link vuelven a lo mismo
        if (document.getElementById('tickets-section'))
            history.replaceState(history.state, '', location.pathname + location.search + '#lista' + (qs ? '?' + qs : ''));
    }

    function restaurar() {
        let qs = '';
        if (location.hash.startsWith('#lista?')) qs = location.hash.slice(7);
        else { try { qs = localStorage.getItem(CLAVE) || ''; } catch { /* */ } }
        F = desdeTexto(qs);
    }

    // ── Cambios ──────────────────────────────────────────────────────────────
    function cambiar(parcial) {
        Object.assign(F, parcial);
        if ('ingreso' in parcial && parcial.ingreso) { F.desde = ''; F.hasta = ''; conFechas = false; }
        if (('desde' in parcial || 'hasta' in parcial) && (F.desde || F.hasta)) F.ingreso = '';
        guardar();
        render();
        ui._lista.pagina = 0;
        ui.loadTickets();
        if (typeof Kanban !== 'undefined' && Kanban.visible?.()) Kanban.cargar();
    }

    function alternar(lista, valor) {
        const a = F[lista].includes(valor) ? F[lista].filter(v => v !== valor) : [...F[lista], valor];
        cambiar({ [lista]: a });
    }

    /** Saca los filtros (el estado elegido en los chips queda, salvo con todo = true). */
    function limpiar(todo = false) { const estado = F.estado; F = vacio(); if (!todo) F.estado = estado; conFechas = false; cambiar({}); }

    // ── Datos ────────────────────────────────────────────────────────────────
    async function cargarOpciones() {
        if (opciones && !opciones.fallo) return opciones;
        try { opciones = await api.request('tickets/filtros/opciones'); }
        catch { opciones = { tecnicos: [], prioridades: ['Urgente', 'Alta', 'Normal', 'Baja'], categorias: [], etiquetas: [], ubicaciones: [], fallo: true }; }
        return opciones;
    }

    async function contar() {
        if (!activo) return;
        try {
            rapidos = await api.request('tickets/filtros/rapidos?' + new URLSearchParams(params({ sin: ['rapido'] })));
            rapidosFallo = false;
        } catch { rapidosFallo = true; }         // sin contadores: el menú sigue andando
        render();
    }

    /** Lo llama la lista después de cargar: totales para «4 de 175» y contadores de los rápidos. */
    function actualizarTotales(filtrado, general) {
        totalFiltrado = filtrado;
        if (general != null) totalGeneral = general;
        renderAplicados();
        if (Hoja.abierta()) Hoja.pintar();
        contar();
    }

    // ── Dibujo ───────────────────────────────────────────────────────────────
    const nombreRapido = id => (rapidos.find(r => r.id === id) || {}).nombre || id;
    const colorRapido = id => (rapidos.find(r => r.id === id) || {}).color || '#6b7280';

    function boton(attr, icono_, texto, n, abierto) {
        const on = n > 0 || abierto;
        return `<button type="button" ${attr} aria-expanded="${abierto}" aria-haspopup="true"
            class="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg text-sm font-semibold border transition whitespace-nowrap shrink-0
            ${on ? 'bg-blue-50 border-blue-600 text-blue-900' : 'bg-white border-gray-200 text-gray-700 hover:border-gray-400'}">
            ${icono(icono_, 'w-4 h-4')}<span>${T(texto)}</span>${n ? `<span class="tabular-nums">· ${n}</span>` : ''}
            ${attr.includes('rapidos') ? icono('abajo', 'w-3.5 h-3.5') : ''}</button>`;
    }

    function renderBarra() {
        const barra = $('filtros-barra');
        if (!barra) return;
        barra.classList.toggle('hidden', !activo);
        barra.classList.toggle('flex', activo);
        if (!activo) return;
        const visibles = rapidos.filter(r => r.activo || F.rapido.includes(r.id));
        barra.innerHTML = `
            <div class="relative max-sm:hidden">
                ${boton('data-filtros-rapidos', 'rayo', 'Rápidos', F.rapido.length, menuAbierto)}
                ${menuAbierto ? `<div role="menu" aria-label="${T('Filtros rápidos')}" data-menu-rapidos
                    class="absolute z-30 left-0 top-full mt-1 w-80 max-w-[calc(100vw-2rem)] bg-white border border-gray-200 rounded-xl shadow-lg p-2">
                    <p class="text-[11px] font-semibold text-gray-500 uppercase tracking-wider px-2 py-1.5">${T('Se combinan entre sí')}</p>
                    ${visibles.length ? visibles.map(r => {
                        const on = F.rapido.includes(r.id);
                        return `<label class="flex items-center gap-2.5 min-h-[36px] px-2 rounded-lg text-sm cursor-pointer hover:bg-gray-50 ${on ? 'bg-blue-50 font-semibold' : ''}">
                            <input type="checkbox" data-rapido="${esc(r.id)}" ${on ? 'checked' : ''} class="w-4 h-4 accent-blue-600">
                            <span class="w-2 h-2 rounded-full shrink-0" style="background:${esc(r.color)}"></span>
                            <span class="flex-1">${T(r.nombre)}</span><span class="text-xs text-gray-500 tabular-nums">${r.n}</span></label>`;
                    }).join('') : `<p class="text-sm text-gray-500 px-2 py-2">${T('Cargando…')}</p>`}
                    ${F.rapido.length ? `<div class="border-t border-gray-100 mt-1.5 pt-1.5 px-1">
                        <button type="button" data-rapidos-limpiar class="text-sm text-blue-700 hover:underline px-1 py-1.5">${T('Limpiar')}</button></div>` : ''}
                </div>` : ''}
            </div>
            ${boton('data-filtros-panel', 'filtro', 'Filtros', celular() ? cantidadPanel() + F.rapido.length : cantidadPanel(), panelAbierto)}`;
        if (rapidosFallo && !rapidos.length) {
            const menu = barra.querySelector('[data-menu-rapidos]');
            if (menu && !visibles.length) menu.lastElementChild.remove();        // el «Cargando…»
            components.noCargo(menu, contar);
        }
    }

    function pastilla(attr, valor, texto, on) {
        return `<button type="button" ${attr}="${esc(valor)}" aria-pressed="${on}"
            class="h-8 px-3 rounded-full text-sm font-medium border transition ${on ? 'bg-blue-600 border-blue-600 text-white' : 'bg-white border-gray-200 text-gray-700 hover:border-gray-400'}">${esc(texto)}</button>`;
    }

    function campo(etiqueta, html, extra = '') {
        return `<div class="flex flex-col gap-1.5 min-w-0 ${extra}"><span class="text-xs font-semibold text-gray-700">${T(etiqueta)}</span>${html}</div>`;
    }

    const claseControl = on => `h-9 w-full border rounded-lg px-2.5 text-sm ${on ? 'border-blue-600 bg-blue-50' : 'border-gray-300 bg-white'}`;

    function select(nombre, valor, items, todos, etiqueta) {
        return `<select data-filtro="${nombre}" class="${claseControl(!!valor)}" aria-label="${T(etiqueta)}">
            <option value="">${T(todos)}</option>
            ${items.map(([v, t]) => `<option value="${esc(v)}" ${String(v) === String(valor) ? 'selected' : ''}>${esc(t)}</option>`).join('')}
        </select>`;
    }

    function renderPanel() {
        const p = $('filtros-panel');
        if (!p) return;
        const ver = activo && panelAbierto;
        p.classList.toggle('hidden', !ver);
        if (!ver) return;
        if (!opciones) { p.innerHTML = `<div class="bg-white border border-gray-200 rounded-xl p-4 text-sm text-gray-500">${T('Cargando…')}</div>`; return; }
        const o = opciones;
        const tecnicos = [['yo', I18N.t('Yo')], ['ninguno', I18N.t('Sin asignar')], ...o.tecnicos.map(t => [t.id, t.nombre])];
        const PER = { hoy: 'Hoy', '7d': '7 días', '30d': '30 días', mes: 'Este mes' };
        const fechas = conFechas || F.desde || F.hasta;
        p.innerHTML = `<section aria-label="${T('Filtros')}" class="bg-white border border-gray-200 rounded-xl p-4 flex flex-col gap-3">
            <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-x-4 gap-y-3">
                ${campo('Técnico', select('tecnico', F.tecnico, tecnicos, 'Cualquiera', 'Técnico'))}
                ${campo('Prioridad', `<div class="flex flex-wrap gap-1.5">${o.prioridades.map(x => pastilla('data-prioridad', x, I18N.t(x), F.prioridad.includes(x))).join('')}</div>`)}
                ${campo('Cliente', `<input type="search" data-filtro-texto="cliente" value="${esc(F.cliente)}" placeholder="${T('Nombre, teléfono o email')}" class="${claseControl(!!F.cliente)}">`)}
                ${campo('Categoría', select('categoria', F.categoria, o.categorias.map(c => [c, c]), 'Todas', 'Categoría'))}
                ${campo('Fecha de ingreso', `<div class="flex flex-wrap items-center gap-1.5">
                    ${Object.entries(PER).map(([k, t]) => pastilla('data-ingreso', k, I18N.t(t), F.ingreso === k)).join('')}
                    ${pastilla('data-fechas', '1', I18N.t('Elegir fechas…'), !!fechas)}
                    ${fechas ? `<span class="inline-flex items-center gap-1.5">
                        <input type="date" data-filtro="desde" value="${esc(F.desde)}" aria-label="${T('Desde')}" class="h-8 border border-gray-300 rounded-lg px-2 text-sm">
                        <span class="text-gray-500 text-sm">–</span>
                        <input type="date" data-filtro="hasta" value="${esc(F.hasta)}" aria-label="${T('Hasta')}" class="h-8 border border-gray-300 rounded-lg px-2 text-sm"></span>` : ''}
                </div>`, 'sm:col-span-2')}
                ${campo('Garantía', `<div class="flex h-9 border border-gray-300 rounded-lg overflow-hidden" role="group">
                    ${[['', 'Todas'], ['si', 'Sí'], ['no', 'No']].map(([v, t], i) => `<button type="button" data-garantia="${v}" aria-pressed="${F.garantia === v}"
                        class="flex-1 text-sm ${i ? 'border-l border-gray-300' : ''} ${F.garantia === v ? 'bg-blue-600 text-white' : 'bg-white text-gray-700 hover:bg-gray-50'}">${T(t)}</button>`).join('')}
                </div>`)}
                ${campo('Días en el taller (más de)', `<input type="number" min="0" max="3650" inputmode="numeric" data-filtro-texto="dias_min" value="${esc(F.dias_min)}" placeholder="${T('Ej.: 7')}" class="${claseControl(!!F.dias_min)}">`)}
                ${campo('Producto', `<input type="search" data-filtro-texto="producto" value="${esc(F.producto)}" placeholder="${T('Marca o modelo')}" class="${claseControl(!!F.producto)}">`)}
                ${o.ubicaciones.length ? campo('Ubicación', select('ubicacion', F.ubicacion, o.ubicaciones.map(u => [u.id, u.ruta]), 'Cualquiera', 'Ubicación')) : ''}
                ${o.etiquetas.length ? campo('Etiqueta', select('etiqueta', F.etiqueta, o.etiquetas.map(e => [e.id, e.nombre]), 'Cualquiera', 'Etiqueta')) : ''}
            </div>
            <div class="flex flex-wrap items-center gap-2 border-t border-gray-100 pt-3">
                <span class="text-xs text-gray-500">${T('Los cambios se aplican solos')}</span>
                <span class="flex-1"></span>
                ${cantidadPanel() ? `<button type="button" data-panel-limpiar class="text-sm text-blue-700 hover:underline px-2 py-1">${T('Limpiar filtros')}</button>` : ''}
                <button type="button" data-panel-cerrar class="text-sm text-gray-600 hover:text-gray-900 px-2 py-1">${T('Cerrar')}</button>
            </div>
        </section>`;
        if (o.fallo) components.noCargo(p.firstElementChild, () => cargarOpciones().then(render), I18N.t('No se pudieron cargar los técnicos y las categorías'));
    }

    function chips() {
        const o = opciones || { tecnicos: [], ubicaciones: [], etiquetas: [] };
        const out = [];
        F.rapido.forEach(id => out.push({ quitar: { rapido: F.rapido.filter(x => x !== id) }, rapido: true, color: colorRapido(id), texto: I18N.t(nombreRapido(id)) }));
        const nombreTec = v => v === 'yo' ? I18N.t('Yo') : v === 'ninguno' ? I18N.t('Sin asignar') : (o.tecnicos.find(t => String(t.id) === String(v)) || {}).nombre || `#${v}`;
        if (F.tecnico) out.push({ quitar: { tecnico: '' }, campo: 'Técnico', texto: nombreTec(F.tecnico) });
        if (F.prioridad.length) out.push({ quitar: { prioridad: [] }, campo: 'Prioridad', texto: F.prioridad.map(p => I18N.t(p)).join(', ') });
        if (F.cliente) out.push({ quitar: { cliente: '' }, campo: 'Cliente', texto: F.cliente });
        if (F.categoria) out.push({ quitar: { categoria: '' }, campo: 'Categoría', texto: F.categoria });
        if (F.producto) out.push({ quitar: { producto: '' }, campo: 'Producto', texto: F.producto });
        if (F.garantia) out.push({ quitar: { garantia: '' }, campo: 'Garantía', texto: I18N.t(F.garantia === 'si' ? 'Sí' : 'No') });
        const PER = { hoy: 'hoy', '7d': 'últimos 7 días', '30d': 'últimos 30 días', mes: 'este mes' };
        if (F.ingreso) out.push({ quitar: { ingreso: '' }, campo: 'Ingreso', texto: I18N.t(PER[F.ingreso] || F.ingreso) });
        if (F.desde || F.hasta) {
            const f = d => d ? new Date(d + 'T12:00').toLocaleDateString(I18N.locale) : '…';
            out.push({ quitar: { desde: '', hasta: '' }, campo: 'Ingreso', texto: `${f(F.desde)} – ${f(F.hasta)}` });
        }
        if (F.dias_min) out.push({ quitar: { dias_min: '' }, campo: 'Días en el taller', texto: I18N.t('más de {0} días', F.dias_min) });
        if (F.ubicacion) out.push({ quitar: { ubicacion: '' }, campo: 'Ubicación', texto: (o.ubicaciones.find(u => String(u.id) === String(F.ubicacion)) || {}).ruta || `#${F.ubicacion}` });
        if (F.etiqueta) out.push({ quitar: { etiqueta: '' }, campo: 'Etiqueta', texto: (o.etiquetas.find(e => String(e.id) === String(F.etiqueta)) || {}).nombre || `#${F.etiqueta}` });
        return out;
    }

    let _chips = [];
    function renderAplicados() {
        const el = $('filtros-aplicados');
        if (!el) return;
        _chips = activo ? chips() : [];
        const ver = _chips.length > 0 || (activo && !!F.q);
        el.classList.toggle('hidden', !ver);
        el.classList.toggle('flex', ver);
        if (!ver) { el.innerHTML = ''; return; }
        const cuenta = totalFiltrado != null && totalGeneral != null
            ? `<span class="text-sm text-gray-600 tabular-nums ml-1">${esc(I18N.t('{0} de {1} tickets', totalFiltrado, totalGeneral))}</span>` : '';
        el.innerHTML = _chips.map((c, i) => c.rapido
            ? `<span class="inline-flex items-center gap-1.5 h-7 pl-2.5 pr-1 rounded-full text-xs font-semibold bg-indigo-100 text-indigo-900">
                <span class="w-2 h-2 rounded-full" style="background:${esc(c.color)}"></span>${esc(c.texto)}
                <button type="button" data-quitar="${i}" aria-label="${esc(I18N.t('Quitar {0}', c.texto))}" class="px-1.5 text-sm leading-none hover:text-red-700">×</button></span>`
            : `<span class="inline-flex items-center gap-1 h-7 pl-2.5 pr-1 rounded-lg text-xs border border-indigo-200 bg-indigo-50 text-indigo-900 max-w-full">
                <span class="truncate">${T(c.campo)}: <b class="font-semibold">${esc(c.texto)}</b></span>
                <button type="button" data-quitar="${i}" aria-label="${esc(I18N.t('Quitar {0}', I18N.t(c.campo)))}" class="px-1.5 text-sm leading-none hover:text-red-700">×</button></span>`).join('')
            + cuenta
            + `<button type="button" data-aplicados-limpiar class="text-sm text-blue-700 hover:underline px-1.5">${T('Limpiar todo')}</button>
               <span class="flex-1"></span>
               <button type="button" data-exportar="xlsx" class="text-sm text-gray-600 hover:text-gray-900 inline-flex items-center gap-1 px-1.5">${icono('descargar', 'w-4 h-4')}${T('Exportar lo filtrado')}</button>`;
    }



    // ── Celular: hoja de filtros que sube desde abajo ────────────────────────
    // Rápidos (con su punto de color y contador), estado, prioridad, técnico, fecha de ingreso,
    // garantía, cliente y producto. Cada toque se aplica; «Ver N tickets» cierra.
    const celular = () => window.matchMedia('(max-width: 639px)').matches;
    const Hoja = (() => {
        let ov = null, volver = null;
        const pill = (attr, valor, texto, on, punto, n) => `<button type="button" ${attr}="${esc(valor)}" aria-pressed="${on}"
            class="inline-flex items-center gap-1.5 h-10 px-3.5 rounded-full text-sm font-medium border whitespace-nowrap
            ${on ? 'bg-blue-50 border-blue-700 text-blue-900' : 'bg-white border-gray-200 text-gray-700'}">
            ${punto ? `<span class="w-2 h-2 rounded-full shrink-0 ${punto.startsWith('#') ? '' : punto}" ${punto.startsWith('#') ? `style="background:${esc(punto)}"` : ''}></span>` : ''}${esc(texto)}${n != null ? `<span class="text-xs opacity-75 tabular-nums">${n}</span>` : ''}</button>`;
        const grupo = (titulo, html) => `<div class="flex flex-col gap-2"><span class="text-sm font-semibold text-gray-700">${T(titulo)}</span><div class="flex flex-wrap gap-2">${html}</div></div>`;
        const colorEstado = e => ((components.statusClass(e) || '').match(/\btext-[a-z]+-\d00\b/) || ['text-gray-500'])[0].replace('text-', 'bg-');

        function contenido() {
            const o = opciones || { tecnicos: [], prioridades: [] };
            const PER = { hoy: 'Hoy', '7d': '7 días', '30d': '30 días', mes: 'Este mes' };
            const tecnicos = [['yo', I18N.t('Yo')], ['ninguno', I18N.t('Sin asignar')], ...o.tecnicos.map(t => [String(t.id), t.nombre])];
            const n = totalFiltrado ?? '…';
            return `<section role="dialog" aria-label="${T('Filtros')}" class="bg-white rounded-t-2xl w-full max-h-[92vh] flex flex-col">
                <div class="flex justify-center pt-2"><span class="w-10 h-1 rounded-full bg-gray-300"></span></div>
                <div class="flex items-center justify-between pl-5 pr-2 py-1">
                    <h2 class="text-lg font-bold text-gray-900">${T('Filtros')}</h2>
                    <button type="button" data-hoja-cerrar aria-label="${T('Cerrar')}" class="w-11 h-11 inline-flex items-center justify-center text-gray-500">${icono('x', 'w-5 h-5')}</button>
                </div>
                <div class="flex-1 min-h-0 overflow-y-auto px-5 pb-4 flex flex-col gap-5">
                    ${grupo('Rápidos', rapidos.filter(r => r.activo || F.rapido.includes(r.id)).map(r => pill('data-h-rapido', r.id, I18N.t(r.nombre), F.rapido.includes(r.id), r.color, r.n)).join(''))}
                    ${grupo('Estado', (ui._estadosOrden || []).map(e => pill('data-h-estado', e, I18N.t(e), F.estado === e, colorEstado(e))).join(''))}
                    ${grupo('Prioridad', o.prioridades.map(p => pill('data-h-prioridad', p, I18N.t(p), F.prioridad.includes(p))).join(''))}
                    ${grupo('Técnico', tecnicos.map(([v, t]) => pill('data-h-tecnico', v, t, String(F.tecnico) === v)).join(''))}
                    ${grupo('Fecha de ingreso', Object.entries(PER).map(([k, t]) => pill('data-h-ingreso', k, I18N.t(t), F.ingreso === k)).join(''))}
                    ${grupo('Garantía', [['', 'Todas'], ['si', 'Sí'], ['no', 'No']].map(([v, t]) => pill('data-h-garantia', v, I18N.t(t), F.garantia === v)).join(''))}
                    <label class="flex flex-col gap-2 text-sm font-semibold text-gray-700">${T('Cliente')}
                        <input type="search" data-h-texto="cliente" value="${esc(F.cliente)}" placeholder="${T('Nombre, teléfono o email')}" class="h-11 border border-gray-300 rounded-xl px-3 text-base font-normal"></label>
                    <label class="flex flex-col gap-2 text-sm font-semibold text-gray-700">${T('Producto')}
                        <input type="search" data-h-texto="producto" value="${esc(F.producto)}" placeholder="${T('Marca o modelo')}" class="h-11 border border-gray-300 rounded-xl px-3 text-base font-normal"></label>
                </div>
                <div class="flex gap-2.5 px-5 pt-3 pb-5 border-t border-gray-200">
                    <button type="button" data-hoja-limpiar class="h-12 px-4 rounded-xl border border-gray-300 bg-white text-base">${T('Limpiar')}</button>
                    <button type="button" data-hoja-ver class="flex-1 h-12 rounded-xl bg-blue-600 text-white text-base font-semibold">${esc(I18N.t('Ver {0} tickets', n))}</button>
                </div>
            </section>`;
        }

        function pintar() {
            if (!ov) return;
            const scroll = ov.querySelector('.overflow-y-auto')?.scrollTop || 0;
            const foco = document.activeElement?.dataset?.hTexto;
            ov.innerHTML = contenido();
            ov.querySelector('.overflow-y-auto').scrollTop = scroll;
            if (foco) { const i = ov.querySelector(`[data-h-texto="${foco}"]`); if (i) { i.focus(); i.setSelectionRange(i.value.length, i.value.length); } }
        }

        function cerrar() { ov?.remove(); ov = null; volver?.focus?.(); }

        function abrir() {
            volver = document.activeElement;
            ov = document.createElement('div');
            ov.className = 'fixed inset-0 z-50 bg-black/50 flex items-end';
            document.body.appendChild(ov);
            pintar();
            ov.addEventListener('click', e => {
                if (e.target === ov || e.target.closest('[data-hoja-cerrar],[data-hoja-ver]')) return cerrar();
                if (e.target.closest('[data-hoja-limpiar]')) return limpiar(true);
                const b = e.target.closest('button');
                if (!b) return;
                const d = b.dataset;
                if (d.hRapido) return alternar('rapido', d.hRapido);
                if (d.hEstado) return cambiar({ estado: F.estado === d.hEstado ? '' : d.hEstado });
                if (d.hPrioridad) return alternar('prioridad', d.hPrioridad);
                if (d.hTecnico) return cambiar({ tecnico: String(F.tecnico) === d.hTecnico ? '' : d.hTecnico });
                if (d.hIngreso) return cambiar({ ingreso: F.ingreso === d.hIngreso ? '' : d.hIngreso });
                if ('hGarantia' in d) return cambiar({ garantia: d.hGarantia });
            });
            let espera = null;
            ov.addEventListener('input', e => {
                const t = e.target.closest('[data-h-texto]');
                if (!t) return;
                clearTimeout(espera);
                espera = setTimeout(() => cambiar({ [t.dataset.hTexto]: t.value.trim() }), 500);
            });
            if (!rapidos.length) contar();
        }

        return { abrir, pintar, abierta: () => !!ov };
    })();

    // ── Buscador de la lista con atajos ──────────────────────────────────────
    // Texto libre → q (RMA, serie, producto, descripción, comentarios). Atajos que se vuelven filtros:
    //   @nombre → técnico · #urgente/#alta/… → prioridad · #etiqueta · estado:reparado · cliente:gómez
    //   serie:ABC / rma:0012 → texto · >7d → más de 7 días en el taller
    const Buscador = (() => {
        const norm = x => (x || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '');
        let input = null, caja = null, sugerencias = [], sel = 0, espera = null;
        const AYUDA = [['@', 'técnico'], ['#', 'prioridad o etiqueta'], ['estado:', 'estado'], ['cliente:', 'cliente'],
                       ['serie:', 'número de serie'], ['>7d', 'más de 7 días en el taller']];

        function token() {
            const pos = input.selectionStart ?? input.value.length;
            const antes = input.value.slice(0, pos);
            const m = antes.match(/(\S+)$/);
            return m ? { texto: m[1], ini: pos - m[1].length, fin: pos } : null;
        }

        function opcionesDe(tk) {
            if (!tk) return [];
            const o = opciones || { tecnicos: [], prioridades: [], etiquetas: [] };
            const t = tk.texto, low = norm(t);
            if (t.startsWith('@')) {
                const q = norm(t.slice(1));
                return [['yo', I18N.t('Yo')], ['ninguno', I18N.t('Sin asignar')], ...o.tecnicos.map(x => [String(x.id), x.nombre])]
                    .filter(([, n]) => norm(n).includes(q)).slice(0, 6)
                    .map(([v, n]) => ({ texto: n, tipo: I18N.t('Técnico'), aplicar: { tecnico: v } }));
            }
            if (t.startsWith('#')) {
                const q = norm(t.slice(1));
                return [...o.prioridades.filter(p => norm(p).startsWith(q) || norm(I18N.t(p)).startsWith(q))
                            .map(p => ({ texto: I18N.t(p), tipo: I18N.t('Prioridad'), aplicar: { prioridad: [...new Set([...F.prioridad, p])] } })),
                        ...o.etiquetas.filter(e => norm(e.nombre).includes(q))
                            .map(e => ({ texto: e.nombre, tipo: I18N.t('Etiqueta'), aplicar: { etiqueta: String(e.id) } }))].slice(0, 6);
            }
            if (low.startsWith('estado:')) {
                const q = norm(t.slice(7));
                return (ui._estadosOrden || []).filter(e => norm(e).includes(q) || norm(I18N.t(e)).includes(q)).slice(0, 6)
                    .map(e => ({ texto: I18N.t(e), tipo: I18N.t('Estado'), aplicar: { estado: e } }));
            }
            if (low.startsWith('cliente:') && t.length > 8)
                return [{ texto: t.slice(8), tipo: I18N.t('Cliente'), aplicar: { cliente: t.slice(8) } }];
            const dias = low.match(/^>(\d{1,4})d?$/);
            if (dias) return [{ texto: I18N.t('más de {0} días', dias[1]), tipo: I18N.t('Días en el taller'), aplicar: { dias_min: dias[1] } }];
            return [];
        }

        /** El texto libre (sin atajos; serie: y rma: se buscan como texto). */
        function textoLibre() {
            return input.value.split(/\s+/).filter(Boolean)
                .map(w => w.replace(/^(serie|rma):/i, ''))
                .filter(w => w && !/^[@#]/.test(w) && !/^(estado|cliente):/i.test(w) && !/^>\d+d?$/i.test(w))
                .join(' ');
        }

        function pintar() {
            if (document.activeElement !== input) { caja.classList.add('hidden'); input.setAttribute('aria-expanded', 'false'); return; }
            const tk = token();
            sugerencias = opcionesDe(tk);
            if (sel >= sugerencias.length) sel = 0;
            const ayuda = !input.value.trim();
            if (!sugerencias.length && !ayuda) { caja.classList.add('hidden'); input.setAttribute('aria-expanded', 'false'); return; }
            caja.innerHTML = sugerencias.length
                ? sugerencias.map((x, i) => `<button type="button" role="option" data-sug="${i}" aria-selected="${i === sel}"
                    class="w-full flex items-center gap-2.5 min-h-[38px] px-2.5 rounded-lg text-sm text-left ${i === sel ? 'bg-blue-50' : 'hover:bg-gray-50'}">
                    <span class="flex-1 min-w-0 truncate"><b class="font-semibold">${esc(x.texto)}</b></span>
                    <span class="text-xs text-gray-500">${esc(I18N.t('filtro «{0}»', x.tipo))}</span>
                    ${i === sel ? '<kbd class="text-[11px] font-mono bg-gray-100 border border-gray-300 rounded px-1">Enter</kbd>' : ''}</button>`).join('')
                : `<p class="text-[11px] font-semibold text-gray-500 uppercase tracking-wider px-2.5 pt-1.5 pb-1">${T('Atajos (opcionales: el texto libre busca igual)')}</p>
                   <div class="grid grid-cols-1 sm:grid-cols-2 gap-x-3 px-1 pb-1">${AYUDA.map(([k, d]) => `<button type="button" data-atajo="${esc(k)}"
                    class="flex items-center gap-2 min-h-[34px] px-1.5 rounded-lg text-sm text-left hover:bg-gray-50">
                    <kbd class="text-xs font-mono bg-gray-100 border border-gray-300 rounded px-1.5">${esc(k)}</kbd><span class="text-gray-700">${T(d)}</span></button>`).join('')}</div>`;
            caja.classList.remove('hidden');
            input.setAttribute('aria-expanded', 'true');
        }

        function aplicarSugerencia(i) {
            const x = sugerencias[i], tk = token();
            if (!x || !tk) return;
            input.value = (input.value.slice(0, tk.ini) + input.value.slice(tk.fin)).replace(/\s+/g, ' ').trimStart();
            caja.classList.add('hidden');
            cambiar({ ...x.aplicar, q: textoLibre() });
            input.focus();
        }

        function conectar() {
            const cont = $('filtros-buscar');
            if (!cont || cont.dataset.conectado) return;
            cont.dataset.conectado = '1';
            cont.innerHTML = `<label class="relative flex items-center">
                    <span class="absolute left-3 text-gray-500 pointer-events-none">${icono('buscar', 'w-4 h-4')}</span>
                    <input type="search" id="lista-buscar" role="combobox" aria-expanded="false" aria-controls="lista-buscar-sug" autocomplete="off"
                        placeholder="${T('Buscar en la lista… @técnico, #urgente, cliente:')}" aria-label="${T('Buscar en la lista')}"
                        class="h-10 w-full pl-9 pr-3 border border-gray-300 rounded-xl bg-white text-sm focus:border-blue-600 focus:ring-2 focus:ring-blue-100 outline-none">
                </label>
                <div id="lista-buscar-sug" role="listbox" class="hidden absolute z-30 left-0 right-0 top-full mt-1 bg-white border border-gray-200 rounded-xl shadow-lg p-1.5"></div>`;
            input = $('lista-buscar'); caja = $('lista-buscar-sug');
            input.value = F.q;
            input.addEventListener('focus', () => { cargarOpciones().then(pintar); });
            input.addEventListener('input', () => {
                sel = 0; pintar();
                clearTimeout(espera);
                espera = setTimeout(() => { const q = textoLibre(); if (q !== F.q) cambiar({ q }); }, 400);
            });
            input.addEventListener('keydown', e => {
                if (e.key === 'ArrowDown' && sugerencias.length) { e.preventDefault(); sel = (sel + 1) % sugerencias.length; pintar(); }
                else if (e.key === 'ArrowUp' && sugerencias.length) { e.preventDefault(); sel = (sel - 1 + sugerencias.length) % sugerencias.length; pintar(); }
                else if (e.key === 'Enter') {
                    e.preventDefault();
                    if (sugerencias.length && !caja.classList.contains('hidden')) aplicarSugerencia(sel);
                    else { clearTimeout(espera); cambiar({ q: textoLibre() }); }
                } else if (e.key === 'Escape') caja.classList.add('hidden');
            });
            caja.addEventListener('mousedown', e => e.preventDefault());       // no pierde el foco al elegir
            caja.addEventListener('click', e => {
                const b = e.target.closest('[data-sug]');
                if (b) return aplicarSugerencia(+b.dataset.sug);
                const a = e.target.closest('[data-atajo]');
                if (a) { input.value = a.dataset.atajo === '>7d' ? '>7d ' : a.dataset.atajo; input.focus(); pintar(); }
            });
            input.addEventListener('blur', () => setTimeout(() => caja.classList.add('hidden'), 120));
            document.addEventListener('click', e => { if (!e.target.closest('#filtros-buscar')) caja.classList.add('hidden'); });
            window.addEventListener('blur', () => caja.classList.add('hidden'));
        }

        function sincronizar() {
            const cont = $('filtros-buscar');
            if (!cont) return;
            cont.classList.toggle('hidden', !activo);
            if (!activo) return;
            conectar();
            if (input && document.activeElement !== input && textoLibre() !== F.q) input.value = F.q;
        }

        return { sincronizar };
    })();

    function render() { renderBarra(); renderPanel(); renderAplicados(); Buscador.sincronizar(); if (Hoja.abierta()) Hoja.pintar(); }

    // ── Eventos ──────────────────────────────────────────────────────────────
    let _tiempoTexto = null;
    function conectar() {
        const barra = $('filtros-barra'), panel = $('filtros-panel'), aplic = $('filtros-aplicados');
        if (!barra || barra.dataset.conectada) return;
        barra.dataset.conectada = '1';
        barra.addEventListener('click', async e => {
            if (e.target.closest('[data-filtros-rapidos]')) { menuAbierto = !menuAbierto; renderBarra(); if (menuAbierto) contar(); return; }
            if (e.target.closest('[data-filtros-panel]')) {
                if (celular()) { menuAbierto = false; await cargarOpciones(); return Hoja.abrir(); }
                panelAbierto = !panelAbierto; menuAbierto = false; render();
                if (panelAbierto && (!opciones || opciones.fallo)) { await cargarOpciones(); render(); }
                return;
            }
            if (e.target.closest('[data-rapidos-limpiar]')) cambiar({ rapido: [] });
        });
        barra.addEventListener('change', e => {
            const c = e.target.closest('[data-rapido]');
            if (c) alternar('rapido', c.dataset.rapido);
        });
        document.addEventListener('click', e => {
            // (un clic dentro del menú lo redibuja: su botón ya no está en la página y no cuenta como "afuera")
            if (menuAbierto && e.target.isConnected && !e.target.closest('#filtros-barra')) { menuAbierto = false; renderBarra(); }
        });
        document.addEventListener('keydown', e => {
            if (e.key === 'Escape' && menuAbierto) { menuAbierto = false; renderBarra(); barra.querySelector('[data-filtros-rapidos]')?.focus(); }
        });
        panel.addEventListener('click', e => {
            const b = e.target.closest('button');
            if (!b) return;
            if (b.dataset.prioridad) return alternar('prioridad', b.dataset.prioridad);
            if (b.dataset.ingreso) return cambiar({ ingreso: F.ingreso === b.dataset.ingreso ? '' : b.dataset.ingreso });
            if (b.hasAttribute('data-fechas')) { conFechas = !(conFechas || F.desde || F.hasta); if (!conFechas) return cambiar({ desde: '', hasta: '' }); return renderPanel(); }
            if ('garantia' in b.dataset) return cambiar({ garantia: b.dataset.garantia });
            if (b.hasAttribute('data-panel-limpiar')) return limpiar();
            if (b.hasAttribute('data-panel-cerrar')) { panelAbierto = false; render(); barra.querySelector('[data-filtros-panel]')?.focus(); }
        });
        panel.addEventListener('change', e => {
            const s = e.target.closest('[data-filtro]');
            if (s) cambiar({ [s.dataset.filtro]: s.value });
        });
        panel.addEventListener('input', e => {
            const t = e.target.closest('[data-filtro-texto]');
            if (!t) return;
            clearTimeout(_tiempoTexto);
            const campo_ = t.dataset.filtroTexto, valor = t.value.trim();
            _tiempoTexto = setTimeout(() => {
                const pos = t.selectionStart;
                cambiar({ [campo_]: valor });
                const nuevo = panel.querySelector(`[data-filtro-texto="${campo_}"]`);   // el panel se redibuja: seguir escribiendo
                if (nuevo) { nuevo.focus(); try { nuevo.setSelectionRange(pos, pos); } catch { /* number */ } }
            }, 400);
        });
        aplic.addEventListener('click', async e => {
            const q = e.target.closest('[data-quitar]');
            if (q) return cambiar(_chips[+q.dataset.quitar].quitar);
            if (e.target.closest('[data-aplicados-limpiar]')) return limpiar();
            const x = e.target.closest('[data-exportar]');
            if (x) {
                try { await api.downloadExport('tickets', x.dataset.exportar, params()); }
                catch (err) { toast.error(err.message); }
            }
        });
    }

    /** Pone todos los filtros de una vez (una vista guardada). `cargar: false` = sin recargar la lista. */
    function aplicarTodo(guardados, orden, { cargar = true } = {}) {
        F = desdeTexto(new URLSearchParams(guardados || {}));
        conFechas = !!(F.desde || F.hasta);
        if (orden) ui._lista.orden = orden;
        guardar();
        render();
        if (!cargar) return;
        ui._lista.pagina = 0;
        ui.loadTickets();
        if (typeof Kanban !== 'undefined' && Kanban.visible?.()) Kanban.cargar();
    }

    /** Textos de lo aplicado (para el resumen de «Guardar vista»). */
    function resumen() {
        return chips().map(c => c.rapido ? c.texto : `${I18N.t(c.campo)}: ${c.texto}`)
            .concat(F.estado ? [`${I18N.t('Estado')}: ${I18N.t(F.estado)}`] : [])
            .concat(F.q ? [`${I18N.t('Texto')}: «${F.q}»`] : []);
    }

    function iniciar(esTaller) {
        activo = !!esTaller;
        if (activo) { restaurar(); conectar(); cargarOpciones().then(() => renderAplicados()); }
        else F = vacio();
        render();
    }

    return {
        iniciar, params, hayFiltros, actualizarTotales, aplicarTodo, resumen,
        hayHash: () => location.hash.startsWith('#lista?'),
        estado: () => F.estado,
        ponerEstado: e => cambiar({ estado: e || '' }),
        limpiar,
    };
})();
window.Filtros = Filtros;
