/**
 * budget.js — Presupuesto del ticket: tarjeta del detalle (crear, editar,
 * cambiar de estado y versiones).
 *
 * Es la puerta de entrada (window.Budget): re-exporta las plantillas
 * (budget-plantillas.js) y Finanzas (budget-finanzas.js), que se usan en
 * Administración. Lo compartido está en budget-comun.js.
 */
import { $, fmt, escHtml, showToast } from './budget-comun.js';

export { initPlantillasPresupuesto } from './budget-plantillas.js';
export { initFinancialStats } from './budget-finanzas.js';

const ESTADO_COLORS = {
    borrador:  { bg: "bg-gray-100",    text: "text-gray-600",    label: "Borrador"  },
    enviado:   { bg: "bg-amber-100",   text: "text-amber-700",   label: "Enviado"   },
    aprobado:  { bg: "bg-emerald-100", text: "text-emerald-700", label: "Aprobado"  },
    rechazado: { bg: "bg-red-100",     text: "text-red-700",     label: "Rechazado" },
};

/* ═══════════════════════════════════════════════════════════════════════════
   TICKET DETAIL — Presupuesto card
   ═══════════════════════════════════════════════════════════════════════════ */

let _currentTicketId = null;
let _currentBudget   = null;
let _editingBudget   = false;  // false = create, true = edit
let _plantillas      = [];
let _repuestos       = [];   // catálogo (solo taller), para vincular ítems a repuestos
let _esTaller        = false;
let _tiempo          = null; // tiempo registrado en el ticket (GET /tickets/{id}/tiempo), para la mano de obra

let _iva             = null; // alícuota que se le suma hoy a un borrador (Ajustes), o null si no se suma

const cantidadTxt = n => (+n || 0).toLocaleString(I18N.locale, { maximumFractionDigits: 2 });   // 1,5

let _productoTicket = null;   // producto_id del ticket: sus plantillas se sugieren primero

export async function initPresupuestoCard(ticketId, userRole, productoId = null) {
    _currentTicketId = ticketId;
    _currentBudget   = null;     // el del ticket anterior no puede quedar a mano mientras carga este
    _productoTicket  = productoId;
    _editingBudget   = false;
    _esTaller        = ["tecnico", "administrador"].includes(userRole);

    // Load templates (for the picker) — only tech/admin edit budgets
    _plantillas = [];
    if (userRole !== "cliente") {
        try { _plantillas = await api.getPlantillasPresupuesto(); } catch { _plantillas = []; }
        try { _repuestos = await api.getParts(); } catch { _repuestos = []; }
        const pub = await api.request("config/ajustes/publicos").catch(() => ({}));
        _iva = pub.sumar_iva ? pub.alicuota_iva : null;
    }

    // Load budget. Solo un 404 es «no tiene»: con cualquier otra falla no se ofrece crear uno
    let budget = null, fallo = false;
    try { budget = await api.getPresupuesto(ticketId); } catch (e) { fallo = e.status !== 404; }
    // Mientras cargaba se pudo salir del ticket (o abrir otro, p. ej. con el lector)
    if (!$("presupuesto-empty") || ui.currentTicketId !== ticketId) return;
    components.siCargo($("presupuesto-card"));
    if (fallo) {
        ["presupuesto-empty", "presupuesto-summary", "presupuesto-estado-badge"].forEach(id => $(id).classList.add("hidden"));
        components.noCargo($("presupuesto-card"), () => initPresupuestoCard(ticketId, userRole, productoId));
        return;
    }
    _currentBudget = budget;

    renderPresupuestoCard(budget, userRole);
    bindCardEvents(userRole);
}

