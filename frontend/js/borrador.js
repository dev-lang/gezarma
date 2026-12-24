/**
 * borrador.js — Lo que el taller escribe en un ticket (comentario, nota interna, diagnóstico) no se
 * pierde al recargar, tocar un repuesto o ir a otro ticket y volver.
 *
 * Queda en sessionStorage, por usuario y ticket: solo en esa pestaña, y se pierde al cerrarla. Se
 * borra al enviarlo, al descartarlo y con «Cerrar sesión». Si la sesión se vence sola, no: al
 * volver a entrar tiene que seguir ahí. Otro usuario en la misma pestaña no lo ve.
 */
const Borrador = (() => {
    const PREFIJO = 'gezarma-borrador:';
    const CAMPOS = { comentario: 'new-comment', diagnostico: 'update-diagnostic' };
    const $ = id => document.getElementById(id);
    const usuario = () => auth.getUser()?.user_id;
    const clave = ticketId => `${PREFIJO}${usuario()}:${ticketId}`;
    const esTaller = () => ['administrador', 'tecnico'].includes(auth.getUser()?.role);

    function leer(ticketId) {
        try { return JSON.parse(sessionStorage.getItem(clave(ticketId)) || '{}') || {}; } catch { return {}; }
    }

    function escribir(ticketId, datos) {
        try {
            if (datos.comentario || datos.diagnostico) sessionStorage.setItem(clave(ticketId), JSON.stringify(datos));
            else sessionStorage.removeItem(clave(ticketId));
        } catch { /* sin almacenamiento: se sigue sin borrador */ }
    }

    function guardar() {
        const ticketId = ui.currentTicketId;
        if (!ticketId || !esTaller()) return;
        escribir(ticketId, { comentario: $('new-comment')?.value || '', interna: !!$('is-internal-toggle')?.checked,
                             diagnostico: $('update-diagnostic')?.value || '' });
    }

    /** La línea «Borrador sin enviar · Descartar» debajo del campo. */
    function linea(campo, ver) {
        const el = $(CAMPOS[campo]);
        let p = $(`borrador-${campo}`);
        if (!ver || !el) { p?.remove(); return; }
        if (p) return;
        p = document.createElement('p');
        p.id = `borrador-${campo}`;
        p.setAttribute('role', 'status');
        p.className = 'text-xs text-amber-700';
        p.innerHTML = `<span>${esc(I18N.t('Borrador sin enviar'))}</span> · <button type="button" class="font-semibold underline min-h-[44px] sm:min-h-0">${esc(I18N.t('Descartar'))}</button>`;
        p.querySelector('button').addEventListener('click', () => {
            el.value = '';
            if (campo === 'comentario' && $('is-internal-toggle')?.checked) $('is-internal-toggle').click();
            el.dispatchEvent(new Event('input', { bubbles: true }));
            enviado(ui.currentTicketId, campo);
            el.focus();
        });
        el.after(p);
    }

    /** Repone lo que quedó escrito. Lo llama ui.showTicketDetail al terminar de armar la pantalla. */
    function reponer(ticketId) {
        if (!esTaller()) return;
        const d = leer(ticketId);
        for (const [campo, id] of Object.entries(CAMPOS)) {
            if (!d[campo] || !$(id)) continue;
            $(id).value = d[campo];
            linea(campo, true);
        }
        if (d.comentario && d.interna) {
            $('is-internal-toggle').checked = true;
            $('is-internal-toggle').dispatchEvent(new Event('change'));
        }
        if (d.diagnostico && $('save-mgmt-btn')) $('save-mgmt-btn').disabled = !d.diagnostico.trim();
    }

    /** Se envió (o se descartó): ese campo deja de tener borrador. */
    function enviado(ticketId, campo) {
        const d = leer(ticketId);
        d[campo] = '';
        if (campo === 'comentario') d.interna = false;
        escribir(ticketId, d);
        if (ui.currentTicketId === ticketId) linea(campo, false);
    }

    /** «Cerrar sesión»: no queda nada de este usuario en la pestaña. */
    function olvidar() {
        try {
            Object.keys(sessionStorage).filter(k => k.startsWith(`${PREFIJO}${usuario()}:`)).forEach(k => sessionStorage.removeItem(k));
        } catch { /* sin almacenamiento */ }
    }

    /** Se llama en cada bindEvents con su `on`. */
    function conectar(on) {
        on('new-comment', 'input', guardar);
        on('update-diagnostic', 'input', guardar);
        on('is-internal-toggle', 'change', guardar);
    }

    return { conectar, reponer, enviado, olvidar };
})();
window.Borrador = Borrador;
