"""Integracion con un servidor HTTP local: corrida completa sin red externa."""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

import busqueda  # noqa: E402
from busqueda.adaptadores import elempleo as modulo_elempleo  # noqa: E402
from busqueda.adaptadores import findjob24h as modulo_findjob  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def leer(nombre):
    with open(os.path.join(FIXTURES, nombre), encoding="utf-8") as archivo:
        return archivo.read()


class ServidorFalso:
    """Servidor local que responde las rutas indicadas con texto fijo."""

    def __init__(self, rutas):
        self.rutas = rutas
        self.peticiones = []
        servidor = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                servidor.peticiones.append(("GET", self.path, {}))
                servidor._responder(self, self.path.split("?")[0])

            def do_POST(self):
                largo = int(self.headers.get("Content-Length") or 0)
                cuerpo = self.rfile.read(largo).decode("utf-8") if largo else ""
                servidor.peticiones.append(
                    ("POST", self.path, dict(self.headers.items()))
                )
                servidor._responder(self, self.path.split("?")[0], cuerpo)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.hilo = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def _responder(self, handler, ruta, cuerpo=""):
        valor = self.rutas.get(ruta)
        if callable(valor):
            valor = valor(cuerpo)
        if valor is None:
            handler.send_response(404)
            handler.end_headers()
            return
        datos = valor.encode("utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(datos)))
        handler.end_headers()
        handler.wfile.write(datos)

    def __enter__(self):
        self.hilo.start()
        return self

    def __exit__(self, *args):
        self.httpd.shutdown()
        self.httpd.server_close()


def config_base(**extra):
    cfg = {
        "pausa_segundos": 0,
        "palabras_clave_busqueda": ["soporte"],
        "consultas_fijas": 0,
        "consultas_por_corrida": 1,
        "max_paginas_por_busqueda": 1,
        "zonas": ["San José"],
        "linkedin_ubicaciones": ["Costa Rica"],
        "busqueda": {
            "peticiones_por_segundo": 0,
            "timeout_segundos": 5,
            "reintentos": 1,
            "cache_etag": False,
            "ubicaciones_por_corrida": 1,
            "max_paginas_elempleo": 1,
            "max_paginas_tecoloco": 1,
            "presupuesto": {
                "LinkedIn": 0,
                "Computrabajo": 0,
                "Trabajo.org": 0,
                "FindJob24h": 2,
                "elempleo": 2,
                "Tecoloco": 0,
            },
        },
    }
    cfg.update(extra)
    return cfg


class PruebaIntegracion(unittest.TestCase):
    """El motor completo contra 127.0.0.1, sin red externa."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="integracion_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_findjob24h_de_punta_a_punta(self):
        with ServidorFalso({"/list-job-search": leer("findjob24h.html")}) as servidor:
            original = modulo_findjob.BASE
            modulo_findjob.BASE = servidor.base
            try:
                ofertas = busqueda.recolectar(
                    config_base(),
                    datos=self.tmp,
                    adaptadores=[modulo_findjob.FindJob24h()],
                    imprimir=False,
                )
            finally:
                modulo_findjob.BASE = original
        self.assertEqual(len(ofertas), 2)
        self.assertEqual({o["fuente"] for o in ofertas}, {"FindJob24h"})
        self.assertTrue(os.path.isdir(os.path.join(self.tmp, "metricas")))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "estado_busqueda.json")))

    def test_elempleo_token_y_post(self):
        pagina = (
            '<span class="js-search-api-token">'
            '<input name="__RequestVerificationToken" value="tok-local"></span>'
            '<div data-init-filters="{&quot;pageSize&quot;:50}"></div>'
        )
        cabeceras = {}

        def api(_cuerpo):
            return leer("elempleo.json")

        with ServidorFalso(
            {"/cr/ofertas-empleo/": pagina, "/cr/api/joboffers/findbyfilter": api}
        ) as servidor:
            originales = (modulo_elempleo.BASE, modulo_elempleo.BUSCAR, modulo_elempleo.API)
            modulo_elempleo.BASE = servidor.base
            modulo_elempleo.BUSCAR = servidor.base + "/cr/ofertas-empleo/"
            modulo_elempleo.API = servidor.base + "/cr/api/joboffers/findbyfilter"
            try:
                ofertas = busqueda.recolectar(
                    config_base(),
                    datos=self.tmp,
                    adaptadores=[modulo_elempleo.Elempleo()],
                    imprimir=False,
                )
            finally:
                modulo_elempleo.BASE, modulo_elempleo.BUSCAR, modulo_elempleo.API = originales
        peticiones_post = [p for p in servidor.peticiones if p[0] == "POST"]
        self.assertEqual(len(peticiones_post), 1)
        cabeceras = {k.lower(): v for k, v in peticiones_post[0][2].items()}
        self.assertEqual(cabeceras.get("__requestverificationtoken"), "tok-local")
        self.assertEqual(len([o for o in ofertas if o["fuente"] == "elempleo"]), 2)


if __name__ == "__main__":
    unittest.main()
