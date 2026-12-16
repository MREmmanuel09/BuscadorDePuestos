"""Pruebas del instalador de un solo uso (`empaquetado/instalar.py`).

Todo se hace en temporales: escaneo de copias viejas por firma, fusión de datos
con respaldo, retirada recuperable y marca de instalación.
"""

import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if os.path.join(RAIZ, "empaquetado") not in sys.path:
    sys.path.insert(0, os.path.join(RAIZ, "empaquetado"))

import instalar  # noqa: E402
import checksums  # noqa: E402


def crear_proyecto(base, lanzador=True, ofertas=None, config=None):
    """Crea una copia falsa del buscador en 'base'."""
    base = Path(base)
    (base / "buscador").mkdir(parents=True, exist_ok=True)
    (base / "buscador" / "main.py").write_text("# main\n", encoding="utf-8")
    if lanzador:
        (base / "Abrir Ofertas.cmd").write_text("@echo off\n", encoding="utf-8")
    if ofertas is not None:
        datos = base / "buscador" / "data"
        datos.mkdir(parents=True, exist_ok=True)
        (datos / "ofertas.csv").write_text(ofertas, encoding="utf-8")
    if config is not None:
        (base / "buscador" / "config.json").write_text(
            json.dumps(config), encoding="utf-8"
        )
    return base