function renderPresupuestoCard(budget, userRole) {
    const isTechAdmin = ["tecnico", "administrador"].includes(userRole);
    const isClient    = userRole === "cliente";

    if (!budget) {
        $("presupuesto-empty").classList.remove("hidden");
        $("presupuesto-summary").classList.add("hidden");
        $("presupuesto-estado-badge").classList.add("hidden");
        $("create-presupuesto-btn").classList.toggle("hidden", !isTechAdmin);
        return;
    }

    $("presupuesto-empty").classList.add("hidden");
    $("presupuesto-summary").classList.remove("hidden");

    // Badge
    const badge = $("presupuesto-estado-badge");
    const cfg   = ESTADO_COLORS[budget.estado] || ESTADO_COLORS.borrador;
    badge.textContent = cfg.label;
    badge.className   = `inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold ${cfg.bg} ${cfg.text}`;
    badge.classList.remove("hidden");

    // Totals — clients only see the price (the API doesn't send cost/profit to them)
    $("presupuesto-costo").textContent    = fmt(budget.costo_total);
    // El cliente ve lo que paga; el taller, el precio del que sale la ganancia y abajo lo que paga el cliente
    $("presupuesto-precio").textContent   = fmt(isClient ? budget.total_final : budget.precio_total);
    pintarIva("presupuesto-iva", { alicuota: budget.alicuota_iva, iva: budget.iva, final: budget.total_final });
    $("presupuesto-ganancia").textContent = fmt(budget.ganancia);
    $("presupuesto-costo").parentElement.classList.toggle("hidden", isClient);
    $("presupuesto-ganancia").parentElement.classList.toggle("hidden", isClient);
    const totalsGrid = $("presupuesto-precio").parentElement.parentElement;
    totalsGrid.classList.toggle("grid-cols-3", !isClient);
    totalsGrid.classList.toggle("grid-cols-1", isClient);

    // Items list (compact)
    const list = $("presupuesto-items-list");
    list.innerHTML = budget.items.map(i =>
        `<div class="flex justify-between text-gray-600 py-0.5 border-b border-gray-50">
            <span class="truncate flex-1">${i.repuesto_codigo ? icono('paquete', 'w-3.5 h-3.5 mr-1 text-indigo-500') : ''}${escHtml(i.descripcion)} <span class="text-gray-400">×${cantidadTxt(i.cantidad)}</span>${
                i.stock_disponible != null && i.stock_disponible < i.cantidad && budget.estado !== "aprobado"
                    ? ' <span class="text-red-600 font-semibold">(stock insuficiente)</span>' : ''}</span>
            <span class="font-semibold ml-2">${fmt(i.precio_total)}</span>
        </div>`
    ).join("") || '<p class="text-gray-400 text-center py-2">Sin ítems</p>';

    // Notes
    const notasEl = $("presupuesto-notas-display");
    if (budget.notas) {
        notasEl.textContent = budget.notas;
        notasEl.classList.remove("hidden");
    } else {
        notasEl.classList.add("hidden");
    }

    // Actions
    $("edit-presupuesto-btn").classList.toggle("hidden",
        !isTechAdmin || budget.estado === "aprobado");
    $("send-presupuesto-btn").classList.toggle("hidden",
        !isTechAdmin || budget.estado !== "borrador");
    $("mostrador-presupuesto-btn").classList.toggle("hidden",
        !isTechAdmin || budget.estado !== "borrador");
    $("client-presupuesto-actions").classList.toggle("hidden",
        !(isClient || isTechAdmin) || budget.estado !== "enviado");
    $("view-versions-btn").classList.toggle("hidden",
        !isTechAdmin || (budget.versiones && budget.versiones.length === 0));
}

/** Confirma la respuesta del cliente. Si la carga el taller, pregunta cómo contestó (sin nada elegido de
    antemano: nadie lo miraría). Devuelve null si cancela, o lo que va con el cambio de estado. */
async function confirmarRespuesta(titulo, texto, boton, peligro, enPersona = false) {
    if (!_esTaller) return await confirmDialog(titulo, texto, boton, { peligro }) ? {} : null;
    const extra = document.createElement("div");
    extra.className = "text-left text-sm mb-6 space-y-3";
    extra.innerHTML = `
        <fieldset ${enPersona ? "hidden" : ""}>
            <legend class="font-semibold text-gray-700 mb-2">${escHtml(I18N.t("¿Cómo respondió?"))}</legend>
            <div class="grid grid-cols-2 gap-2">${[["telefono", "Teléfono"], ["whatsapp", "WhatsApp"], ["en_persona", "En persona"], ["mail", "Mail"]].map(([v, t]) => `
                <label class="flex items-center gap-2 border rounded-lg px-3 py-2 cursor-pointer text-gray-700">
                    <input type="radio" name="presupuesto-canal" value="${v}"> ${escHtml(I18N.t(t))}</label>`).join("")}</div>
        </fieldset>
        <label class="block font-semibold text-gray-700">${escHtml(I18N.t("Quién contestó o nota (opcional)"))}
            <input type="text" data-nota maxlength="500" class="mt-1 w-full px-3 py-2 border rounded-lg text-sm font-normal"></label>
        <p class="text-xs text-gray-500">${escHtml(I18N.t("La nota es interna: el cliente no la ve."))}</p>`;
    const canal = () => extra.querySelector("[name=presupuesto-canal]:checked")?.value;
    if (!await confirmDialog(titulo, texto, boton, { peligro, extra, listo: () => enPersona || !!canal() })) return null;
    return { canal: canal(), nota: extra.querySelector("[data-nota]").value.trim() || null };
}

