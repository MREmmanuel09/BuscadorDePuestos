"""Prueba de humo de la ventana real de Tkinter.

Construye la aplicacion y abre cada dialogo principal en un temporal. Se
omite automaticamente cuando no hay display (por ejemplo en CI sin xvfb) y
nunca toca los datos reales del usuario.
"""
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

import tkinter as tk  # noqa: E402

import app  # noqa: E402
import interfaz.helpers as helpers  # noqa: E402
import main  # noqa: E402
import postulados  # noqa: E402

RUTAS_MAIN = (
    "DATA", "CONFIG_PATH", "EJEMPLO_CONFIG_PATH", "VISTAS_PATH", "OFERTAS_PATH",
    "REPORTE_PATH", "LOG_PATH", "NEGRA_PATH", "VERIFICADO_PATH",
)


class PruebaGui(unittest.TestCase):
    """Ventana principal y dialogos contra rutas temporales."""

    def setUp(self):
        """Crea la raiz de Tk (o se omite), redirige rutas y monta la app."""
        try:
            self.raiz = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"Tk no disponible: {e}")
        self.raiz.withdraw()
        self.tmp = tempfile.mkdtemp(prefix="gui_test_")
        self._orig_main = {clave: getattr(main, clave) for clave in RUTAS_MAIN}
        self._orig_ui = (app.UI_STATE_PATH, helpers.UI_STATE_PATH)
        self._orig_postulados = postulados.POSTULADOS_PATH
        main.DATA = self.tmp
        main.CONFIG_PATH = os.path.join(self.tmp, "config.json")
        main.EJEMPLO_CONFIG_PATH = os.path.join(self.tmp, "sin_ejemplo.json")
        for clave in RUTAS_MAIN:
            if clave in ("DATA", "CONFIG_PATH", "EJEMPLO_CONFIG_PATH"):
                continue
            setattr(main, clave, os.path.join(self.tmp, os.path.basename(getattr(main, clave))))
        app.UI_STATE_PATH = helpers.UI_STATE_PATH = os.path.join(self.tmp, "ui_state.json")
        postulados.POSTULADOS_PATH = os.path.join(self.tmp, "postulados.json")
        self.app = app.Aplicacion(self.raiz)
        self.raiz.update_idletasks()

    def tearDown(self):
        """Cierra la ventana, restaura las rutas y borra el temporal."""
        try:
            if hasattr(self, "app"):
                self.app.cerrar()
            elif hasattr(self, "raiz"):
                self.raiz.destroy()
        except tk.TclError:
            pass
        for clave, valor in self._orig_main.items():
            setattr(main, clave, valor)
        app.UI_STATE_PATH, helpers.UI_STATE_PATH = self._orig_ui
        postulados.POSTULADOS_PATH = self._orig_postulados
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _cerrar_dialogos(self):
        """Destruye los Toplevel abiertos por una accion."""
        for hijo in list(self.raiz.winfo_children()):
            if isinstance(hijo, tk.Toplevel):
                hijo.destroy()
        self.raiz.update_idletasks()

    def test_ventana_principal(self):
        """La tabla, los filtros, los chips y el orden responden sin error."""
        self.app.pintar()
        self.app._leer_filtros()
        self.app._alternar_panel_filtros()
        self.app.var_categoria.set("Todas")
        self.app._al_cambiar_chip()
        self.app.ordenar_por("titulo")
        self.app.limpiar_filtros()
        self.app.pintar()
        self.raiz.update_idletasks()
        self.assertTrue(self.app.tabla.winfo_exists())

    def test_progreso_json_y_cancelacion(self):
        """Los eventos del motor pintan la barra y el boton crea la bandera."""
        self.app._ocupado(True)
        self.app._actualizar_progreso(
            {
                "evento": "progreso",
                "fuente": "LinkedIn",
                "global_total": 10,
                "global_completadas": 4,
            }
        )
        self.raiz.update_idletasks()
        self.assertEqual(int(self.app.progreso["value"]), 4)
        self.assertEqual(int(self.app.progreso["maximum"]), 10)
        self.app._cancelar_ruta = os.path.join(self.tmp, "cancelar.flag")
        self.app.accion_cancelar()
        self.assertTrue(os.path.exists(self.app._cancelar_ruta))
        self.app._ocupado(False)

    def test_boton_actualizar_prepara_la_descarga(self):
        """Con una release v3.0.0 y una app 2.0.0, el boton elige el paquete,
        toma su hash y lanza la descarga en segundo plano."""
        import interfaz.ventanas as ventanas

        llamadas = {}
        release = {
            "version": "v3.0.0",
            "notas": "",
            "assets": [
                {
                    "name": "BuscadorDePuestos-Linux.tar.gz",
                    "browser_download_url": "https://x/linux.tar.gz",
                    "digest": "sha256:abc",
                }
            ],
        }
        nombres = ("consultar_ultima", "elegir_asset", "hash_publicado", "descargar", "__version__")
        originales = {nombre: getattr(ventanas, nombre) for nombre in nombres}
        original_ask = ventanas.messagebox.askyesno
        original_correr = self.app._correr_hilo
        try:
            ventanas.consultar_ultima = lambda: release
            ventanas.elegir_asset = lambda assets: assets[0]
            ventanas.hash_publicado = lambda asset, assets: "abc"
            ventanas.descargar = (
                lambda url, sha256=None, sufijo="": llamadas.update(
                    url=url, sha=sha256, sufijo=sufijo
                )
                or "/tmp/x"
            )
            ventanas.__version__ = "2.0.0"
            ventanas.messagebox.askyesno = lambda *a, **k: True
            self.app._correr_hilo = lambda fn, cb=None: llamadas.update(fn=fn)
            self.app.accion_actualizar()
            self.assertIn("fn", llamadas)
            llamadas["fn"]()
        finally:
            for nombre, valor in originales.items():
                setattr(ventanas, nombre, valor)
            ventanas.messagebox.askyesno = original_ask
            self.app._correr_hilo = original_correr
        self.assertEqual(llamadas["url"], "https://x/linux.tar.gz")
        self.assertEqual(llamadas["sha"], "abc")
        self.assertEqual(llamadas["sufijo"], ".tar.gz")

    def test_accion_licencia(self):
        """El dialogo de licencia muestra la version y el copyright."""
        import interfaz.ventanas as ventanas

        llamadas = []
        original = ventanas.messagebox.showinfo
        try:
            ventanas.messagebox.showinfo = lambda *a, **k: llamadas.append(a)
            self.app.accion_licencia()
        finally:
            ventanas.messagebox.showinfo = original
        self.assertEqual(len(llamadas), 1)
        self.assertIn("3.0.0", llamadas[0][1])
        self.assertIn("derechos reservados", llamadas[0][1])

    def test_dialogos_se_construyen(self):
        """Cada dialogo principal se abre y se puede cerrar sin bloquear."""
        for accion in (
            "accion_perfil",
            "accion_preferencias",
            "accion_estadisticas",
            "accion_negra",
            "accion_postulados",
            "accion_bienvenida",
        ):
            with self.subTest(accion=accion):
                getattr(self.app, accion)()
                self.raiz.update_idletasks()
                self._cerrar_dialogos()


if __name__ == "__main__":
    unittest.main()
