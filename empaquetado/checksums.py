"""Genera archivos .sha256 para los artefactos de dist/.

El actualizador descarga el instalador y compara su hash con el publicado;
asi no depende de que la API de GitHub incluya el campo 'digest'.

Uso: python empaquetado/checksums.py [carpeta]
"""

import hashlib
import sys
from pathlib import Path


def sha256(ruta):
    """Devuelve el sha256 hexadecimal de un archivo."""
    digest = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(65536), b""):
            digest.update(bloque)
    return digest.hexdigest()


def generar(carpeta):
    """Escribe '<archivo>.sha256' para cada artefacto de la carpeta.

    Omite los propios .sha256 y devuelve la lista de archivos generados.
    """
    carpeta = Path(carpeta)
    generados = []
    if not carpeta.is_dir():
        return generados
    for ruta in sorted(carpeta.iterdir()):
        if not ruta.is_file() or ruta.suffix == ".sha256":
            continue
        destino = ruta.with_name(ruta.name + ".sha256")
        destino.write_text(f"{sha256(ruta)}  {ruta.name}\n", encoding="utf-8")
        generados.append(destino)
    return generados


if __name__ == "__main__":
    for ruta in generar(sys.argv[1] if len(sys.argv) > 1 else "dist"):
        print(ruta)
