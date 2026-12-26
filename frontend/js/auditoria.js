/**
 * auditoria.js — Administración → Registro: quién cambió qué y quién se llevó datos, por día.
 *
 * Solo se lee. Cada acción que anota el servidor (TEMA_DE, en services/auditoria.py) tiene acá su frase.
 * Lo que no se guarda (claves, nombres y teléfonos) se dice que no se guarda.
 */
const Auditoria = (() => {
    const $ = id => document.getElementById(id);
    const LARGO = 60;                    // un texto más largo no entra en el renglón
    let _filas = [], _hayMas = false, _turno = 0;

    // ── Partes de una frase ──────────────────────────────────────────────────
    /** La frase se traduce entera y recién después lleva las partes, que ya son HTML. */
    const frase = (texto, ...partes) => esc(texto).replace(/\{(\d)\}/g, (_, i) => partes[i]);
    const tal = texto => `<span translate="no">${esc(texto)}</span>`;
    const negrita = html => `<b class="font-semibold text-gray-900">${html}</b>`;
    const flecha = (antes, despues) => `${tal(antes)} → ${tal(despues)}`;
    const rol = r => I18N.t(components.nombreRol(r));
    const lista = textos => new Intl.ListFormat(I18N.locale, { type: 'conjunction' }).format([...new Set(textos)]);
    const pesos = n => `$\u00a0${numero(n, n % 1 ? 2 : 0)}`;
    const desplegable = (titulo, html) => `<details><summary class="cursor-pointer font-semibold text-blue-700 hover:text-blue-900">${esc(titulo)}</summary>${html}</details>`;
    const fecha = iso => new Date(`${iso}T12:00:00`).toLocaleDateString(I18N.locale);
    // De un cliente se anota solo el número: el nombre sale de su ficha, y si se borró ya no está
    const cuenta = d => d.nombre ? negrita(tal(d.nombre)) : esc(I18N.t('un cliente (n.º {0})', d.id));

    const CAMPOS = { nombre: () => I18N.t('nombre'), email: () => I18N.t('email'), telefono: () => I18N.t('teléfono') };
    const LISTAS = {
        tickets: () => I18N.t('Tickets'), productos: () => I18N.t('Productos'), repuestos: () => I18N.t('Repuestos'),
        usuarios: () => I18N.t('Usuarios'), envios: () => I18N.t('Fuera del taller'), horas: () => I18N.t('Horas'),
        facturas_compra: () => I18N.t('Facturas de compra'),
    };
    const INGRESO = () => I18N.t('fecha de ingreso'), CLIENTE = () => I18N.t('cliente');
    const FILTROS = {
        estado: () => I18N.t('estado'), tecnico: () => I18N.t('técnico'), prioridad: () => I18N.t('prioridad'), cliente: CLIENTE, cliente_id: CLIENTE,
        categoria: () => I18N.t('categoría'), producto: () => I18N.t('producto'), garantia: () => I18N.t('garantía'), etiqueta: () => I18N.t('etiqueta'),
        ubicacion: () => I18N.t('ubicación'), ingreso: INGRESO, desde: INGRESO, hasta: INGRESO, dias_min: () => I18N.t('días en el taller'),
        q: () => I18N.t('búsqueda'), rapido: () => I18N.t('filtro rápido'), destino: () => I18N.t('destino'),
    };

    function salida(d) {
        const { desde, hasta, ...resto } = d.filtros || {};
        const nombres = Object.keys(desde && hasta ? resto : d.filtros || {}).map(f => FILTROS[f]?.() || f);
        return esc([d.filas === 1 ? I18N.t('1 fila') : I18N.t('{0} filas', numero(d.filas)),
                    desde && hasta && I18N.t('del {0} al {1}', fecha(desde), fecha(hasta)),
                    nombres.length && I18N.t('con filtro de {0}', lista(nombres))].filter(Boolean).join(' · '));
    }

    function valor(v, c) {
        if (typeof v === 'boolean') return v ? I18N.t('Sí') : I18N.t('No');
        if (v === '') return I18N.t('vacío');
        if (typeof v === 'number') return c.moneda ? pesos(v) : numero(v);
        return c.opcion ? I18N.t(v) : v;
    }

    function cambio(c) {
        if (!('despues' in c)) return esc(I18N.t('El valor no se guarda'));
        const antes = valor(c.antes, c), despues = valor(c.despues, c);
        if (Math.max(antes.length, despues.length) <= LARGO && !/\n/.test(antes + despues)) return flecha(antes, despues);
        const texto = (titulo, t) => `<span class="block mt-2 text-xs font-semibold text-gray-600">${esc(titulo)}</span>
            <span class="block whitespace-pre-wrap break-words" translate="no">${esc(t)}</span>`;
        return desplegable(I18N.t('Ver el texto'), texto(I18N.t('Antes'), antes) + texto(I18N.t('Después'), despues));
    }

    function importacion(d) {
        const precios = (d.precios || []).map(([codigo, antes, despues]) => `<div>${negrita(tal(codigo))}: ${flecha(pesos(antes), pesos(despues))}</div>`);
        return `${tal(d.archivo)} · ${esc(I18N.t('nuevos: {0}, actualizados: {1}', numero(d.creados), numero(d.actualizados)))}`
            + (precios.length ? desplegable(I18N.t('Precios que cambiaron: {0}', numero(precios.length)), precios.join('')) : '');
    }

    const intentos = d => [
        esc(d.cuantos === 1 ? I18N.t('1 intento') : I18N.t('{0} intentos', numero(d.cuantos))),
        d.tipo === 'nadie' ? esc(I18N.t('de una cuenta que no existe')) : d.tipo && frase(I18N.t('de {0}'), cuenta(d)),
        d.conexion && frase(I18N.t('desde {0}'), tal(d.conexion)),
    ].filter(Boolean).join(' · ');

    // Acción → [qué pasó, el detalle de abajo]. {0} es quién lo hizo
    const FRASES = {
        usuario_alta: (q, d) => [frase(I18N.t('{0} creó la cuenta de {1}'), q, cuenta(d)), esc(rol(d.despues))],
        usuario_rol: (q, d) => [frase(I18N.t('{0} cambió el rol de {1}'), q, cuenta(d)), flecha(rol(d.antes), rol(d.despues))],
        usuario_activo: (q, d) => [frase(d.despues ? I18N.t('{0} volvió a habilitar la cuenta de {1}') : I18N.t('{0} deshabilitó la cuenta de {1}'), q, cuenta(d))],
        usuario_datos: (q, d) => [frase(I18N.t('{0} cambió los datos de {1}'), q, cuenta(d)),
                                  esc(`${lista(d.campos.map(c => CAMPOS[c]()))} · ${I18N.t('los valores no se guardan')}`)],
        usuario_clave: (q, d) => [frase(I18N.t('{0} generó una clave temporal para {1}'), q, cuenta(d))],
        usuario_borrado: (q, d) => [frase(I18N.t('{0} borró la cuenta de {1}'), q, cuenta(d)), esc(rol(d.antes))],
        clave_recuperada: (_, d) => [frase(I18N.t('Se generó una clave temporal para {0} desde la PC del servidor'), cuenta(d))],
        intentos_borrados: (q, d) => [frase(I18N.t('{0} borró intentos de ingreso fallidos'), q), intentos(d)],
        ajustes: (q, { cambios }) => cambios.length === 1
            ? [frase(I18N.t('{0} cambió {1}'), q, negrita(esc(I18N.t(cambios[0].etiqueta)))), cambio(cambios[0])]
            : [frase(I18N.t('{0} cambió {1} ajustes'), q, cambios.length),
               cambios.map(c => `<div><span class="font-semibold">${esc(I18N.t(c.etiqueta))}:</span> ${cambio(c)}</div>`).join('')],
        exporto: (q, d) => [frase(I18N.t('{0} exportó {1} en {2}'), q, negrita(esc(LISTAS[d.que]())), d.formato === 'xlsx' ? 'Excel' : 'CSV'), salida(d)],
        copia_descargada: (q, d) => [frase(I18N.t('{0} descargó una {1}'), q, negrita(esc(I18N.t('copia de seguridad')))), tal(d.nombre)],
        copia_borrada: (q, d) => [frase(I18N.t('{0} borró una {1}'), q, negrita(esc(I18N.t('copia de seguridad')))), tal(d.nombre)],
        bi_token_creado: (q, d) => [frase(I18N.t('{0} creó el token de Power BI {1}'), q, negrita(tal(d.nombre))),
                                    esc(d.con_clientes ? I18N.t('Con datos de clientes') : I18N.t('Sin datos de clientes'))],
        bi_token_revocado: (q, d) => [frase(I18N.t('{0} revocó el token de Power BI {1}'), q, negrita(tal(d.nombre)))],
        repuesto_precio: (q, d) => [frase(I18N.t('{0} cambió el precio de {1}'), q, negrita(tal(d.nombre))),
                                    flecha(pesos(d.antes), pesos(d.despues)) + (d.pedido ? ` · ${esc(I18N.t('al recibir el pedido {0}', d.pedido))}` : '')],
        importo: (q, d) => [frase(I18N.t('{0} importó {1}'), q, negrita(esc(LISTAS[d.que]()))), importacion(d)],
        stock_nota: (q, d) => [frase(I18N.t('{0} cambió la nota de un movimiento de stock de {1}'), q, negrita(tal(d.nombre))), cambio(d)],
        repuesto_borrado: (q, d) => [frase(I18N.t('{0} borró el repuesto {1}'), q, negrita(tal(d.nombre))), tal(d.descripcion)],
        producto_borrado: (q, d) => [frase(I18N.t('{0} borró el producto {1}'), q, negrita(tal(d.nombre)))],
    };

    // ── Pantalla ─────────────────────────────────────────────────────────────
    function filaHtml(f) {
        const [que, detalle] = FRASES[f.accion](f.usuario && negrita(tal(f.usuario)), f.detalle);
        const hora = new Date(f.fecha).toLocaleTimeString(I18N.locale, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
        return `<li class="flex gap-4 px-5 py-3 text-sm">
            <time datetime="${esc(f.fecha)}" class="w-10 shrink-0 text-gray-500 tabular-nums" ${f.ip ? `title="${esc(I18N.t('Desde la dirección {0}', f.ip))}"` : ''}>${esc(hora)}</time>
            <div class="flex-1 min-w-0 break-words text-gray-700"><p>${que}</p>${detalle ? `<div class="mt-0.5 text-gray-500">${detalle}</div>` : ''}</div>
        </li>`;
    }

    function tituloDia(d) {
        const hoy = new Date(), dia0 = x => new Date(x).setHours(0, 0, 0, 0);
        const faltan = Math.round((dia0(hoy) - dia0(d)) / 86400000);
        let texto = d.toLocaleDateString(I18N.locale, { weekday: 'long', day: 'numeric', month: 'long',
                                                         ...(d.getFullYear() === hoy.getFullYear() ? {} : { year: 'numeric' }) });
        if (I18N.codigo.startsWith('es')) texto = texto.replace(',', '');           // «jueves 24 de diciembre»
        return faltan === 0 ? I18N.t('Hoy, {0}', texto) : faltan === 1 ? I18N.t('Ayer, {0}', texto) : texto[0].toUpperCase() + texto.slice(1);
    }

    function render() {
        const dias = new Map();
        _filas.forEach(f => {
            const titulo = tituloDia(new Date(f.fecha));
            dias.set(titulo, [...(dias.get(titulo) || []), f]);
        });
        $('registro-lista').innerHTML = !_filas.length
            ? components.vacio({ icono: 'historial', titulo: I18N.t('No hay nada anotado con esos filtros.'), chico: true })
            : [...dias].map(([titulo, filas]) => `<section>
                <h3 class="mb-2 text-sm font-bold text-gray-800">${esc(titulo)}</h3>
                <ul class="bg-white rounded-2xl shadow border border-gray-100 divide-y">${filas.map(filaHtml).join('')}</ul>
            </section>`).join('') + (_hayMas ? `<button type="button" id="registro-mas"
                class="w-full py-2.5 bg-white border border-gray-300 rounded-lg text-sm font-semibold text-gray-700 hover:bg-gray-50">${esc(I18N.t('Ver más'))}</button>` : '');
        $('registro-mas')?.addEventListener('click', () => cargar({ mas: true }));
        $('registro-estado').textContent = I18N.t('Se muestran {0}.', _filas.length);
    }

    async function cargar({ mas = false } = {}) {
        const root = $('registro-lista');
        if (!root) return;
        const turno = ++_turno, vistas = mas ? _filas.length : 0;
        const quien = $('registro-quien'), dias = $('registro-dias'), tema = $('registro-tema');
        [quien, dias, tema].forEach(s => { s.onchange = () => cargar(); });
        if (mas) $('registro-mas').disabled = true; else skeleton.list('registro-lista', 4);
        const q = new URLSearchParams({ dias: dias.value });
        if (quien.value) q.set('usuario_id', quien.value);
        if (tema.value) q.set('tema', tema.value);
        if (mas) q.set('antes_de', _filas.at(-1).id);
        try {
            const datos = await api.request(`auditoria?${q}`);
            if (turno !== _turno || !$('registro-lista')) return;
            _filas = mas ? [..._filas, ...datos.filas] : datos.filas;
            _hayMas = datos.hay_mas;
            const elegido = quien.value;
            quien.innerHTML = `<option value="">${esc(I18N.t('Todos'))}</option>`
                + datos.usuarios.map(u => `<option value="${Number(u.id)}" translate="no">${esc(u.nombre)}</option>`).join('');
            quien.value = elegido;
            render();
        } catch (err) {
            if (turno === _turno) components.noCargo($('registro-lista'), () => cargar(), I18N.t('No se pudo cargar el registro.'), { entero: true, detalle: err.message });
            return;
        }
        if (mas) {                       // el botón se redibujó: se sigue desde la primera nueva
            const nueva = root.querySelectorAll('li')[vistas];
            nueva.tabIndex = -1;
            nueva.focus({ preventScroll: true });
        }
    }

    return { cargar };
})();
window.Auditoria = Auditoria;
