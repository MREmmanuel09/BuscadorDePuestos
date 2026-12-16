"""Rutas de datos y configuracion del usuario, fuera del repositorio.

Solo usa la biblioteca estandar y no importa nada del proyecto para evitar
ciclos: main y postulados lo usan para ubicar sus archivos.

En Windows y macOS datos y configuracion viven juntos; en Linux se separan
segun el estandar XDG (datos en XDG_DATA_HOME, config en XDG_CONFIG_HOME).
La variable BUSCADOR_DATA permite forzar la carpeta de datos (pruebas o
instalaciones portables).
"""

import os
import shutil
import sys

NOMBRE_APP = "BuscadorDePuestos"
NOMBRE_LINUX = "buscador-de-puestos"


def _casa():
    """Devuelve la carpeta personal del usuario."""
    return os.path.expanduser("~")


def directorio_datos():
    """Devuelve la carpeta de datos del usuario.

    BUSCADOR_DATA tiene prioridad si esta definida. Si no: en Windows
    %APPDATA%/BuscadorDePuestos, en macOS
    ~/Library/Application Support/BuscadorDePuestos y en Linux
    $XDG_DATA_HOME/buscador-de-puestos (o ~/.local/share/buscador-de-puestos).
    """
    personalizado = os.environ.get("BUSCADOR_DATA")
    if personalizado:
        return personalizado
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.join(_casa(), "AppData", "Roaming")
        return os.path.join(base, NOMBRE_APP)
    if sys.platform == "darwin":
        return os.path.join(_casa(), "Library", "Application Support", NOMBRE_APP)
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(_casa(), ".local", "share")
    return os.path.join(base, NOMBRE_LINUX)


def directorio_config():
    """Devuelve la carpeta de configuracion (config.json).

    En Linux sigue XDG: $XDG_CONFIG_HOME/buscador-de-puestos o
    ~/.config/buscador-de-puestos. En Windows y macOS es la misma carpeta
    que la de datos.
    """
    if sys.platform in ("win32", "darwin"):
        return directorio_datos()
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(_casa(), ".config")
    return os.path.join(base, NOMBRE_LINUX)


def _ruta_legada():
    """Devuelve buscador/data dentro del repositorio (datos de versiones viejas)."""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


def _copiar_sin_sobrescribir(origen, destino):
    """Copia los archivos de origen a destino conservando los ya existentes.

    Recorre subcarpetas (por ejemplo backups/) y devuelve cuantos archivos
    copio. Nunca reemplaza un archivo que ya este en destino.
    """
    copiados = 0
    for raiz, _, archivos in os.walk(origen):
        relativa = os.path.relpath(raiz, origen)
        destino_dir = destino if relativa == "." else os.path.join(destino, relativa)
        for nombre in archivos:
            if nombre == ".buscador.lock":
                continue
            ruta_origen = os.path.join(raiz, nombre)
            ruta_destino = os.path.join(destino_dir, nombre)
            if os.path.exists(ruta_destino):
                continue
            os.makedirs(destino_dir, exist_ok=True)
            shutil.copy2(ruta_origen, ruta_destino)
            copiados += 1
    return copiados


def migrar_datos_legados(destino):
    """Copia buscador/data y config.json viejos al destino, sin borrar el original.

    Solo actua si existen datos viejos (ofertas.csv) y el destino aun no
    tiene su propio ofertas.csv; el config viejo se copia solo si falta en
    la carpeta de configuracion. Los archivos que ya existen en destino se
    conservan. Es idempotente: llamarla otra vez no vuelve a copiar, asi que
    puede usarse desde main() y desde asegurar_config() sin duplicar trabajo.
    Solo migra hacia la carpeta canonica del usuario (directorio_datos()):
    si 'destino' es otra (por ejemplo un temporal de pruebas), no hace nada.
    Devuelve cuantos archivos copio (0 si no habia nada que migrar).
    """
    if os.path.abspath(destino) != os.path.abspath(directorio_datos()):
        return 0
    copiados = 0
    origen = _ruta_legada()
    if (
        os.path.isfile(os.path.join(origen, "ofertas.csv"))
        and not os.path.exists(os.path.join(destino, "ofertas.csv"))
    ):
        copiados += _copiar_sin_sobrescribir(origen, destino)
    origen_config = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")
    destino_config = os.path.join(directorio_config(), "config.json")
    if os.path.isfile(origen_config) and not os.path.exists(destino_config):
        os.makedirs(os.path.dirname(destino_config) or ".", exist_ok=True)
        shutil.copy2(origen_config, destino_config)
        copiados += 1
    if copiados:
        print(
            f"Aviso: se copiaron {copiados} archivo(s) de datos de {origen} "
            f"a {destino}; el original se conserva."
        )
    return copiados