/** «Neto + IVA = TOTAL FINAL» debajo de los importes. Sin IVA aparte, no hay nada que mostrar. */
function pintarIva(id, { alicuota, iva, final }) {
    const el = $(id), hay = iva != null;
    el.classList.toggle("hidden", !hay);
    el.textContent = hay ? I18N.t("Neto {0} + IVA ({1} %) {2} = TOTAL FINAL {3}", fmt(final - iva), alicuota, fmt(iva), fmt(final)) : "";
}

/** Cambia el estado de la versión que se está viendo («mostrador»: del borrador a aprobado de una vez). Si ya no es la vigente, la recarga y avisa (devuelve false). */
async function cambiarEstado(estado, userRole, { ticket_id: id, version } = _currentBudget, respuesta = {}) {
    try {
        const nuevo = estado === "mostrador" ? await api.aceptadoEnMostrador(id, version, respuesta.nota)
            : await api.updateEstadoPresupuesto(id, estado, version, respuesta);
        if (_esTaller && estado !== "enviado") window.Avisado?.enTicket(id);      // el mensaje de WhatsApp es otro
        if (id === _currentTicketId) _currentBudget = nuevo;   // si se abrió otro ticket, su tarjeta no se toca
        return true;
    } catch (e) {
        if (e.status !== 409) throw e;
        showToast(e.message, "warn");
        const vigente = await api.getPresupuesto(id).catch(() => null);   // el cliente no ve los borradores
        if (id !== _currentTicketId || !$("presupuesto-empty")) return false;
        _currentBudget = vigente;
        renderPresupuestoCard(vigente, userRole);
        return false;
    }
}

function bindCardEvents(userRole) {
    /* Create */
    $("create-presupuesto-btn").onclick = () => openBudgetModal(false);

    /* Edit */
    $("edit-presupuesto-btn").onclick = () => openBudgetModal(true);

    /* Send */
    $("send-presupuesto-btn").onclick = async () => {
        const visto = _currentBudget;
        if (!visto.items.length) { showToast("El presupuesto no tiene ítems: agregá al menos uno antes de enviarlo", "warn"); return; }
        const { texto, avisos } = textoAntesDeEnviar(visto, I18N.t("El cliente va a ver un total de {0} y podrá aprobarlo o rechazarlo.", fmt(visto.total_final)));
        if (!await confirmDialog("¿Enviar el presupuesto al cliente?", texto, avisos ? "Enviar igual" : "Enviar", { peligro: false })) return;
        try {
            if (!await cambiarEstado("enviado", userRole, visto)) return;
            if (visto.ticket_id === _currentTicketId) renderPresupuestoCard(_currentBudget, userRole);
            showToast("Presupuesto enviado al cliente", "success");
            window.Avisado?.revisar(visto.ticket_id);
        } catch (e) { showToast(e.message || "Error", "error"); }
    };

    /* Aceptó en el mostrador: los mismos avisos que al enviar, sin mandarle nada para aprobar */
    $("mostrador-presupuesto-btn").onclick = async () => {
        const visto = _currentBudget;
        if (!visto.items.length) { showToast("El presupuesto no tiene ítems: agregá al menos uno antes de enviarlo", "warn"); return; }
        const { texto, avisos } = textoAntesDeEnviar(visto, I18N.t("Vas a aprobar {0}.", fmt(visto.total_final)));
        const respuesta = await confirmarRespuesta("¿El cliente aceptó en el mostrador?", texto, avisos ? "Aprobar igual" : "Aprobar", false, true);
        if (respuesta) await aprobar(visto, "mostrador", respuesta);
    };

    /* Approve */
    const aprobar = async (visto, como, respuesta) => {
        try {
            if (!await cambiarEstado(como, userRole, visto, respuesta)) return;
            if (visto.ticket_id === _currentTicketId) renderPresupuestoCard(_currentBudget, userRole);
            showToast("Presupuesto aprobado.", "success");
            // Al aprobar se descuenta stock: el select de repuestos del detalle quedó viejo
            if (_esTaller && typeof ui !== "undefined") { ui.olvidarListas?.("repuestos"); ui.loadPartsSelect?.(); }
        } catch (e) { showToast(e.message || "Error", "error"); }
    };
    $("approve-presupuesto-btn").onclick = async () => {
        const visto = _currentBudget;
        const respuesta = await confirmarRespuesta("¿Aprobar el presupuesto?", I18N.t("Vas a aprobar {0}.", fmt(visto.total_final)), "Aprobar", false);
        if (respuesta) await aprobar(visto, "aprobado", respuesta);
    };

    /* Reject */
    $("reject-presupuesto-btn").onclick = async () => {
        const visto = _currentBudget;
        const respuesta = await confirmarRespuesta("¿Rechazar el presupuesto?", "", "Rechazar", true);
        if (!respuesta) return;
        try {
            if (!await cambiarEstado("rechazado", userRole, visto, respuesta)) return;
            if (visto.ticket_id === _currentTicketId) renderPresupuestoCard(_currentBudget, userRole);
            showToast("Presupuesto rechazado", "warn");
        } catch (e) { showToast(e.message || "Error", "error"); }
    };

    /* Versions */
    $("view-versions-btn").onclick = () => openVersionesModal();

    /* Modal close */
    $("close-presupuesto-modal").onclick = cancelarPresupuesto;
    $("presupuesto-modal-overlay").onclick = cancelarPresupuesto;
    $("cancel-presupuesto-btn").onclick = cancelarPresupuesto;
    $("save-presupuesto-btn").onclick = () => saveBudget(userRole);

    /* Add item row */
    $("add-item-row-btn").onclick = () => addItemRow();

    /* Versiones modal close */
    $("close-versiones-modal").onclick = () => $("versiones-modal").classList.add("hidden");
    $("versiones-modal-overlay").onclick = () => $("versiones-modal").classList.add("hidden");
}

