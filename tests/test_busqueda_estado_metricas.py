"""Pruebas del estado persistente y de las metricas del motor v2."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

from busqueda.estado import EstadoBusqueda  # noqa: E402
from busqueda.metricas import Metricas, leer_ultimas  # noqa: E402
from busqueda.modelo import Tarea  # noqa: E402


class PruebaEstado(unittest.TestCase):
    """Cursores, URLs vistas, bloqueos y recuperacion ante corrupcion."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="estado_test_")
        self.ruta = os.path.join(self.tmp, "estado_busqueda.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_cursor_y_vistos(self):
        estado = EstadoBusqueda(self.ruta)
        self.assertTrue(estado.es_nuevo("https://a/1"))
        self.assertTrue(estado.registrar_url("https://a/1"))
        self.assertFalse(estado.registrar_url("https://a/1"))
        estado.actualizar_cursor("LinkedIn", "soporte", "Costa Rica", 2, True)
        cursor = estado.cursor("LinkedIn", "soporte", "Costa Rica")
        self.assertEqual(cursor["ultima_pagina"], 2)
        self.assertEqual(cursor["sin_nuevas"], 0)
        estado.actualizar_cursor("LinkedIn", "soporte", "Costa Rica", 3, False)
        self.assertEqual(estado.cursor("LinkedIn", "soporte", "Costa Rica")["sin_nuevas"], 1)

    def test_bloqueo_persistente(self):
        estado = EstadoBusqueda(self.ruta)
        hasta = datetime.now() + timedelta(hours=2)
        estado.bloquear("Tecoloco", hasta)
        self.assertTrue(estado.bloqueado("Tecoloco"))
        self.assertFalse(estado.bloqueado("Tecoloco", hasta + timedelta(minutes=1)))
        estado.guardar()
        otro = EstadoBusqueda(self.ruta)
        self.assertTrue(otro.bloqueado("Tecoloco"))

    def test_corrupto_se_respalda_y_reinicia(self):
        with open(self.ruta, "w", encoding="utf-8") as archivo:
            archivo.write("{no es json")
        estado = EstadoBusqueda(self.ruta)
        self.assertEqual(estado.resumen()["vistos"], 0)
        backups = os.path.join(self.tmp, "backups")
        self.assertTrue(os.path.isdir(backups))
        estado.guardar()
        with open(self.ruta, encoding="utf-8") as archivo:
            self.assertIsInstance(json.load(archivo), dict)

    def test_podar_elimina_viejos(self):
        estado = EstadoBusqueda(self.ruta, retencion_dias=2)
        estado.datos["vistos"]["vieja"] = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")
        estado.datos["vistos"]["nueva"] = datetime.now().strftime("%Y-%m-%d")
        estado.podar()
        self.assertNotIn("vieja", estado.datos["vistos"])
        self.assertIn("nueva", estado.datos["vistos"])

    def test_sembrar_vistas_no_pisa_fechas(self):
        estado = EstadoBusqueda(self.ruta)
        estado.registrar_url("https://a/1", datetime(2026, 1, 1))
        estado.sembrar_vistos({"https://a/1": "2027-01-01", "https://a/2": "2026-02-02"})
        self.assertEqual(estado.datos["vistos"]["https://a/1"], "2026-01-01")
        self.assertEqual(estado.datos["vistos"]["https://a/2"], "2026-02-02")


class PruebaMetricas(unittest.TestCase):
    """Contadores por fuente y JSONL del dia."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="metricas_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_acumula_y_guarda(self):
        metricas = Metricas(self.tmp)
        metricas.registrar_peticion("LinkedIn", {200: 2}, 100, 0.5)
        metricas.registrar_tarea(Tarea("LinkedIn", "soporte"), 3, 1, 2)
        metricas.aviso("LinkedIn", "sin tarjetas")
        resumen = metricas.guardar()
        self.assertEqual(resumen["fuentes"]["LinkedIn"]["peticiones"], 2)
        self.assertEqual(resumen["fuentes"]["LinkedIn"]["ofertas"], 3)
        self.assertEqual(resumen["fuentes"]["LinkedIn"]["avisos"], 1)
        self.assertEqual(leer_ultimas(self.tmp)[0]["fuentes"]["LinkedIn"]["nuevas"], 1)

    def test_error_no_lanza_si_la_carpeta_no_se_puede_crear(self):
        metricas = Metricas(os.path.join(self.tmp, "no", "existe"))
        metricas.error("X", "fallo")
        resumen = metricas.guardar()
        self.assertEqual(resumen["errores"][0]["mensaje"], "fallo")


if __name__ == "__main__":
    unittest.main()
