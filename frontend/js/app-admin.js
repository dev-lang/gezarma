/**
 * app-admin.js — Eventos de Administración: pestañas, usuarios, productos, repuestos, etiquetas,
 * plantillas, estados y stock, con sus formularios.
 * Se suma al objeto `app` (js/app.js, que se carga antes). La llama `bindEvents` en cada cambio de pantalla;
 * `on`, `onAll` y `sig` son los suyos: al volver a conectar se sueltan los eventos anteriores.
 */
Object.assign(app, {
    _bindAdmin({ on, onAll, sig }) {
        // ── Admin panel ────────────────────────────────────────────────────
        on('back-to-dashboard-from-admin', 'click', () => ui.initDashboard());

        // Tab switching
        document.querySelectorAll('.admin-tab-btn').forEach(btn => {
            btn.addEventListener('click', () => ui.adminSwitchTab(btn.dataset.tab), sig);
        });

        // Users tab filters
        on('admin-user-filter-rol',    'change', () => ui.adminRenderUsers());
        on('admin-user-filter-activo', 'change', () => ui.adminRenderUsers());

        // Products tab
        on('admin-new-product-btn',      'click',  () => ui.openNewProductForm());
        on('admin-import-products-btn',  'click',  () => Importar.abrir('productos', () => ui.loadAdminPanel('products')));
        on('admin-import-parts-btn',     'click',  () => Importar.abrir('repuestos', () => ui.loadAdminPanel('parts')));
        on('import-parts-btn',           'click',  () => Importar.abrir('repuestos', () => ui.loadPartsManagement()));
        document.getElementById('import-parts-btn')?.classList.toggle('hidden', auth.getUser()?.role !== 'administrador');
        on('admin-product-search',       'input',  () => ui.adminRenderProducts());
        on('admin-product-filter-cat',   'change', () => ui.adminRenderProducts());

        // Parts tab
        on('admin-new-part-btn',  'click', () => ui.openNewPartForm());
        on('admin-parts-search',  'input', () => ui.adminRenderParts());

        // New user from admin
        on('admin-new-user-btn', 'click', () => {
            ['nu-username','nu-nombre','nu-email','nu-password'].forEach(id => {
                const el = document.getElementById(id);
                if (el) el.value = '';
            });
            document.getElementById('nu-rol').value  = 'cliente';
            document.getElementById('nu-tipo').value = 'persona';
            document.getElementById('new-user-modal').classList.remove('hidden');
            document.getElementById('nu-username').focus();
        });
        on('close-new-user-modal', 'click', () => document.getElementById('new-user-modal').classList.add('hidden'));
        on('cancel-new-user',      'click', () => document.getElementById('new-user-modal').classList.add('hidden'));
        document.getElementById('new-user-modal')?.addEventListener('click', e => {
            if (e.target.id === 'new-user-modal') e.target.classList.add('hidden');
        });
        on('new-user-form', 'submit', async e => {
            e.preventDefault();
            const data = {
                username:     document.getElementById('nu-username').value.trim(),
                password:     document.getElementById('nu-password').value,
                nombre:       document.getElementById('nu-nombre').value.trim(),
                email:        document.getElementById('nu-email').value.trim(),
                rol:          document.getElementById('nu-rol').value,
                tipo_cliente: document.getElementById('nu-tipo').value,
            };
            if (!data.username || !data.password || !data.nombre || !data.email) {
                toast.warning('Completá todos los campos obligatorios.'); return;
            }
            if (data.password.length < 6) {
                toast.warning('La contraseña debe tener al menos 6 caracteres.'); return;
            }
            try {
                ui.setLoading('create-user-btn', true);
                await api.register(data);
                document.getElementById('new-user-modal').classList.add('hidden');
                toast.success(`Usuario "${data.username}" creado correctamente.`);
                const updated = await api.getUsers();
                ui._adminUsersCache = updated;
                document.getElementById('admin-user-count').textContent = updated.length;
                ui.adminRenderUsers();
            } catch(err) {
                toast.error(err.message);
            } finally {
                ui.setLoading('create-user-btn', false);
            }
        });

        // Tags tab
        on('admin-new-tag-btn', 'click', () => {
            document.getElementById('tag-form-id').value     = '';
            document.getElementById('tag-form-nombre').value = '';
            document.getElementById('tag-form-color').value  = '#3b82f6';
            document.getElementById('tag-form-container').classList.remove('hidden');
            document.getElementById('tag-form-nombre').focus();
        });
        on('tag-form-cancel', 'click', () => document.getElementById('tag-form-container').classList.add('hidden'));
        on('tag-form-save',   'click', async () => {
            const id     = document.getElementById('tag-form-id').value;
            const nombre = document.getElementById('tag-form-nombre').value.trim();
            const color  = document.getElementById('tag-form-color').value;
            if (!nombre) { toast.warning('Ingresá un nombre.'); return; }
            try {
                if (id) { await api.updateTag(parseInt(id), { nombre, color }); toast.success('Etiqueta actualizada.'); }
                else    { await api.createTag({ nombre, color }); toast.success('Etiqueta creada.'); }
                document.getElementById('tag-form-container').classList.add('hidden');
                await ui.loadAdminTags();
            } catch(err) { toast.error(err.message); }
        });

        // Plantillas tab
        on('admin-new-plantilla-btn', 'click', () => {
            ['plantilla-form-id','plantilla-form-nombre','plantilla-form-texto'].forEach(id => {
                const el = document.getElementById(id); if (el) el.value = '';
            });
            document.getElementById('plantilla-form-orden').value = '0';
            document.getElementById('plantilla-form-container').classList.remove('hidden');
            document.getElementById('plantilla-form-nombre').focus();
        });
        on('plantilla-form-cancel', 'click', () => document.getElementById('plantilla-form-container').classList.add('hidden'));
        on('plantilla-form-save',   'click', async () => {
            const id     = document.getElementById('plantilla-form-id').value;
            const nombre = document.getElementById('plantilla-form-nombre').value.trim();
            const texto  = document.getElementById('plantilla-form-texto').value.trim();
            const orden  = parseInt(document.getElementById('plantilla-form-orden').value) || 0;
            if (!nombre || !texto) { toast.warning('Completá nombre y texto.'); return; }
            try {
                if (id) await api.updatePlantilla(parseInt(id), { nombre, texto, orden });
                else    await api.createPlantilla({ nombre, texto, orden });
                document.getElementById('plantilla-form-container').classList.add('hidden');
                await ui.loadAdminPlantillas();
                toast.success(id ? 'Plantilla actualizada.' : 'Plantilla creada.');
            } catch(err) { toast.error(err.message); }
        });

        // Estados tab
        on('admin-new-estado-btn', 'click', () => {
            ['estado-form-id','estado-form-valor','estado-form-etiqueta'].forEach(id => {
                const el = document.getElementById(id); if (el) el.value = '';
            });
            document.getElementById('estado-form-color').value  = '#6b7280';
            document.getElementById('estado-form-orden').value  = '0';
            document.getElementById('estado-form-activo').checked = true;
            document.getElementById('estado-form-final').checked  = false;
            document.getElementById('estado-form-container').classList.remove('hidden');
            document.getElementById('estado-form-valor').focus();
        });
        on('estado-form-cancel', 'click', () => document.getElementById('estado-form-container').classList.add('hidden'));
        on('estado-form-save',   'click', async () => {
            const id       = document.getElementById('estado-form-id').value;
            const valor    = document.getElementById('estado-form-valor').value.trim();
            const etiqueta = document.getElementById('estado-form-etiqueta').value.trim();
            const color    = document.getElementById('estado-form-color').value;
            const orden    = parseInt(document.getElementById('estado-form-orden').value) || 0;
            const activo   = document.getElementById('estado-form-activo').checked;
            const es_final = document.getElementById('estado-form-final').checked;
            if (!valor || !etiqueta) { toast.warning('Completá valor y etiqueta.'); return; }
            try {
                if (id) await api.updateEstado(parseInt(id), { valor, etiqueta, color, orden, activo, es_final });
                else    await api.createEstado({ valor, etiqueta, color, orden, activo, es_final });
                document.getElementById('estado-form-container').classList.add('hidden');
                await ui.loadAdminEstados();
                toast.success(id ? 'Estado actualizado.' : 'Estado creado.');
            } catch(err) { toast.error(err.message); }
        });

        // Stock tab
        on('admin-reposicion-btn',    'click', () => app.openReposicionModal());
        on('close-reposicion-modal',  'click', () => document.getElementById('reposicion-modal')?.classList.add('hidden'));
        on('cancel-reposicion',       'click', () => document.getElementById('reposicion-modal')?.classList.add('hidden'));
        on('confirm-reposicion-btn',  'click', () => app.confirmarReposicion());
        on('admin-stock-refresh-btn', 'click', async () => {
            const v = document.getElementById('admin-stock-filter-part')?.value;
            await ui.loadStockHistory(v ? parseInt(v) : null);
        });
        on('admin-stock-filter-cat', 'change', async () => {
            // When category changes, also reset part filter to match
            await ui.loadStockHistory();
        });
        on('admin-stock-filter-part', 'change', async e => {
            await ui.loadStockHistory(e.target.value ? parseInt(e.target.value) : null);
        });

        // ── Users page (standalone, legacy) ───────────────────────────────
        on('back-to-dashboard-from-users', 'click', () => ui.initDashboard());
        on('user-filter-rol', 'change', () => ui.renderUsers());
        on('user-filter-activo', 'change', () => ui.renderUsers());

        // ── User edit modal ────────────────────────────────────────────────
        on('close-user-modal', 'click', () => document.getElementById('user-edit-modal')?.classList.add('hidden'));
        on('cancel-user-edit', 'click', () => document.getElementById('user-edit-modal')?.classList.add('hidden'));

        onAll('input[name="user-rol"]', 'change', e => ui._updateRolDescription(e.target.value));

        on('toggle-activo-btn', 'click', () => {
            ui._userEditActivo = !ui._userEditActivo;
            ui._updateActivoToggle();
        });

        on('user-edit-form', 'submit', async e => {
            e.preventDefault();
            const id     = document.getElementById('user-edit-id').value;
            const rol    = document.querySelector('input[name="user-rol"]:checked')?.value;
            const nombre    = document.getElementById('user-edit-nombre')?.value.trim();
            const email     = document.getElementById('user-edit-email')?.value.trim();
            const telefono  = document.getElementById('user-edit-telefono')?.value.trim();
            const data      = { rol, activo: ui._userEditActivo };
            try {
                ui.setLoading('save-user-btn', true);
                await api.updateUser(id, data);
                if (nombre || email || telefono !== undefined) {
                    const profileData = {};
                    if (nombre)   profileData.nombre   = nombre;
                    if (email)    profileData.email    = email;
                    if (telefono !== undefined) profileData.telefono = telefono || null;
                    await api.updateUserProfile(id, profileData);
                }
                document.getElementById('user-edit-modal')?.classList.add('hidden');
                document.getElementById('temp-pw-display')?.classList.add('hidden');
                toast.success('Usuario actualizado correctamente.');
                if (document.getElementById('admin-section')) {
                    const updated = await api.getUsers();
                    ui._adminUsersCache = updated;
                    document.getElementById('admin-user-count').textContent = updated.length;
                    ui.adminRenderUsers();
                } else { ui.loadUsers(); }
            } catch (err) {
                toast.error(err.message);
            } finally {
                ui.setLoading('save-user-btn', false);
            }
        });

        // Reset password
        on('reset-pw-btn', 'click', async () => {
            const id = document.getElementById('user-edit-id')?.value;
            if (!id) return;
            const ok = await confirmDialog('¿Blanquear contraseña?',
                'Se generará una clave temporal. El usuario deberá cambiarla en el próximo login.');
            if (!ok) return;
            try {
                const res = await api.resetPassword(parseInt(id));
                document.getElementById('temp-pw-value').textContent = res.temp_password;
                document.getElementById('temp-pw-display').classList.remove('hidden');
                toast.success('Contraseña reseteada. Copiala antes de cerrar.');
            } catch(err) { toast.error(err.message); }
        });
        on('copy-temp-pw', 'click', () => {
            const val = document.getElementById('temp-pw-value')?.textContent;
            if (val) { navigator.clipboard.writeText(val); toast.success('Copiada al portapapeles.'); }
        });

        // ── Products page ──────────────────────────────────────────────────
        on('back-to-dashboard-from-products', 'click', () => ui.initDashboard());
        on('new-product-btn', 'click', () => ui.openNewProductForm());
        on('close-product-modal', 'click', () => document.getElementById('product-form-modal')?.classList.add('hidden'));
        on('cancel-product-form', 'click', () => document.getElementById('product-form-modal')?.classList.add('hidden'));
        on('product-search-input', 'input', () => ui.filterProducts());
        on('product-filter-categoria', 'change', () => ui.filterProducts());

        on('product-form', 'submit', async e => {
            e.preventDefault();
            const id   = document.getElementById('product-form-id').value;
            const data = {
                marca:                    document.getElementById('product-form-marca').value.trim(),
                modelo:                   document.getElementById('product-form-modelo').value.trim(),
                categoria:                document.getElementById('product-form-categoria').value.trim(),
                periodo_garantia_meses:   parseInt(document.getElementById('product-form-garantia').value),
                numero_parte:             document.getElementById('product-form-nroparte').value.trim() || null,
            };
            try {
                ui.setLoading('product-form-btn', true);
                id ? await api.updateProduct(id, data) : await api.createProduct(data);
                document.getElementById('product-form-modal')?.classList.add('hidden');
                toast.success(id ? 'Producto actualizado.' : 'Producto creado correctamente.');
                // Refresh whichever view is active
                if (document.getElementById('admin-section')) {
                    const updated = await api.getProducts();
                    ui._adminProductsCache = updated;
                    document.getElementById('admin-product-count').textContent = updated.length;
                    ui.adminBuildProductCats();
                    ui.adminRenderProducts();
                } else { ui.loadProducts(); }
            } catch (err) {
                toast.error(err.message);
            } finally {
                ui.setLoading('product-form-btn', false);
            }
        });

        // ── Parts page ────────────────────────────────────────────────────
        on('back-to-dashboard-from-parts', 'click', () => ui.initDashboard());
        on('new-part-btn', 'click', () => ui.openNewPartForm());
        on('close-part-modal', 'click', () => document.getElementById('parts-form-modal')?.classList.add('hidden'));

        // ── Parts form ────────────────────────────────────────────────────
        on('part-form-stock', 'input', () => ui.motivoDelStock());
        on('part-form', 'submit', async e => {
            e.preventDefault();
            const id   = document.getElementById('part-form-id').value;
            const data = {
                nombre:     document.getElementById('part-form-nombre').value,
                codigo:     document.getElementById('part-form-codigo').value,
                proveedor:  document.getElementById('part-form-proveedor').value,
                precio:     parseFloat(document.getElementById('part-form-precio').value),
                stock_minimo: parseInt(document.getElementById('part-form-stock-minimo')?.value || '0') || 0,
                categoria:  document.getElementById('part-form-categoria')?.value || 'General',
            };
            // Al editar, el stock viaja solo si la persona lo cambió: la lista pudo quedar vieja
            const stock = document.getElementById('part-form-stock');
            if (!id || stock.value !== stock.dataset.visto) data.stock = parseInt(stock.value);
            if (id && 'stock' in data) {
                data.stock_visto  = Number(stock.dataset.visto);
                data.motivo_stock = document.getElementById('part-form-motivo').value;
            }
            const ubicSel = document.getElementById('part-form-ubicacion');
            if (ubicSel && ubicSel.options.length > 1) data.ubicacion_id = Number(ubicSel.value) || null;
            try {
                ui.setLoading('part-form-btn', true);
                id ? await api.updatePart(id, data) : await api.createPart(data);
                document.getElementById('parts-form-modal')?.classList.add('hidden');
                toast.success(id ? 'Repuesto actualizado.' : 'Repuesto creado correctamente.');
                if (document.getElementById('admin-section')) {
                    const updated = await api.getParts();
                    ui._adminPartsCache = updated;
                    document.getElementById('admin-parts-count').textContent = updated.length;
                    ui.adminRenderParts();
                    ui.adminCheckStockAlerts(updated);
                } else { ui.loadPartsManagement(); }
            } catch (err) {
                toast.error(err.message);
                if (err.status === 409) {   // alguien usó o recibió mientras tanto: se parte del número de ahora
                    const ahora = (await api.getParts().catch(() => [])).find(p => p.id === Number(id));
                    if (ahora) { stock.value = stock.dataset.visto = ahora.stock; ui.motivoDelStock(); stock.focus(); }
                }
            } finally {
                ui.setLoading('part-form-btn', false);
            }
        });
    },
});