/* ── Budget modal (create / edit) ──────────────────────────────────────── */
function openBudgetModal(editing) {
    _editingBudget = editing;
    $("presupuesto-modal-title").textContent = editing ? "Editar Presupuesto" : "Crear Presupuesto";
    $("presupuesto-items-body").innerHTML = "";
    $("presupuesto-notas").value = editing && _currentBudget ? (_currentBudget.notas || "") : "";

    if (editing && _currentBudget) {
        _currentBudget.items.forEach(i => addItemRow(i));
    } else {
        addItemRow(); // start with one empty row
    }

    renderTemplatePills();
    renderRepuestoPicker();
    recalcTotals();
    $("presupuesto-modal").classList.remove("hidden");
    _alAbrir = loCargado();
    prepararManoObra();
}

let _alAbrir = "";
const loCargado = () => JSON.stringify([...$("presupuesto-items-body").querySelectorAll("input")].map(i => i.value).concat($("presupuesto-notas").value));

function closeBudgetModal() {
    $("presupuesto-modal").classList.add("hidden");
}

/** Cerrar sin guardar: si se tocó algo, pregunta (Atrás en el celular también pasa por acá). */
async function cancelarPresupuesto() {
    if (loCargado() !== _alAbrir && !await confirmDialog("¿Descartar cambios?", "Tenés cambios sin guardar. Si cerrás perderás la información ingresada.")) return;
    closeBudgetModal();
}

/** Si la única fila está vacía, se reemplaza en lugar de dejarla en blanco. */
function quitarFilaVacia() {
    const filas = [...$("presupuesto-items-body").querySelectorAll("tr")];
    if (filas.length === 1 && !filas[0].querySelector(".item-desc").value.trim()) filas[0].remove();
}

/* ── Mano de obra desde el tiempo registrado (solo taller) ──────────────────
   El ítem se llama "Mano de obra" a secas: la descripción la lee el cliente y
   las horas son internas. Con ese nombre también se lo reconoce al reabrir. */
const MANO_OBRA = "Mano de obra";
const ES_MANO_OBRA = /^mano de obra(\s|$)/i;
const esManoObra   = tr => !tr.dataset.repuestoId
    && (tr.dataset.manoObra === "1" || ES_MANO_OBRA.test(tr.querySelector(".item-desc").value.trim()));
const filaManoObra = () => [...$("presupuesto-items-body").querySelectorAll("tr")].find(esManoObra);

function duracion(min) {   // igual que en la tarjeta de tiempo
    const m = Math.round(min), h = Math.floor(m / 60);
    return h ? `${h} h ${String(m % 60).padStart(2, "0")} min` : `${m} min`;
}

async function prepararManoObra() {
    _tiempo = null;
    if (!_esTaller) return;
    if (!$("mano-obra-wrap")) {
        $("template-picker-wrap").insertAdjacentHTML("afterend", `
            <div id="mano-obra-wrap" class="hidden">
                <button type="button" id="mano-obra-btn" aria-describedby="mano-obra-hint"
                    class="px-3 py-1 rounded-full text-xs font-semibold border transition border-indigo-200 text-indigo-700 bg-indigo-50 hover:bg-indigo-100 disabled:opacity-50"></button>
                <p id="mano-obra-hint" class="text-[11px] text-gray-500 mt-1"></p>
            </div>`);
        $("mano-obra-btn").onclick = ponerManoObra;
    }
    $("mano-obra-wrap").classList.add("hidden");
    await leerTiempo().catch(() => { /* sin el dato no se ofrece; el presupuesto se arma igual */ });
}

