/**
 * avisado.js — A quién no le llegó el aviso, y «Ya le avisé» (solo el taller; ver services/avisos_cliente.py).
 *
 *   Avisado.revisar(ticketId)     // después de enviar un presupuesto o dejarlo listo: si no le sale el mail, «avisale vos»
 *   Avisado.preguntar(ticketId)   // ¿cómo le avisaste? Lo anota y devuelve la ficha, o null si cancela
 *   Avisado.boton(ticketId)       // el botón de las filas; Avisado.texto(t.avisado) dice quién y cuándo
 *   Avisado.enTicket(ticketId)    // en los datos del cliente: el botón de WhatsApp y quién le avisó. Llamarlo cuando
 *                                 // cambia el estado, el presupuesto o el teléfono: el mensaje es otro
 */
const Avisado = (() => {
    const CANALES = [{ valor: 'telefono', texto: 'Por teléfono', dibujo: 'telefono' }, { valor: 'whatsapp', texto: 'Por WhatsApp', dibujo: 'mensaje' },
                     { valor: 'en_persona', texto: 'En persona', dibujo: 'usuario' }, { valor: 'no_atiende', texto: 'Llamé y no atiende', dibujo: 'alerta' }];
    const DURACION = 15000;      // hay que llegar a leer el teléfono

    /** «Avisado ayer por Ana» o «Llamado el 12/12, no atendió». */
    function texto(a) {
        if (!a) return '';
        const f = new Date(a.fecha), dias = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(f).setHours(0, 0, 0, 0)) / 86400000);
        const cuando = dias === 0 ? I18N.t('hoy') : dias === 1 ? I18N.t('ayer')
            : I18N.t('el {0}', f.toLocaleDateString(I18N.locale, { day: 'numeric', month: 'numeric' }));
        return a.canal === 'no_atiende' ? I18N.t('Llamado {0}, no atendió', cuando) : I18N.t('Avisado {0} por {1}', cuando, a.usuario || '—');
    }

    const boton = id => `<button type="button" data-avise="${id}" class="text-xs font-semibold text-blue-600 hover:text-blue-800 whitespace-nowrap">${esc(I18N.t('Ya le avisé'))}</button>`;

    async function preguntar(ticketId) {
        const canal = await elegirDialog('¿Cómo le avisaste?', CANALES);
        if (!canal) return null;
        try {
            const ficha = await api.request(`tickets/${ticketId}/aviso`, { method: 'POST', body: JSON.stringify({ canal }) });
            toast.success(I18N.t('Anotado.'));
            return ficha;
        } catch (err) { toast.error(err.message); return null; }
    }

    /** Anota y refresca lo que esté a la vista: las alertas del panel o el ticket abierto. */
    async function anotar(ticketId) {
        if (!await preguntar(ticketId)) return;
        if (ui.currentTicketId === ticketId && document.getElementById('detail-section')) { enTicket(ticketId); ui.loadHistory(ticketId); }
        if (document.getElementById('alertas-panel')) window.Alertas?.cargar();
    }

    /** No frena ni pregunta nada: el estado ya cambió. */
    async function revisar(ticketId) {
        try {
            const [f] = await Promise.all([api.request(`tickets/${ticketId}/aviso`), window.WhatsApp?.preparar()]);
            if (ui.currentTicketId === ticketId) enTicket(ticketId, f);
            if (!f.motivo) return;
            toast.avisar(`${I18N.t(f.motivo)}: ${I18N.t('avisale vos')}`, {
                debajo: `<div class="flex flex-wrap items-center gap-3 mt-2 text-sm">
                    ${f.telefono ? `<a href="tel:${esc(f.telefono)}" class="font-semibold text-gray-800 underline-offset-2 hover:underline">${esc(f.telefono)}</a>${window.WhatsApp?.boton(f.telefono, f.whatsapp) || ''}`
                        : `<span class="text-gray-500">${esc(I18N.t('Tampoco tiene teléfono cargado.'))}</span>`}</div>`,
                texto: I18N.t('Ya le avisé'), hacer: () => anotar(ticketId), duracion: DURACION });
        } catch { /* es una ayuda: el cambio ya se guardó */ }
    }

    async function enTicket(ticketId, ficha = null) {
        const caja = document.getElementById('client-avisado');
        if (!caja || !ui._esTaller()) return;
        try { [ficha] = await Promise.all([ficha || api.request(`tickets/${ticketId}/aviso`), window.WhatsApp?.preparar()]); } catch { return; }
        if (ui.currentTicketId !== ticketId) return;
        const chat = document.getElementById('client-whatsapp');
        if (chat && window.WhatsApp) chat.innerHTML = WhatsApp.boton(ficha.telefono, ficha.whatsapp);
        caja.classList.toggle('hidden', !ficha.de_que);
        caja.innerHTML = ficha.de_que ? `${ficha.avisado ? `<span class="text-xs text-gray-500">${esc(texto(ficha.avisado))}</span>` : ''}${boton(ticketId)}` : '';
        caja.querySelector('[data-avise]')?.addEventListener('click', () => anotar(ticketId));
    }

    return { texto, boton, preguntar, anotar, revisar, enTicket };
})();
window.Avisado = Avisado;
