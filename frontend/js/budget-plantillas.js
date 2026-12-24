/**
 * budget-plantillas.js — Administración: ABM de las plantillas de presupuesto
 * y sus categorías. Lo re-exporta budget.js.
 */
import { fmt, escHtml, showToast } from './budget-comun.js';

/* ═══════════════════════════════════════════════════════════════════════════
   ADMIN — Plantillas de Presupuesto
   ═══════════════════════════════════════════════════════════════════════════ */

// In-memory category list (persisted via plantilla data)
let _ppCategories = ["General", "Servicio", "Repuesto"];
let _ppActiveCatFilter = ""; // "" = all

function _syncCatsFromItems(items) {
    const fromItems = [...new Set(items.map(i => i.categoria).filter(Boolean))];
    fromItems.forEach(c => { if (!_ppCategories.includes(c)) _ppCategories.push(c); });
}

function _rebuildCatSelect() {
    const sel = document.getElementById("pp-categoria");
    if (!sel) return;
    const current = sel.value;
    sel.innerHTML = _ppCategories.map(c =>
        `<option value="${escHtml(c)}" ${c === current ? "selected" : ""}>${escHtml(c)}</option>`
    ).join("");
    if (!sel.value) sel.value = _ppCategories[0] || "General";
}

function _renderCatFilterPills(items) {
    const wrap = document.getElementById("pp-cat-filter-pills");
    if (!wrap) return;
    const cats = ["", ..._ppCategories.filter(c =>
        items.some(i => i.categoria === c)
    )];
    wrap.innerHTML = cats.map(c => {
        const active = _ppActiveCatFilter === c;
        const label  = c === "" ? "Todas" : c;
        return `<button type="button" data-cat="${escHtml(c)}"
            class="pp-cat-pill px-3 py-1 rounded-full text-xs font-semibold border transition
                ${active ? "bg-emerald-700 text-white border-emerald-700" : "border-gray-200 text-gray-600 hover:bg-gray-50"}">
            ${escHtml(label)}
        </button>`;
    }).join("");
    wrap.querySelectorAll(".pp-cat-pill").forEach(btn => {
        btn.onclick = () => {
            _ppActiveCatFilter = btn.dataset.cat;
            _renderCatFilterPills(items);
            _renderPlantillaRows(items);
        };
    });
}

function _renderPlantillaRows(items) {
    const list = document.getElementById("plantillas-pres-list");
    if (!list) return;
    const filtered = _ppActiveCatFilter
        ? items.filter(i => i.categoria === _ppActiveCatFilter)
        : items;

    if (!filtered.length) {
        list.innerHTML = '<p class="text-gray-400 text-sm p-5 text-center">Sin plantillas para esta categoría</p>';
        return;
    }
    list.innerHTML = filtered.map(p => `
        <div class="flex items-center px-5 py-3.5 hover:bg-gray-50 transition gap-4" data-id="${p.id}">
            <div class="flex-1 min-w-0">
                <div class="flex items-center gap-2 flex-wrap">
                    <span class="text-sm font-semibold text-gray-800">${escHtml(p.nombre)}</span>
                    <span class="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-gray-100 text-gray-500">${escHtml(p.categoria || "General")}</span>
                    ${!p.activo ? '<span class="text-[10px] px-1.5 py-0.5 rounded bg-amber-50 text-amber-500 font-bold">inactivo</span>' : ""}
                    ${p.producto_nombre ? `<span class="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-600">${icono("notebook", "w-3 h-3 mr-1")}${escHtml(p.producto_nombre)}</span>` : ""}
                </div>
                <p class="text-xs text-gray-400 mt-0.5 truncate">${escHtml(p.descripcion)}</p>
                <p class="text-xs text-gray-500 mt-0.5">
                    <span class="text-gray-400">Costo:</span> <strong>${fmt(p.costo_interno)}</strong>
                    &nbsp;·&nbsp;
                    <span class="text-gray-400">Precio:</span> <strong class="text-blue-700">${fmt(p.precio_cliente)}</strong>
                    &nbsp;·&nbsp;
                    <span class="text-emerald-600 font-semibold">+${fmt(p.precio_cliente - p.costo_interno)}</span>
                </p>
            </div>
            <div class="flex gap-3 shrink-0">
                <button type="button" class="edit-pp-btn w-8 h-8 inline-flex items-center justify-center rounded-lg text-gray-400 hover:text-blue-600 hover:bg-blue-50 transition" data-id="${p.id}" aria-label="Editar" title="Editar">${icono('lapiz', 'w-4 h-4')}</button>
                <button type="button" class="del-pp-btn w-8 h-8 inline-flex items-center justify-center rounded-lg text-gray-400 hover:text-red-600 hover:bg-red-50 transition" data-id="${p.id}" aria-label="Eliminar" title="Eliminar">${icono('papelera', 'w-4 h-4')}</button>
            </div>
        </div>`).join("");

    // Bind edit buttons
    list.querySelectorAll(".edit-pp-btn").forEach(btn => {
        btn.onclick = () => {
            const item = items.find(x => x.id == btn.dataset.id);
            if (!item) return;
            _openPpModal(item);
        };
    });

    // Bind delete buttons
    list.querySelectorAll(".del-pp-btn").forEach(btn => {
        btn.onclick = async () => {
            if (!await confirmDialog("¿Eliminar esta plantilla?", "Los presupuestos ya hechos con ella no cambian.")) return;
            try {
                await api.deletePlantillaPresupuesto(btn.dataset.id);
                showToast("Plantilla eliminada", "success");
                await loadPlantillasPresupuesto();
            } catch (e) { showToast(e.message || "Error", "error"); }
        };
    });
}