/** Pide el tiempo del ticket y actualiza el botón. Devuelve false si se cambió de ticket mientras tanto. */
async function leerTiempo() {
    const ticketId = _currentTicketId;
    const datos = await api.request(`tickets/${ticketId}/tiempo`);
    if (ticketId !== _currentTicketId || !$("mano-obra-wrap")) return false;
    _tiempo = datos;
    renderManoObra();
    return true;
}

function renderManoObra() {
    const wrap = $("mano-obra-wrap");
    if (!wrap || !_tiempo) return;
    const btn = $("mano-obra-btn"), hint = $("mano-obra-hint");
    const hayTiempo = Math.round(_tiempo.total_minutos) > 0;
    const hayMonto  = hayTiempo && _tiempo.costo !== null;
    const tiempo    = duracion(_tiempo.total_minutos);
    btn.textContent = !hayTiempo ? "Agregar mano de obra registrada"
        : filaManoObra() ? `Actualizar mano de obra registrada (${tiempo})`
        : `Agregar mano de obra registrada (${tiempo})`;
    btn.disabled = !hayMonto;
    hint.textContent = !hayTiempo ? "Este ticket todavía no tiene tiempo de trabajo registrado."
        : !hayMonto ? "Sin monto: cargá el costo de la hora de trabajo en Ajustes → Gestión del taller."
        : "El cliente ve «Mano de obra» y el precio; las horas y el costo son solo del taller.";
    wrap.classList.remove("hidden");
}

async function ponerManoObra() {
    const btn = $("mano-obra-btn");
    btn.disabled = true;
    try {
        if (!await leerTiempo()) return;   // pudo correr el reloj o cargarse más tiempo
    } catch (e) {
        btn.disabled = false;
        showToast(e.message || "Error", "error");
        return;
    }
    if (btn.disabled) return;   // ya no hay tiempo o monto: la ayuda explica por qué
    const costo = _tiempo.costo;
    let tr = filaManoObra();
    if (tr) {
        const valor = c => parseFloat(tr.querySelector(c).value) || 0;
        const cant = cantidadDe(tr) || 1;
        // Un precio ya puesto a mano se respeta (el total de la fila); si era el costo, sigue al costo nuevo
        const precio = valor(".item-price") === valor(".item-cost") ? costo : valor(".item-price") * cant;
        tr.querySelector(".item-qty").value   = 1;
        tr.querySelector(".item-cost").value  = costo;
        tr.querySelector(".item-price").value = +precio.toFixed(2);
    } else {
        quitarFilaVacia();
        tr = addItemRow({ descripcion: MANO_OBRA, cantidad: 1, costo_interno: costo, precio_cliente: costo });
    }
    tr.dataset.manoObra = "1";
    updateRowTotal(tr);
    recalcTotals();
    tr.querySelector(".item-price").focus();
    tr.querySelector(".item-price").select();
}

/** Resalta el precio de la mano de obra mientras no supere al costo (arranca igual). */
function avisarPrecioManoObra(tr) {
    const inp = tr.querySelector(".item-price");
    const costo = parseFloat(tr.querySelector(".item-cost").value) || 0;
    const revisar = esManoObra(tr) && costo > 0 && (parseFloat(inp.value) || 0) <= costo;
    inp.classList.toggle("bg-amber-50", revisar);
    inp.classList.toggle("border-amber-500", revisar);
    let nota = tr.querySelector(".item-price-warn");
    if (revisar && !nota) {
        nota = document.createElement("p");
        nota.className = "item-price-warn text-[10px] mt-0.5 text-amber-700 font-semibold";
        nota.setAttribute("role", "status");
        nota.textContent = "Revisá el precio: no supera el costo";
        inp.after(nota);
    } else if (!revisar) nota?.remove();
}

