/**
 * budget-comun.js — Lo que comparten los módulos de presupuesto
 * (budget.js, budget-plantillas.js y budget-finanzas.js).
 */

export const $ = id => document.getElementById(id);
const _ars = new Intl.NumberFormat(I18N.locale, { style: 'currency', currency: 'ARS' });
export const fmt = n => _ars.format(+n || 0);   // $ 12.345,50
export const escHtml = s => window.esc(s);   // ui/escape.js

/* ── Tiny toast helper (falls back to global if available) ──────────────── */
export function showToast(msg, type = "info") {
    const t = typeof toast !== "undefined" ? toast : null;   // const global: no cuelga de window
    if (t) {
        const map = { success: "success", error: "error", warn: "warning", info: "info" };
        const fn = map[type] || "info";
        if (t[fn]) t[fn](msg);
    } else {
        console.log(`[${type}] ${msg}`);
    }
}
