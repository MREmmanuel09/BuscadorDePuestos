"""Pruebas de los adaptadores con fixtures; nunca tocan la red."""
import json
import os
import sys
import unittest
from datetime import date

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

from busqueda.adaptadores import (  # noqa: E402
    Computrabajo,
    Elempleo,
    FindJob24h,
    LinkedIn,
    Tecoloco,
    TrabajoOrg,
)
from busqueda.modelo import Tarea  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


class Respuesta:
    """Respuesta minima que consumen los adaptadores."""

    def __init__(self, texto, codigo=200):
        self.texto = texto
        self.codigo = codigo
        self.url = ""


def leer(nombre):
    with open(os.path.join(FIXTURES, nombre), encoding="utf-8") as archivo:
        return archivo.read()


class PruebaComputrabajo(unittest.TestCase):
    """Parseo de tarjetas y respaldo por enlaces sueltos."""

    def test_fixture_pequeno(self):
        adaptador = Computrabajo()
        adaptador.fecha = date(2026, 12, 15)
        resultado = adaptador.parsear(Respuesta(leer("computrabajo.html")), Tarea("Computrabajo", "x"))
        self.assertEqual(len(resultado.ofertas), 2)
        self.assertIn("Soporte Tecnico", resultado.ofertas[0].titulo)
        self.assertTrue(resultado.ofertas[0].url.startswith("https://cr.computrabajo.com/"))

    def test_tarjeta_completa(self):
        html = '''
        <article class="box_offer" data-id="ABC">
          <h2><a href="/ofertas-de-trabajo/oferta-de-trabajo-de-soporte-en-heredia-ABC#lc=1">Soporte Técnico</a></h2>
          <a offer-grid-article-company-url>Acme S.A.</a>
          <p class="fs16 fc_base mt5"><span class="mr10">Heredia</span></p>
          <p class="fs13 fc_aux mt15">Hace 2 días</p>
        </article>'''
        adaptador = Computrabajo()
        adaptador.fecha = date(2026, 12, 15)
        resultado = adaptador.parsear(Respuesta(html), Tarea("Computrabajo", "x"))
        oferta = resultado.ofertas[0]
        self.assertEqual(oferta.empresa, "Acme S.A.")
        self.assertEqual(oferta.ubicacion, "Heredia")
        self.assertEqual(oferta.fecha_publicacion, "2026-12-13")
        self.assertEqual(oferta.id_externo, "ABC")


    def test_pagina_sin_resultados_no_alerta(self):
        html = '<p>¡Ups! Parece que no hay ofertas para el empleo que buscas.</p>'
        resultado = Computrabajo().parsear(Respuesta(html), Tarea("Computrabajo", "x"))
        self.assertEqual(resultado.ofertas, [])
        self.assertEqual(resultado.aviso, "")

    def test_pagina_rota_alerta(self):
        resultado = Computrabajo().parsear(Respuesta("<html>otra cosa</html>"), Tarea("Computrabajo", "x"))
        self.assertIn("layout", resultado.aviso)


class PruebaLinkedIn(unittest.TestCase):
    """Tarjetas del endpoint de invitados."""

    def test_fixture(self):
        adaptador = LinkedIn()
        resultado = adaptador.parsear(Respuesta(leer("linkedin.html")), Tarea("LinkedIn", "x", ubicacion="Costa Rica"))
        self.assertEqual(len(resultado.ofertas), 2)
        self.assertEqual(resultado.ofertas[0].id_externo, "1234567890")
        self.assertNotIn("?", resultado.ofertas[0].url)

    def test_plan_rota_dos_ubicaciones(self):
        adaptador = LinkedIn()
        cfg = {
            "linkedin_ubicaciones": ["A", "B", "C", "D", "E"],
            "palabras_clave_busqueda": ["soporte"],
            "max_paginas_por_busqueda": 1,
            "busqueda": {"ubicaciones_por_corrida": 2},
        }
        tareas = adaptador.planificar(cfg, None, date(2026, 12, 15))
        self.assertEqual(len(tareas), 2)
        self.assertEqual(len({t.ubicacion for t in tareas}), 2)


class PruebaTrabajoOrg(unittest.TestCase):
    """Tarjetas job-item y ubicacion real."""

    def test_fixture(self):
        adaptador = TrabajoOrg()
        resultado = adaptador.parsear(Respuesta(leer("trabajo_org.html")), Tarea("Trabajo.org", "San José"))
        self.assertEqual(len(resultado.ofertas), 2)
        self.assertEqual(resultado.ofertas[0].empresa, "Acme S.A.")
        self.assertEqual(resultado.ofertas[0].ubicacion, "San José, Costa Rica")


