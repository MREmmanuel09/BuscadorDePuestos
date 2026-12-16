"""Deteccion de como esta instalada la app y utilidades del lanzador.

El actualizador necesita saber si corre como binario empaquetado o como codigo
fuente, donde vive la instalacion y cual es el lanzador. Todo se puede
sobrescribir por entorno para las pruebas y las instalaciones portables:

- ``BUSCADOR_HOME``: prefijo de la instalacion.
- ``BUSCADOR_LANZADOR``: ruta del script que abre la app.
"""
import os
import sys

NOMBRE_BINARIO = "BuscadorDePuestos"
NOMBRE_LANZADOR = "buscador-de-puestos"
MARCADOR = ".instalado"


def modo():
    """Devuelve 'frozen' si corre como ejecutable empaquetado, o 'fuente'."""
    return "frozen" if getattr(sys, "frozen", False) else "fuente"


def prefijo():
    """Carpeta de la instalacion (donde vive el binario o el paquete fuente)."""
    valor = os.environ.get("BUSCADOR_HOME")
    if valor:
        return os.path.abspath(os.path.expanduser(valor))
    if modo() == "frozen":
        return os.path.dirname(os.path.abspath(sys.executable))
    # buscador/instalacion.py -> buscador -> prefijo
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def binario(base=None):
    """Ruta del ejecutable instalado (puede no existir todavia)."""
    return os.path.join(base or prefijo(), NOMBRE_BINARIO)


def paquete_fuente(base=None):
    """Carpeta del codigo fuente instalado (la que se retira al actualizar)."""
    return os.path.join(base or prefijo(), "buscador")


def lanzador():
    """Ruta del script que abre la app desde el Escritorio."""
    valor = os.environ.get("BUSCADOR_LANZADOR")
    if valor:
        return os.path.abspath(os.path.expanduser(valor))
    return os.path.join(
        os.path.expanduser("~"), ".local", "bin", NOMBRE_LANZADOR
    )


def gestionada(base=None):
    """True si el prefijo es una instalacion marcada que podemos actualizar.

    El marcador ``.instalado`` lo escribe la propia app al instalar el
    lanzador: asi una copia de desarrollo (un clon del repositorio) nunca se
    toma por una instalacion y no se borra su codigo fuente.
    """
    base = base or prefijo()
    return (
        os.path.isdir(base)
        and os.path.isfile(os.path.join(base, MARCADOR))
        and (
            os.path.isfile(os.path.join(base, "buscador", "app.py"))
            or os.path.isfile(os.path.join(base, NOMBRE_BINARIO))
        )
    )


def contenido_lanzador(base=None):
    """Genera el lanzador: usa el binario si existe y si no el codigo fuente.

    El respaldo por codigo fuente permite volver atras mientras la migracion
    al binario no se confirma; ``BUSCADOR_HOME`` evita rutas duplicadas.
    """
    base = base or "{{BASE}}"
    return f"""#!/usr/bin/env bash
# Lanzador del Buscador de Puestos. Generado por la app; no editar a mano.
BASE="${{BUSCADOR_HOME:-{base}}}"
export BUSCADOR_HOME="$BASE"
BIN="$BASE/BuscadorDePuestos"
if [ -x "$BIN" ]; then
    exec "$BIN" "$@"
fi
# Respaldo: instalacion por codigo fuente (se retira al actualizar al binario).
TK="$BASE/.tk"
export PYTHONPATH="$TK/usr/lib/python3.14:$TK/usr/lib/python3.14/lib-dynload${{PYTHONPATH:+:$PYTHONPATH}}"
export LD_LIBRARY_PATH="$TK/usr/lib/x86_64-linux-gnu${{LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}}"
export TCL_LIBRARY="$TK/usr/share/tcltk/tcl8.6"
export TK_LIBRARY="$TK/usr/share/tcltk/tk8.6"
exec python3 "$BASE/buscador/app.py" "$@"
"""