function renderTemplatePills() {
    const wrap = $("template-pills");
    wrap.innerHTML = "";
    const activas  = _plantillas.filter(p => p.activo);
    const delModelo = activas.filter(p => _productoTicket && p.producto_id === _productoTicket);
    const generales = activas.filter(p => !p.producto_id);   // las de otros modelos no se muestran
    const agregar = p => {
        quitarFilaVacia();
        addItemRow({ descripcion: p.descripcion, cantidad: 1, costo_interno: p.costo_interno, precio_cliente: p.precio_cliente });
        recalcTotals();
    };
    const pill = (p, cls) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = `px-3 py-1 rounded-full text-xs font-semibold border transition ${cls}`;
        btn.textContent = `+ ${p.nombre}`;
        btn.onclick = () => agregar(p);
        return btn;
    };
    if (delModelo.length) {
        const fila = document.createElement("div");
        fila.className = "w-full flex flex-wrap items-center gap-2 mb-1";
        fila.innerHTML = `<span class="text-[11px] font-bold uppercase text-indigo-500">Para este modelo:</span>`;
        delModelo.forEach(p => fila.appendChild(pill(p, "border-indigo-200 text-indigo-700 bg-indigo-50 hover:bg-indigo-100")));
        const todas = document.createElement("button");
        todas.type = "button";
        todas.className = "px-3 py-1 rounded-full text-xs font-bold bg-indigo-600 hover:bg-indigo-700 text-white";
        todas.textContent = `Cargar las ${delModelo.length}`;
        todas.onclick = () => delModelo.forEach(agregar);
        if (delModelo.length > 1) fila.appendChild(todas);
        wrap.appendChild(fila);
    }
    generales.forEach(p => wrap.appendChild(pill(p, "border-emerald-200 text-emerald-700 bg-emerald-50 hover:bg-emerald-100")));
}

function renderRepuestoPicker() {
    const sel = $("presupuesto-repuesto-select");
    if (!sel) return;
    sel.innerHTML = '<option value="">Elegí un repuesto…</option>' + _repuestos.map(r =>
        `<option value="${r.id}">${escHtml(r.nombre)} · ${escHtml(r.codigo)} · stock ${r.stock}${r.precio_fecha ? ' · ' + escHtml(components.precioDeHace(r.precio_fecha)) : ''}${r.ubicacion_ruta ? ' · ' + escHtml(r.ubicacion_ruta) : ''}</option>`).join("");
    sel.onchange = () => {
        const r = _repuestos.find(x => String(x.id) === sel.value);
        sel.value = "";
        if (!r) return;
        addItemRow({ repuesto_id: r.id, repuesto_codigo: r.codigo, stock_disponible: r.stock,
                     descripcion: r.nombre, cantidad: 1, costo_interno: r.precio, precio_cliente: 0 });
        recalcTotals();
    };
}

function addItemRow(data = {}) {
    const tbody = $("presupuesto-items-body");
    const tr = document.createElement("tr");
    tr.className = "border-b border-gray-50";
    if (data.repuesto_id) {
        tr.dataset.repuestoId = data.repuesto_id;
        tr.dataset.stock = data.stock_disponible ?? "";
    }
    const repBadge = data.repuesto_id
        ? `<div class="item-rep text-[10px] mt-0.5 text-indigo-600 font-semibold">${icono("paquete", "w-3 h-3 mr-0.5")}${escHtml(data.repuesto_codigo || "")} · stock ${data.stock_disponible ?? "?"}<span class="item-rep-warn text-red-600"></span></div>`
        : "";
    tr.innerHTML = `
        <td class="px-1 py-1">
            <input type="text" class="item-desc w-full px-2 py-1 border rounded text-xs focus:ring-1 focus:ring-blue-400 outline-none"
                value="${escHtml(data.descripcion || "")}" placeholder="Descripción" aria-label="Descripción">${repBadge}
        </td>
        <td class="px-1 py-1">
            <input type="number" class="item-qty w-16 px-2 py-1 border rounded text-xs text-right focus:ring-1 focus:ring-blue-400 outline-none"
                value="${data.cantidad ?? 1}" ${data.repuesto_id ? 'min="1" step="1"' : 'min="0" step="any"'} aria-label="Cantidad">
        </td>
        <td class="px-1 py-1">
            <input type="number" class="item-cost w-24 px-2 py-1 border rounded text-xs text-right focus:ring-1 focus:ring-blue-400 outline-none"
                value="${data.costo_interno ?? 0}" min="0" step="0.01" aria-label="Costo c/u">
        </td>
        <td class="px-1 py-1">
            <input type="number" class="item-price w-24 px-2 py-1 border rounded text-xs text-right focus:ring-1 focus:ring-blue-400 outline-none"
                value="${data.precio_cliente ?? 0}" min="0" step="0.01" aria-label="Precio c/u">
        </td>
        <td class="px-1 py-1 text-right">
            <span class="item-total text-xs font-semibold text-blue-700">$0.00</span>
        </td>
        <td class="px-1 py-1 text-center">
            <button type="button" class="remove-item-btn text-red-400 hover:text-red-600 text-base leading-none font-bold">×</button>
        </td>`;
    tbody.appendChild(tr);

    // Events
    tr.querySelectorAll("input").forEach(inp => inp.addEventListener("input", () => {
        updateRowTotal(tr);
        recalcTotals();
    }));
    tr.querySelector(".remove-item-btn").onclick = () => { tr.remove(); recalcTotals(); };
    updateRowTotal(tr);
    return tr;
}

