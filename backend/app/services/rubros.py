"""
rubros.py — Lo típico de cada tipo de taller, para la configuración inicial.

Cada rubro propone estados extra, el checklist de ingreso (accesorios y
preguntas Sí / No), categorías de productos, plantillas de diagnóstico, los
plazos de SLA y el tamaño de etiqueta. Si se eligen varios, se suma todo y
para los plazos se toma el más largo (para no tener alertas de más).
Los datos de ejemplo de cada rubro (productos, repuestos y fallas) están en
datos_demo/base.json.
"""

# Plantillas de diagnóstico que trae una instalación nueva (services/semilla.py).
# Si el taller no eligió Computación y siguen sin tocar, el setup las quita.
SEMILLA_PLANTILLAS = [
    ("No enciende",  "No enciende. Se verificó fuente de alimentación y placa base. Sin tensión en conector de batería."),
    ("Batería",      "Falla de batería confirmada. Capacidad de ciclos agotada. Se procede a reemplazo bajo garantía."),
    ("Pantalla",     "Pantalla con daño físico (rotura de cristal / retroiluminación fallida). Requiere reemplazo de módulo LCD completo."),
    ("Teclado",      "Teclado con teclas sin respuesta / daño por líquido. Se realizó limpieza con IPA 99%. Requiere reemplazo de membrana."),
    ("Disco",        "Unidad de almacenamiento con sectores defectuosos detectados. Se realizó respaldo de datos y reemplazo de unidad."),
    ("Líquido",      "Equipo ingresó con daño por líquido. Corrosión en placa base. Se realizó limpieza ultrasónica."),
    ("Sin falla",    "Equipo revisado. No se detectaron fallas de hardware. Se realizó reinstalación de sistema operativo y actualización de drivers."),
]

# Estados que algunos rubros suman: (color, orden). Los de siempre ya están en services/semilla.py.
ESTADOS_EXTRA = {
    "Respaldo de datos": ("#0891b2", 4),
    "En prueba":         ("#65a30d", 6),
}

# Los accesorios que trae el checklist sin configurar (igual que el default del ajuste)
ACCESORIOS_BASE = ["Cargador", "Cable", "Caja", "Funda"]

