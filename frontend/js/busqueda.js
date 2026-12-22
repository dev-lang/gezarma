/**
 * busqueda.js — Búsqueda global de la barra superior: resultados mientras se
 * escribe (flechas + Enter o clic para abrir uno) y Enter para la página
 * completa (o abrir el ticket si es un RMA exacto).
 *
 * El campo vive en index.html y no se recrea al navegar: se conecta una sola
 * vez. (Antes se conectaba en cada pantalla y, después de navegar un rato,
 * cada tecla disparaba varias búsquedas y Enter abría el ticket varias veces.)
 */
const Busqueda = (() => {
    let _iniciada = false, _espera = null, _ultima = 0;
    let input = null, cont = null, aviso = null;
    let _sel = -1, _q = '';   // resultado marcado con las flechas (-1 = ninguno) y búsqueda que está pintada

    const opciones = () => [...cont.querySelectorAll('[data-ticket], [data-todos]')];

    function marcar(i) {
        _sel = i;
        opciones().forEach((el, n) => {
            el.setAttribute('aria-selected', String(n === i));
            el.classList.toggle('bg-blue-50', n === i);
            if (n === i) el.scrollIntoView({ block: 'nearest' });
        });
        if (i >= 0) input.setAttribute('aria-activedescendant', `search-op-${i}`);
        else input.removeAttribute('aria-activedescendant');
    }

    function mostrar() {
        cont.classList.remove('hidden');
        input.setAttribute('aria-expanded', 'true');
        marcar(-1);
    }

    function cerrar() {
        clearTimeout(_espera);
        _ultima++;   // si hay un pedido en curso, su respuesta ya no reabre la lista
        cont.classList.add('hidden');
        input.setAttribute('aria-expanded', 'false');
        aviso.textContent = '';
        marcar(-1);
    }

    /** Una sola fila de texto: buscando, sin resultados o error (también la lee el lector de pantalla). */
    function pintarMensaje(texto, clases = 'text-gray-400 italic') {
        cont.innerHTML = `<div role="option" aria-disabled="true" aria-selected="false" class="p-4 ${clases} text-sm">${esc(texto)}</div>`;
        aviso.textContent = texto;
        mostrar();
    }

    function pintar(resultados, q) {
        _q = q;
        if (!resultados.length) return pintarMensaje('Sin resultados');
        aviso.textContent = '';
        cont.innerHTML = resultados.slice(0, 6).map((t, i) => `
                <div role="option" id="search-op-${i}" data-ticket="${t.id}" class="p-4 border-b hover:bg-gray-50 cursor-pointer transition">
                    <div class="flex items-center gap-2">
                        <span class="font-bold text-blue-600 text-sm">${esc(t.numero_rma)}</span>
                        <span class="text-[10px] bg-gray-100 text-gray-500 px-1.5 py-0.5 rounded uppercase">${esc(t.estado)}</span>
                    </div>
                    <div class="text-xs text-gray-500 mt-0.5">${esc(t.producto)} · SN: ${esc(t.numero_serie)}</div>
                </div>`).join('')
            + (resultados.length > 6 ? `<div role="option" id="search-op-6" data-todos class="p-3 text-center text-blue-600 text-xs font-bold hover:bg-blue-50 cursor-pointer">Ver los ${resultados.length} resultados →</div>` : '');
        mostrar();
    }

    function abrir(el) {
        cerrar();
        if (el.dataset.ticket) app.viewTicket(+el.dataset.ticket);
        else ui.loadSearchPage(_q);
    }

    /** Flechas: recorren los resultados; si la lista se cerró con Escape, abajo la vuelve a abrir. */
    function mover(e) {
        const total = opciones().length;
        if (!total) return;
        if (cont.classList.contains('hidden')) {
            if (e.key !== 'ArrowDown' || input.value.trim() !== _q) return;
            mostrar();
        }
        e.preventDefault();
        if (e.key === 'ArrowDown') marcar((_sel + 1) % total);
        else marcar(_sel <= 0 ? total - 1 : _sel - 1);
    }

    function prepararAccesibilidad() {
        for (const [k, v] of Object.entries({ role: 'combobox', autocomplete: 'off', 'aria-autocomplete': 'list',
                                              'aria-controls': 'search-results', 'aria-expanded': 'false' })) input.setAttribute(k, v);
        cont.setAttribute('role', 'listbox');
        cont.setAttribute('aria-label', 'Resultados');
        aviso = document.createElement('span');
        aviso.className = 'sr-only';
        aviso.setAttribute('role', 'status');
        cont.after(aviso);
    }

    function iniciar() {
        if (_iniciada) return;
        input = document.getElementById('global-search');
        cont = document.getElementById('search-results');
        if (!input || !cont) return;
        _iniciada = true;
        prepararAccesibilidad();

        input.addEventListener('keydown', e => {
            if (e.key === 'Escape') { cerrar(); return; }
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { mover(e); return; }
            if (e.key !== 'Enter') return;
            e.preventDefault();
            const q = input.value.trim();
            const elegido = opciones()[_sel];
            cerrar();
            clearTimeout(_espera);
            _ultima++;   // descarta resultados que lleguen tarde
            if (elegido) { abrir(elegido); return; }
            if (q.length < 2) return;
            // N° de RMA exacto (tipeado o del lector de código de barras): abre el ticket
            Recepcion.abrirRma(q).then(abierto => {
                if (abierto) input.value = '';
                else ui.loadSearchPage(q);
            });
        });

        input.addEventListener('input', () => {
            clearTimeout(_espera);
            const q = input.value.trim();
            if (q.length < 2) { cerrar(); return; }
            const pedido = ++_ultima;
            pintarMensaje('Buscando…');
            _espera = setTimeout(async () => {
                try {
                    const resultados = await api.searchGlobal(q);
                    if (pedido === _ultima) pintar(resultados, q);   // solo la última búsqueda
                } catch (err) {
                    console.error(err);
                    if (pedido === _ultima && input.value.trim() === q)
                        pintarMensaje('No se pudo buscar. Probá de nuevo.', 'text-red-600');
                }
            }, 300);
        });

        // Al salir con Tab se cierra (un clic en un resultado no pasa el foco a otro control)
        input.addEventListener('blur', e => { if (e.relatedTarget && !cont.contains(e.relatedTarget)) cerrar(); });

        cont.addEventListener('click', e => {
            const el = e.target.closest('[data-ticket], [data-todos]');
            if (el) abrir(el);
        });

        document.addEventListener('click', e => {
            if (!input.contains(e.target) && !cont.contains(e.target)) cerrar();
        });
    }

    return { iniciar };
})();
window.Busqueda = Busqueda;
