/**
 * fotos.js — Achicar una foto antes de subirla: las del celular pesan 5 a 15 MB y el ticket admite 10.
 * La usan el ingreso en mostrador (recepcion.js) y los adjuntos del ticket (adjuntos.js).
 */
async function reducirFoto(file, lado = 1600) {
    try {
        const bmp = await createImageBitmap(file);
        const k = Math.min(1, lado / Math.max(bmp.width, bmp.height));
        const c = document.createElement('canvas');
        c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
        const ctx = c.getContext('2d');
        ctx.fillStyle = '#fff';                 // un PNG transparente pasaría a fondo negro
        ctx.fillRect(0, 0, c.width, c.height);
        ctx.drawImage(bmp, 0, 0, c.width, c.height);
        const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.82));
        if (!blob || blob.size >= file.size) return file;      // ya venía chica
        const nombre = (file.name || 'foto').replace(/\.[^.]+$/, '') + '.jpg';
        return new File([blob], nombre, { type: 'image/jpeg' });
    } catch {
        return file;   // si el navegador no la puede leer, se sube tal cual (el servidor valida)
    }
}
