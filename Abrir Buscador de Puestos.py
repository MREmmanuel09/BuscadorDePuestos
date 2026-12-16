#!/usr/bin/env python3
"""Lanzador universal del Buscador de Puestos.

Detecta el sistema operativo y abre la interfaz de escritorio (Tkinter):

- Windows: usa pythonw.exe para abrir la app sin la ventana negra de consola.
- Linux / macOS: usa el intérprete de Python actual (ejecuta el .pyw igual).

Funciona con doble clic (si el sistema lo permite) o desde la terminal:

    python "Abrir Buscador de Puestos.py"
"""
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(BASE, "buscador", "app.py")


def _ejecutable():
    """Devuelve el intérprete ideal para abrir la app en este sistema."""
    if sys.platform == "win32":
        # pythonw.exe no abre consola; si no existe, usa el actual
        candidato = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        if os.path.exists(candidato):
            return candidato
    return sys.executable


def main():
    """Abre la interfaz correspondiente al sistema y devuelve un código de salida."""
    if not os.path.exists(APP):
        print(f"No se encontró la interfaz en: {APP}")
        return 1
    sistema = {"win32": "Windows", "darwin": "macOS"}.get(sys.platform, "Linux")
    print(f"Sistema detectado: {sistema}. Abriendo la interfaz...")
    subprocess.Popen([_ejecutable(), APP], cwd=BASE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