function _openPpModal(item = null) {
    const isEdit = !!item;
    document.getElementById("pp-modal-title").textContent = isEdit ? "Editar plantilla" : "Nueva plantilla";
    document.getElementById("pp-edit-id").value    = item ? item.id : "";
    document.getElementById("pp-nombre").value     = item ? item.nombre : "";
    document.getElementById("pp-descripcion").value = item ? item.descripcion : "";
    document.getElementById("pp-costo").value      = item ? item.costo_interno : 0;
    document.getElementById("pp-precio").value     = item ? item.precio_cliente : 0;
    document.getElementById("pp-orden").value      = item ? item.orden : 0;
    _rebuildCatSelect();
    if (item) document.getElementById("pp-categoria").value = item.categoria || "General";
    const sel = document.getElementById("pp-producto");
    api.getProducts().then(productos => {
        sel.innerHTML = '<option value="">Todos los productos</option>' + productos.map(pr =>
            `<option value="${pr.id}">${escHtml(`${pr.marca} ${pr.modelo}`)}</option>`).join("");
        sel.value = item && item.producto_id ? String(item.producto_id) : "";
    }).catch(() => {});
    document.getElementById("pp-modal").classList.remove("hidden");
    document.getElementById("pp-nombre").focus();
}

function _closePpModal() {
    document.getElementById("pp-modal").classList.add("hidden");
}

// ── Category manager modal ────────────────────────────────────────────────────
function _openCatsModal() {
    _renderCatsModalList();
    document.getElementById("pp-new-cat-input").value = "";
    document.getElementById("pp-cats-modal").classList.remove("hidden");
}
function _closeCatsModal() {
    document.getElementById("pp-cats-modal").classList.add("hidden");
}
function _renderCatsModalList() {
    const list = document.getElementById("pp-cats-list");
    if (!list) return;
    if (!_ppCategories.length) {
        list.innerHTML = '<p class="text-gray-400 text-sm text-center">Sin categorías</p>';
        return;
    }
    list.innerHTML = _ppCategories.map(c => `
        <div class="flex items-center justify-between bg-gray-50 rounded-lg px-3 py-2">
            <span class="text-sm font-medium text-gray-700">${escHtml(c)}</span>
            ${c !== "General" ? `<button type="button" class="del-cat-btn w-8 h-8 inline-flex items-center justify-center rounded-lg text-gray-400 hover:text-red-600 hover:bg-red-50 transition" data-cat="${escHtml(c)}" aria-label="Eliminar" title="Eliminar">${icono('papelera', 'w-4 h-4')}</button>` : '<span class="text-xs text-gray-300">predeterminada</span>'}
        </div>`).join("");
    list.querySelectorAll(".del-cat-btn").forEach(btn => {
        btn.onclick = () => {
            const cat = btn.dataset.cat;
            _ppCategories = _ppCategories.filter(c => c !== cat);
            _renderCatsModalList();
            _rebuildCatSelect();
            loadPlantillasPresupuesto();
        };
    });
}

