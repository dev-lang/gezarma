const path = require('path');
const FRONTEND = path.join(__dirname, '..', '..', 'frontend').replace(/\\/g, '/');

module.exports = {
    content: [`${FRONTEND}/*.html`, `${FRONTEND}/partials/**/*.html`, `${FRONTEND}/js/**/*.js`, `!${FRONTEND}/js/externos/**`],
    // Clases armadas con plantillas (bg-${c}-100 en horas.js, historial de components.js): no se ven
    // en el código, así que van en todos los colores
    safelist: [{ pattern: /^(bg-[a-z]+-(50|100|500)|text-[a-z]+-(600|800)|border-[a-z]+-200)$/ }],
    // Solo el texto: los grises de fábrica no se leen en letra chica (2,5:1). Estos pasan 4,5:1 también sobre gray-100.
    theme: { extend: { textColor: { gray: { 400: '#686f7d', 500: '#5b6472' } } } },
};
