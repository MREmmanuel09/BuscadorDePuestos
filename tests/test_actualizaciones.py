"""Pruebas del sistema de actualizaciones (sin red: urlopen simulado)."""

import io
import json
import os
import sys
import tarfile
import tempfile
import unittest
from unittest import mock

RUTA_BUSCADOR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "buscador"
)
if RUTA_BUSCADOR not in sys.path:
    sys.path.insert(0, RUTA_BUSCADOR)

import actualizaciones as act  # noqa: E402

ASSETS_ACTUALES = [
    {"name": "BuscadorDePuestos-Setup-3.0.0.exe", "browser_download_url": "https://x/setup-2.exe"},
    {"name": "BuscadorDePuestos-Linux.tar.gz", "browser_download_url": "https://x/linux.tar.gz"},
    {"name": "BuscadorDePuestos-macOS.zip", "browser_download_url": "https://x/macos.zip"},
    {"name": "BuscadorDePuestos-Setup-3.0.0.exe.sha256", "browser_download_url": "https://x/setup-2.exe.sha256"},
]

ASSETS = [
    {"name": "BuscadorDePuestos.exe", "browser_download_url": "https://x/portable.exe"},
    {"name": "BuscadorDePuestos-Setup-0.4.0.exe", "browser_download_url": "https://x/setup.exe", "digest": "sha256:abc"},
    {"name": "BuscadorDePuestos-0.4.0.AppImage", "browser_download_url": "https://x/app.AppImage"},
]


class PruebaVersiones(unittest.TestCase):
    """Comparacion de versiones y eleccion de paquete."""

    def test_partir_version(self):
        """Acepta prefijo v y sufijos de texto; vacio si no hay numeros."""
        self.assertEqual(act.partir_version("v0.3.1"), (0, 3, 1))
        self.assertEqual(act.partir_version("1.2.3-beta"), (1, 2, 3))
        self.assertEqual(act.partir_version("sin numeros"), ())

    def test_hay_actualizacion(self):
        """Compara numericamente, no como texto, y trata 0.3 como 0.3.0."""
        self.assertTrue(act.hay_actualizacion("0.3.0", "v0.3.1"))
        self.assertTrue(act.hay_actualizacion("0.9.0", "0.10.0"))
        self.assertFalse(act.hay_actualizacion("0.3.1", "v0.3.1"))
        self.assertFalse(act.hay_actualizacion("0.4.0", "0.3.9"))
        self.assertFalse(act.hay_actualizacion("0.3", "0.3.0"))
        self.assertFalse(act.hay_actualizacion("x", "0.4.0"))

    def test_version_actual(self):
        """La version nueva se compara bien y se ofrece a quien tiene 2.0.0."""
        self.assertEqual(act.partir_version("v3.0.0"), (3, 0, 0))
        self.assertTrue(act.hay_actualizacion("2.0.0", "v3.0.0"))
        self.assertFalse(act.hay_actualizacion("3.0.0", "v3.0.0"))
        self.assertFalse(act.hay_actualizacion("3.0.0", "v2.0.0"))

    def test_assets_de_la_release(self):
        """Cada sistema encuentra su paquete entre los artefactos reales."""
        self.assertEqual(
            act.elegir_asset(ASSETS_ACTUALES, "win32")["name"],
            "BuscadorDePuestos-Setup-3.0.0.exe",
        )
        self.assertEqual(
            act.elegir_asset(ASSETS_ACTUALES, "linux")["name"],
            "BuscadorDePuestos-Linux.tar.gz",
        )
        self.assertEqual(
            act.elegir_asset(ASSETS_ACTUALES, "darwin")["name"],
            "BuscadorDePuestos-macOS.zip",
        )

    def test_elegir_asset_windows_prefiere_instalador(self):
        """En Windows el .exe de Setup gana sobre el portable."""
        elegido = act.elegir_asset(ASSETS, "win32")
        self.assertIn("Setup", elegido["name"])

    def test_elegir_asset_linux(self):
        """En Linux se elige el paquete con sufijo de Linux."""
        self.assertTrue(act.elegir_asset(ASSETS, "linux")["name"].endswith(".AppImage"))

    def test_elegir_asset_sin_paquete(self):
        """Sin archivo para la plataforma devuelve None."""
        self.assertIsNone(act.elegir_asset(ASSETS, "darwin"))
        self.assertIsNone(act.elegir_asset([], "win32"))

    def test_hash_del_asset(self):
        """Solo acepta digests sha256; otros formatos se ignoran."""
        self.assertEqual(act.hash_del_asset({"digest": "sha256:abc"}), "abc")
        self.assertIsNone(act.hash_del_asset({"digest": "md5:abc"}))
        self.assertIsNone(act.hash_del_asset({}))

    def test_hash_publicado_desde_archivo(self):
        """Sin digest de la API se usa el asset '<nombre>.sha256'."""
        asset = {"name": "app.exe"}
        assets = [
            {"name": "app.exe.sha256", "browser_download_url": "https://x/app.exe.sha256"}
        ]
        contexto = mock.MagicMock()
        contexto.__enter__.return_value = io.BytesIO(b"abc123  app.exe\n")
        with mock.patch("urllib.request.urlopen", return_value=contexto):
            self.assertEqual(act.hash_publicado(asset, assets), "abc123")

    def test_hash_publicado_digest(self):
        """Si la API trae digest, no hace falta descargar nada."""
        self.assertEqual(act.hash_publicado({"digest": "sha256:ff"}), "ff")

    def test_hash_publicado_sin_fuente(self):
        """Sin digest ni archivo .sha256 no hay verificación posible."""
        self.assertIsNone(act.hash_publicado({"name": "app.exe"}, []))


