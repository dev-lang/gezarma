/**
 * budget-finanzas.js — Administración: Finanzas (totales, gráfico y tabla por mes).
 * Lo re-exporta budget.js.
 */
import { $, fmt } from './budget-comun.js';

// Finanzas en pesos o en dólares (cotización de cada día; ver cotizaciones.js)
const _usd = new Intl.NumberFormat(I18N.locale, { style: 'currency', currency: 'USD' });
let _finMoneda = (() => { try { return localStorage.getItem('gezarma-fin-moneda') === 'USD' ? 'USD' : 'ARS'; } catch { return 'ARS'; } })();
let _finPeriodo = 'mes';      // siempre abre en «este mes»: con inflación, el total histórico no dice cómo viene
const fmtF = n => _finMoneda === 'USD' ? _usd.format(+n || 0) : fmt(n);

/* ═══════════════════════════════════════════════════════════════════════════
   ADMIN — Financial Stats
   ═══════════════════════════════════════════════════════════════════════════ */

/** Un grupo de botones donde hay uno elegido (moneda, período). */
function conectarGrupo(dato, elegido, alElegir) {
    document.querySelectorAll(`[data-${dato}]`).forEach(b => {
        const valor = b.getAttribute(`data-${dato}`), activo = valor === elegido;
        b.classList.toggle('bg-white', activo); b.classList.toggle('shadow', activo);
        b.classList.toggle('text-gray-800', activo); b.classList.toggle('text-gray-500', !activo);
        b.setAttribute('aria-pressed', activo ? 'true' : 'false');
        if (b.dataset.conectado) return;
        b.dataset.conectado = '1';
        b.addEventListener('click', () => { alElegir(valor); initFinancialStats(); });
    });
}

function conectarBotones() {
    conectarGrupo('fin-periodo', _finPeriodo, v => { _finPeriodo = v; });
    conectarGrupo('fin-moneda', _finMoneda, v => {
        _finMoneda = v;
        try { localStorage.setItem('gezarma-fin-moneda', v); } catch { /* */ }
    });
    const btn = $('fin-cotizaciones-btn');
    if (btn && !btn.dataset.conectado) {
        btn.dataset.conectado = '1';
        btn.addEventListener('click', () => window.Cotizaciones && Cotizaciones.abrir(() => initFinancialStats()));
    }
}

async function mostrarCotizacion(s) {
    const el = $('fin-cotizacion');
    if (!el) return;
    if (_finMoneda !== 'USD') { el.textContent = I18N.t('Montos en pesos, tal como se cargaron.'); return; }
    let r = null;
    try { r = (await api.request('cotizaciones/?limite=1')).resumen; } catch { /* */ }
    const partes = [r && r.ultima_fecha
        ? I18N.t('En dólares con la cotización {0} de la fecha de cada presupuesto (última: {1} · {2}).',
                 r.ultima_fuente === 'bcra' ? I18N.t('del BCRA') : I18N.t('cargada a mano'),
                 new Date(r.ultima_fecha + 'T12:00').toLocaleDateString(I18N.locale), fmt(r.ultimo_valor))
        : I18N.t('Todavía no hay cotizaciones del dólar cargadas.')];
    if (s.sin_cotizacion) partes.push(I18N.t(s.sin_cotizacion === 1 ? '1 presupuesto sin cotización para su fecha no se cuenta.' : '{0} presupuestos sin cotización para su fecha no se cuentan.', s.sin_cotizacion));
    el.textContent = partes.join(' ');
    el.classList.toggle('text-amber-700', !!s.sin_cotizacion || !(r && r.ultima_fecha));
}

let _ultimoPedido = null;
const dia = iso => new Date(iso + 'T12:00').toLocaleDateString(I18N.locale, { day: '2-digit', month: '2-digit', year: 'numeric' });

/** De cuándo son las tarjetas, y contra qué se comparan. */
function titular(s) {
    const a = s.anterior;
    $("fin-titulo").textContent = !a ? I18N.t('Todo, desde el primer presupuesto aprobado')
        : I18N.t(s.periodo === 'mes' ? 'Este mes: {0} al {1}' : 'Mes pasado: {0} al {1}', dia(s.desde), dia(s.hasta));
    ["ingreso", "ganancia", "costo"].forEach(k => {
        const el = $(`fin-${k}-antes`);
        el.textContent = a ? I18N.t('{0} del {1} al {2}', fmtF(a[k]), dia(a.desde), dia(a.hasta)) : '';
    });
}

/** Aprobado no es cobrado, si va con IVA, y qué quedó afuera por cancelado. */
function aclarar(s) {
    const c = s.cancelados, partes = [I18N.t('Aprobado no es cobrado.'),
        s.con_iva ? I18N.t('Los montos llevan IVA incluido, según Ajustes.') : I18N.t('Los montos van sin IVA, según Ajustes.')];
    if (c.cantidad) partes.push(I18N.t(c.cantidad === 1 ? 'No suma 1 aprobado de un ticket cancelado: {1}, con {2} de costo presupuestado.'
        : 'No suman {0} aprobados de tickets cancelados: {1}, con {2} de costo presupuestado.', c.cantidad, fmtF(c.ingreso), fmtF(c.costo)));
    $("fin-aclaracion").textContent = partes.join(' ');
}

