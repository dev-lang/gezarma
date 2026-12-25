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
    const CANALES = [['telefono', 'Por teléfono', 'telefono'], ['whatsapp', 'Por WhatsApp', 'mensaje'],
                     ['en_persona', 'En persona', 'usuario'], ['no_atiende', 'Llamé y no atiende', 'alerta']];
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

    function preguntar(ticketId) {
        return new Promise(resolve => {
            const div = document.createElement('div');
            div.className = 'fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-[60] p-4';
            div.setAttribute('data-modal', '');
            div.innerHTML = `
            <div class="bg-white rounded-xl shadow-2xl p-6 w-full max-w-sm" role="dialog" aria-modal="true" aria-labelledby="avisado-titulo">
                <h3 id="avisado-titulo" class="text-lg font-bold text-gray-900 mb-3">${esc(I18N.t('¿Cómo le avisaste?'))}</h3>
                <div class="space-y-2">${CANALES.map(([canal, rotulo, dibujo]) => `
                    <button type="button" data-canal="${canal}" class="w-full flex items-center gap-3 px-4 py-2.5 border border-gray-300 rounded-lg text-left text-sm font-semibold text-gray-700 hover:bg-gray-50 transition">
                        ${icono(dibujo, 'w-4 h-4 text-gray-400')}${esc(I18N.t(rotulo))}</button>`).join('')}
                </div>
                <button type="button" data-cancelar class="w-full mt-4 px-4 py-2 text-gray-500 font-semibold hover:text-gray-700">${esc(I18N.t('Cancelar'))}</button>
            </div>`;
            const fin = r => { div.remove(); resolve(r); };
            div.querySelector('[data-cancelar]').addEventListener('click', () => fin(null));
            div.querySelectorAll('[data-canal]').forEach(b => b.addEventListener('click', async () => {
                div.querySelectorAll('button').forEach(x => { x.disabled = true; });
                try {
                    const ficha = await api.request(`tickets/${ticketId}/aviso`, { method: 'POST', body: JSON.stringify({ canal: b.dataset.canal }) });
                    toast.success(I18N.t('Anotado.'));
                    fin(ficha);
                } catch (err) { toast.error(err.message); fin(null); }
            }));
            document.body.appendChild(div);
            div.querySelector('[data-canal]').focus();
        });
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
