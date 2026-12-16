"""Pruebas del ejecutor con adaptadores y sesiones falsas."""
import os
import shutil
import sys
import tempfile
import threading
import unittest

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

from busqueda.ejecutor import ejecutar  # noqa: E402
from busqueda.estado import EstadoBusqueda  # noqa: E402
from busqueda.http import ErrorHTTP  # noqa: E402
from busqueda.metricas import Metricas  # noqa: E402
from busqueda.modelo import Oferta, Resultado, Tarea  # noqa: E402
from busqueda.planificador import Plan  # noqa: E402


class SesionFalsa:
    """Solo expone los contadores que el ejecutor mide."""

    def __init__(self):
        self.peticiones = 0
        self.codigos = {}
        self.bytes = 0
        self.latencia = 0.0


class AdaptadorFalso:
    """Devuelve resultados preparados por tarea o lanza un error."""

    def __init__(self, nombre, resultados, error=None):
        self.nombre = nombre
        self.prioridad = 1
        self.resultados = resultados
        self.error = error
        self.llamadas = []

    def obtener(self, sesion, tarea):
        self.llamadas.append(tarea.pagina)
        sesion.peticiones += 1
        sesion.codigos[200] = sesion.codigos.get(200, 0) + 1
        sesion.bytes += 10
        sesion.latencia += 0.01
        if self.error:
            raise self.error
        return Resultado(ofertas=self.resultados.get(tarea.pagina, []))

    def parsear(self, respuesta, tarea):
        return respuesta


def oferta(url, titulo="Soporte"):
    return Oferta(titulo=titulo, url=url, fuente="Falsa", ubicacion="San José")


class PruebaEjecutor(unittest.TestCase):
    """Aislamiento, corte por paginas sin novedades y cancelacion."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ejecutor_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _correr(self, adaptadores, tareas, cancelar=None, progreso=None):
        plan = Plan(por_fuente={a.nombre: tareas[a.nombre] for a in adaptadores})
        estado = EstadoBusqueda(os.path.join(self.tmp, "estado.json"))
        metricas = Metricas(os.path.join(self.tmp, "metricas"))
        sesiones = {a.nombre: SesionFalsa() for a in adaptadores}
        ofertas, conteos = ejecutar(
            plan,
            adaptadores,
            estado,
            metricas,
            {"busqueda": {"peticiones_por_segundo": 0}},
            datos=self.tmp,
            cancelar=cancelar,
            progreso_callback=progreso,
            sesiones=sesiones,
        )
        return ofertas, conteos, estado, metricas

    def test_pagina_sin_novedades_corta_la_busqueda(self):
        adaptador = AdaptadorFalso(
            "Falsa",
            {
                1: [oferta("https://x/1")],
                2: [oferta("https://x/1")],
                3: [oferta("https://x/3")],
            },
        )
        tareas = {"Falsa": [Tarea("Falsa", "q", p) for p in (1, 2, 3)]}
        ofertas, conteos, estado, metricas = self._correr([adaptador], tareas)
        self.assertEqual(adaptador.llamadas, [1, 2])
        self.assertEqual(len(ofertas), 2)
        self.assertEqual(conteos["Falsa"], 2)
        self.assertEqual(estado.resumen()["vistos"], 1)
        self.assertEqual(metricas.resumen()["fuentes"]["Falsa"]["ofertas"], 2)

    def test_una_fuente_que_falla_no_afecta_a_la_otra(self):
        buena = AdaptadorFalso("Buena", {1: [oferta("https://x/1")]})
        mala = AdaptadorFalso("Mala", {}, error=ErrorHTTP("sin red"))
        tareas = {
            "Buena": [Tarea("Buena", "q", 1)],
            "Mala": [Tarea("Mala", "q", 1)],
        }
        ofertas, conteos, _, metricas = self._correr([buena, mala], tareas)
        self.assertEqual([o.url for o in ofertas], ["https://x/1"])
        self.assertEqual(conteos["Mala"], 0)
        self.assertEqual(metricas.resumen()["fuentes"]["Mala"]["errores"], 1)

    def test_cancelacion_no_pide_nada(self):
        adaptador = AdaptadorFalso("Falsa", {1: [oferta("https://x/1")]})
        evento = threading.Event()
        evento.set()
        ofertas, conteos, _, _ = self._correr(
            [adaptador], {"Falsa": [Tarea("Falsa", "q", 1)]}, cancelar=evento
        )
        self.assertEqual(adaptador.llamadas, [])
        self.assertEqual(ofertas, [])

    def test_progreso_emite_por_tarea_y_fuente(self):
        eventos = []
        adaptador = AdaptadorFalso("Falsa", {1: [oferta("https://x/1")]})
        self._correr(
            [adaptador],
            {"Falsa": [Tarea("Falsa", "q", 1)]},
            progreso=eventos.append,
        )
        self.assertTrue(any(e["evento"] == "progreso" for e in eventos))
        self.assertTrue(any(e["evento"] == "fuente" for e in eventos))


if __name__ == "__main__":
    unittest.main()
