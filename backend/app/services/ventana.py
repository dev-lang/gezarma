"""
ventana.py — Lo que se lee en la ventana del servidor (en Docker, en el log del contenedor).

Sale con print y no por el registro: registros/gezarma.log se manda para pedir ayuda, y la clave
inicial no puede viajar ahí.

    python -m backend.app.services.ventana PUERTO

es lo que usa GEZARMA.bat para decir con qué dirección se entra desde el celular. Corre antes que el
servidor, así que no lee la configuración: si está mal, el error lo muestra el servidor.
"""
import ipaddress
import os
import socket
import sys

_LINEA = "=" * 66
EN_DOCKER = os.path.exists("/.dockerenv")


def _cartel(*renglones: str) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")        # una consola sin acentos no puede frenar el arranque
    print("\n".join(["", _LINEA, *(f"  {r}".rstrip() for r in renglones), _LINEA, ""]), flush=True)


def primer_ingreso(clave: str | None, base_nueva: str | None) -> None:
    """`clave`: la que puso el sistema (None si vino de ADMIN_PASSWORD: esa no se muestra).
    `base_nueva`: dónde se acaba de crear la base."""
    renglones = ["PRIMER INGRESO", ""]
    if clave:
        renglones += ["Usuario:     admin",
                      f"Contraseña:  {clave}", "",
                      "Al entrar te pide que la cambies. Si reiniciás GEZARMA sin haber",
                      "entrado, esta deja de servir y aparece otra."]
    else:
        renglones += ["Usuario admin, con la contraseña que pusiste en ADMIN_PASSWORD."]
    if base_nueva:          # quien descomprime la versión nueva en otra carpeta cree que perdió todo
        renglones += ["", f"Se creó una base nueva en {base_nueva}",
                      "¿Ya usabas GEZARMA? No cargues nada. Tus datos están en la carpeta (o",
                      "el volumen de Docker) donde lo tenías antes. Si cambiaste de PC, en",
                      "tu última copia de seguridad: su LEEME.txt dice cómo restaurarla."]
    _cartel(*renglones)


def direccion_en_la_red(puerto) -> str | None:
    """Con qué dirección entra otra PC o un celular de la misma red. None si no se puede saber."""
    if EN_DOCKER:                               # acá se ve la del contenedor, que no abre desde ningún lado
        return None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))         # no manda nada: es para saber por qué placa saldría
            ip = s.getsockname()[0]
        except OSError:                         # sin salida a internet
            try:
                ip = socket.gethostbyname(socket.gethostname())
            except OSError:
                return None
    a = ipaddress.ip_address(ip)
    return f"http://{ip}:{puerto}" if a.is_private and not (a.is_loopback or a.is_link_local) else None


if __name__ == "__main__":
    direccion = direccion_en_la_red(sys.argv[1])
    if direccion:
        print(f"  Desde otra PC o el celular, en la misma red, probá con: {direccion}")
