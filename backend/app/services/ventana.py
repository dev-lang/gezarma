"""
ventana.py — Lo que el servidor le dice a quien lo abrió, en su ventana (en Docker, en el log del contenedor).

Sale con print y no por el registro: registros/gezarma.log se manda para pedir ayuda, y la clave
inicial no puede viajar ahí.
"""
import sys

_LINEA = "=" * 66


def _cartel(*renglones: str) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")        # una consola sin acentos no puede frenar el arranque
    print("\n".join(["", _LINEA, *(f"  {r}".rstrip() for r in renglones), _LINEA, ""]), flush=True)


def primer_ingreso(clave: str) -> None:
    _cartel("PRIMER INGRESO", "",
            "Usuario:     admin",
            f"Contraseña:  {clave}", "",
            "Al entrar te pide que la cambies. Si reiniciás GEZARMA sin haber",
            "entrado, esta deja de servir y aparece otra.")
