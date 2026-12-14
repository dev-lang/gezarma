/**
 * vistas.js — Vistas guardadas de la lista de tickets, como pestañas (solo taller).
 *
 * Una vista guarda los filtros (js/filtros.js) y el orden de la lista con un nombre
 * (routers/vistas.py). Pestañas: «Todos» + mis vistas y las del taller (★ = la que se
 * abre al entrar). Si cambiás algo con una vista elegida aparece «Cambiaste «X»» con
 * Guardar / Guardar como nueva / Descartar. «+» guarda lo que se ve como vista nueva.
 */
const Vistas = (() => {
    const $ = id => document.getElementById(id);
    const T = s => esc(I18N.t(s));
    const CLAVE_SEL = 'gezarma-vista-elegida';
    const LISTAS = ['prioridad', 'rapido', 'estado'];
    let activo = false, vistas = [], predeterminada = null, puedeCompartir = false, elegida = null, menuDe = null;

    const req = (url, method = 'GET', body) => api.request(url, { method, ...(body !== undefined ? { body: JSON.stringify(body) } : {}) });
    const porId = id => vistas.find(v => v.id === id);

    function clave(filtros, orden) {
        const o = {};
        Object.keys(filtros || {}).sort().forEach(k => {
            const v = String(filtros[k]);
            o[k] = LISTAS.includes(k) ? v.split(',').filter(Boolean).sort().join(',') : v;
        });
        return JSON.stringify(o) + '|' + (orden || 'fecha_desc');
    }
    const actual = () => clave(Filtros.params(), ui._lista.orden);
    const cambiada = () => { const v = porId(elegida); return !!v && clave(v.filtros, v.orden) !== actual(); };

    function elegir(id) {
        elegida = id;
        try { id ? localStorage.setItem(CLAVE_SEL, String(id)) : localStorage.removeItem(CLAVE_SEL); } catch { /* */ }
    }

    // ── Dibujo ───────────────────────────────────────────────────────────────
    function pestana(id, nombre, sel, { estrella = false, taller = false, menu = false } = {}) {
        return `<div class="relative flex items-end">
            <button type="button" role="tab" aria-selected="${sel}" data-vista-id="${id ?? ''}"
                class="inline-flex items-center gap-1.5 h-9 px-3.5 text-sm whitespace-nowrap border rounded-t-lg -mb-px transition
                ${sel ? 'bg-gray-50 border-gray-300 border-b-gray-50 text-gray-900 font-semibold' : 'border-transparent text-gray-600 font-medium hover:text-gray-900'}">
                ${estrella ? `<span class="text-amber-600" title="${T('Se abre al entrar')}">★</span>` : ''}${esc(nombre)}
                ${taller ? `<span class="text-[10px] font-semibold uppercase tracking-wide text-gray-600 bg-gray-200 rounded px-1.5 py-px">${T('del taller')}</span>` : ''}
                ${menu ? `<span data-vista-menu="${id}" role="button" tabindex="0" aria-label="${T('Opciones de la vista')}" aria-haspopup="true"
                    class="-mr-1.5 ml-0.5 inline-flex items-center justify-center w-6 h-6 rounded hover:bg-gray-200 text-gray-500">${icono('puntos', 'w-4 h-4')}</span>` : ''}
            </button>
        </div>`;
    }

    function menuVista(v) {
        if (!v) return '';
        const item = (attr, texto, peligro) => `<button type="button" ${attr} role="menuitem"
            class="w-full text-left px-3 py-2 rounded-lg text-sm hover:bg-gray-50 ${peligro ? 'text-red-700' : 'text-gray-800'}">${texto}</button>`;
        return `<div role="menu" data-vista-menu-caja class="absolute z-30 top-full mt-1 w-60 bg-white border border-gray-200 rounded-xl shadow-lg p-1.5">
            ${predeterminada === v.id ? item('data-vm-defecto="0"', T('Dejar de abrirla al entrar'))
                                      : item('data-vm-defecto="1"', '★ ' + T('Abrir esta vista al entrar'))}
            ${v.puede_editar ? item('data-vm-renombrar', T('Renombrar…')) + item('data-vm-borrar', T('Borrar vista'), true) : ''}
            ${!v.propia ? `<p class="px-3 pt-1.5 pb-1 text-xs text-gray-500">${esc(I18N.t('Vista del taller · creada por {0}', v.autor || '—'))}</p>` : ''}
        </div>`;
    }

    function render() {
        const el = $('vistas-tabs');
        if (!el) return;
        el.classList.toggle('hidden', !activo);
        el.classList.toggle('flex', activo);
        if (!activo) return;
        const sel = porId(elegida);
        const enTodos = !sel && !Filtros.hayFiltros();
        const mod = cambiada();
        el.innerHTML = `<div role="tablist" aria-label="${T('Vistas guardadas')}" class="flex items-end gap-0.5 min-w-0 max-w-full sm:flex-wrap max-sm:overflow-x-auto max-sm:[scrollbar-width:none]">
                ${pestana(null, I18N.t('Todos'), enTodos)}
                ${vistas.map(v => pestana(v.id, v.nombre, v.id === elegida, { estrella: predeterminada === v.id, taller: v.compartida, menu: v.id === elegida })).join('')}
                <button type="button" data-vista-nueva aria-label="${T('Guardar como vista nueva')}" title="${T('Guardar como vista nueva')}"
                    class="h-9 w-9 shrink-0 inline-flex items-center justify-center text-gray-500 hover:text-gray-900">${icono('mas', 'w-4 h-4')}</button>
            </div>
            <div class="ml-auto flex flex-wrap items-center gap-2 pb-1.5 pl-2">
                ${mod ? `<span class="text-sm font-medium text-amber-800">● ${esc(I18N.t('Cambiaste «{0}»', sel.nombre))}</span>
                    ${sel.puede_editar ? `<button type="button" data-vista-guardar class="h-8 px-3 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold">${T('Guardar')}</button>` : ''}
                    <button type="button" data-vista-nueva class="h-8 px-3 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 text-sm">${T('Guardar como nueva')}</button>
                    <button type="button" data-vista-descartar class="h-8 px-2 text-sm text-gray-600 hover:text-gray-900">${T('Descartar')}</button>`
                : (!sel && Filtros.hayFiltros() ? `<button type="button" data-vista-nueva class="h-8 px-3 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 text-sm inline-flex items-center gap-1.5">${icono('estrella', 'w-4 h-4')}${T('Guardar como vista')}</button>` : '')}
            </div>
            ${menuDe !== null ? menuVista(porId(menuDe)) : ''}`;
        // En el celular las pestañas se deslizan: la elegida, a la vista (sin mover la página)
        const lista = el.querySelector('[role=tablist]'), elegidaEl = lista?.querySelector('[aria-selected=true]');
        if (lista && elegidaEl && lista.scrollWidth > lista.clientWidth) {
            const a = elegidaEl.getBoundingClientRect().left - lista.getBoundingClientRect().left + lista.scrollLeft;
            const b = a + elegidaEl.offsetWidth;
            if (a < lista.scrollLeft || b > lista.scrollLeft + lista.clientWidth) lista.scrollLeft = Math.max(0, b - lista.clientWidth + 40);
        }
        // El menú va afuera de las pestañas (en el celular se deslizan y lo recortarían): debajo de la suya
        const caja = el.querySelector('[data-vista-menu-caja]'), tab = el.querySelector(`[data-vista-id="${menuDe}"]`);
        if (caja && tab) {
            const izq = tab.getBoundingClientRect().left - el.getBoundingClientRect().left;
            caja.style.left = Math.max(0, Math.min(izq, el.clientWidth - caja.offsetWidth)) + 'px';
            caja.style.top = (tab.getBoundingClientRect().bottom - el.getBoundingClientRect().top) + 'px';
            caja.classList.remove('top-full');
        }
    }

    // ── Guardar ──────────────────────────────────────────────────────────────
    function modalGuardar() {
        const resumen = Filtros.resumen();
        const orden = ui._lista.orden;
        const ov = document.createElement('div');
        ov.className = 'fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4';
        ov.innerHTML = `<form role="dialog" class="w-full max-w-lg bg-white rounded-2xl shadow-xl flex flex-col max-h-[90vh] overflow-y-auto">
            <div class="px-6 pt-5 pb-2"><h2 class="text-lg font-bold text-gray-900">${T('Guardar vista')}</h2>
                <p class="text-sm text-gray-600">${T('Guarda los filtros y el orden de la lista.')}</p></div>
            <div class="px-6 py-3 flex flex-col gap-4">
                <label class="flex flex-col gap-1.5 text-sm font-semibold text-gray-700">${T('Nombre')}
                    <input name="nombre" required maxlength="60" autocomplete="off" class="h-10 border border-gray-300 rounded-lg px-3 text-base font-normal focus:border-blue-600 focus:ring-2 focus:ring-blue-100 outline-none"></label>
                <div class="flex flex-col gap-1.5"><span class="text-sm font-semibold text-gray-700">${T('Qué guarda')}</span>
                    <div class="flex flex-wrap gap-1.5 p-2.5 bg-gray-50 border border-gray-200 rounded-lg">
                        ${resumen.length ? resumen.map(t => `<span class="h-6 inline-flex items-center px-2 rounded-md bg-indigo-50 text-indigo-900 text-xs">${esc(t)}</span>`).join('')
                                         : `<span class="text-xs text-gray-600">${T('Sin filtros: todos los tickets')}</span>`}
                        <span class="h-6 inline-flex items-center px-2 rounded-md bg-gray-100 text-gray-700 text-xs">${esc(I18N.t('Orden: {0}', I18N.t(ordenTexto(orden))))}</span>
                    </div></div>
                <fieldset class="flex flex-col gap-2"><legend class="text-sm font-semibold text-gray-700 mb-2">${T('Quién la ve')}</legend>
                    <label class="flex items-start gap-2.5 p-3 border rounded-xl text-sm cursor-pointer has-[:checked]:border-blue-600 has-[:checked]:bg-blue-50">
                        <input type="radio" name="quien" value="yo" checked class="mt-0.5 accent-blue-600">
                        <span><b class="font-semibold">${T('Solo yo')}</b><br><span class="text-gray-600">${T('Aparece solo en tus pestañas.')}</span></span></label>
                    <label class="flex items-start gap-2.5 p-3 border rounded-xl text-sm ${puedeCompartir ? 'cursor-pointer has-[:checked]:border-blue-600 has-[:checked]:bg-blue-50' : 'opacity-60'}">
                        <input type="radio" name="quien" value="taller" ${puedeCompartir ? '' : 'disabled'} class="mt-0.5 accent-blue-600">
                        <span><b class="font-semibold">${T('Todo el taller')}</b><br><span class="text-gray-600">${T(puedeCompartir
                            ? 'La ven todos los técnicos. Solo un administrador puede cambiarla o borrarla.'
                            : 'Solo un administrador puede compartir vistas con el taller.')}</span></span></label>
                </fieldset>
                <label class="flex items-center gap-2.5 text-sm"><input type="checkbox" name="defecto" class="w-4 h-4 accent-blue-600">${T('Abrir esta vista al entrar a la lista')}</label>
            </div>
            <div class="px-6 pt-3 pb-5 flex justify-end gap-2.5 border-t border-gray-100 mt-1">
                <button type="button" data-cancelar class="h-10 px-4 rounded-lg border border-gray-300 bg-white hover:bg-gray-50 text-sm">${T('Cancelar')}</button>
                <button type="submit" class="h-10 px-5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-sm font-semibold">${T('Guardar vista')}</button>
            </div></form>`;
        document.body.appendChild(ov);
        const cerrar = () => ov.remove();
        ov.querySelector('[data-cancelar]').addEventListener('click', cerrar);
        ov.addEventListener('click', e => { if (e.target === ov) cerrar(); });
        ov.querySelector('form').addEventListener('submit', async e => {
            e.preventDefault();
            const f = e.target;
            try {
                const v = await req('vistas', 'POST', { nombre: f.nombre.value, filtros: Filtros.params(), orden,
                    compartida: f.quien.value === 'taller', predeterminada: f.defecto.checked });
                cerrar();
                await cargar();
                elegir(v.id);
                render();
                toast.success(I18N.t('Vista «{0}» guardada.', v.nombre));
            } catch (err) { toast.error(err.message); }
        });
        setTimeout(() => ov.querySelector('input[name=nombre]')?.focus(), 30);
    }

    function ordenTexto(o) {
        const [c, s] = (o || 'fecha_desc').split('_');
        const C = { fecha: 'Fecha', rma: 'Ticket', producto: 'Equipo', cliente: 'Cliente', tecnico: 'Técnico', estado: 'Estado', prioridad: 'Prioridad', dias: 'Días' };
        return `${C[c] || c} ${s === 'asc' ? '↑' : '↓'}`;
    }

    // ── Acciones ─────────────────────────────────────────────────────────────
    function abrir(id) {
        menuDe = null;
        const v = porId(id);
        elegir(v ? v.id : null);
        if (v) Filtros.aplicarTodo(v.filtros, v.orden);
        else Filtros.aplicarTodo({}, 'fecha_desc');
    }

    async function guardarCambios() {
        const v = porId(elegida);
        if (!v) return;
        try {
            await req(`vistas/${v.id}`, 'PUT', { filtros: Filtros.params(), orden: ui._lista.orden });
            await cargar(); render();
            toast.success(I18N.t('Vista «{0}» actualizada.', v.nombre));
        } catch (err) { toast.error(err.message); }
    }

    async function accionMenu(b) {
        const v = porId(menuDe);
        menuDe = null;
        if (!v) return render();
        try {
            if (b.dataset.vmDefecto !== undefined) {
                await req('vistas/predeterminada', 'PUT', { id: b.dataset.vmDefecto === '1' ? v.id : null });
            } else if (b.hasAttribute('data-vm-renombrar')) {
                const nombre = await promptDialog(I18N.t('Renombrar vista'), v.nombre);
                if (nombre && nombre.trim() && nombre.trim() !== v.nombre) await req(`vistas/${v.id}`, 'PUT', { nombre: nombre.trim() });
            } else if (b.hasAttribute('data-vm-borrar')) {
                const ok = await confirmDialog(I18N.t('¿Borrar la vista «{0}»?', v.nombre),
                    v.compartida ? I18N.t('Es del taller: deja de verse para todos.') : I18N.t('Los tickets no cambian; solo se borra la vista.'), I18N.t('Borrar'));
                if (!ok) return render();
                await req(`vistas/${v.id}`, 'DELETE');
                if (elegida === v.id) elegir(null);
            }
            await cargar();
        } catch (err) { toast.error(err.message); }
        render();
    }

    function conectar() {
        const el = $('vistas-tabs');
        if (!el || el.dataset.conectada) return;
        el.dataset.conectada = '1';
        el.addEventListener('click', e => {
            const m = e.target.closest('[data-vista-menu]');
            if (m) { e.stopPropagation(); menuDe = menuDe === +m.dataset.vistaMenu ? null : +m.dataset.vistaMenu; return render(); }
            const it = e.target.closest('[role=menuitem]');
            if (it) return accionMenu(it);
            const tab = e.target.closest('[data-vista-id]');
            if (tab) return abrir(tab.dataset.vistaId ? +tab.dataset.vistaId : null);
            if (e.target.closest('[data-vista-nueva]')) return modalGuardar();
            if (e.target.closest('[data-vista-guardar]')) return guardarCambios();
            if (e.target.closest('[data-vista-descartar]')) return abrir(elegida);
        });
        el.addEventListener('keydown', e => {
            const m = e.target.closest('[data-vista-menu]');
            if (m && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); e.stopPropagation(); menuDe = +m.dataset.vistaMenu; render(); }
        });
        document.addEventListener('click', e => {
            if (menuDe !== null && e.target.isConnected && !e.target.closest('#vistas-tabs')) { menuDe = null; render(); }
        });
        document.addEventListener('keydown', e => { if (e.key === 'Escape' && menuDe !== null) { menuDe = null; render(); } });
    }

    async function cargar() {
        const r = await req('vistas');
        vistas = r.vistas; predeterminada = r.predeterminada; puedeCompartir = r.puede_compartir;
        if (elegida && !porId(elegida)) elegir(null);
    }

    /** Al entrar: un link con filtros manda; si no, la vista predeterminada; si no, lo último que se usó. */
    async function iniciar(esTaller) {
        activo = !!esTaller;
        if (!activo) return render();
        conectar();
        try { elegida = +(localStorage.getItem(CLAVE_SEL) || 0) || null; } catch { elegida = null; }
        try { await cargar(); } catch { vistas = []; }
        if (!Filtros.hayHash() && predeterminada) {
            const v = porId(predeterminada);
            elegir(v.id);
            Filtros.aplicarTodo(v.filtros, v.orden, { cargar: false });
        } else if (Filtros.hayHash() && elegida && cambiada()) {
            elegir(null);       // vino un link con otros filtros: no es la vista que había elegida
        }
        render();
    }

    return { iniciar, actualizar: render };
})();
window.Vistas = Vistas;
