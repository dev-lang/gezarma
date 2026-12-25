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
    let input = null, cont = null, lista = null;   // lista: flechas y lector de pantalla (ui/lista.js)
    let _q = '';   // búsqueda que está pintada
    const esTaller = () => ['administrador', 'tecnico'].includes(auth.getUser()?.role || '');

    function cerrar() {
        clearTimeout(_espera);
        _ultima++;   // si hay un pedido en curso, su respuesta ya no reabre la lista
        lista.cerrar();
    }

    /** Una sola fila de texto: buscando, sin resultados o error (también la lee el lector de pantalla). */
    function pintarMensaje(texto, clases = 'text-gray-400 italic') {
        cont.innerHTML = `<div role="option" aria-disabled="true" aria-selected="false" class="p-4 ${clases} text-sm">${esc(texto)}</div>`;
        lista.decir(texto);
        lista.mostrar();
    }

    function pintar(resultados, q) {
        _q = q;
        if (!resultados.length) return pintarMensaje('Sin resultados');
        lista.decir('');
        cont.innerHTML = resultados.slice(0, 6).map((t, i) => `
                <div role="option" data-ticket="${t.id}" class="p-4 border-b hover:bg-gray-50 cursor-pointer transition">
                    <div class="flex items-center gap-2">
                        <span class="font-bold text-blue-600 text-sm">${esc(t.numero_rma)}</span>
                        <span class="text-[10px] bg-gray-100 text-gray-500 px-1.5 py-0.5 rounded uppercase">${esc(t.estado)}</span>
                    </div>
                    <div class="text-xs text-gray-500 mt-0.5">${esc(t.producto)} · SN: ${esc(t.numero_serie)}</div>
                    ${esTaller() && t.usuario_nombre ? `<div class="text-xs text-gray-700 mt-0.5" translate="no">${esc(t.usuario_nombre)}</div>` : ''}
                </div>`).join('')
            + (resultados.length > 6 ? `<div role="option" data-todos class="p-3 text-center text-blue-600 text-xs font-bold hover:bg-blue-50 cursor-pointer">Ver los ${resultados.length} resultados →</div>` : '');
        lista.mostrar();
    }

    function abrir(el) {
        cerrar();
        if (el.dataset.ticket) app.viewTicket(+el.dataset.ticket);
        else ui.loadSearchPage(_q);
    }

    function iniciar() {
        input = document.getElementById('global-search');
        // En cada pantalla: pudo entrar otra persona. El cliente no busca por nombre ni teléfono
        if (input) input.placeholder = I18N.t(esTaller() ? 'Buscar por serie, RMA, cliente o teléfono…' : 'Buscar por serie, RMA o producto…');
        if (_iniciada) return;
        cont = document.getElementById('search-results');
        if (!input || !cont) return;
        _iniciada = true;
        lista = ListaConFlechas(input, cont, '[data-ticket], [data-todos]');

        input.addEventListener('keydown', e => {
            if (e.key === 'Escape') { cerrar(); return; }
            if (lista.tecla(e, { reabrir: () => input.value.trim() === _q })) return;
            if (e.key !== 'Enter') return;
            e.preventDefault();
            const q = input.value.trim();
            const elegido = lista.marcada();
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
