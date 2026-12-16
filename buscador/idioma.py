"""Catalogo de textos de la interfaz en espanol e ingles.

El espanol es el idioma principal y el defecto. Los catalogos viven en
``idioma/es.json`` e ``idioma/en.json`` como diccionarios planos con claves
tipo ``"ventana.titulo"``.

La extraccion de cadenas es incremental: por ahora cubre la ventana principal,
el asistente de bienvenida y el selector de idioma de Preferencias. Las cadenas
que aun no estan en el catalogo se quedan tal cual en espanol.
"""
import os
import sys

from almacen import leer_json

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
DIRECTORIO_IDIOMAS = os.path.join(BASE, "idioma")

IDIOMAS = {"es": "Español", "en": "English (beta)"}
IDIOMA_DEFECTO = "es"

# Cache en memoria: {clave_idioma: catalogo}. Se limpia con _CATALOGOS.clear().
_CATALOGOS = {}


def normalizar_idioma(valor):
    """Devuelve una clave de idioma valida (``es``/``en``) o el idioma por defecto."""
    if isinstance(valor, str):
        clave = valor.strip().lower()
        if clave in IDIOMAS:
            return clave
    return IDIOMA_DEFECTO


def cargar_catalogo(idioma):
    """Lee y cachea el catalogo JSON de ``idioma``; devuelve {} si falta o esta danado."""
    clave = normalizar_idioma(idioma)
    if clave in _CATALOGOS:
        return _CATALOGOS[clave]
    ruta = os.path.join(DIRECTORIO_IDIOMAS, f"{clave}.json")
    datos = leer_json(ruta, {})
    catalogo = datos if isinstance(datos, dict) else {}
    _CATALOGOS[clave] = catalogo
    return catalogo


class _FormatoTolerante(dict):
    """Diccionario de formato que deja el marcador ``{clave}`` si falta el valor."""

    def __missing__(self, clave):
        return "{" + clave + "}"


def t(clave, idioma=None, **valores):
    """Traduce ``clave`` al idioma pedido con respaldo al espanol.

    Si la clave no existe en el idioma pedido se busca en espanol; si tampoco
    esta alli se devuelve la propia clave. La interpolacion es tolerante: un
    valor faltante se muestra como ``{nombre}`` en vez de lanzar una excepcion.
    """
    idioma = normalizar_idioma(idioma)
    texto = cargar_catalogo(idioma).get(clave)
    if texto is None and idioma != IDIOMA_DEFECTO:
        texto = cargar_catalogo(IDIOMA_DEFECTO).get(clave)
    if not isinstance(texto, str):
        return clave
    if not valores:
        return texto
    try:
        return texto.format_map(_FormatoTolerante(valores))
    except (IndexError, KeyError, ValueError):
        # Texto con llaves sueltas o campos posicionales sin argumentos:
        # mejor mostrar la cadena original que romper la interfaz.
        return texto
