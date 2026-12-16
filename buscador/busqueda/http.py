"""API publica del cliente HTTP del motor de busqueda.

Los adaptadores y el ejecutor importan de aqui: errores tipados, `Sesion` y
las funciones de descarga simple que usa la verificacion de ofertas. Los
detalles viven en `http_base.py` (tipos) y `sesion.py` (transporte).
"""
import time

from .http_base import (
    CABECERAS_BASE as CABECERAS_BASE,
    CTX as CTX,
    TOPE_RETRY_AFTER as TOPE_RETRY_AFTER,
    UA as UA,
    Bloqueo as Bloqueo,
    CircuitoAbierto as CircuitoAbierto,
    ErrorHTTP as ErrorHTTP,
    ErrorRed as ErrorRed,
    Respuesta as Respuesta,
    _retry_after as _retry_after,
)
from .sesion import Sesion as Sesion

_SESION_VERIFICACION = None


def sesion_verificacion():
    """Sesion compartida por verificar.py, con limite de 1 req/s."""
    global _SESION_VERIFICACION
    if _SESION_VERIFICACION is None:
        _SESION_VERIFICACION = Sesion(
            "verificacion",
            {"peticiones_por_segundo": 1.0, "timeout_segundos": 30, "reintentos": 2},
        )
    return _SESION_VERIFICACION


def descargar(url, timeout=30, intentos=3):
    """Compatibilidad con el codigo viejo: (codigo, url final, HTML)."""
    sesion = sesion_verificacion()
    respuesta = sesion.pedir(url)
    return respuesta.codigo, respuesta.url, respuesta.texto


def pausar(segundos):
    """Espera los segundos indicados; no hace nada si son 0 o negativos."""
    if segundos and segundos > 0:
        time.sleep(segundos)


def limpiar_sesion():
    """Reinicia la sesion de verificacion (pruebas y nueva corrida)."""
    global _SESION_VERIFICACION
    _SESION_VERIFICACION = None
