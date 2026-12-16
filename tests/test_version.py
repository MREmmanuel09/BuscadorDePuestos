"""Pruebas de la version de la app: una sola fuente de verdad."""

import os
import re
import sys
import unittest

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

from version import __version__  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class PruebaVersion(unittest.TestCase):
    """La version de version.py debe coincidir con pyproject.toml."""

    def test_coincide_con_pyproject(self):
        """Evita que el instalador y el ejecutable declaren versiones distintas."""
        with open(os.path.join(RAIZ, "pyproject.toml"), encoding="utf-8") as f:
            texto = f.read()
        encontrada = re.search(r'^version\s*=\s*"([^"]+)"', texto, re.M)
        self.assertIsNotNone(encontrada)
        self.assertEqual(encontrada.group(1), __version__)

    def test_licencia_propietaria(self):
        """La licencia es propietaria y el EULA existe."""
        raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(raiz, "LICENSE"), encoding="utf-8") as f:
            texto = f.read()
        self.assertIn("Todos los derechos reservados", texto)
        self.assertNotIn("MIT License", texto)
        self.assertTrue(os.path.isfile(os.path.join(raiz, "EULA.txt")))
        self.assertTrue(os.path.isfile(os.path.join(raiz, "THIRD_PARTY_NOTICES.txt")))

    def test_formato_semver(self):
        """La version tiene tres numeros (la compara el actualizador)."""
        partes = __version__.split(".")
        self.assertEqual(len(partes), 3)
        self.assertTrue(all(p.isdigit() for p in partes), __version__)


if __name__ == "__main__":
    unittest.main()