def crear_zip(ruta, con_firma=True):
    """Crea un ZIP de prueba con (o sin) la firma del buscador."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ruta, "w") as paquete:
        paquete.writestr("BucadorDePuestos/buscador/main.py", "# main\n")
        if con_firma:
            paquete.writestr("BucadorDePuestos/Abrir Ofertas.cmd", "@echo off\n")
    return ruta


class PruebaFirmas(unittest.TestCase):
    """Detección de copias del buscador por su firma."""

    def test_carpeta_con_firma(self):
        """Con main.py y lanzador se reconoce como copia."""
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(instalar.firma_carpeta(crear_proyecto(tmp)))

    def test_carpeta_sin_lanzador(self):
        """Un proyecto con main.py pero sin lanzador ni datos no se toca."""
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(instalar.firma_carpeta(crear_proyecto(tmp, lanzador=False)))

    def test_carpeta_ajena(self):
        """Una carpeta cualquiera no se confunde con el buscador."""
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(instalar.firma_carpeta(tmp))

    def test_zip_con_y_sin_firma(self):
        """Solo los ZIP con el proyecto y su lanzador son candidatos."""
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(instalar.firma_zip(crear_zip(Path(tmp) / "bueno.zip")))
            self.assertFalse(
                instalar.firma_zip(crear_zip(Path(tmp) / "sin.zip", con_firma=False))
            )
            (Path(tmp) / "roto.zip").write_text("no es zip", encoding="utf-8")
            self.assertFalse(instalar.firma_zip(Path(tmp) / "roto.zip"))


class PruebaEscaneo(unittest.TestCase):
    """Búsqueda de copias viejas en las carpetas del usuario."""

    def setUp(self):
        """Crea un hogar falso con copias, ruido y una copia a excluir."""
        self.tmp = tempfile.TemporaryDirectory()
        self.casa = Path(self.tmp.name)
        for nombre in ("Escritorio", "Descargas", "Documentos"):
            (self.casa / nombre).mkdir()
        self.vieja = crear_proyecto(self.casa / "Escritorio" / "Bucador viejo")
        crear_proyecto(self.casa / "Descargas" / "otro", lanzador=False)
        (self.casa / "Documentos" / "fotos").mkdir()
        (self.casa / "Documentos" / "fotos" / "a.txt").write_text("x")
        self.zip = crear_zip(self.casa / "Descargas" / "paquete.zip")
        self.excluida = crear_proyecto(self.casa / "Escritorio" / "paquete actual")

    def tearDown(self):
        """Borra el hogar falso."""
        self.tmp.cleanup()

    def test_detecta_carpetas_y_zip(self):
        """Encuentra las copias con firma y respeta las exclusiones."""
        raices = [self.casa]
        encontradas = instalar.listar_copias_viejas(raices, excluir=[self.excluida])
        self.assertIn(self.vieja, encontradas)
        self.assertIn(self.zip, encontradas)
        self.assertNotIn(self.excluida, encontradas)
        self.assertEqual(len(encontradas), 2)

    def test_profundidad_maxima(self):
        """Una copia enterrada demasiado profundo no se toca."""
        profunda = self.casa / "Escritorio" / "a" / "b" / "c" / "d" / "e"
        crear_proyecto(profunda)
        encontradas = instalar.listar_copias_viejas([self.casa], excluir=[self.excluida])
        self.assertNotIn(profunda, encontradas)


class PruebaFusionDatos(unittest.TestCase):
    """Fusión de datos conservando lo más nuevo y respaldando lo anterior."""

    def test_gana_el_mas_nuevo_y_respalda(self):
        """El archivo más reciente reemplaza al viejo; el destino se respalda."""
        with tempfile.TemporaryDirectory() as tmp:
            destino = Path(tmp) / "destino"
            destino.mkdir()
            (destino / "ofertas.csv").write_text("viejo", encoding="utf-8")
            origen = crear_proyecto(
                Path(tmp) / "origen", ofertas="nuevo", config={"zonas": ["heredia"]}
            )
            os.utime(destino / "ofertas.csv", (1000, 1000))

            copiados, respaldo = instalar.fusionar_datos(destino, [origen])

            self.assertEqual((destino / "ofertas.csv").read_text(), "nuevo")
            self.assertEqual(
                json.loads((destino / "config.json").read_text())["zonas"], ["heredia"]
            )
            self.assertGreater(copiados, 0)
            self.assertTrue((respaldo / "ofertas.csv").exists())
            self.assertEqual((respaldo / "ofertas.csv").read_text(), "viejo")

    def test_no_recopia_backups(self):
        """Los backups del origen no se copian en cadena."""
        with tempfile.TemporaryDirectory() as tmp:
            destino = Path(tmp) / "destino"
            origen = crear_proyecto(Path(tmp) / "origen", ofertas="dato")
            backups = origen / "buscador" / "data" / "backups"
            backups.mkdir()
            (backups / "ofertas-vieja.csv").write_text("backup", encoding="utf-8")
            instalar.fusionar_datos(destino, [origen])
            self.assertFalse((destino / "backups" / "ofertas-vieja.csv").exists())

    def test_fusiona_desde_zip_extraido(self):
        """Un ZIP con datos anidados también aporta sus datos."""
        with tempfile.TemporaryDirectory() as tmp:
            destino = Path(tmp) / "destino"
            origen = crear_proyecto(Path(tmp) / "origen", ofertas="desde zip")
            paquete = Path(tmp) / "viejo.zip"
            with zipfile.ZipFile(paquete, "w") as z:
                for ruta in origen.rglob("*"):
                    if ruta.is_file():
                        z.write(ruta, "BucadorDePuestos/" + str(ruta.relative_to(origen)))
            origenes, temporales = instalar._origenes_de_copias([paquete])
            try:
                instalar.fusionar_datos(destino, origenes)
            finally:
                for temporal in temporales:
                    instalar.shutil.rmtree(temporal, ignore_errors=True)
            self.assertEqual((destino / "ofertas.csv").read_text(), "desde zip")


class PruebaRetirarYPrograma(unittest.TestCase):
    """Retirada recuperable de copias e instalación del programa."""

    def test_retira_y_recupera(self):
        """Mueve carpeta y ZIP al respaldo sin perder nada."""
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = crear_proyecto(Path(tmp) / "vieja")
            archivo = crear_zip(Path(tmp) / "paquete.zip")
            respaldo = Path(tmp) / "respaldo"
            movidas = instalar.retirar_copias([carpeta, archivo], respaldo)
            self.assertFalse(carpeta.exists())
            self.assertFalse(archivo.exists())
            self.assertEqual(len(movidas), 2)
            self.assertTrue((respaldo / "vieja" / "buscador" / "main.py").exists())
            self.assertTrue((respaldo / "paquete.zip").exists())

    def test_instala_programa_y_respalda_anterior(self):
        """Copia el proyecto sin datos ni basura y respalda la instalación previa."""
        with tempfile.TemporaryDirectory() as tmp:
            origen = crear_proyecto(Path(tmp) / "origen", ofertas="x")
            (origen / "__pycache__").mkdir()
            (origen / "__pycache__" / "a.pyc").write_bytes(b"x")
            destino = Path(tmp) / "Programas" / "BuscadorDePuestos"
            destino.mkdir(parents=True)
            (destino / "viejo.txt").write_text("anterior", encoding="utf-8")
            instalar.instalar_programa(origen, destino)
            self.assertTrue((destino / "buscador" / "main.py").exists())
            self.assertFalse((destino / "buscador" / "data").exists())
            self.assertFalse((destino / "__pycache__").exists())
            respaldos = list(destino.parent.glob("BuscadorDePuestos-backup-*"))
            self.assertEqual(len(respaldos), 1)
            self.assertEqual((respaldos[0] / "viejo.txt").read_text(), "anterior")


class PruebaMarcasYUnSoloUso(unittest.TestCase):
    """Marca de instalación y desactivación de la opción de instalar."""

    def test_marca_y_ya_instalado(self):
        """La marca guarda versión, fecha y programa; ya_instalado la detecta."""
        with tempfile.TemporaryDirectory() as tmp:
            datos = Path(tmp) / "datos"
            self.assertFalse(instalar.ya_instalado(datos))
            instalar.escribir_marca(datos, Path(tmp) / "Programas", "9.9.9")
            self.assertTrue(instalar.ya_instalado(datos))
            marca = json.loads((datos / ".instalado.json").read_text())
            self.assertEqual(marca["version"], "9.9.9")

    def test_retira_opcion_de_instalacion(self):
        """Los scripts se renombran: la opción deja de existir."""
        with tempfile.TemporaryDirectory() as tmp:
            for nombre in ("INSTALAR.cmd", "instalar.py"):
                (Path(tmp) / nombre).write_text("x", encoding="utf-8")
            renombrados = instalar.retirar_opcion_instalacion(tmp)
            self.assertEqual(len(renombrados), 2)
            self.assertFalse((Path(tmp) / "INSTALAR.cmd").exists())
            self.assertFalse((Path(tmp) / "instalar.py").exists())
            self.assertTrue((Path(tmp) / "INSTALAR.cmd.hecho.txt").exists())

    def test_version_en(self):
        """Lee la versión del proyecto copiado."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "buscador").mkdir()
            (Path(tmp) / "buscador" / "version.py").write_text(
                '__version__ = "1.2.3"\n', encoding="utf-8"
            )
            self.assertEqual(instalar.version_en(tmp), "1.2.3")
            self.assertEqual(instalar.version_en(Path(tmp) / "nada"), "?")


