"""Pruebas de las herramientas sin red: diagnostico, auditoria y replay."""
import os
import shutil
import sys
import tempfile
import unittest

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

import busqueda  # noqa: E402
from busqueda.informe import replay  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


class PruebaInforme(unittest.TestCase):
    """El replay y el diagnostico funcionan sin tocar la red."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="informe_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_replay_fixture(self):
        ofertas = replay(
            "FindJob24h", os.path.join(FIXTURES, "findjob24h.html"), "soporte"
        )
        self.assertEqual(len(ofertas), 2)
        self.assertEqual(ofertas[0]["fuente"], "FindJob24h")

    def test_replay_portal_desconocido(self):
        with self.assertRaises(ValueError):
            replay("NoExiste", "x.html")

    def test_diagnostico_sin_red(self):
        cfg = {
            "palabras_clave_busqueda": ["soporte"],
            "consultas_por_corrida": 1,
            "zonas": [],
            "linkedin_ubicaciones": ["Costa Rica"],
            "busqueda": {"presupuesto": {"LinkedIn": 5}},
        }
        datos = busqueda.diagnostico(cfg, datos=self.tmp)
        self.assertEqual(datos["version"], "2.0.0")
        self.assertIn("LinkedIn", datos["por_fuente"])
        self.assertEqual(datos["por_fuente"]["Trabajo.org"], 0)
        self.assertLessEqual(datos["estimacion_peticiones"], datos["total_tareas"] + 1)


if __name__ == "__main__":
    unittest.main()
