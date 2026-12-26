/**
 * modales.js — Accesibilidad común a todos los modales, sin tocar cada uno:
 *   - role="dialog" + aria-modal + aria-labelledby (el primer título)
 *   - al abrir, el foco va al primer campo/botón; al cerrar, vuelve a donde estaba
 *   - Escape, o Atrás (navegacion.js), cierra el de arriba (usa su botón de cerrar/cancelar, así corre su lógica)
 *   - Tab no se escapa del modal abierto (salvo a los avisos de toast.js, que quedan a la vista)
 *
 * Se considera modal: un elemento con id "...-modal", [data-modal], o un
 * overlay "fixed inset-0" que contiene un [role=dialog] (los que arman los módulos).
 */
(() => {
    const FOCO = 'input:not([type=hidden]):not([disabled]),select:not([disabled]),textarea:not([disabled]),button:not([disabled]),a[href],[tabindex]:not([tabindex="-1"])';
    const pila = [];          // [{ el, volver }]
    let _antes = null;        // de dónde vino el foco: hay ventanas que enfocan su campo antes de que se las vea acá
    document.addEventListener('focusin', e => { _antes = e.relatedTarget; });
    let _sinTitulo = 0;

    // Un modal es un overlay (fixed inset-0): ojo, "close-modal" y similares son botones, no modales
    const esModal = el => el.nodeType === 1 && (el.hasAttribute('data-modal') ||
        (el.classList.contains('fixed') && el.classList.contains('inset-0') &&
         ((el.id && el.id.endsWith('-modal')) || el.querySelector(':scope > [role=dialog]'))));
    const visible = el => el.isConnected && !el.classList.contains('hidden');
    const enfocables = el => [...el.querySelectorAll(FOCO)].filter(x => x.offsetParent !== null || x === document.activeElement);

    /** ¿Hay alguna ventana abierta? Lo usan los atajos de teclado y el lector de códigos. */
    window.hayVentana = () => [...document.querySelectorAll('[role=dialog]')].some(d =>
        visible(d.closest('[id$="-modal"],[data-modal],.fixed') || d));

    function preparar(el) {
        const caja = el.querySelector(':scope > [role=dialog]') || el;
        caja.setAttribute('role', 'dialog');
        caja.setAttribute('aria-modal', 'true');
        if (!caja.hasAttribute('aria-labelledby') && !caja.hasAttribute('aria-label')) {
            const t = caja.querySelector('h1,h2,h3');
            if (t) { if (!t.id) t.id = `modal-titulo-${++_sinTitulo}`; caja.setAttribute('aria-labelledby', t.id); }
        }
    }

    function abierto(el) {
        if (pila.some(p => p.el === el)) return;
        preparar(el);
        const foco = document.activeElement;
        pila.push({ el, volver: el.contains(foco) ? _antes : foco });
        // Después de que el módulo termine de llenar el modal
        requestAnimationFrame(() => {
            if (!visible(el) || el.contains(document.activeElement)) return;
            const campos = enfocables(el);
            const primero = campos.find(x => x.matches('input,select,textarea')) || campos.find(x => !/close|cerrar/i.test(x.id + ' ' + (x.getAttribute('aria-label') || ''))) || campos[0];
            primero?.focus({ preventScroll: true });
        });
    }

    function cerrado(i) {
        const { el, volver } = pila.splice(i, 1)[0];
        const foco = document.activeElement;
        // Lo que siguió ya se lo llevó. Si es otra ventana, al cerrarla se vuelve acá
        if (foco && foco !== document.body && !el.contains(foco)) { _antes = volver; return; }
        if (volver?.isConnected && typeof volver.focus === 'function' && !pila.length) volver.focus({ preventScroll: true });
    }

    function revisar() {
        for (let i = pila.length - 1; i >= 0; i--) if (!visible(pila[i].el)) cerrado(i);
        document.querySelectorAll('[id$="-modal"],[data-modal],.fixed.inset-0').forEach(el => {
            if (esModal(el) && visible(el)) abierto(el);
        });
    }

    function botonCerrar(el) {
        return el.querySelector('#confirm-cancel-btn,[data-cancelar],[data-cerrar],[id^="close"],[id$="-cancel"],[id$="-close"],[aria-label="Cerrar"]');
    }

    /** Cierra la ventana de arriba con su propio botón, así corre su lógica (preguntar, limpiar). false: no había. */
    window.cerrarVentana = () => {
        const arriba = pila[pila.length - 1]?.el;
        if (!arriba || !visible(arriba)) return false;
        const b = botonCerrar(arriba);
        if (b) b.click(); else arriba.classList.add('hidden');
        return true;
    };

    document.addEventListener('keydown', e => {
        const arriba = pila[pila.length - 1]?.el;
        if (!arriba || !visible(arriba)) return;
        if (e.key === 'Escape') {
            // Una lista abierta debajo de un campo se cierra ella sola (ui/lista.js); el modal queda
            const campo = document.activeElement;
            if (campo?.getAttribute('role') === 'combobox' && campo.getAttribute('aria-expanded') === 'true') return;
            e.preventDefault(); e.stopPropagation();
            window.cerrarVentana();
        } else if (e.key === 'Tab') {
            const campos = enfocables(arriba);
            if (!campos.length) return;
            // Después del último campo vienen los avisos a la vista (un error queda hasta cerrarlo) y se vuelve a empezar
            const avisos = enfocables(document.getElementById('toast-container'));
            const vuelta = [campos[campos.length - 1], ...avisos, campos[0]];
            const paso = e.shiftKey ? -1 : 1;
            const i = e.shiftKey ? vuelta.lastIndexOf(document.activeElement) : vuelta.indexOf(document.activeElement);
            if (vuelta[i + paso] && i >= 0) { e.preventDefault(); vuelta[i + paso].focus(); }
            else if (!arriba.contains(document.activeElement)) { e.preventDefault(); campos[0].focus(); }
        }
    }, true);

    let _pendiente = false;
    new MutationObserver(() => {
        if (_pendiente) return;
        _pendiente = true;
        queueMicrotask(() => { _pendiente = false; revisar(); });
    }).observe(document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
})();

/** Una ventana nueva, con título y botón de cerrar. `cuerpo` va escapado por quien la pide. */
function modal(titulo, subtitulo, cuerpo, ancho = 'max-w-4xl') {
    const div = document.createElement('div');
    div.className = 'fixed inset-0 bg-black bg-opacity-50 flex items-start sm:items-center justify-center z-[70] p-4 overflow-y-auto';
    div.setAttribute('data-modal', '');
    div.innerHTML = `
    <div class="bg-white rounded-2xl shadow-2xl w-full ${ancho} my-auto" role="dialog" aria-modal="true">
        <div class="flex ${subtitulo ? 'items-start' : 'items-center'} justify-between gap-3 px-6 py-4 border-b">
            <div><h3 class="text-lg font-extrabold text-gray-900" translate="no">${esc(titulo)}</h3>
                ${subtitulo ? `<p class="text-sm text-gray-500">${esc(subtitulo)}</p>` : ''}</div>
            <button type="button" data-cerrar class="w-10 h-10 rounded-lg text-gray-400 hover:text-gray-700 hover:bg-gray-100 flex items-center justify-center" aria-label="${esc(I18N.t('Cerrar'))}">${icono('x', 'w-5 h-5')}</button>
        </div>
        ${cuerpo}
    </div>`;
    div.querySelectorAll('[data-cerrar]').forEach(b => b.addEventListener('click', () => div.remove()));
    document.body.appendChild(div);
    return div;
}
window.modal = modal;