export async function initPlantillasPresupuesto() {
    await loadPlantillasPresupuesto();

    // New plantilla button → open modal
    document.getElementById("new-plantilla-pres-btn").onclick = () => _openPpModal(null);

    // Modal close
    document.getElementById("close-pp-modal").onclick       = _closePpModal;
    document.getElementById("cancel-pp-modal-btn").onclick  = _closePpModal;
    document.getElementById("pp-modal-overlay").onclick     = _closePpModal;

    // Save plantilla
    document.getElementById("save-plantilla-pres-btn").onclick = savePlantillaPresupuesto;

    // Category manager
    document.getElementById("manage-pp-cats-btn").onclick       = _openCatsModal;
    document.getElementById("close-pp-cats-modal").onclick      = _closeCatsModal;
    document.getElementById("pp-cats-modal-overlay").onclick    = _closeCatsModal;
    document.getElementById("add-pp-cat-btn").onclick           = () => {
        const input = document.getElementById("pp-new-cat-input");
        const val   = input.value.trim();
        if (!val) return;
        if (_ppCategories.includes(val)) { showToast("Esa categoría ya existe", "warn"); return; }
        _ppCategories.push(val);
        input.value = "";
        _renderCatsModalList();
        _rebuildCatSelect();
        loadPlantillasPresupuesto();
    };
    // Allow Enter key in category input
    document.getElementById("pp-new-cat-input").onkeydown = e => {
        if (e.key === "Enter") document.getElementById("add-pp-cat-btn").click();
    };
}

async function loadPlantillasPresupuesto() {
    const list = document.getElementById("plantillas-pres-list");
    if (!list) return;
    list.innerHTML = '<p class="text-gray-400 text-sm p-5 text-center">Cargando...</p>';
    try {
        const items = await api.getPlantillasPresupuesto();
        _syncCatsFromItems(items);
        _renderCatFilterPills(items);
        _renderPlantillaRows(items);
    } catch (e) {
        list.innerHTML = `<p class="text-red-400 text-sm p-5 text-center"><span>Error al cargar plantillas</span> · ${escHtml(e.message)}</p>`;
    }
}

async function savePlantillaPresupuesto() {
    const id    = document.getElementById("pp-edit-id").value;
    const payload = {
        nombre:         document.getElementById("pp-nombre").value.trim(),
        descripcion:    document.getElementById("pp-descripcion").value.trim(),
        costo_interno:  parseFloat(document.getElementById("pp-costo").value)  || 0,
        precio_cliente: parseFloat(document.getElementById("pp-precio").value) || 0,
        categoria:      document.getElementById("pp-categoria").value.trim() || "General",
        orden:          parseInt(document.getElementById("pp-orden").value)    || 0,
        activo:         true,
        producto_id:    parseInt(document.getElementById("pp-producto").value) || null,
    };
    if (!payload.nombre) { showToast("El nombre es obligatorio", "warn"); return; }
    if (!payload.descripcion) { showToast("La descripción es obligatoria", "warn"); return; }
    try {
        if (id) {
            await api.updatePlantillaPresupuesto(id, payload);
        } else {
            await api.createPlantillaPresupuesto(payload);
        }
        _closePpModal();
        showToast("Plantilla guardada", "success");
        await loadPlantillasPresupuesto();
    } catch (e) { showToast(e.message || "Error", "error"); }
}
