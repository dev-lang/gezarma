/**
 * alertas.js — Panel de alertas del dashboard (solo taller): SLA vencidos o por
 * vencer, equipos listos para retirar, presupuestos sin respuesta y repuestos
 * bajo el stock mínimo. Arriba, "Para hoy": cuántos hay de cada cosa (click → la tarjeta; los SLA → Tickets).
 */
const Alertas = (() => {

    // Clases completas (no armadas con variables) para que Tailwind las detecte siempre
    const COLORES = {
        red:   { head: 'bg-red-50',   text: 'text-red-700',   border: 'border-red-200' },
        blue:  { head: 'bg-blue-50',  text: 'text-blue-700',  border: 'border-blue-200' },
        green: { head: 'bg-emerald-50', text: 'text-emerald-700', border: 'border-emerald-200' },
        amber: { head: 'bg-amber-50', text: 'text-amber-700', border: 'border-amber-200' },
    };

    const TOPE = 100;       // el servidor corta ahí la lista de presupuestos
    const cuantos = n => (n >= TOPE ? I18N.t('{0} o más', TOPE) : n);

    function tarjeta(titulo, color, filas, pie = '', id = '', cantidad = filas.length) {
        const c = COLORES[color];
        return `
        <div class="bg-white rounded-2xl shadow border border-gray-100 overflow-hidden scroll-mt-24" ${id ? `id="alerta-${id}"` : ''}>
            <div class="px-5 py-3 border-b ${c.head} flex items-center justify-between">
                <h3 class="font-bold ${c.text} text-sm uppercase tracking-wide">${titulo}</h3>
                <span class="text-xs font-bold ${c.text} bg-white border ${c.border} rounded-full px-2">${cantidad}</span>
            </div>
            <ul class="divide-y max-h-64 overflow-y-auto">${filas.join('')}</ul>${pie}
        </div>`;
    }

    function filaStock(r) {
        const neg = r.stock < 0;
        return `
        <li class="px-5 py-2.5 flex items-center justify-between text-sm">
            <span><span class="font-semibold text-gray-800">${esc(r.nombre)}</span>
                <span class="font-mono text-xs text-gray-400 ml-1">${esc(r.codigo)}</span></span>
            <span class="text-xs font-bold ${neg ? 'text-red-600' : 'text-amber-600'}">
                ${neg ? `Faltan ${-r.stock}` : `Quedan ${r.stock}`}${r.stock_minimo ? ` · mín. ${r.stock_minimo}` : ''}
            </span>
        </li>`;
    }

    function horas(h) {
        const a = Math.abs(h);
        const txt = a >= 48 ? `${Math.round(a / 24)} días` : a >= 1 ? `${Math.round(a)} h` : `${Math.max(1, Math.round(a * 60))} min`;
        return h < 0 ? `vencido hace ${txt}` : `vence en ${txt}`;
    }

    /**
     * Fila que abre un ticket: con un click en cualquier parte, o con Enter o Espacio (ver conectar()).
     * En el celular, si no entra todo en un renglón, lo de la derecha baja. `accion` va aparte del botón de la fila.
     */
    function filaTicket(t, detalle, color, derecha, accion = '') {
        return `
        <li class="px-5 py-2.5 flex items-center gap-3 text-sm hover:bg-gray-50 cursor-pointer" data-ticket="${t.id}">
            <div role="button" tabindex="0"
                class="flex-1 min-w-0 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-500">
                <span class="min-w-0 break-words"><span class="font-semibold text-blue-700">${esc(t.numero_rma)}</span>
                    <span class="text-gray-500"> · ${detalle}</span></span>
                <span class="shrink-0 text-xs font-bold ${color}">${derecha}</span>
            </div>${accion}
        </li>`;
    }

    const contacto = t => `${esc(t.cliente || '')}${t.telefono ? ' · ' + esc(t.telefono) : ''}`;
    /** Segundo renglón: con veinte iguales del mismo cliente, lo que los distingue es la serie. */
    const equipo = t => `<span class="block text-xs text-gray-500"><span translate="no">${esc(t.producto || '')}</span>${t.serie ? ` · ${esc(I18N.t('N° de serie: {0}', t.serie))}` : ''}</span>`;
    // whatsapp.js es opcional: sin él, la fila queda sin botón
    const whatsapp = (t, mensaje) => window.WhatsApp?.boton(t.telefono, WhatsApp.mensajes[mensaje](t), { compacto: true }) || '';

    // Quién le avisó y, si falta, el botón para anotarlo (avisado.js, solo el taller)
    const avisado = t => { const a = window.Avisado?.texto(t.avisado); return a ? `<span class="block text-xs text-gray-500">${esc(a)}</span>` : ''; };
    const acciones = (t, mensaje) => `<div class="shrink-0 flex flex-col items-end gap-1">${whatsapp(t, mensaje)}${window.Avisado?.boton(t.id) || ''}</div>`;

    function filaSla(t) {
        return filaTicket(t, `${esc(t.estado)}${t.tecnico_nombre ? ' · ' + esc(t.tecnico_nombre) : ' · sin técnico'}`,
            t.horas_restantes < 0 ? 'text-red-600' : 'text-amber-600', horas(t.horas_restantes));
    }

    function filaRetiro(t) {
        if (t.firmado) return filaTicket(t, contacto(t) + equipo(t), 'text-gray-500', 'firmado, falta cerrar');
        return filaTicket(t, contacto(t) + equipo(t) + avisado(t), t.vencido ? 'text-red-600' : 'text-emerald-700',
            t.vencido ? `plazo vencido · ${t.dias_esperando} días` : `${t.dias_esperando} días · quedan ${t.dias_restantes}`,
            acciones(t, 'retiro'));
    }

    function filaPresupuesto(t) {
        // El monto llega solo para el administrador
        const monto = t.total == null ? '' : ` · <span class="whitespace-nowrap">${esc(I18N.t('presupuestado {0}', '$ ' + Number(t.total).toLocaleString(I18N.locale, { maximumFractionDigits: 0 })))}</span>`;
        return filaTicket(t, contacto(t) + monto + equipo(t) + avisado(t), t.dias_esperando >= 3 ? 'text-red-600' : 'text-blue-700',
            t.dias_esperando === 0 ? 'enviado hoy' : t.dias_esperando === 1 ? 'hace 1 día' : `hace ${t.dias_esperando} días`,
            acciones(t, 'presupuesto'));
    }

    /** Abrir el ticket de una fila. Los links y botones de adentro (WhatsApp) hacen lo suyo y no lo abren. */
    function conectar(panel) {
        const abrir = e => {
            const fila = e.target.closest('[data-ticket]');
            if (!fila || e.target.closest('a, button')) return false;
            app.viewTicket(Number(fila.dataset.ticket));
            return true;
        };
        panel.onclick = e => {                // sin devolver nada: un false acá cancelaría el link
            const avise = e.target.closest('[data-avise]');
            if (avise) window.Avisado.anotar(Number(avise.dataset.avise)); else abrir(e);
        };
        panel.onkeydown = e => { if ((e.key === 'Enter' || e.key === ' ') && !e.repeat && abrir(e)) e.preventDefault(); };
    }

    /** Fila de contadores de arriba: lo que hay que mirar hoy. n = null: no se pudo cargar (nunca un 0 ni «Todo al día») */
    function paraHoy(items) {
        if (items.every(i => i.n === 0)) {
            return `<div class="flex items-center gap-2 text-sm text-emerald-700 bg-emerald-50 border border-emerald-200 rounded-xl px-4 py-3">
                ${icono('check-circulo', 'w-4 h-4')}<span>Todo al día: nada vencido ni esperando.</span></div>`;
        }
        return `
        <div>
            <h3 class="text-xs font-bold uppercase tracking-wide text-gray-500 mb-2">Para hoy</h3>
            <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">${items.map(i => `
                <button type="button" data-ir="${i.id}" ${i.rapido ? `data-rapido="${i.rapido}" title="${esc(I18N.t('Ver en Tickets'))}"` : ''} ${i.n ? '' : 'disabled'}
                    class="text-left bg-white rounded-xl border ${i.n ? i.borde + ' hover:shadow-md' : 'border-gray-100 opacity-60'} shadow-sm px-4 py-3 transition">
                    <span class="block text-2xl font-black ${i.n ? i.color : 'text-gray-400'}">${i.n == null ? '—' : i.tope ? cuantos(i.n) : i.n}</span>
                    <span class="block text-xs font-semibold text-gray-600">${i.texto}</span>
                </button>`).join('')}
            </div>
        </div>`;
    }

    async function cargar() {
        const panel = document.getElementById('alertas-panel');
        if (!panel) return;
        const taller = ['administrador', 'tecnico'].includes(auth.getUser()?.role || '');
        // Lo que falla queda en null; si ese dato ya estaba en pantalla, se sigue mostrando el anterior
        const antes = panel._datos || (panel._datos = {});
        let fallo = false;
        const pedir = ruta => api.request(ruta).then(d => (antes[ruta] = d), () => { fallo = true; return antes[ruta] ?? null; });
        const [sla, stock, retiro, presupuestos, externos] = await Promise.all([
            pedir('tickets/sla/alertas'),
            pedir('stock/alertas'),
            pedir('tickets/retiro/pendientes'),
            pedir('tickets/presupuestos/pendientes'),
            taller ? pedir('envios?estado=enviado&atrasados=true') : null,
            window.WhatsApp?.preparar(),
        ]);
        const vencidos = sla && sla.filter(t => t.horas_restantes < 0).length;
        const hoy = paraHoy([
            { id: 'sla', rapido: 'sla_vencido', n: vencidos, texto: 'SLA vencidos', color: 'text-red-600', borde: 'border-red-200' },
            { id: 'sla', rapido: 'sla_por_vencer', n: sla && sla.length - vencidos, texto: 'SLA por vencer', color: 'text-amber-600', borde: 'border-amber-200' },
            { id: 'retiro', n: retiro && retiro.length, texto: 'Listos para retirar', color: 'text-emerald-700', borde: 'border-emerald-200' },
            { id: 'presupuestos', n: presupuestos && presupuestos.length, tope: true, texto: 'Presupuestos sin respuesta', color: 'text-blue-700', borde: 'border-blue-200' },
            { id: 'stock', n: stock && stock.length, texto: 'Repuestos bajo el mínimo', color: 'text-amber-700', borde: 'border-amber-200' },
            ...(taller ? [{ id: 'externos', n: externos && externos.envios.length, texto: 'Atrasados en el fabricante', color: 'text-fuchsia-700', borde: 'border-fuchsia-200' }] : []),
        ]);
        const bloques = [];
        if (retiro?.length) bloques.push(tarjeta('Listos para retirar', 'green', retiro.map(filaRetiro), '', 'retiro'));
        if (sla?.length) bloques.push(tarjeta('SLA vencidos o por vencer', 'red', sla.map(filaSla), '', 'sla'));
        if (presupuestos?.length) bloques.push(tarjeta('Presupuestos sin respuesta', 'blue', presupuestos.map(filaPresupuesto), '', 'presupuestos', cuantos(presupuestos.length)));
        if (stock?.length) {
            const pie = (auth.getUser()?.role || '') === 'administrador' ? `
                <div class="px-5 py-2.5 border-t text-right"><button type="button" onclick="ui.loadAdminPanel('pedidos')"
                    class="text-xs font-bold text-amber-700 hover:text-amber-900">Armar pedidos a proveedor →</button></div>` : '';
            bloques.push(tarjeta('Repuestos bajo el mínimo', 'amber', stock.map(filaStock), pie, 'stock'));
        }
        // "Para hoy" y las tarjetas son dos bloques del panel (se ordenan por separado, ver panel.js)
        const cajaHoy = document.getElementById('parahoy-panel');
        if (cajaHoy) {
            cajaHoy.innerHTML = hoy;
            if (fallo) components.noCargo(cajaHoy, cargar, I18N.t('No se pudo cargar todo lo de hoy'));
            cajaHoy.classList.remove('hidden');
        }
        panel.innerHTML = bloques.join('');
        conectar(panel);
        panel.classList.toggle('hidden', !bloques.length);
        cajaHoy?.querySelectorAll('[data-ir]').forEach(b => b.addEventListener('click', () => {
            if (b.dataset.ir === 'externos') { window.Envios?.abrir(); return; }
            // Los SLA llevan a la sección Tickets con el rápido puesto (los mismos que cuenta la tarjeta);
            // el resto, a su lista de acá abajo
            if (b.dataset.rapido) { ui.abrirTickets({ qs: 'rapido=' + b.dataset.rapido }); return; }
            panel.classList.add('panel-por-esta-vez');      // si lo tiene oculto, se muestra ahora sin tocar lo guardado
            const destino = document.getElementById(`alerta-${b.dataset.ir}`);
            destino?.scrollIntoView({ behavior: 'smooth', block: 'start' });
            destino?.classList.add('ring-2', 'ring-blue-400');
            setTimeout(() => destino?.classList.remove('ring-2', 'ring-blue-400'), 1500);
        }));
    }

    return { cargar };
})();
window.Alertas = Alertas;
