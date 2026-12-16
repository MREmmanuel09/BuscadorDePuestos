"""Busqueda, descarga y aplicacion de actualizaciones desde GitHub Releases.

La app consulta la ultima release del repositorio, elige el paquete de su
sistema, lo descarga a un temporal verificando su hash y lo abre (en Windows
es el instalador .exe de Inno Setup). Los datos del usuario viven en su propia
carpeta y no los toca ni el instalador ni este modulo: las migraciones de
formato ya se encargan de actualizarlos con respaldo.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

import instalacion
from version import __version__

API_ULTIMA = (
    "https://api.github.com/repos/MREmmanuel09/BuscadorDePuestos/releases/latest"
)
AGENTE = f"BuscadorDePuestos/{__version__}"
TIEMPO_MAXIMO = 20

# Sufijos aceptados por sistema; el primero que exista gana.
SUFIJOS = {
    "win32": (".exe",),
    "darwin": (".pkg", ".dmg", ".zip"),
    "linux": (".appimage", ".tar.gz", ".zip"),
}


def partir_version(texto):
    """Convierte 'v0.3.1' en (0, 3, 1); tupla vacia si no hay numeros."""
    limpio = str(texto or "").strip().lstrip("vV")
    partes = []
    for trozo in limpio.split("."):
        numero = ""
        for caracter in trozo:
            if not caracter.isdigit():
                break
            numero += caracter
        if not numero:
            break
        partes.append(int(numero))
    return tuple(partes)


def hay_actualizacion(actual, ultima):
    """True si 'ultima' es una version mayor que 'actual' (semver simple)."""
    a, b = partir_version(actual), partir_version(ultima)
    if not a or not b:
        return False
    largo = max(len(a), len(b))
    a = a + (0,) * (largo - len(a))
    b = b + (0,) * (largo - len(b))
    return a < b


def hash_del_asset(asset):
    """Devuelve el sha256 del asset si GitHub lo publica ('sha256:...'), o None."""
    digest = str((asset or {}).get("digest") or "")
    return digest.split(":", 1)[1] if digest.lower().startswith("sha256:") else None


def hash_publicado(asset, assets=None, timeout=TIEMPO_MAXIMO):
    """Hash del asset: el 'digest' de la API o su archivo '<nombre>.sha256'.

    GitHub no siempre publica 'digest'; en ese caso se busca el asset
    '<nombre>.sha256' de la misma release y se lee su primera palabra.
    Devuelve None si no hay forma de verificar.
    """
    directo = hash_del_asset(asset)
    if directo:
        return directo
    nombre = str((asset or {}).get("name") or "") + ".sha256"
    for otro in assets or []:
        if otro.get("name") != nombre or not otro.get("browser_download_url"):
            continue
        peticion = urllib.request.Request(
            otro["browser_download_url"], headers={"User-Agent": AGENTE}
        )
        try:
            with urllib.request.urlopen(peticion, timeout=timeout) as respuesta:
                return respuesta.read(200).decode("ascii", "replace").split()[0]
        except Exception:
            return None
    return None


def consultar_ultima(url=API_ULTIMA, timeout=TIEMPO_MAXIMO):
    """Consulta la ultima release y devuelve {'version', 'notas', 'assets'}.

    Lanza RuntimeError con un mensaje claro si no hay red o la respuesta no
    es la esperada; la interfaz decide si muestra un aviso o lo ignora.
    """
    peticion = urllib.request.Request(
        url,
        headers={
            "User-Agent": AGENTE,
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(peticion, timeout=timeout) as respuesta:
            datos = json.load(respuesta)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise RuntimeError(
                "Todavia no hay ninguna version publicada en GitHub."
            ) from e
        raise RuntimeError(
            f"No se pudo consultar la ultima version: HTTP {e.code}"
        ) from e
    except Exception as e:
        raise RuntimeError(
            f"No se pudo consultar la ultima version: {type(e).__name__}"
        ) from e
    if not isinstance(datos, dict) or not datos.get("tag_name"):
        raise RuntimeError("La respuesta de actualizaciones no es valida.")
    assets = [
        asset
        for asset in datos.get("assets", [])
        if isinstance(asset, dict) and asset.get("browser_download_url")
    ]
    return {
        "version": str(datos["tag_name"]),
        "notas": str(datos.get("body") or ""),
        "assets": assets,
    }


def elegir_asset(assets, plataforma=None):
    """Elige el archivo para la plataforma; en Windows prefiere el instalador.

    Devuelve el asset ({'name', 'browser_download_url', 'digest'...}) o None.
    """
    plataforma = plataforma or sys.platform
    sufijos = SUFIJOS.get(plataforma, (".zip",))
    candidatos = [
        asset
        for asset in assets or []
        if str(asset.get("name", "")).lower().endswith(sufijos)
    ]
    if plataforma == "win32":
        candidatos.sort(
            key=lambda asset: 0
            if any(p in asset["name"].lower() for p in ("setup", "instalador"))
            else 1
        )
    return candidatos[0] if candidatos else None


def sha256_de(ruta):
    """Calcula el sha256 de un archivo (para verificar la descarga)."""
    digest = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(65536), b""):
            digest.update(bloque)
    return digest.hexdigest()


def sufijo_asset(nombre):
    """Extension descargable de un asset (incluye compuestos como .tar.gz)."""
    texto = str(nombre or "").lower()
    for sufijo in (
        ".tar.gz", ".appimage", ".exe", ".msi", ".zip", ".dmg", ".pkg", ".gz"
    ):
        if texto.endswith(sufijo):
            return sufijo
    return os.path.splitext(texto)[1]


def descargar(url, destino=None, sha256=None, timeout=TIEMPO_MAXIMO, sufijo=""):
    """Descarga 'url' a 'destino' (temporal por defecto) y verifica su hash.

    Escribe a un archivo '.parcial' y lo renombra al terminar: una descarga
    cortada nunca deja un archivo a medio escribir. El nombre temporal
    conserva la extension del asset: Windows necesita el '.exe' para
    ejecutarlo y Linux reconoce el '.tar.gz'. Devuelve la ruta final.
    """
    destino = destino or os.path.join(
        tempfile.gettempdir(), "BuscadorDePuestos-actualizacion" + (sufijo or "")
    )
    parcial = destino + ".parcial"
    peticion = urllib.request.Request(url, headers={"User-Agent": AGENTE})
    try:
        with urllib.request.urlopen(peticion, timeout=timeout) as respuesta, open(
            parcial, "wb"
        ) as salida:
            shutil.copyfileobj(respuesta, salida)
        os.replace(parcial, destino)
    except Exception as e:
        if os.path.exists(parcial):
            try:
                os.remove(parcial)
            except OSError:
                pass
        raise RuntimeError(
            f"No se pudo descargar la actualizacion: {type(e).__name__}"
        ) from e
    if sha256 and sha256_de(destino).lower() != str(sha256).lower():
        os.remove(destino)
        raise RuntimeError(
            "El archivo descargado no coincide con su hash; se descarto."
        )
    return destino


def aplicar(ruta, plataforma=None, version=""):
    """Instala la actualizacion descargada segun la plataforma.

    - Windows: lanza el instalador de Inno Setup, que actualiza en su sitio.
    - Linux: reemplaza el binario, actualiza el lanzador y retira la fuente.
    - macOS: abre el paquete descargado (sin instalacion automatica todavia).

    Devuelve True si se lanzo el proceso o la instalacion termino bien.
    """
    plataforma = plataforma or sys.platform
    ruta = str(ruta or "")
    if not os.path.isfile(ruta):
        raise RuntimeError("No existe el archivo de actualizacion.")
    if plataforma == "win32":
        subprocess.Popen([ruta])
        return True
    if plataforma == "darwin":
        subprocess.Popen(["open", ruta])
        return True
    aplicar_linux(ruta, version=version)
    return True


def _validar_miembro(nombre):
    """Rechaza rutas absolutas o con '..' dentro de un paquete."""
    texto = str(nombre).replace("\\", "/")
    if os.path.isabs(texto) or ".." in Path(texto).parts:
        raise RuntimeError(f"El paquete trae una ruta insegura: {nombre}")


def _extraer(ruta, destino):
    """Extrae un tar.gz/zip validando cada miembro."""
    if zipfile.is_zipfile(ruta):
        with zipfile.ZipFile(ruta) as archivo:
            for nombre in archivo.namelist():
                _validar_miembro(nombre)
            archivo.extractall(destino)
        return
    with tarfile.open(ruta, "r:*") as archivo:
        for miembro in archivo.getmembers():
            _validar_miembro(miembro.name)
            if miembro.issym() or miembro.islnk():
                raise RuntimeError(
                    "El paquete trae enlaces; se rechaza por seguridad."
                )
        if hasattr(tarfile, "data_filter"):
            archivo.extractall(destino, filter="data")
        else:
            archivo.extractall(destino)


def _buscar_binario(carpeta):
    """Localiza el ejecutable de la app dentro del paquete extraido."""
    candidatos = []
    for raiz, _, archivos in os.walk(carpeta):
        for nombre in archivos:
            if not nombre.startswith(instalacion.NOMBRE_BINARIO):
                continue
            ruta = os.path.join(raiz, nombre)
            if os.path.isfile(ruta) and not os.path.islink(ruta):
                candidatos.append(ruta)
    candidatos.sort(
        key=lambda ruta: (
            os.path.basename(ruta) != instalacion.NOMBRE_BINARIO,
            len(ruta),
        )
    )
    return candidatos[0] if candidatos else ""


def _probar_binario(ruta, timeout=20):
    """Ejecuta '--version' y devuelve (ok, salida recortada)."""
    try:
        resultado = subprocess.run(
            [ruta, "--version"], capture_output=True, text=True, timeout=timeout
        )
    except (OSError, subprocess.SubprocessError) as error:
        return False, f"{type(error).__name__}: {error}"
    salida = ((resultado.stdout or "") + (resultado.stderr or "")).strip()
    return resultado.returncode == 0, salida[:300]


def _respaldo_por_defecto():
    """Carpeta de respaldos de los datos del usuario."""
    import rutas

    return os.path.join(rutas.directorio_datos(), "backups")


def _respaldar(base, lanzador, respaldo_dir, version):
    """Copia binario, lanzador y fuente antes de tocar la instalacion.

    Conserva una sola generacion: el respaldo anterior se descarta cuando el
    nuevo queda completo.
    """
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    etiqueta = str(version or "").strip().lstrip("vV") or "desconocida"
    destino = os.path.join(respaldo_dir, f"actualizacion-v{etiqueta}-{marca}")
    os.makedirs(destino, exist_ok=True)
    binario = instalacion.binario(base)
    if os.path.isfile(binario):
        shutil.copy2(binario, os.path.join(destino, instalacion.NOMBRE_BINARIO))
    if lanzador and os.path.isfile(lanzador):
        shutil.copy2(lanzador, os.path.join(destino, os.path.basename(lanzador)))
    fuente = instalacion.paquete_fuente(base)
    if os.path.isdir(fuente):
        shutil.copytree(
            fuente,
            os.path.join(destino, "buscador-fuente"),
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    for nombre in sorted(os.listdir(respaldo_dir)):
        ruta = os.path.join(respaldo_dir, nombre)
        if nombre.startswith("actualizacion-") and ruta != destino:
            shutil.rmtree(ruta, ignore_errors=True)
    return destino


def _restaurar(base, lanzador, respaldo):
    """Devuelve la instalacion al estado respaldado."""
    destino = instalacion.binario(base)
    origen = os.path.join(respaldo, instalacion.NOMBRE_BINARIO)
    if os.path.isfile(origen):
        temporal = destino + ".restaurar"
        shutil.copy2(origen, temporal)
        os.chmod(temporal, 0o755)
        os.replace(temporal, destino)
    elif os.path.isfile(destino):
        os.remove(destino)
    origen_lanzador = (
        os.path.join(respaldo, os.path.basename(lanzador)) if lanzador else ""
    )
    if origen_lanzador and os.path.isfile(origen_lanzador):
        shutil.copy2(origen_lanzador, lanzador)
    fuente = os.path.join(respaldo, "buscador-fuente")
    actual = instalacion.paquete_fuente(base)
    if os.path.isdir(fuente) and not os.path.isdir(actual):
        shutil.copytree(fuente, actual)


def _instalar_lanzador(lanzador, base):
    """Escribe el lanzador y el marcador de instalacion de forma atomica."""
    os.makedirs(os.path.dirname(lanzador) or ".", exist_ok=True)
    temporal = lanzador + ".nuevo"
    with open(temporal, "w", encoding="utf-8", newline="\n") as archivo:
        archivo.write(instalacion.contenido_lanzador(base))
    os.chmod(temporal, 0o755)
    os.replace(temporal, lanzador)
    marcador = os.path.join(base, instalacion.MARCADOR)
    temporal = marcador + ".nuevo"
    with open(temporal, "w", encoding="utf-8") as archivo:
        json.dump(
            {"lanzador": lanzador, "version": __version__},
            archivo,
            ensure_ascii=False,
            indent=2,
        )
    os.replace(temporal, marcador)


def aplicar_linux(
    ruta,
    version="",
    base=None,
    lanzador=None,
    respaldo_dir=None,
    relanzar=True,
):
    """Instala un paquete Linux sobre la instalacion actual, con rollback.

    El paquete ya viene verificado por hash. Se extrae, se prueba el ejecutable,
    se respalda la generacion anterior, se reemplaza el binario de forma
    atomica, se actualiza el lanzador y se retira la fuente vieja. Si el
    binario instalado no arranca, se restaura todo y se lanza RuntimeError.
    """
    base = base or instalacion.prefijo()
    lanzador = lanzador if lanzador is not None else instalacion.lanzador()
    if not instalacion.gestionada(base):
        raise RuntimeError(
            "No se reconoce la instalacion; abre el paquete manualmente."
        )
    respaldo_dir = respaldo_dir or _respaldo_por_defecto()
    os.makedirs(respaldo_dir, exist_ok=True)
    temporal = tempfile.mkdtemp(prefix="buscador_actualizacion_")
    try:
        if sufijo_asset(ruta) == ".appimage":
            nuevo = ruta
        else:
            _extraer(ruta, temporal)
            nuevo = _buscar_binario(temporal)
        if not nuevo:
            raise RuntimeError("El paquete no trae el ejecutable de la app.")
        os.chmod(nuevo, 0o755)
        ok, salida = _probar_binario(nuevo)
        if not ok:
            raise RuntimeError(f"El ejecutable nuevo no arranca: {salida}")
        respaldo = _respaldar(base, lanzador, respaldo_dir, version)
        destino = instalacion.binario(base)
        temporal_destino = destino + ".nuevo"
        shutil.copy2(nuevo, temporal_destino)
        os.chmod(temporal_destino, 0o755)
        os.replace(temporal_destino, destino)
        _instalar_lanzador(lanzador, base)
        ok, salida = _probar_binario(destino)
        if not ok:
            _restaurar(base, lanzador, respaldo)
            raise RuntimeError(f"El ejecutable instalado no arranca: {salida}")
        fuente = instalacion.paquete_fuente(base)
        if os.path.isdir(fuente):
            shutil.rmtree(fuente, ignore_errors=True)
        if relanzar:
            subprocess.Popen([destino], start_new_session=True)
        return destino
    finally:
        shutil.rmtree(temporal, ignore_errors=True)
