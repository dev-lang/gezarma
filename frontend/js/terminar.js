/**
 * terminar.js — La pregunta antes de cerrar o cancelar un ticket, desde el detalle y desde el tablero.
 *
 *   const extra = await TerminarTicket.preguntar(ticketId, estado, etiqueta)
 *
 * null si no confirma; si no, lo que va con el cambio de estado. Al cancelar un ticket con repuestos
 * cargados pregunta cuántos vuelven al stock: arranca en 0, porque una pieza usada no vuelve.
 */
const TerminarTicket = (() => {
    const CANCELADO = 'Cancelado';

    function lista(repuestos, sinRespuesta) {
        const div = document.createElement('div');
        div.className = 'text-left text-sm mb-6 space-y-3';
        div.innerHTML = (sinRespuesta ? `<p class="text-amber-700">${esc(I18N.t('Hay un presupuesto enviado sin respuesta.'))}</p>` : '')
            + (repuestos.length ? `
            <p class="font-semibold text-gray-700">${esc(I18N.t('¿Cuántos repuestos vuelven al stock?'))}</p>
            <ul class="space-y-3 max-h-60 overflow-y-auto">${repuestos.map(r => `
                <li>
                    <label class="flex items-center gap-3">
                        <span class="min-w-0 flex-1 text-gray-700"><span translate="no">${esc(r.nombre)}</span>
                            <span class="block text-xs text-gray-500">${esc(I18N.t('Cargados: {0}', r.cantidad))}</span></span>
                        <input type="number" inputmode="numeric" min="0" max="${r.cantidad}" value="0" data-devolver="${r.id}"
                            class="w-20 px-3 py-2 border rounded-lg text-sm text-right">
                    </label>
                    ${r.stock < 0 ? `<p class="text-xs text-amber-700 mt-1">${esc(I18N.t('El stock está en {0}: si la pieza nunca llegó, indicá que vuelve.', r.stock))}</p>` : ''}
                </li>`).join('')}</ul>` : '');
        // Lo que se escriba queda siempre entre 0 y lo cargado: el diálogo no tiene dónde mostrar un error
        div.addEventListener('change', e => {
            const i = e.target;
            i.value = Math.min(+i.max, Math.max(0, Math.trunc(+i.value) || 0));
        });
        return div;
    }

    async function preguntar(ticketId, estado, etiqueta) {
        let extra = null;
        if (estado === CANCELADO) {
            try {
                const [t, p] = await Promise.all([api.getTicket(ticketId), api.getPresupuesto(ticketId).catch(() => null)]);
                const sinRespuesta = p?.estado === 'enviado', repuestos = t.repuestos_usados || [];
                if (sinRespuesta || repuestos.length) extra = lista(repuestos, sinRespuesta);
            } catch (err) { toast.error(err.message); return null; }     // sin saber qué tiene cargado no se cancela
        }
        const ok = await confirmDialog(I18N.t('¿Pasar el ticket a «{0}»?', I18N.t(etiqueta || estado)),
            I18N.t('El ticket se cierra y, si está activado, se le avisa al cliente.'), I18N.t('Confirmar'), { peligro: false, extra });
        if (!ok) return null;
        const devolver = [...(extra?.querySelectorAll('[data-devolver]') || [])]
            .map(i => ({ part_id: +i.dataset.devolver, cantidad: +i.value })).filter(d => d.cantidad > 0);
        return devolver.length ? { devolver } : {};
    }

    return { preguntar };
})();