/** La cantidad tal como se guarda: con decimales (1,5 horas), igual en la fila, el total y el envío. */
const cantidadDe = tr => parseFloat(tr.querySelector(".item-qty").value) || 0;

function updateRowTotal(tr) {
    marcarFila(tr, "");      // al corregirla se va el aviso
    const qty   = cantidadDe(tr);
    const price = parseFloat(tr.querySelector(".item-price").value) || 0;
    tr.querySelector(".item-total").textContent = fmt(qty * price);
    const warn = tr.querySelector(".item-rep-warn");
    if (warn && tr.dataset.stock !== "") {
        warn.textContent = qty > parseInt(tr.dataset.stock) ? " · stock insuficiente" : "";
    }
    avisarPrecioManoObra(tr);
}

function recalcTotals() {
    let costo = 0, precio = 0;
    $("presupuesto-items-body").querySelectorAll("tr").forEach(tr => {
        const qty   = cantidadDe(tr);
        const cost  = parseFloat(tr.querySelector(".item-cost").value)  || 0;
        const price = parseFloat(tr.querySelector(".item-price").value) || 0;
        costo  += qty * cost;
        precio += qty * price;
    });
    $("modal-costo-total").textContent  = fmt(costo);
    $("modal-precio-total").textContent = fmt(precio);
    $("modal-ganancia").textContent     = fmt(precio - costo);
    const centavos = n => Math.round(+(n * 100).toFixed(4)) / 100;      // como el servidor (services/importes.py)
    const neto = centavos(precio), iva = _iva === null ? null : centavos(neto * _iva / 100);
    pintarIva("modal-iva", { alicuota: _iva, iva, final: neto + iva });
    renderManoObra();   // "Agregar" o "Actualizar", según haya o no una fila de mano de obra
}

/** Señala una fila que no se puede guardar así (con texto vacío, le saca la marca). */
function marcarFila(tr, texto, campo = ".item-desc") {
    tr.querySelectorAll(".item-falla").forEach(x => x.remove());
    tr.querySelectorAll(".border-red-500").forEach(x => { x.classList.remove("border-red-500"); x.removeAttribute("aria-invalid"); });
    if (!texto) return;
    const inp = tr.querySelector(campo);
    inp.classList.add("border-red-500");
    inp.setAttribute("aria-invalid", "true");
    const p = document.createElement("p");
    p.className = "item-falla text-[10px] mt-0.5 text-red-600 font-semibold";
    p.textContent = texto;
    inp.after(p);
}

/** Lo que se ve es lo que se guarda: las filas vacías se ignoran y las incompletas se señalan (devuelve null). */
function collectItems() {
    const items = [];
    let primera = null;
    $("presupuesto-items-body").querySelectorAll("tr").forEach(tr => {
        const desc = tr.querySelector(".item-desc").value.trim();
        const repuestoId = tr.dataset.repuestoId ? parseInt(tr.dataset.repuestoId) : null;
        const cantidad = cantidadDe(tr);
        const costo  = parseFloat(tr.querySelector(".item-cost").value)  || 0;
        const precio = parseFloat(tr.querySelector(".item-price").value) || 0;
        marcarFila(tr, "");
        if (!desc && !repuestoId && !costo && !precio) return;
        const falla = !desc && !repuestoId ? ["Falta la descripción", ".item-desc"]
            : cantidad <= 0 ? ["Tiene que ser mayor a 0", ".item-qty"]
            : repuestoId && !Number.isInteger(cantidad) ? ["Los repuestos van enteros", ".item-qty"] : null;
        if (falla) {
            marcarFila(tr, ...falla);
            primera = primera || tr.querySelector(falla[1]);
            return;
        }
        items.push({ descripcion: desc, cantidad, costo_interno: costo, precio_cliente: precio, repuesto_id: repuestoId });
    });
    if (!primera) return items;
    primera.focus();
    showToast("Revisá las filas marcadas: así no se pueden guardar.", "error");
    return null;
}