class PruebaSimulacion(unittest.TestCase):
    """El modo --simular no modifica nada."""

    def test_simular_no_toca_nada(self):
        """Con --simular solo se lista lo que haría."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            paquete = tmp / "paquete"
            crear_proyecto(paquete / "proyecto")
            (paquete / "datos").mkdir()
            (paquete / "INSTALAR.cmd").write_text("x", encoding="utf-8")
            entorno = {
                "HOME": str(tmp / "home"),
                "XDG_DATA_HOME": str(tmp / "user_data"),
                "BUSCADOR_PROGRAMAS": str(tmp / "programas"),
                "USERPROFILE": str(tmp / "home"),
            }
            (tmp / "home").mkdir()
            salida = io.StringIO()
            with mock.patch.dict(os.environ, entorno), redirect_stdout(salida):
                codigo = instalar.main(["--simular", "--paquete", str(paquete)])
            self.assertEqual(codigo, 0)
            self.assertIn("Simulacion", salida.getvalue())
            self.assertTrue((paquete / "INSTALAR.cmd").exists())
            self.assertFalse((tmp / "user_data").exists())
            self.assertFalse((tmp / "programas").exists())


class PruebaChecksums(unittest.TestCase):
    """Generación de archivos .sha256 para los artefactos."""

    def test_genera_sha256(self):
        """Cada artefacto deja su hash y su nombre en un .sha256."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "app.exe").write_bytes(b"abc")
            generados = checksums.generar(tmp)
            self.assertEqual(len(generados), 1)
            hash_, nombre = generados[0].read_text(encoding="utf-8").split()
            self.assertEqual(
                hash_,
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            )
            self.assertEqual(nombre, "app.exe")

    def test_carpeta_inexistente(self):
        """Sin carpeta no genera nada y no falla."""
        self.assertEqual(checksums.generar("/tmp/no_existe_checksums_123"), [])


if __name__ == "__main__":
    unittest.main()
