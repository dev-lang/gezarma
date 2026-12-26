/**
 * kanban.js — Vista de tablero del dashboard (solo taller).
 *
 * Una columna por estado activo (en el orden configurado en Administración →
 * Estados). Arrastrar una tarjeta a otra columna, o elegirla con «Mover a…» (sirve
 * en el celular y con el teclado), cambia el estado con el mismo endpoint que el
 * detalle del ticket (historial, avisos y mails incluidos).
 * Los estados finales piden confirmación, y los que necesitan datos (transporte,
 * envío al fabricante) no se cambian desde acá: se ofrece abrir el ticket.
 * Las columnas de estados finales (Cerrado, Cancelado…) muestran solo los más
 * recientes para no llenar el tablero.
 */
const Kanban = (() => {
    const MAX_FINALES = 10;
    const ENVIADO = 'Enviado al cliente', EXTERNO = 'En servicio técnico oficial';
    let _tickets = [];
    let _estados = [];
    let _arrastrado = null;

    function tarjeta(t) {
        return `
        <div class="kanban-card bg-white rounded-lg border border-gray-200 shadow-sm p-3 cursor-grab active:cursor-grabbing hover:border-blue-300 transition"
             draggable="true" data-id="${t.id}">
            <div class="flex items-center gap-2">
                <button type="button" data-abrir aria-label="${esc(`${I18N.t('Abrir el ticket {0}', `#${t.id}`)}: ${t.producto}`)}" class="font-bold text-blue-600 text-sm hover:underline">#${t.id}</button>
                <button type="button" data-mover aria-label="${esc(`${I18N.t('Mover a…')} #${t.id}`)}" class="mr-auto text-xs font-semibold text-blue-700 border border-blue-200 hover:bg-blue-50 rounded-md px-2 py-0.5 max-sm:py-2">${esc(I18N.t('Mover a…'))}</button>
                ${components.priorityBadge(t.prioridad)}
            </div>
            <p class="font-mono text-[10px] text-gray-400">${esc(t.numero_rma)}${t.reingreso_garantia ? ' <span class="font-sans font-bold text-amber-700" title="Reingreso en garantía de la reparación">↩ reingreso</span>' : ''}</p>
            <p class="text-sm font-semibold text-gray-800 mt-1 leading-tight">${esc(t.producto)}</p>
            <p class="text-xs text-gray-500 truncate">${esc(t.usuario_nombre || '')}</p>
            ${t.ubicacion_ruta ? `<p class="text-[11px] text-gray-500 truncate mt-0.5" title="${esc(t.ubicacion_ruta)}">${icono('pin', 'w-3 h-3 mr-0.5 text-gray-400')}${esc(t.ubicacion_ruta)}</p>` : ''}
            <div class="flex items-center justify-between mt-2 gap-1">
                <span class="text-[11px] ${t.tecnico_nombre ? 'text-gray-600' : 'text-gray-400 italic'} truncate">
                    ${t.tecnico_nombre ? icono('usuario', 'w-3 h-3 mr-0.5') + esc(t.tecnico_nombre) : 'Sin técnico'}</span>
                ${components.slaBadge(t.deadline_sla, t.estado).replace('ml-2', '')}
            </div>
        </div>`;
    }

    function render() {
        const cont = document.getElementById('kanban-board');
        if (!cont) return;
        cont.innerHTML = _estados.map(e => {
            let lista = _tickets.filter(t => t.estado === e.valor);
            const total = lista.length;
            let extra = '';
            if (e.es_final && total > MAX_FINALES) {
                lista = [...lista].sort((a, b) => new Date(b.fecha_actualizacion) - new Date(a.fecha_actualizacion)).slice(0, MAX_FINALES);
                extra = `<p class="text-[11px] text-gray-400 text-center py-1">y ${total - MAX_FINALES} más (usá el filtro de la lista)</p>`;
            }
            return `
            <div class="kanban-col flex-shrink-0 w-64 bg-gray-100 rounded-xl flex flex-col max-h-[70vh]" data-estado="${esc(e.valor)}">
                <div class="px-3 py-2 flex items-center justify-between border-b-2" style="border-color:${esc(e.color)}">
                    <span class="text-xs font-bold uppercase tracking-wide text-gray-700">${esc(e.etiqueta)}</span>
                    <span class="text-xs font-bold text-gray-500 bg-white rounded-full px-2">${total}</span>
                </div>
                <div class="kanban-drop flex-1 overflow-y-auto p-2 space-y-2 min-h-[80px] rounded-b-xl transition">
                    ${lista.map(tarjeta).join('')}${extra}
                </div>
            </div>`;
        }).join('');
        conectar(cont);
    }

    function conectar(cont) {
        cont.querySelectorAll('.kanban-card').forEach(card => {
            card.addEventListener('dragstart', e => {
                _arrastrado = parseInt(card.dataset.id);
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('text/plain', card.dataset.id);
                setTimeout(() => card.classList.add('opacity-40'), 0);
            });
            card.addEventListener('dragend', () => { card.classList.remove('opacity-40'); _arrastrado = null; });
            card.addEventListener('click', e => {
                const id = parseInt(card.dataset.id);
                if (e.target.closest('[data-mover]')) elegirColumna(id); else app.viewTicket(id);
            });
        });
        cont.querySelectorAll('.kanban-col').forEach(col => {
            const zona = col.querySelector('.kanban-drop');
            col.addEventListener('dragover', e => { e.preventDefault(); zona.classList.add('bg-blue-50', 'ring-2', 'ring-blue-300'); });
            col.addEventListener('dragleave', e => {
                if (!col.contains(e.relatedTarget)) zona.classList.remove('bg-blue-50', 'ring-2', 'ring-blue-300');
            });
            col.addEventListener('drop', e => {
                e.preventDefault();
                zona.classList.remove('bg-blue-50', 'ring-2', 'ring-blue-300');
                const id = _arrastrado ?? parseInt(e.dataTransfer.getData('text/plain'));
                if (id) mover(id, col.dataset.estado);
            });
        });
    }

    /** Lo que el detalle del ticket pregunta antes de cambiar el estado. Devuelve lo que va con
     *  el pedido, o algo falso si no se mueve. */
    async function permitido(id, estado) {
        const cfg = _estados.find(e => e.valor === estado);
        const nombre = I18N.t(cfg?.etiqueta || estado);
        if (estado === ENVIADO || estado === EXTERNO) {
            const abrir = await confirmDialog(I18N.t('El paso a «{0}» se hace desde el ticket', nombre),
                estado === ENVIADO ? I18N.t('Hay que cargar el transporte y el número de tracking.')
                    : I18N.t('Hay que completar los datos del envío al fabricante.'),
                I18N.t('Abrir el ticket'), { peligro: false });
            if (abrir) app.viewTicket(id);
            return false;
        }
        return cfg?.es_final ? TerminarTicket.preguntar(id, estado, cfg.etiqueta) : {};
    }

    async function mover(id, estado) {
        const buscar = () => _tickets.find(x => x.id === id && x.estado !== estado);
        if (!buscar()) return;
        const extra = await permitido(id, estado);
        if (!extra) return;
        const t = buscar();          // mientras se confirmaba, el tablero se pudo recargar
        if (!t) return;
        const anterior = t.estado;
        t.estado = estado;           // se mueve ya; si el servidor lo rechaza, vuelve
        render();
        try {
            const actualizado = await api.updateTicketStatus(id, estado, extra);
            Object.assign(t, actualizado);
            render();
            const cfg = _estados.find(e => e.valor === estado);
            toast.success([`#${id} → ${I18N.t(cfg?.etiqueta || estado)}`,
                cfg?.es_retiro ? I18N.t('El cliente ya lo ve como listo para retirar.') : ''].filter(Boolean).join('. '));
            if (cfg?.es_retiro) window.Avisado?.revisar(id);
            if (typeof Alertas !== 'undefined') Alertas.cargar();
        } catch (err) {
            t.estado = anterior;
            render();
            toast.error(`No se pudo mover el ticket: ${err.message}`);
        }
    }

    async function elegirColumna(id) {
        const t = _tickets.find(x => x.id === id);
        const estado = await elegirDialog('Mover a…', _estados.filter(e => e.activo && e.valor !== t.estado)
            .map(e => ({ valor: e.valor, texto: e.etiqueta, color: e.color })), { debajo: `${t.numero_rma} · ${t.producto}` });
        if (!estado) return;
        await mover(id, estado);
        // El tablero se dibujó de nuevo: se sigue desde la misma tarjeta
        if (document.activeElement === document.body) document.querySelector(`.kanban-card[data-id="${id}"] [data-mover]`)?.focus();
    }

    async function cargar() {
        const cont = document.getElementById('kanban-board');
        if (cont) cont.innerHTML = '<p class="text-gray-400 italic text-sm p-4">Cargando tablero…</p>';
        try {
            const [estados, tickets] = await Promise.all([api.getEstadosConfig(), api.getTickets({ limit: 1000, ...(typeof Filtros !== 'undefined' ? Filtros.params({ sin: ['estado'] }) : {}) })]);
            _estados = estados.filter(e => e.activo).sort((a, b) => a.orden - b.orden);
            // Tickets con un estado que ya no está activo: se muestran igual, en su propia columna
            const conocidos = new Set(_estados.map(e => e.valor));
            [...new Set(tickets.map(t => t.estado))].filter(v => !conocidos.has(v))
                .forEach(v => _estados.push({ valor: v, etiqueta: v, color: '#9ca3af', es_final: false }));
            _tickets = tickets;
            render();
        } catch (e) { components.noCargo(cont, cargar, 'No se pudo cargar el tablero.', { entero: true, detalle: e.message }); }
    }

    // ── Lista / Tablero ──────────────────────────────────────────────────────
    function vista() { try { return localStorage.getItem('gezarma-vista') || 'lista'; } catch { return 'lista'; } }

    function mostrar(v, recargar = true) {
        try { localStorage.setItem('gezarma-vista', v); } catch { /* sin storage: no se recuerda */ }
        const tablero = v === 'tablero';
        document.getElementById('kanban-wrap')?.classList.toggle('hidden', !tablero);
        document.getElementById('ticket-list-wrap')?.classList.toggle('hidden', tablero);
        // En el tablero los estados son las columnas: quedan los rápidos y el panel de filtros
        document.getElementById('ticket-chips')?.classList.toggle('hidden', tablero);
        document.getElementById('ticket-densidad')?.classList.toggle('hidden', tablero);
        document.querySelectorAll('[data-vista]').forEach(b => {
            const activo = b.dataset.vista === v;
            b.classList.toggle('bg-white', activo);
            b.classList.toggle('shadow', activo);
            b.classList.toggle('text-gray-900', activo);
            b.classList.toggle('text-gray-500', !activo);
        });
        if (tablero && recargar) cargar();
    }

    function iniciar(esTaller) {
        const selector = document.getElementById('vista-selector');
        selector?.classList.toggle('hidden', !esTaller);
        selector?.classList.toggle('flex', esTaller);
        document.querySelectorAll('[data-vista]').forEach(b => { b.onclick = () => mostrar(b.dataset.vista); });
        mostrar(esTaller ? vista() : 'lista');
    }

    const visible = () => !document.getElementById('kanban-wrap')?.classList.contains('hidden');

    return { iniciar, cargar, mostrar, visible };
})();
window.Kanban = Kanban;