RUBROS = {
    "celulares": dict(
        nombre="Celulares y tablets",
        descripcion="Smartphones, tablets y relojes inteligentes.",
        icono="telefono",
        estados=["Respaldo de datos"],
        accesorios=["Cargador", "Cable", "Funda", "Chip / SIM", "Tarjeta de memoria", "Lápiz"],
        controles=["¿Tiene la pantalla rota?", "¿Se desvinculó la cuenta Google / iCloud?",
                   "¿Se retiraron el chip y la memoria?", "¿Tiene signos de humedad?"],
        categorias=["Celulares", "Tablets", "Smartwatches"],
        plantillas=[
            ("Pantalla rota", "Módulo de pantalla con daño físico (vidrio y/o display). Se reemplaza el módulo completo y se prueba el táctil en toda la superficie."),
            ("Batería agotada", "Batería con capacidad reducida o hinchada. Se reemplaza y se verifica la carga y el consumo en reposo."),
            ("Pin de carga", "Conector de carga con suciedad o pines dañados. Se limpia o reemplaza el flex de carga y se prueba con cargador original."),
            ("Placa", "Falla en placa principal (consumo anormal / no da imagen). Se diagnostica con fuente regulada; requiere reparación a nivel componente."),
            ("Humedad", "Equipo con ingreso de líquido. Se desarma, se limpia la placa con ultrasonido e IPA y se prueban todas las funciones."),
            ("Software", "Falla de software (reinicios / no inicia el sistema). Se reinstala el firmware oficial. Se informó al cliente la pérdida de datos no respaldados."),
        ],
        sla=(24, 24, 2), etiqueta="50x25",
    ),
    "computacion": dict(
        nombre="Computación",
        descripcion="Notebooks, PC de escritorio, monitores e impresoras.",
        icono="notebook",
        estados=["Respaldo de datos"],
        accesorios=["Cargador", "Cable de alimentación", "Mouse", "Bolso o funda", "Disco externo"],
        controles=["¿Hay datos para resguardar?", "¿Tiene golpes o bisagras flojas?", "¿Le faltan teclas?"],
        categorias=["Notebooks", "PC de escritorio", "Monitores", "Impresoras"],
        plantillas=SEMILLA_PLANTILLAS,
        sla=(24, 48, 5), etiqueta="62x29",
    ),
    "consolas": dict(
        nombre="Consolas y videojuegos",
        descripcion="Consolas de mesa y portátiles, joysticks y accesorios.",
        icono="play",
        estados=[],
        accesorios=["Joystick", "Cable HDMI", "Cable de alimentación", "Juego o disco", "Base o dock"],
        controles=["¿Lee discos?", "¿Tiene los sellos de garantía intactos?", "¿Se apaga sola o recalienta?"],
        categorias=["Consolas", "Joysticks", "Consolas portátiles"],
        plantillas=[
            ("Lector", "Lectora óptica que no lee o hace ruido. Se limpia la lente y se calibra; si no responde, se reemplaza el lector."),
            ("Puerto HDMI", "Puerto HDMI dañado (sin imagen o intermitente). Se reemplaza el conector y se prueba en varias resoluciones."),
            ("Recalentamiento", "Se apaga por temperatura. Se limpia el disipador y los ventiladores y se cambia la pasta térmica."),
            ("Stick drift", "Joystick con desplazamiento sin tocarlo (drift). Se reemplaza el módulo analógico y se calibra."),
            ("Fuente", "Fuente de alimentación sin salida o con caídas. Se repara o reemplaza la fuente."),
        ],
        sla=(24, 48, 5), etiqueta="62x29",
    ),
    "electro": dict(
        nombre="Electrodomésticos",
        descripcion="Pequeños electrodomésticos, línea blanca y climatización.",
        icono="engranaje",
        estados=["En prueba"],
        accesorios=["Cable de alimentación", "Accesorios del equipo", "Control remoto", "Manual"],
        controles=["¿Funciona en parte?", "¿El cable está en buen estado?", "¿Pierde agua o gas?"],
        categorias=["Pequeños electrodomésticos", "Línea blanca", "Climatización"],
        plantillas=[
            ("Motor", "Motor sin giro o con ruido. Se revisan carbones y rulemanes; se reparan o se reemplaza el motor."),
            ("Resistencia", "Resistencia cortada (no calienta). Se reemplaza y se prueba la temperatura de trabajo."),
            ("Plaqueta", "Plaqueta de control con falla (no responde o muestra error). Se repara o reemplaza la plaqueta."),
            ("Termostato", "Termostato o sensor fuera de rango. Se reemplaza y se verifica el corte."),
            ("Pérdida", "Pérdida de agua o de gas. Se localiza la fuga, se reemplaza la junta o el componente y se prueba."),
        ],
        sla=(48, 72, 7), etiqueta="62x29",
    ),
    "audio_tv": dict(
        nombre="Audio y TV",
        descripcion="Televisores, equipos de audio y proyectores.",
        icono="ojo",
        estados=["En prueba"],
        accesorios=["Control remoto", "Base o soporte", "Cable de alimentación"],
        controles=["¿Da imagen?", "¿Da sonido?", "¿Tiene la pantalla marcada o rota?"],
        categorias=["Televisores", "Audio", "Proyectores"],
        plantillas=[
            ("Fuente", "Fuente de alimentación con falla (no enciende / se apaga). Se reparan los componentes dañados."),
            ("Retroiluminación", "Hay sonido pero no imagen (retroiluminación LED). Se reemplaza la tira LED completa."),
            ("Placa main", "Placa principal con falla (se reinicia / no reconoce entradas). Se repara o reemplaza la main."),
            ("Sin sonido", "Sin audio. Se revisa el amplificador y los parlantes; se repara la etapa de salida."),
        ],
        sla=(48, 72, 7), etiqueta="62x29",
    ),
    "herramientas": dict(
        nombre="Herramientas eléctricas",
        descripcion="Taladros, amoladoras y herramientas a batería.",
        icono="llave",
        estados=["En prueba"],
        accesorios=["Batería", "Cargador", "Maletín", "Mechas o discos"],
        controles=["¿Gira?", "¿Hace chispas o huele a quemado?"],
        categorias=["Taladros", "Amoladoras", "Herramientas a batería"],
        plantillas=[
            ("Carbones", "Carbones gastados (chispea o corta). Se reemplazan y se limpia el colector."),
            ("Rulemanes", "Rulemanes con juego o ruido. Se reemplazan y se lubrica."),
            ("Inducido", "Inducido quemado. Se reemplaza el inducido y se prueba en carga."),
            ("Gatillo", "Gatillo / interruptor con falla (no arranca o no regula). Se reemplaza."),
            ("Batería", "Batería que no carga o dura poco. Se prueban las celdas; se reemplaza el pack."),
        ],
        sla=(48, 48, 5), etiqueta="62x29",
    ),
    "general": dict(
        nombre="General",
        descripcion="Lo básico para cualquier taller; lo demás lo cargás vos.",
        icono="portapapeles",
        estados=[],
        accesorios=ACCESORIOS_BASE,
        controles=[],
        categorias=[],
        plantillas=[],
        sla=(24, 48, 5), etiqueta="62x29",
    ),
}


def validar(ids) -> list:
    ids = [i for i in dict.fromkeys(ids or []) if i in RUBROS]
    return ids


def combinar(ids: list) -> dict:
    """Lo que proponen los rubros elegidos, sumado (sin repetir)."""
    def unir(campo):
        vistos = []
        for i in ids:
            for x in RUBROS[i][campo]:
                if x not in vistos:
                    vistos.append(x)
        return vistos
    plantillas, nombres = [], set()
    for i in ids:
        for nombre, texto in RUBROS[i]["plantillas"]:
            if nombre not in nombres:
                nombres.add(nombre)
                plantillas.append((nombre, texto))
    slas = [RUBROS[i]["sla"] for i in ids] or [RUBROS["general"]["sla"]]
    etiquetas = {RUBROS[i]["etiqueta"] for i in ids}
    return {
        "estados": unir("estados"),
        "accesorios": unir("accesorios"),
        "controles": unir("controles"),
        "categorias": unir("categorias"),
        "plantillas": plantillas,
        "sla": tuple(max(s[k] for s in slas) for k in range(3)),
        "etiqueta": etiquetas.pop() if len(etiquetas) == 1 else "62x29",
    }


def listado() -> list:
    """Para la pantalla: cada rubro con un resumen de lo que trae."""
    return [{"id": i, "nombre": r["nombre"], "descripcion": r["descripcion"], "icono": r["icono"],
             "estados": r["estados"], "accesorios": r["accesorios"], "controles": r["controles"],
             "categorias": r["categorias"], "plantillas": [n for n, _ in r["plantillas"]],
             "sla": {"horas_nuevo": r["sla"][0], "horas_diagnostico": r["sla"][1], "dias_reparacion": r["sla"][2]},
             "etiqueta": r["etiqueta"]}
            for i, r in RUBROS.items()]
