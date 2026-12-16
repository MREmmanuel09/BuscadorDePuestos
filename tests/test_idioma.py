"""Pruebas del catalogo de idiomas: normalizacion, respaldo e interpolacion."""

import os
import sys
import unittest
from unittest import mock

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

import idioma  # noqa: E402


class PruebaIdioma(unittest.TestCase):
    """Casos basicos del modulo idioma con catalogos reales y simulados."""

    def setUp(self):
        """Limpia la cache para que cada caso lea catalogos frescos."""
        idioma._CATALOGOS.clear()

    def tearDown(self):
        """Deja la cache limpia al terminar el caso."""
        idioma._CATALOGOS.clear()

    def test_idioma_por_defecto(self):
        """Sin idioma valido se usa el espanol."""
        self.assertEqual(idioma.IDIOMA_DEFECTO, "es")
        self.assertEqual(idioma.IDIOMAS[idioma.IDIOMA_DEFECTO], "Español")
        self.assertEqual(idioma.normalizar_idioma(None), "es")
        self.assertEqual(idioma.normalizar_idioma(""), "es")

    def test_normaliza_valores_invalidos(self):
        """Claves desconocidas o de otro tipo caen al defecto; las validas se respetan."""
        for valor in ("fr", "xx", 123, [], {}, True):
            self.assertEqual(idioma.normalizar_idioma(valor), "es")
        self.assertEqual(idioma.normalizar_idioma("EN"), "en")
        self.assertEqual(idioma.normalizar_idioma(" en "), "en")

    def test_fallback_al_espanol(self):
        """Una clave ausente en ingles se busca en el catalogo espanol."""
        with mock.patch.object(
            idioma,
            "cargar_catalogo",
            side_effect=lambda lang: {"hola": "Hola"} if lang == "es" else {},
        ):
            self.assertEqual(idioma.t("hola", "en"), "Hola")

    def test_interpolacion(self):
        """Los valores se interpolan y los que faltan no rompen el texto."""
        catalogo = {"saludo": "Hola {nombre}, tienes {cantidad}"}
        with mock.patch.object(idioma, "cargar_catalogo", return_value=catalogo):
            self.assertEqual(
                idioma.t("saludo", "es", nombre="Ana", cantidad=2),
                "Hola Ana, tienes 2",
            )
            self.assertEqual(
                idioma.t("saludo", "es", nombre="Ana"),
                "Hola Ana, tienes {cantidad}",
            )

    def test_clave_inexistente_devuelve_clave(self):
        """Si la clave no esta en ningun catalogo se devuelve tal cual."""
        self.assertEqual(idioma.t("no.existe", "es"), "no.existe")
        self.assertEqual(idioma.t("no.existe", "en"), "no.existe")

    def test_todas_las_claves_de_ingles_existen_en_espanol(self):
        """El espanol es la fuente: ingles no puede tener claves de mas."""
        espanol = idioma.cargar_catalogo("es")
        ingles = idioma.cargar_catalogo("en")
        self.assertTrue(espanol)
        self.assertTrue(ingles)
        self.assertEqual(sorted(set(ingles) - set(espanol)), [])

    def test_catalogos_reales_coinciden(self):
        """Ambos catalogos tienen las mismas claves (traduccion completa)."""
        self.assertEqual(
            sorted(idioma.cargar_catalogo("en")),
            sorted(idioma.cargar_catalogo("es")),
        )


if __name__ == "__main__":
    unittest.main()
