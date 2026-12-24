# Novedades

Qué cambió en cada versión. La versión es la fecha: se ve en *Administración → Ajustes → General*.

## 2026.12.24

**Antes de actualizar:** con SQLite, dos GEZARMA abiertos con la misma base ya no pueden funcionar a la vez. Si usás más de uno, dejá uno solo. Y si otro sitio llama a la API de GEZARMA, definí `CORS_ORIGINS` en el `.env` con su dirección: ya no viene abierto.

- El cliente ya no recibe datos internos del taller, y los mails dicen lo que pasó de verdad: un equipo sin reparar no llega como «reparado».
- El presupuesto no se traba ni sale en $ 0, y se aprueba el mismo que vio el cliente.
- Restaurar una copia de seguridad es un solo paso: se arrastra el zip sobre `GEZARMA.bat`.
- Antes de cambiar la base queda una copia, y si la actualización se corta no la deja a medias.
- Si algo falla, la pantalla muestra un código para encontrar el error en `registros/gezarma.log`.

## 2026.12.22

- Funciona sin internet.
- Copias de seguridad automáticas, una por día.
- En Windows se abre con doble clic en `GEZARMA.bat`.
