"""Pruebas de normalizacion, claves y deduplicacion del motor v2."""
import os
import sys
import unittest

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

from busqueda.normalizar import (  # noqa: E402
    clave_difusa,
    clave_url,
    deduplicar,
    empresa_normalizada,
    titulo_normalizado,
    url_canonica,
)
from busqueda.modelo import Oferta  # noqa: E402


class PruebaURL(unittest.TestCase):
    """La URL del CSV abre la oferta, sin parametros de seguimiento."""

    def test_quita_parametros_y_fragmento(self):
        self.assertEqual(
            url_canonica("https://cr.linkedin.com/jobs/view/123?trk=x#frag"),
            "https://cr.linkedin.com/jobs/view/123",
        )

    def test_resuelve_relativa(self):
        self.assertEqual(
            url_canonica("/ofertas/1", "https://cr.computrabajo.com"),
            "https://cr.computrabajo.com/ofertas/1",
        )

    def test_clave_en_minusculas(self):
        self.assertEqual(
            clave_url("https://X.com/A/?utm=1"), "https://x.com/a"
        )


class PruebaTexto(unittest.TestCase):
    """Titulos y empresas se comparan sin ruido, pero se muestran limpios."""

    def test_titulo_normalizado(self):
        self.assertEqual(titulo_normalizado("  Soporte Técnico (N1) "), "soporte tecnico n1")

    def test_empresa_sin_sufijo_legal(self):
        self.assertEqual(empresa_normalizada("Acme S.A."), "acme")
        self.assertEqual(empresa_normalizada("Otra, S.R.L."), "otra")


class PruebaDedup(unittest.TestCase):
    """Se conserva la fuente prioritaria y se completan campos."""

    def test_url_repetida_conserva_prioridad(self):
        ofertas = [
            {"titulo": "Soporte", "empresa": "", "ubicacion": "San José",
             "url": "https://cr.linkedin.com/jobs/view/1?trk=x", "fuente": "Computrabajo"},
            {"titulo": "Soporte", "empresa": "Acme", "ubicacion": "San José",
             "url": "https://cr.linkedin.com/jobs/view/1", "fuente": "LinkedIn"},
        ]
        salida = deduplicar(ofertas)
        self.assertEqual(len(salida), 1)
        self.assertEqual(salida[0]["fuente"], "LinkedIn")
        self.assertEqual(salida[0]["empresa"], "Acme")

    def test_misma_oferta_en_dos_portales(self):
        ofertas = [
            {"titulo": "Soporte Técnico", "empresa": "Acme S.A.",
             "ubicacion": "San José", "url": "https://a/1", "fuente": "FindJob24h"},
            {"titulo": "Soporte Tecnico", "empresa": "Acme",
             "ubicacion": "San José", "url": "https://b/2", "fuente": "LinkedIn"},
        ]
        salida = deduplicar(ofertas)
        self.assertEqual(len(salida), 1)
        self.assertEqual(salida[0]["fuente"], "LinkedIn")

    def test_titulos_distintos_no_se_fusionan(self):
        ofertas = [
            {"titulo": "Soporte Técnico", "empresa": "Acme", "ubicacion": "San José",
             "url": "https://a/1", "fuente": "LinkedIn"},
            {"titulo": "Vendedor", "empresa": "Acme", "ubicacion": "San José",
             "url": "https://a/2", "fuente": "LinkedIn"},
        ]
        self.assertEqual(len(deduplicar(ofertas)), 2)

    def test_clave_difusa_sin_empresa(self):
        oferta = Oferta(titulo="Soporte", url="https://a", fuente="X", ubicacion="Heredia")
        self.assertEqual(clave_difusa(oferta), ("soporte", "heredia"))


if __name__ == "__main__":
    unittest.main()