class PruebaFindJob24h(unittest.TestCase):
    """Tarjetas AMP con enlaces relativos y fechas."""

    def test_fixture(self):
        adaptador = FindJob24h()
        adaptador.fecha = date(2026, 12, 15)
        resultado = adaptador.parsear(Respuesta(leer("findjob24h.html")), Tarea("FindJob24h", "x"))
        self.assertEqual(len(resultado.ofertas), 2)
        self.assertTrue(resultado.ofertas[0].url.startswith("https://cr.findjob24h.com/"))

    def test_limpia_icono_y_fecha(self):
        html = '''<li id=7><p class=entry-title><a href=x-job7>Soporte</a></p>
        <div class=location>🌏 San José</div><div class=time>⏰ 25-12-2026</div></li>'''
        adaptador = FindJob24h()
        adaptador.fecha = date(2026, 12, 15)
        oferta = adaptador.parsear(Respuesta(html), Tarea("FindJob24h", "x")).ofertas[0]
        self.assertEqual(oferta.ubicacion, "San José")
        self.assertEqual(oferta.fecha_publicacion, "2026-12-25")


class PruebaElempleo(unittest.TestCase):
    """API JSON: token, filtros y campos estructurados."""

    def test_parsea_respuesta(self):
        adaptador = Elempleo()
        adaptador.fecha = date(2026, 12, 15)
        respuesta = Respuesta(leer("elempleo.json"))
        resultado = adaptador.parsear(respuesta, Tarea("elempleo", "x"))
        self.assertEqual(len(resultado.ofertas), 2)
        self.assertEqual(resultado.total_paginas, 3)
        self.assertEqual(resultado.ofertas[0].fecha_publicacion, "2026-12-15")
        self.assertEqual(resultado.ofertas[1].ubicacion, "Heredia")
        self.assertTrue(resultado.ofertas[0].url.startswith("https://www.elempleo.com/"))

    def test_preparar_lee_el_token_correcto(self):
        html = '''
        <form><input name="__RequestVerificationToken" value="formulario"></form>
        <span class="hidden js-search-api-token">
          <input name="__RequestVerificationToken" value="token-api"></span>
        <div data-init-filters="{&quot;pageSize&quot;:50,&quot;query&quot;:null}"></div>'''
        llamadas = []

        class SesionFalsa:
            def pedir(self, url, **kwargs):
                llamadas.append((url, kwargs))
                return Respuesta(html)

        adaptador = Elempleo()
        tarea = Tarea("elempleo", "soporte tecnico")
        adaptador.preparar(SesionFalsa(), tarea)
        self.assertEqual(adaptador._token, "token-api")
        self.assertEqual(adaptador._filtros["pageSize"], 50)

    def test_obtener_envia_token_y_query(self):
        html = '''<span class="js-search-api-token">
        <input name="__RequestVerificationToken" value="tok"></span>
        <div data-init-filters="{&quot;pageSize&quot;:50}"></div>'''
        respuesta_json = json.dumps({"results": [], "paginationInfo": {"totalPages": 0}})
        llamadas = []

        class SesionFalsa:
            peticiones = 0
            codigos = {}
            bytes = 0
            latencia = 0.0

            def pedir(self, url, metodo="GET", datos=None, cabeceras=None, **kwargs):
                llamadas.append((metodo, datos, cabeceras))
                if metodo == "GET":
                    return Respuesta(html)
                return Respuesta(respuesta_json)

        resultado = Elempleo().obtener(SesionFalsa(), Tarea("elempleo", "soporte", pagina=1))
        self.assertEqual(resultado.codigo, 200)
        metodo, datos, cabeceras = llamadas[-1]
        self.assertEqual(metodo, "POST")
        self.assertEqual(cabeceras["__RequestVerificationToken"], "tok")
        self.assertIn("soporte", json.loads(datos.decode("utf-8"))["query"])


class PruebaTecoloco(unittest.TestCase):
    def test_sin_resultados_no_alerta(self):
        html = '<div class="no-results-content"><h1>No se encontraron trabajos</h1></div>'
        resultado = Tecoloco().parsear(Respuesta(html), Tarea("Tecoloco", "x"))
        self.assertEqual(resultado.aviso, "")

    """Tarjetas desktop y ubicacion con spans anidados."""

    def test_fixture(self):
        adaptador = Tecoloco()
        adaptador.fecha = date(2026, 12, 15)
        resultado = adaptador.parsear(Respuesta(leer("tecoloco.html")), Tarea("Tecoloco", "x"))
        self.assertEqual(len(resultado.ofertas), 2)
        self.assertEqual(resultado.ofertas[0].id_externo, "1135037")
        self.assertEqual(resultado.ofertas[1].ubicacion, "San José, Costa Rica")
        self.assertEqual(resultado.ofertas[0].meta["expira"], "2027-01-14")


if __name__ == "__main__":
    unittest.main()