class PruebaConsultaYDescarga(unittest.TestCase):
    """Consulta de la release y descarga verificada."""

    @staticmethod
    def _respuesta(cuerpo):
        """Contexto de urlopen que devuelve 'cuerpo' como bytes."""
        contexto = mock.MagicMock()
        contexto.__enter__.return_value = io.BytesIO(cuerpo)
        return contexto

    def test_consultar_ultima(self):
        """Lee tag, notas y assets de la API."""
        datos = {"tag_name": "v0.4.0", "body": "notas", "assets": ASSETS}
        with mock.patch(
            "urllib.request.urlopen", return_value=self._respuesta(json.dumps(datos).encode())
        ):
            resultado = act.consultar_ultima()
        self.assertEqual(resultado["version"], "v0.4.0")
        self.assertEqual(resultado["notas"], "notas")
        self.assertEqual(len(resultado["assets"]), 3)

    def test_consultar_ultima_error(self):
        """Un fallo de red o una respuesta invalida se convierten en RuntimeError."""
        with mock.patch("urllib.request.urlopen", side_effect=OSError("sin red")):
            with self.assertRaises(RuntimeError):
                act.consultar_ultima()
        with mock.patch(
            "urllib.request.urlopen", return_value=self._respuesta(b"{}")
        ):
            with self.assertRaises(RuntimeError):
                act.consultar_ultima()

    def test_consultar_ultima_sin_releases(self):
        """Un 404 (no hay releases) se explica sin mostrar HTTPError."""
        import urllib.error

        error = urllib.error.HTTPError("https://api", 404, "Not Found", None, None)
        with mock.patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(RuntimeError) as contexto:
                act.consultar_ultima()
        self.assertIn("ninguna version publicada", str(contexto.exception))

    def test_sha256_de(self):
        """El hash coincide con el valor conocido de 'abc'."""
        with tempfile.NamedTemporaryFile(delete=False) as f:
            f.write(b"abc")
            ruta = f.name
        try:
            self.assertEqual(
                act.sha256_de(ruta),
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            )
        finally:
            os.remove(ruta)

    def test_descargar_verifica_hash(self):
        """Se guarda el archivo y un hash incorrecto lo descarta."""
        with tempfile.TemporaryDirectory() as carpeta:
            destino = os.path.join(carpeta, "update.exe")
            with mock.patch(
                "urllib.request.urlopen",
                side_effect=lambda *a, **k: self._respuesta(b"contenido"),
            ):
                ruta = act.descargar("https://x/update.exe", destino)
                self.assertEqual(open(ruta, "rb").read(), b"contenido")
                correcto = act.sha256_de(destino)
                self.assertEqual(
                    act.descargar("https://x/update.exe", destino, sha256=correcto), destino
                )
                with self.assertRaises(RuntimeError):
                    act.descargar("https://x/update.exe", destino, sha256="00")
                self.assertFalse(os.path.exists(destino))

    def test_descargar_error_deja_sin_parcial(self):
        """Una descarga fallida no deja el archivo '.parcial'."""
        with tempfile.TemporaryDirectory() as carpeta:
            destino = os.path.join(carpeta, "update.exe")
            with mock.patch("urllib.request.urlopen", side_effect=OSError("corte")):
                with self.assertRaises(RuntimeError):
                    act.descargar("https://x/update.exe", destino)
            self.assertFalse(os.path.exists(destino + ".parcial"))

    def test_aplicar_lanza_instalador(self):
        """En Windows se ejecuta el .exe descargado."""
        with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as f:
            ruta = f.name
        try:
            with mock.patch("subprocess.Popen") as popen:
                self.assertTrue(act.aplicar(ruta, "win32"))
            popen.assert_called_once_with([ruta])
        finally:
            os.remove(ruta)

    def test_aplicar_archivo_inexistente(self):
        """Sin archivo no se intenta ejecutar nada."""
        with self.assertRaises(RuntimeError):
            act.aplicar("/tmp/no_existe_actualizacion.exe", "win32")