/** Lo que conviene mirar antes de mandar: un renglón por ítem. Los descuentos (precio negativo) no cuentan. */
function avisosAntesDeEnviar(budget) {
    const DESVIO = 0.05;       // costo cargado distinto del catálogo en 5 % o más
    return budget.items.filter(i => i.precio_cliente >= 0).flatMap(i => {
        const motivos = [], costo = i.costo_interno || 0;
        if (!i.precio_cliente) motivos.push(I18N.t("está en $ 0"));
        else if (i.precio_cliente < costo) motivos.push(I18N.t("está por debajo del costo ({0})", fmt(costo)));
        else if (costo && i.precio_cliente === costo && !i.repuesto_id && ES_MANO_OBRA.test(i.descripcion.trim())) motivos.push(I18N.t("está al costo"));
        const catalogo = i.repuesto_id && _repuestos.find(r => r.id === i.repuesto_id)?.precio;
        if (catalogo && Math.abs(costo - catalogo) / catalogo >= DESVIO) {
            motivos.push(I18N.t("tiene costo {0} y en el catálogo está a {1}", fmt(costo), fmt(catalogo)));
        }
        return motivos.length ? [`\n• ${i.descripcion}: ${motivos.join("; ")}`] : [];
    });
}

/** El cuerpo de la confirmación, al enviar y en el mostrador: el importe, si va sin IVA y los ítems a revisar. */
function textoAntesDeEnviar(budget, importe) {
    const avisos = avisosAntesDeEnviar(budget);
    return { avisos: avisos.length, texto: importe
        + (budget.va_sin_iva ? "\n" + I18N.t("Este total va sin IVA y el papel no lo aclara.") : "")
        + (avisos.length ? "\n\n" + I18N.t("Revisá estos ítems:") + avisos.join("") : "") };
}

async function saveBudget(userRole) {
    const ticketId = _currentTicketId, editando = _editingBudget;
    const items = collectItems();
    if (!items) return;
    const notas = $("presupuesto-notas").value.trim() || null;
    const payload = { items, notas };

    try {
        const guardado = await (editando ? api.updatePresupuesto(ticketId, payload) : api.createPresupuesto(ticketId, payload));
        showToast("Presupuesto guardado", "success");
        // Se abrió otro ticket mientras guardaba: ni su tarjeta ni el formulario que tenga abierto son de este
        if (ticketId !== _currentTicketId) return;
        _currentBudget = guardado;
        closeBudgetModal();
        renderPresupuestoCard(_currentBudget, userRole);
        window.Avisado?.enTicket(ticketId);
    } catch (e) {
        showToast(e.message || "Error al guardar el presupuesto", "error");
    }
}

/* ── Versions modal ──────────────────────────────────────────────────────── */
async function openVersionesModal() {
    $("versiones-list").innerHTML = '<p class="text-gray-400 text-sm text-center">Cargando...</p>';
    $("versiones-modal").classList.remove("hidden");
    try {
        const versiones = await api.getVersionesPresupuesto(_currentTicketId);
        renderVersiones(versiones);
    } catch (e) {
        components.noCargo($("versiones-list"), openVersionesModal, "No se pudieron cargar las versiones.", { entero: true, detalle: e.message });
    }
}

function renderVersiones(versiones) {
    const el = $("versiones-list");
    if (!versiones.length) {
        el.innerHTML = '<p class="text-gray-400 text-sm text-center">Sin versiones anteriores</p>';
        return;
    }
    el.innerHTML = versiones.map(v => {
        const cfg = ESTADO_COLORS[v.estado] || ESTADO_COLORS.borrador;
        const items = (v.items_snapshot || []).map(i =>
            `<li class="text-xs text-gray-500">${escHtml(i.descripcion)} ×${cantidadTxt(i.cantidad)} — ${fmt(i.precio_total)}</li>`
        ).join("");
        return `
            <div class="bg-gray-50 rounded-xl p-4 border border-gray-100">
                <div class="flex items-center justify-between mb-2">
                    <span class="text-sm font-bold text-gray-700">Versión ${v.version}</span>
                    <span class="px-2 py-0.5 rounded-full text-xs font-bold ${cfg.bg} ${cfg.text}">${cfg.label}</span>
                </div>
                <p class="text-xs text-gray-400 mb-2">
                    ${escHtml(v.usuario_nombre || "—")} &bull; ${new Date(v.fecha).toLocaleString(I18N.locale, { hour12: false })}
                </p>
                ${v.notas ? `<p class="text-xs italic text-gray-500 mb-2">"${escHtml(v.notas)}"</p>` : ""}
                ${items ? `<ul class="space-y-0.5 list-disc list-inside">${items}</ul>` : ""}
            </div>`;
    }).join("");
}
