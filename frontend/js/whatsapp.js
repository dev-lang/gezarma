/**
 * whatsapp.js — Avisos al cliente por WhatsApp con un link wa.me: abre el chat con el mensaje ya escrito y
 * lo manda la persona (acá no se envía nada solo). Se activa y configura en Ajustes → Retiro y encuesta.
 *
 *   await WhatsApp.preparar();                              // lee los ajustes (con caché); antes de armar el HTML
 *   WhatsApp.boton(tel, WhatsApp.mensajes.retiro(t))        // '' si no hay teléfono o está desactivado; si no sirve, lo dice
 *   WhatsApp.boton(tel, texto, { compacto: true })          // solo el ícono
 *   WhatsApp.noSirve(tel)                                   // está cargado, pero no alcanza para escribirle
 *
 * Los mensajes aceptan las filas de las alertas (cliente) y el ticket del detalle (usuario_nombre).
 */
const WhatsApp = (() => {
    const CACHE_MS = 60 * 1000;   // así un cambio en Ajustes se ve sin recargar la página
    let _cfg = null, _hasta = 0, _pedido = null;

    /** Trae los ajustes públicos. Si falla no corta nada: queda lo último que se leyó. */
    function preparar() {
        if (_cfg && Date.now() < _hasta) return Promise.resolve();
        _pedido = _pedido || api.request('config/ajustes/publicos')
            .then(p => {
                _cfg = { activo: p.whatsapp_activo === true, prefijo: p.whatsapp_prefijo || '' };
                _hasta = Date.now() + CACHE_MS;
            })
            .catch(() => { /* sin ajustes no hay botón */ })
            .finally(() => { _pedido = null; });
        return _pedido;
    }

    const AREA_15 = /^(11|[2-9]\d{2}|[2-9]\d{3})15(?=\d{6,8}$)/;   // área (11, o 3 o 4 dígitos) + 15 + número

    /** Argentina con el 54 adelante: wa.me lo quiere como 54 + 9 + área + número, sin 0 ni 15. '' si no cierra. */
    function argentino(n, prefijo) {
        const tenia9 = n[2] === '9';
        let r = n.slice(2).replace(/^9/, '').replace(/^0/, '');
        if (r.length === 12) r = r.replace(AREA_15, '$1');
        if (r.length !== 10) return '';
        return '54' + (tenia9 || /^549/.test(prefijo || '549') ? '9' : '') + r;
    }

    /**
     * Teléfono como lo pide wa.me: solo dígitos, con código de país. '' si no se puede armar.
     * Con + (o 00) adelante se respeta tal cual; si no, se saca el 0 inicial y se antepone el prefijo.
     * En Argentina además se saca el 15 y se exige código de área: sin él, el mensaje le llegaría a otro.
     */
    function numero(telefono, prefijo = _cfg?.prefijo || '') {
        const crudo = String(telefono ?? '').split(/[\/,;]/)[0].trim();   // "11 5555-1234 / 4444-5555": el primero
        let n = crudo.replace(/\D/g, '');
        const valido = x => (x.length >= 8 && x.length <= 15 ? x : '');
        const conPais = x => (x.startsWith('54') ? argentino(x, prefijo) || valido(x) : valido(x));
        if (/^\(?\+/.test(crudo)) return conPais(n);
        if (n.startsWith('00')) return conPais(n.slice(2));
        n = n.replace(/^0/, '');
        if (!n) return '';
        if (prefijo.startsWith('54')) {
            if (/^54\d{10,13}$/.test(n)) return argentino(n, prefijo) || n;   // ya tenía el código de país, sin el +
            if (n.length === 12) n = n.replace(AREA_15, '$1');
            if (n.length !== 10 || n.startsWith('15')) return '';
        }
        return valido(prefijo + n);
    }

    /** Hay un teléfono cargado, pero con él no se arma el link: falta el área, sobra un número, tiene un interno… */
    const noSirve = telefono => !!_cfg?.activo && !!String(telefono ?? '').trim() && !numero(telefono);

    function link(telefono, texto = '') {
        const n = numero(telefono);
        return n ? `https://wa.me/${n}?text=${encodeURIComponent(texto)}` : '';
    }

    function boton(telefono, texto = '', { compacto = false } = {}) {
        if (noSirve(telefono)) return `<span class="shrink-0 ${compacto ? 'w-28 text-right' : 'max-w-[11rem]'} text-xs text-amber-700 leading-tight inline-block">${esc(I18N.t('No sirve para WhatsApp: revisá el teléfono'))}</span>`;
        const url = _cfg?.activo ? link(telefono, texto) : '';
        if (!url) return '';
        const rotulo = esc(I18N.t('Escribir por WhatsApp al {0}', telefono));
        const forma = compacto ? 'justify-center w-9 h-9' : 'gap-1.5 px-3 py-1.5 text-sm font-semibold';
        return `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer" data-whatsapp aria-label="${rotulo}" title="${rotulo}"
            class="shrink-0 inline-flex items-center ${forma} rounded-lg border border-emerald-200 text-emerald-700 hover:bg-emerald-100 transition focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-500">${
            icono('mensaje', 'w-4 h-4')}${compacto ? '' : '<span translate="no">WhatsApp</span>'}</a>`;
    }

    // ── Mensajes ─────────────────────────────────────────────────────────────
    function armar(plantilla, t) {
        const taller = window.Barra?.datosMarca?.().nombre || 'GEZARMA';
        const equipo = [t.numero_rma, t.producto].filter(Boolean).join(' · ');
        return I18N.t(plantilla, t.cliente || t.usuario_nombre || '', taller, equipo).replace(/^(\S+) ,/, '$1,');
    }
    const mensajes = {
        retiro: t => armar(t.sin_reparar   // rechazó el presupuesto (GET tickets/retiro/pendientes)
            ? 'Hola {0}, te escribimos de {1}. Ya podés pasar a buscar tu equipo ({2}); no se hizo la reparación.'
            : 'Hola {0}, te escribimos de {1}. Tu equipo ({2}) ya está listo para retirar.', t),
        presupuesto: t => armar('Hola {0}, te escribimos de {1}. Ya está el presupuesto de tu equipo ({2}) y esperamos tu respuesta para seguir.', t),
        saludo: t => armar('Hola {0}, te escribimos de {1} por tu equipo ({2}).', t),
    };

    return { preparar, numero, noSirve, link, boton, mensajes };
})();
window.WhatsApp = WhatsApp;