@unittest.skipUnless(sys.platform.startswith("linux"), "instalacion Linux")
class PruebaInstalacionLinux(unittest.TestCase):
    """Reemplazo del binario, retiro de la fuente y rollback."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="instalacion_test_")
        self.base = os.path.join(self.tmp, "opt", "BuscadorDePuestos")
        self.fuente = os.path.join(self.base, "buscador")
        os.makedirs(self.fuente)
        with open(os.path.join(self.fuente, "app.py"), "w", encoding="utf-8") as f:
            f.write("# fuente vieja\n")
        with open(os.path.join(self.base, act.instalacion.MARCADOR), "w", encoding="utf-8") as f:
            f.write("{}")
        self.lanzador = os.path.join(self.tmp, "bin", "buscador-de-puestos")
        os.makedirs(os.path.dirname(self.lanzador))
        with open(self.lanzador, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n# lanzador viejo\nexec python3 app.py\n")
        self.respaldo = os.path.join(self.tmp, "datos", "backups")

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def _paquete(self, guion='#!/bin/sh\necho "Buscador de Puestos 2.0.0"\nexit 0\n'):
        """Crea un tar.gz con la estructura real del CI."""
        carpeta = os.path.join(self.tmp, "paquete", "BuscadorDePuestos-Linux")
        os.makedirs(carpeta, exist_ok=True)
        ruta = os.path.join(carpeta, "BuscadorDePuestos")
        with open(ruta, "w", encoding="utf-8") as f:
            f.write(guion)
        os.chmod(ruta, 0o755)
        paquete = os.path.join(self.tmp, "paquete", "BuscadorDePuestos-Linux.tar.gz")
        with tarfile.open(paquete, "w:gz") as archivo:
            archivo.add(carpeta, arcname="BuscadorDePuestos-Linux")
        return paquete

    def _aplicar(self, paquete, **kwargs):
        opciones = {
            "version": "v2.0.0",
            "base": self.base,
            "lanzador": self.lanzador,
            "respaldo_dir": self.respaldo,
            "relanzar": False,
        }
        opciones.update(kwargs)
        return act.aplicar_linux(paquete, **opciones)

    def test_instala_binario_y_retira_fuente(self):
        """Queda el binario nuevo, el lanzador lo usa y la fuente se elimina."""
        os.makedirs(os.path.join(self.respaldo, "actualizacion-v1.0.0-vieja"))
        destino = self._aplicar(self._paquete())
        self.assertTrue(os.path.isfile(destino))
        self.assertTrue(os.access(destino, os.X_OK))
        self.assertFalse(os.path.isdir(self.fuente))
        with open(self.lanzador, encoding="utf-8") as f:
            contenido = f.read()
        self.assertIn('exec "$BIN"', contenido)
        self.assertTrue(os.path.isfile(os.path.join(self.base, act.instalacion.MARCADOR)))
        generaciones = [
            n for n in os.listdir(self.respaldo) if n.startswith("actualizacion-")
        ]
        self.assertEqual(len(generaciones), 1)
        respaldo = os.path.join(self.respaldo, generaciones[0])
        self.assertTrue(os.path.isdir(os.path.join(respaldo, "buscador-fuente")))
        self.assertFalse(os.path.isfile(os.path.join(respaldo, act.instalacion.NOMBRE_BINARIO)))
        self.assertTrue(os.path.isfile(os.path.join(respaldo, "buscador-de-puestos")))

    def test_binario_que_no_arranca_no_toca_nada(self):
        """La primera prueba de humo falla antes de respaldar o reemplazar."""
        paquete = self._paquete("#!/bin/sh\nexit 1\n")
        with self.assertRaises(RuntimeError):
            self._aplicar(paquete)
        self.assertTrue(os.path.isdir(self.fuente))
        self.assertFalse(os.path.isfile(os.path.join(self.base, act.instalacion.NOMBRE_BINARIO)))
        with open(self.lanzador, encoding="utf-8") as f:
            self.assertIn("lanzador viejo", f.read())

    def test_rollback_si_falla_la_prueba_instalada(self):
        """Si el binario instalado no arranca se restauran lanzador y fuente."""
        with mock.patch.object(
            act, "_probar_binario", side_effect=[(True, "ok"), (False, "roto")]
        ):
            with self.assertRaises(RuntimeError):
                self._aplicar(self._paquete())
        self.assertTrue(os.path.isdir(self.fuente))
        self.assertFalse(os.path.isfile(os.path.join(self.base, act.instalacion.NOMBRE_BINARIO)))
        with open(self.lanzador, encoding="utf-8") as f:
            self.assertIn("lanzador viejo", f.read())

    def test_rechaza_rutas_inseguras(self):
        """Un miembro '../fuera' del tar se rechaza antes de extraer."""
        paquete = os.path.join(self.tmp, "malo.tar.gz")
        with tarfile.open(paquete, "w:gz") as archivo:
            datos = b"x"
            info = tarfile.TarInfo("../fuera.txt")
            info.size = len(datos)
            archivo.addfile(info, io.BytesIO(datos))
        with self.assertRaises(RuntimeError):
            self._aplicar(paquete)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "fuera.txt")))

    def test_relanza_el_binario_nuevo(self):
        """Tras instalar, arranca la version nueva en segundo plano."""
        with mock.patch.object(
            act, "_probar_binario", return_value=(True, "ok")
        ), mock.patch.object(act.subprocess, "Popen") as popen:
            destino = self._aplicar(self._paquete(), relanzar=True)
        popen.assert_called_once_with([destino], start_new_session=True)

    def test_rechaza_instalacion_sin_marcador(self):
        """Una copia de desarrollo no se actualiza ni se borra."""
        os.remove(os.path.join(self.base, act.instalacion.MARCADOR))
        with self.assertRaises(RuntimeError):
            self._aplicar(self._paquete())
        self.assertTrue(os.path.isdir(self.fuente))

    def test_descargar_conserva_la_extension(self):
        """El temporal lleva el sufijo del asset (Windows .exe, Linux .tar.gz)."""
        contexto = mock.MagicMock()
        contexto.__enter__.return_value = io.BytesIO(b"datos")
        with mock.patch("urllib.request.urlopen", return_value=contexto):
            ruta = act.descargar("https://x/linux.tar.gz", sufijo=".tar.gz")
        try:
            self.assertTrue(ruta.endswith(".tar.gz"))
        finally:
            os.remove(ruta)

    def test_aplicar_linux_por_plataforma(self):
        """aplicar() en Linux delega en aplicar_linux, no en xdg-open."""
        paquete = self._paquete()
        with mock.patch.object(
            act,
            "aplicar_linux",
            return_value=os.path.join(self.base, act.instalacion.NOMBRE_BINARIO),
        ) as instalar:
            self.assertTrue(act.aplicar(paquete, "linux", version="v2.0.0"))
        instalar.assert_called_once_with(paquete, version="v2.0.0")


if __name__ == "__main__":
    unittest.main()
