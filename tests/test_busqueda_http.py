"""Pruebas del cliente HTTP con transporte falso; sin red."""
import io
import os
import shutil
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

from busqueda.cache import CacheHTTP  # noqa: E402
from busqueda.http import Bloqueo, ErrorHTTP, Sesion, _retry_after  # noqa: E402


class RespuestaFalsa:
    """Respuesta minima compatible con el opener de urllib."""

    def __init__(self, cuerpo=b"<html>ok</html>", status=200, url="https://x.test/a", headers=None):
        self._cuerpo = cuerpo
        self.status = status
        self._url = url
        self.headers = headers or {}

    def read(self):
        return self._cuerpo

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class OpenerFalso:
    """Devuelve respuestas o lanza HTTPError segun una cola."""

    def __init__(self, respuestas):
        self.respuestas = list(respuestas)
        self.llamadas = []

    def open(self, solicitud, timeout=None):
        self.llamadas.append(solicitud)
        respuesta = self.respuestas.pop(0)
        if isinstance(respuesta, Exception):
            raise respuesta
        return respuesta


def error_http(codigo, headers=None, url="https://x.test/a"):
    return urllib.error.HTTPError(
        url, codigo, "error", headers or {}, io.BytesIO(b"")
    )


class PruebaRetryAfter(unittest.TestCase):
    """El tope evita dormir horas por un Retry-After malicioso."""

    def test_segundos_y_fecha(self):
        self.assertEqual(_retry_after({"Retry-After": "3600"}), 30.0)
        self.assertEqual(_retry_after({"Retry-After": "2"}), 2.0)
        self.assertEqual(_retry_after({}), 0.0)

    def test_fecha_muy_lejana(self):
        self.assertEqual(_retry_after({"Retry-After": "Wed, 21 Oct 2099 07:28:00 GMT"}), 30.0)


class PruebaSesion(unittest.TestCase):
    """Reintentos, bloqueos, 404 sano y cache condicional."""

    def setUp(self):
        self.dormido = []

    def _sesion(self, opener, **kwargs):
        with patch("urllib.request.build_opener", return_value=opener):
            sesion = Sesion("prueba", {"peticiones_por_segundo": 0}, dormir=self.dormido.append, reintentos=2, **kwargs)
        return sesion

    def test_404_no_es_fallo(self):
        opener = OpenerFalso([error_http(404)])
        sesion = self._sesion(opener)
        respuesta = sesion.pedir("https://x.test/a")
        self.assertEqual(respuesta.codigo, 404)
        self.assertEqual(sesion.fallos, 0)

    def test_429_corta_tras_dos_bloqueos(self):
        opener = OpenerFalso([error_http(429), error_http(429)])
        sesion = self._sesion(opener)
        with self.assertRaises(Bloqueo):
            sesion.pedir("https://x.test/a")
        self.assertTrue(all(espera <= 30 for espera in self.dormido))

    def test_403_repetido_abre_el_circuito(self):
        opener = OpenerFalso([error_http(403), error_http(403), error_http(403)])
        sesion = self._sesion(opener, max_fallos=2)
        with self.assertRaises(ErrorHTTP):
            sesion.pedir("https://x.test/a")
        with self.assertRaises(Bloqueo):
            sesion.pedir("https://x.test/a")

    def test_cache_condicional_304(self):
        tmp = tempfile.mkdtemp(prefix="cache_test_")
        try:
            cache = CacheHTTP(tmp, horas=24, reloj=lambda: 1000.0)
            opener = OpenerFalso([RespuestaFalsa(headers={"ETag": '"abc"', "Content-Type": "text/html"})])
            with patch("urllib.request.build_opener", return_value=opener):
                primera = Sesion("x", {"peticiones_por_segundo": 0}, cache=cache)
            respuesta = primera.pedir("https://x.test/a")
            self.assertEqual(respuesta.texto, "<html>ok</html>")

            opener2 = OpenerFalso([error_http(304, headers={"ETag": '"abc"'})])
            with patch("urllib.request.build_opener", return_value=opener2):
                segunda = Sesion("x", {"peticiones_por_segundo": 0}, cache=cache, reloj=lambda: 1000.0)
            respuesta2 = segunda.pedir("https://x.test/a")
            self.assertTrue(respuesta2.desde_cache)
            self.assertEqual(respuesta2.texto, "<html>ok</html>")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
