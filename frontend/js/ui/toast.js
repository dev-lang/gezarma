/**
 * toast.js — Avisos que no frenan la pantalla.
 *   toast.success('Ticket creado') | toast.error('…') | toast.warning('…') | toast.info('…')
 *
 * Un error queda hasta que se cierra o se cambia de pantalla; los demás duran unos segundos. A la vista
 * hay como mucho 2 errores (1 en el celular) y siempre queda lugar para un aviso breve.
 * Lo que hay que corregir y ya está marcado en el formulario es warning, no error.
 */
const toast = (() => {
    const DURATION = 4000;
    const DURATION_DESHACER = 7000;   // un poco más, para llegar a apretar "Deshacer"
    const YA_LEIDO = 10000;           // un éxito cierra los errores que llevan este tiempo a la vista

    const ICONS = {
        success: `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M5 13l4 4L19 7"/></svg>`,
        error:   `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"/></svg>`,
        info:    `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 16h-1v-4h-1m1-4h.01M12 2a10 10 0 100 20A10 10 0 0012 2z"/></svg>`,
        warning: `<svg class="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/></svg>`,
    };

    const STYLES = {
        success: 'bg-white border-l-4 border-green-500 text-gray-800',
        error:   'bg-white border-l-4 border-red-500 text-gray-800',
        info:    'bg-white border-l-4 border-blue-500 text-gray-800',
        warning: 'bg-white border-l-4 border-amber-400 text-gray-800',
    };

    const ICON_STYLES = {
        success: 'text-green-500',
        error:   'text-red-500',
        info:    'text-blue-500',
        warning: 'text-amber-400',
    };

    const aLaVista = esError => [...document.querySelectorAll('#toast-container > div:not(.toast-leave)')]
        .filter(el => el.esError === esError);
    const sacar = (els, si) => els.filter(si).forEach(el => el.remove());

    /** Deja lugar: los errores más viejos, y después los avisos breves más viejos. */
    function hacerLugar() {
        const celular = window.matchMedia('(max-width: 639px)').matches;
        const errores = aLaVista(true), breves = aLaVista(false);
        while (errores.length > (celular ? 1 : 2)) errores.shift().remove();
        while (breves.length > 1 && errores.length + breves.length > (celular ? 2 : 3)) breves.shift().remove();
    }

    let _pantalla = null;
    /** Lo llama cada cambio de pantalla. Un error de recién queda: es de lo que se acaba de hacer. */
    function pantalla(cual) {
        if (cual === _pantalla) return;      // redibujar la misma no lo saca
        _pantalla = cual;
        sacar(aLaVista(true), el => Date.now() - el.desde > 1000);
    }

    /** `accion`: { texto, hacer, confirma } suma un botón; `debajo` (HTML ya escapado) y `duracion` son para avisar(). */
    function show(message, type = 'info', accion = null) {
        const container = document.getElementById('toast-container');
        if (!container) return;

        const esError = type === 'error';
        if (esError) sacar(aLaVista(true), el => el.texto === message);      // el mismo lo reemplaza, no se suma
        if (type === 'success') sacar(aLaVista(true), el => Date.now() - el.desde >= YA_LEIDO);

        const el = Object.assign(document.createElement('div'), { esError, texto: message, desde: Date.now() });
        el.className = `pointer-events-auto flex items-start gap-3 px-4 py-3 rounded-xl shadow-lg sm:min-w-[280px] sm:max-w-sm toast-enter ${STYLES[type]}`;
        el.setAttribute('role', esError ? 'alert' : 'status');
        el.innerHTML = `
            <span class="${ICON_STYLES[type]} shrink-0 mt-0.5">${ICONS[type]}</span>
            <div class="flex-1 min-w-0"><p class="text-sm font-medium leading-snug">${esc(message)}</p>${accion?.debajo || ''}</div>
            ${accion ? `<button type="button" data-accion class="shrink-0 text-sm font-bold text-blue-600 hover:text-blue-800 underline-offset-2 hover:underline">${esc(accion.texto)}</button>` : ''}
            <button type="button" data-cerrar aria-label="Cerrar" class="text-gray-300 hover:text-gray-500 shrink-0 ml-2 mt-0.5 text-lg leading-none">×</button>
        `;
        el.querySelector('[data-cerrar]').addEventListener('click', () => el.remove());
        if (accion) {
            el.querySelector('[data-accion]').addEventListener('click', async () => {
                el.remove();
                try { await accion.hacer(); if (accion.confirma) toast.info(accion.confirma); }
                catch (err) { toast.error(err.message || 'No se pudo deshacer.'); }
            }, { once: true });
        }

        container.appendChild(el);
        hacerLugar();
        if (esError) return;

        setTimeout(() => {
            if (!el.isConnected) return;
            el.classList.remove('toast-enter');
            el.classList.add('toast-leave');
            el.addEventListener('animationend', () => el.remove());
        }, accion?.duracion || (accion ? DURATION_DESHACER : DURATION));
    }

    return {
        success: (msg) => show(msg, 'success'),
        error:   (msg) => show(msg, 'error'),
        info:    (msg) => show(msg, 'info'),
        warning: (msg) => show(msg, 'warning'),
        /** Acción reversible: toast.deshacer('Etiqueta quitada.', () => api.addTag(...)) */
        deshacer: (msg, hacer) => show(msg, 'success', { texto: 'Deshacer', hacer, confirma: 'Se deshizo el cambio.' }),
        /** Algo que le toca hacer a la persona: queda más tiempo, con datos debajo del texto y un botón */
        avisar: (msg, opciones) => show(msg, 'warning', opciones),
        /** Aviso con un botón propio: toast.accion('Ticket creado.', 'Abrir', () => app.viewTicket(id)) */
        accion: (msg, texto, hacer) => show(msg, 'success', { texto, hacer }),
        pantalla,
        /** Salió bien lo que venía fallando: los errores ya no van */
        limpiar: () => sacar(aLaVista(true), () => true),
    };
})();
