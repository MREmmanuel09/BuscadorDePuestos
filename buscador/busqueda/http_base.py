"""Tipos, errores y constantes compartidas del cliente HTTP.

Vive aparte para que `http.py` (API publica) y `sesion.py` (transporte) no se
importen mutuamente.
"""
import ssl
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
CABECERAS_BASE = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-CR,es;q=0.9,en;q=0.8",
    "Accept-Encoding": "identity",
}
CTX = ssl.create_default_context()


class ErrorHTTP(RuntimeError):
    """Error HTTP recuperable o definitivo de una peticion."""

    def __init__(self, mensaje, codigo=0):
        super().__init__(mensaje)
        self.codigo = codigo


class ErrorRed(ErrorHTTP):
    """Timeout, DNS o conexion interrumpida."""


class Bloqueo(ErrorHTTP):
    """El portal esta limitando o rechazando la fuente."""


class CircuitoAbierto(ErrorHTTP):
    """Demasiados fallos seguidos; la fuente se corta por esta corrida."""


@dataclass
class Respuesta:
    """Respuesta textual de una peticion."""

    codigo: int
    url: str
    texto: str
    bytes: int = 0
    cabeceras: dict = field(default_factory=dict)
    latencia: float = 0.0
    desde_cache: bool = False


TOPE_RETRY_AFTER = 30.0


def _retry_after(cabeceras, ahora=None):
    """Convierte Retry-After (segundos o fecha HTTP) a segundos, con tope."""
    valor = (cabeceras or {}).get("Retry-After") or (cabeceras or {}).get("retry-after")
    if not valor:
        return 0.0
    try:
        return min(TOPE_RETRY_AFTER, max(0.0, float(valor)))
    except (TypeError, ValueError):
        pass
    try:
        fecha = parsedate_to_datetime(str(valor))
        if fecha.tzinfo is None:
            fecha = fecha.replace(tzinfo=timezone.utc)
        ahora = ahora or datetime.now(timezone.utc)
        return min(TOPE_RETRY_AFTER, max(0.0, (fecha - ahora).total_seconds()))
    except (TypeError, ValueError, OverflowError):
        return 0.0
