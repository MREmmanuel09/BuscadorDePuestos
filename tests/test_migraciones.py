"""Pruebas de las migraciones de datos entre versiones de la app.

Redirige todas las rutas de main a un temporal: nunca tocan los datos reales.
"""

import json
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

import main  # noqa: E402

RUTAS = (
    "DATA", "CONFIG_PATH", "EJEMPLO_CONFIG_PATH", "VISTAS_PATH", "OFERTAS_PATH",
    "REPORTE_PATH", "LOG_PATH", "NEGRA_PATH", "VERIFICADO_PATH",
)


class BaseMigracion(unittest.TestCase):
    """Apunta las rutas de main a un temporal y las restaura al terminar."""

    def setUp(self):
        """Crea el temporal y redirige cada ruta."""
        self.tmp = tempfile.mkdtemp(prefix="migracion_test_")
        self._originales = {clave: getattr(main, clave) for clave in RUTAS}
        main.DATA = self.tmp
        main.CONFIG_PATH = os.path.join(self.tmp, "config.json")
        main.EJEMPLO_CONFIG_PATH = os.path.join(self.tmp, "sin_ejemplo.json")
        for clave in RUTAS:
            if clave in ("DATA", "CONFIG_PATH", "EJEMPLO_CONFIG_PATH"):
                continue
            setattr(main, clave, os.path.join(self.tmp, os.path.basename(getattr(main, clave))))

    def tearDown(self):
        """Restaura las rutas y borra el temporal."""
        for clave, valor in self._originales.items():
            setattr(main, clave, valor)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def escribir_config(self, datos):
        """Escribe un config crudo (sin normalizar) en la ruta redirigida."""
        with open(main.CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(datos, f)

    def escribir_csv(self, encabezado, filas):
        """Escribe un CSV crudo con el encabezado y las filas dadas."""
        with open(main.OFERTAS_PATH, "w", encoding="utf-8", newline="") as f:
            f.write(";".join(encabezado) + "\r\n")
            for fila in filas:
                linea = fila if isinstance(fila, str) else ";".join(fila)
                f.write(linea + "\r\n")

    def migraciones(self):
        """Lista de carpetas de migracion guardadas en backups."""
        carpeta = os.path.join(self.tmp, "backups")
        if not os.path.isdir(carpeta):
            return []
        return sorted(n for n in os.listdir(carpeta) if n.startswith("migracion-v"))


class PruebaVersionConfig(BaseMigracion):
    """Version del formato de config y sus migraciones."""

    def test_config_viejo_se_migra_y_respalda(self):
        """Un config v1 conserva sus valores, gana los nuevos y deja respaldo."""
        self.escribir_config(
            {"config_version": 1, "zonas": ["heredia"], "max_detalles_findjob24h": 5}
        )
        cfg = main.cargar_config()
        self.assertEqual(cfg["config_version"], main.VERSION_CONFIG)
        self.assertEqual(cfg["zonas"], ["heredia"])
        self.assertNotIn("max_detalles_findjob24h", cfg)
        self.assertIn("palabras_fuertes", cfg)
        with open(main.CONFIG_PATH, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["config_version"], main.VERSION_CONFIG)
        migraciones = self.migraciones()
        self.assertEqual(len(migraciones), 1)
        respaldo = os.path.join(self.tmp, "backups", migraciones[0], "config.json")
        self.assertTrue(os.path.exists(respaldo))
        # Una segunda carga no vuelve a migrar ni a respaldar.
        main.cargar_config()
        self.assertEqual(len(self.migraciones()), 1)

    def test_config_futuro_no_se_toca(self):
        """Un config de una version mas nueva se rechaza sin sobrescribirlo."""
        original = {"config_version": 99, "zonas": ["alajuela"]}
        self.escribir_config(original)
        with self.assertRaises(main.DatosDeVersionFutura):
            main.cargar_config()
        with open(main.CONFIG_PATH, encoding="utf-8") as f:
            self.assertEqual(json.load(f), original)
        with self.assertRaises(main.DatosDeVersionFutura):
            main.guardar_config(original)

    def test_config_v4_a_v5_conserva_el_perfil(self):
        """La migracion v5 conserva lo elegido y completa `busqueda`/`sinonimos`."""
        self.escribir_config(
            {
                "config_version": 4,
                "compatibilidad_minima": 80,
                "zonas": ["heredia"],
                "consultas_por_corrida": 4,
                "busqueda": {"presupuesto": {"LinkedIn": 33}},
                "sinonimos": {"soporte": ["help desk", ""]},
            }
        )
        cfg = main.cargar_config()
        self.assertEqual(cfg["config_version"], 5)
        self.assertEqual(cfg["compatibilidad_minima"], 80)
        self.assertEqual(cfg["zonas"], ["heredia"])
        self.assertEqual(cfg["consultas_por_corrida"], 4)
        self.assertEqual(cfg["busqueda"]["presupuesto"]["LinkedIn"], 33)
        self.assertEqual(cfg["busqueda"]["presupuesto"]["Tecoloco"], 80)
        self.assertEqual(cfg["busqueda"]["peticiones_por_segundo"], 1.0)
        self.assertEqual(cfg["sinonimos"], {"soporte": ["help desk"]})

    def test_version_invalida_es_v1(self):
        """Una version ausente o no numerica se trata como la inicial."""
        self.assertEqual(main._version_config({}), 1)
        self.assertEqual(main._version_config({"config_version": "x"}), 1)
        self.assertEqual(main._version_config({"config_version": 3}), 3)


class PruebaMigracionCsv(BaseMigracion):
    """Columnas del CSV de ofertas entre versiones."""

    def test_csv_sin_columna_se_completa(self):
        """Una columna faltante se agrega vacia, se respalda y no se pierde nada."""
        encabezado = ["fecha", "fuente", "titulo", "ubicacion", "empresa", "url"]
        self.escribir_csv(encabezado, ["2026-01-01;LinkedIn;Soporte TI;Alajuela;ACME;https://x/1"])
        filas = main.cargar_ofertas()
        self.assertEqual(len(filas), 1)
        self.assertEqual(filas[0]["estado_envio"], "")
        self.assertEqual(filas[0]["titulo"], "Soporte TI")
        with open(main.OFERTAS_PATH, encoding="utf-8-sig") as f:
            self.assertIn("estado_envio", f.readline())
        self.assertTrue(
            any(n.startswith("ofertas-") for n in os.listdir(os.path.join(self.tmp, "backups")))
        )

    def test_csv_con_columna_futura_no_se_toca(self):
        """Si sobran columnas (version futura), se lee pero no se reescribe."""
        encabezado = list(main.COLUMNAS) + ["columna_futura"]
        self.escribir_csv(
            encabezado,
            ["2026-01-01;LinkedIn;Soporte TI;Alajuela;ACME;https://x/1;;dato"],
        )
        with open(main.OFERTAS_PATH, "rb") as f:
            antes = f.read()
        filas = main.cargar_ofertas()
        self.assertEqual(filas[0]["columna_futura"], "dato")
        with open(main.OFERTAS_PATH, "rb") as f:
            self.assertEqual(f.read(), antes)


if __name__ == "__main__":
    unittest.main()
