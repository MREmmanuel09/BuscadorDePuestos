"""Pruebas del planificador: rotacion, sinonimos y presupuesto."""
import os
import sys
import unittest
from datetime import date

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

from busqueda.modelo import Tarea  # noqa: E402
from busqueda.planificador import (  # noqa: E402
    Plan,
    consultas_para,
    planificar,
    ubicaciones_rotativas,
)


class AdaptadorFalso:
    """Adaptador minimo para probar el plan sin red."""

    def __init__(self, nombre, tareas):
        self.nombre = nombre
        self.tareas = tareas

    def planificar(self, cfg, estado, fecha):
        return [Tarea(**t) for t in self.tareas]


class PruebaConsultas(unittest.TestCase):
    """Ventana fija, rotacion diaria y sinonimos."""

    def test_respeta_limite_y_fijas(self):
        cfg = {
            "palabras_clave_busqueda": [f"consulta {i}" for i in range(10)],
            "consultas_fijas": 2,
            "consultas_por_corrida": 5,
        }
        lista = consultas_para(cfg, "Computrabajo", date(2026, 11, 15))
        self.assertEqual(len(lista), 5)
        self.assertEqual(lista[:2], ["consulta 0", "consulta 1"])
        self.assertEqual(len(set(lista)), len(lista))

    def test_rota_el_resto_por_dia(self):
        cfg = {
            "palabras_clave_busqueda": [f"consulta {i}" for i in range(10)],
            "consultas_fijas": 2,
            "consultas_por_corrida": 5,
        }
        dia1 = consultas_para(cfg, "Computrabajo", date(2026, 11, 15))
        dia2 = consultas_para(cfg, "Computrabajo", date(2026, 11, 16))
        self.assertNotEqual(dia1[2:], dia2[2:])

    def test_sin_limite_usa_todo(self):
        cfg = {"palabras_clave_busqueda": ["a", "b", "c"], "consultas_por_corrida": 0}
        self.assertEqual(consultas_para(cfg, "LinkedIn"), ["a", "b", "c"])

    def test_expande_sinonimos_sin_duplicar(self):
        cfg = {
            "palabras_clave_busqueda": ["soporte tecnico"],
            "sinonimos": {"soporte tecnico": ["help desk", "SOPORTE tecnico"]},
        }
        self.assertEqual(
            consultas_para(cfg, "LinkedIn"), ["soporte tecnico", "help desk"]
        )


class PruebaUbicaciones(unittest.TestCase):
    """La rotacion de LinkedIn cubre las 5 ubicaciones en 3 dias."""

    def test_cubre_en_tres_dias(self):
        ubicaciones = ["A", "B", "C", "D", "E"]
        vistas = set()
        for dia in range(15, 18):
            vistas.update(ubicaciones_rotativas(ubicaciones, 2, date(2026, 12, dia)))
        self.assertEqual(vistas, set(ubicaciones))

    def test_devuelve_todas_si_el_cupo_es_mayor(self):
        self.assertEqual(
            ubicaciones_rotativas(["A", "B"], 5, date(2026, 12, 15)), ["A", "B"]
        )


class PruebaPlan(unittest.TestCase):
    """Orden por pagina y recorte por presupuesto."""

    def test_presupuesto_conserva_la_primera_pagina(self):
        tareas = [
            {"fuente": "Falsa", "consulta": f"c{i}", "pagina": p}
            for p in (2, 1, 3)
            for i in range(3)
        ]
        cfg = {"busqueda": {"presupuesto": {"Falsa": 3}}}
        plan = planificar(cfg, [AdaptadorFalso("Falsa", tareas)], fecha=date(2026, 12, 15))
        self.assertEqual(plan.total, 3)
        self.assertEqual([t.pagina for t in plan.por_fuente["Falsa"]], [1, 1, 1])
        self.assertEqual(plan.estimacion(), 3)

    def test_elempleo_suma_la_peticion_del_token(self):
        plan = Plan(por_fuente={"elempleo": [Tarea("elempleo", "x")]})
        self.assertEqual(plan.estimacion(), 2)

    def test_presupuesto_cero_no_recorta(self):
        tareas = [{"fuente": "Falsa", "consulta": f"c{i}"} for i in range(10)]
        cfg = {"busqueda": {"presupuesto": {"Falsa": 0}}}
        plan = planificar(cfg, [AdaptadorFalso("Falsa", tareas)])
        self.assertEqual(plan.total, 10)


if __name__ == "__main__":
    unittest.main()
