/**
 * lista.js — Un campo de texto con una lista de opciones debajo: flechas para recorrerla y lo que
 * necesita un lector de pantalla. La usan la búsqueda de la barra (busqueda.js) y «Buscar cliente»
 * del mostrador (recepcion.js); cada una arma sus opciones y decide qué pasa con Enter.
 *
 *   const lista = ListaConFlechas(input, contenedor, '[data-ticket]', { etiqueta: 'Resultados' });
 *   lista.mostrar() · lista.cerrar() · lista.tecla(e) (true: la usó) · lista.marcada() · lista.decir(texto)
 *
 * Con la lista abierta, Escape cierra solo la lista: ui/modales.js lo respeta por aria-expanded.
 */
let _listas = 0;
function ListaConFlechas(input, cont, selector, { etiqueta = 'Resultados' } = {}) {
    const n = ++_listas;
    let sel = -1;
    if (!cont.id) cont.id = `lista-${n}`;
    for (const [k, v] of Object.entries({ role: 'combobox', autocomplete: 'off', 'aria-autocomplete': 'list',
                                          'aria-controls': cont.id, 'aria-expanded': 'false' })) input.setAttribute(k, v);
    cont.setAttribute('role', 'listbox');
    cont.setAttribute('aria-label', I18N.t(etiqueta));
    const aviso = document.createElement('span');
    aviso.className = 'sr-only';
    aviso.setAttribute('role', 'status');
    cont.after(aviso);

    const opciones = () => [...cont.querySelectorAll(selector)];
    const abierta = () => !cont.classList.contains('hidden');

    function marcar(i) {
        sel = i;
        opciones().forEach((el, k) => {
            if (!el.id) el.id = `lista-${n}-op-${k}`;
            el.setAttribute('role', 'option');
            el.setAttribute('aria-selected', String(k === i));
            el.classList.toggle('bg-blue-50', k === i);
            if (k === i) el.scrollIntoView({ block: 'nearest' });
        });
        if (i >= 0) input.setAttribute('aria-activedescendant', opciones()[i].id);
        else input.removeAttribute('aria-activedescendant');
    }

    function mostrar() {
        cont.classList.remove('hidden');
        input.setAttribute('aria-expanded', 'true');
        marcar(-1);
    }

    function cerrar() {
        cont.classList.add('hidden');
        input.setAttribute('aria-expanded', 'false');
        aviso.textContent = '';
        marcar(-1);
    }

    /** Flechas y Escape. `reabrir`: si la lista se cerró con Escape, abajo la vuelve a abrir. */
    function tecla(e, { reabrir = () => true } = {}) {
        if (e.key === 'Escape') {
            if (!abierta()) return false;
            e.stopPropagation();
            cerrar();
            return true;
        }
        if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return false;
        const total = opciones().length;
        if (!total) return false;
        if (!abierta()) {
            if (e.key !== 'ArrowDown' || !reabrir()) return false;
            mostrar();
        }
        e.preventDefault();
        if (e.key === 'ArrowDown') marcar((sel + 1) % total);
        else marcar(sel <= 0 ? total - 1 : sel - 1);
        return true;
    }

    return { mostrar, cerrar, tecla, abierta, opciones, marcada: () => opciones()[sel], decir: t => { aviso.textContent = t; } };
}
window.ListaConFlechas = ListaConFlechas;