export async function initFinancialStats() {
    const ids = ["fin-ingreso-total","fin-ganancia-total","fin-costo-total",
                 "fin-margen","fin-ganancia-prom","fin-costo-prom"];
    ids.forEach(id => { const el = $(id); if (el) el.textContent = "Cargando..."; });

    try {
        conectarBotones();
        const pedido = `budget/stats/financiero?moneda=${_finMoneda}&periodo=${_finPeriodo}`;
        _ultimoPedido = pedido;
        const s = await api.request(pedido);
        if (pedido !== _ultimoPedido) return;      // se eligió otra cosa mientras cargaba
        titular(s);
        mostrarCotizacion(s);
        aclarar(s);
        $("fin-ingreso-total").textContent  = fmtF(s.ingreso_total);
        $("fin-ganancia-total").textContent = fmtF(s.ganancia_total);
        $("fin-costo-total").textContent    = fmtF(s.costo_total);
        $("fin-margen").textContent         = s.ingreso_total ? `${numero(s.margen_promedio, 1)}%` : I18N.t('Sin datos');
        $("fin-ganancia-prom").textContent  = fmtF(s.ganancia_promedio_ticket);
        $("fin-costo-prom").textContent     = fmtF(s.costo_promedio_ticket);
        $("fin-tickets-count").textContent  = I18N.t(s.tickets_con_presupuesto === 1 ? '1 presupuesto aprobado' : '{0} presupuestos aprobados', s.tickets_con_presupuesto);

        renderMonthlyChart(s);
        renderMonthlyTable(s);
    } catch (e) {
        ids.forEach(id => { const el = $(id); if (el) el.textContent = "—"; });
        const count = $("fin-tickets-count"); if (count) count.textContent = "";      // era de otra moneda
        const tabla = $("fin-monthly-table"); if (tabla) tabla.innerHTML = "";
        components.noCargo($("fin-chart"), initFinancialStats, "No se pudieron cargar las finanzas.", { entero: true, detalle: e.message });
        console.error("Financial stats error:", e);
    }
}

function renderMonthlyChart(s) {
    const container = $("fin-chart");
    if (!container) return;
    const meses = Object.keys(s.ganancias_por_mes).slice(-12);     // los últimos 12; la tabla los trae todos
    if (!meses.length) {
        container.innerHTML = '<p class="text-gray-400 text-sm text-center py-8">Sin datos aún</p>';
        return;
    }

    const maxVal = Math.max(
        ...meses.map(m => s.ingresos_por_mes[m]), ...meses.map(m => s.ganancias_por_mes[m]), 1
    );

    container.innerHTML = `
        <div class="flex items-end gap-3 h-40 overflow-x-auto pb-2">
            ${meses.map(m => {
                const ingreso  = s.ingresos_por_mes[m]  || 0;
                const ganancia = s.ganancias_por_mes[m] || 0;
                const costo    = s.costos_por_mes[m]    || 0;
                const hI = Math.max(4, Math.round((ingreso  / maxVal) * 130));
                const hG = Math.max(4, Math.round((ganancia / maxVal) * 130));
                const hC = Math.max(4, Math.round((costo    / maxVal) * 130));
                const label = m.slice(0,7); // YYYY-MM
                return `
                    <div class="flex flex-col items-center gap-1 shrink-0" style="min-width:56px">
                        <div class="flex items-end gap-0.5">
                            <div class="w-4 bg-blue-200 rounded-t" style="height:${hI}px" title="Aprobado: ${fmtF(ingreso)}"></div>
                            <div class="w-4 bg-emerald-400 rounded-t" style="height:${hG}px" title="Ganancia: ${fmtF(ganancia)}"></div>
                            <div class="w-4 bg-rose-300 rounded-t" style="height:${hC}px" title="Costo: ${fmtF(costo)}"></div>
                        </div>
                        <span class="text-[10px] text-gray-500 whitespace-nowrap">${label}</span>
                    </div>`;
            }).join("")}
        </div>
        <div class="flex gap-4 mt-3 text-xs text-gray-500">
            <span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-blue-200 inline-block"></span>Presupuestos aprobados</span>
            <span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-emerald-400 inline-block"></span>Ganancia</span>
            <span class="flex items-center gap-1"><span class="w-3 h-3 rounded bg-rose-300 inline-block"></span>Costo</span>
        </div>`;
    const barras = container.firstElementChild;
    barras.scrollLeft = barras.scrollWidth;        // en el celular, que se vea el mes actual
}

function renderMonthlyTable(s) {
    const tbody = $("fin-monthly-table");
    if (!tbody) return;
    const meses = Object.keys(s.ganancias_por_mes).reverse();      // del más nuevo al más viejo
    if (!meses.length) {
        tbody.innerHTML = '<tr><td colspan="5" class="text-center text-gray-400 py-4 text-sm">Sin datos</td></tr>';
        return;
    }
    tbody.innerHTML = meses.map(m => {
        const ing = s.ingresos_por_mes[m]  || 0;
        const cos = s.costos_por_mes[m]    || 0;
        const gan = s.ganancias_por_mes[m] || 0;
        const mar = ing ? numero(gan / ing * 100, 1) + "%" : "—";
        return `<tr class="hover:bg-gray-50 transition">
            <td class="px-4 py-2.5 font-semibold text-gray-700">${m}</td>
            <td class="px-4 py-2.5 text-right text-blue-700 font-semibold">${fmtF(ing)}</td>
            <td class="px-4 py-2.5 text-right text-rose-700 font-semibold">${fmtF(cos)}</td>
            <td class="px-4 py-2.5 text-right text-emerald-700 font-bold">${fmtF(gan)}</td>
            <td class="px-4 py-2.5 text-right text-gray-500">${mar}</td>
        </tr>`;
    }).join("");
}
