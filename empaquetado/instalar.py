"""Instalador de un solo uso para el paquete de Windows del buscador.

Hace, en orden y sin borrar informacion:

1. Fusiona los datos del usuario (los del paquete, los de instalaciones viejas
   y los que ya esten en %APPDATA%) conservando lo mas nuevo de cada archivo.
2. Instala el programa en la carpeta de programas de Windows.
3. Retira copias viejas del buscador (carpetas y ZIP) detectadas por su firma,
   moviendolas a un respaldo dentro de la carpeta de datos.
4. Crea accesos directos, marca la instalacion como hecha y desactiva esta
   opcion: las siguientes actualizaciones se piden desde GitHub en la app.

Uso:
    INSTALAR.cmd              instala (el .cmd pide permisos de administrador)
    INSTALAR.cmd --simular    solo lista lo que haria, sin tocar nada
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

NOMBRE_APP = "BuscadorDePuestos"
FIRMA_PRINCIPAL = "buscador/main.py"
FIRMA_EXTRA = (
    "Abrir Ofertas.cmd",
    "buscar.cmd",
    "buscador/config.json",
    "buscador/app.pyw",
    "buscador/app.py",
)
CARPETAS_IGNORADAS = {
    ".git", "node_modules", "venv", "__pycache__", "Windows", "System32",
    "ProgramData", "AppData", "site-packages",
}
PROFUNDIDAD_MAXIMA = 4


def marca_tiempo():
    """Marca de fecha para nombrar respaldos."""
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def es_windows():
    """Indica si corre en Windows (las pruebas simulan el resto)."""
    return sys.platform == "win32"


def raiz_paquete():
    """Carpeta del paquete que contiene este instalador."""
    return Path(__file__).resolve().parent


def carpeta_datos(entorno=None):
    """Carpeta real de datos/config que usa la app en este sistema."""
    entorno = entorno or os.environ
    if es_windows():
        base = Path(entorno.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        return base / NOMBRE_APP
    base = Path(entorno.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return base / "buscador-de-puestos"


def carpeta_programa(entorno=None):
    """Carpeta donde se instala el programa."""
    entorno = entorno or os.environ
    if es_windows():
        return Path(entorno.get("ProgramFiles") or r"C:\Program Files") / NOMBRE_APP
    return Path(entorno.get("BUSCADOR_PROGRAMAS") or "/tmp/BuscadorDePuestos")


def firma_carpeta(ruta):
    """True si la carpeta parece una copia del buscador (de cualquier version)."""
    ruta = Path(ruta)
    if not (ruta / "buscador" / "main.py").is_file():
        return False
    return any((ruta / extra).exists() for extra in FIRMA_EXTRA)


def firma_zip(ruta):
    """True si el ZIP contiene un proyecto del buscador con lanzador o datos."""
    try:
        with zipfile.ZipFile(ruta) as paquete:
            nombres = paquete.namelist()
    except (OSError, zipfile.BadZipFile):
        return False
    tiene_main = any(n.endswith(FIRMA_PRINCIPAL) for n in nombres)
    tiene_extra = any(
        n.endswith("Abrir Ofertas.cmd")
        or n.endswith("buscar.cmd")
        or n.endswith("buscador/config.json")
        or n.endswith("buscador/app.pyw")
        for n in nombres
    )
    return tiene_main and tiene_extra


def raices_de_busqueda(entorno=None, casa=None):
    """Carpetas del usuario donde se buscan copias viejas."""
    entorno = entorno or os.environ
    casa = Path(casa or entorno.get("USERPROFILE") or Path.home())
    if es_windows():
        appdata = Path(entorno.get("APPDATA") or casa / "AppData" / "Roaming")
        local = Path(entorno.get("LOCALAPPDATA") or casa / "AppData" / "Local")
        programas = Path(entorno.get("ProgramFiles") or r"C:\Program Files")
        candidatas = [
            casa / "Desktop", casa / "OneDrive" / "Desktop",
            casa / "Downloads", casa / "Documents", casa / "OneDrive" / "Documents",
            casa,
            local / "Programs",
            appdata,
            programas,
        ]
    else:
        candidatas = [
            casa / "Escritorio", casa / "Desktop", casa / "Descargas",
            casa / "Downloads", casa / "Documentos", casa / "Documents", casa,
        ]
    return [r for r in candidatas if r.is_dir()]


def listar_copias_viejas(raices, excluir=()):
    """Devuelve carpetas y ZIP con la firma del buscador fuera de 'excluir'."""
    excluidas = [Path(e).resolve() for e in excluir]
    encontradas = []
    vistos = set()
    for raiz in raices:
        raiz = Path(raiz)
        for actual, dirs, archivos in os.walk(raiz):
            actual = Path(actual)
            resuelto = actual.resolve()
            if any(resuelto == e or e in resuelto.parents for e in excluidas):
                dirs[:] = []
                continue
            try:
                relativa = actual.relative_to(raiz)
            except ValueError:
                relativa = Path(".")
            if len(relativa.parts) > PROFUNDIDAD_MAXIMA:
                dirs[:] = []
                continue
            dirs[:] = sorted(d for d in dirs if d not in CARPETAS_IGNORADAS)
            if firma_carpeta(actual):
                if resuelto not in vistos:
                    vistos.add(resuelto)
                    encontradas.append(actual)
                dirs[:] = []
                continue
            for nombre in sorted(archivos):
                if not nombre.lower().endswith(".zip"):
                    continue
                ruta = actual / nombre
                if firma_zip(ruta) and ruta.resolve() not in vistos:
                    vistos.add(ruta.resolve())
                    encontradas.append(ruta)
    return encontradas


def _archivos_datos(carpeta):
    """Rutas con datos dentro de 'carpeta': datos/, buscador/data/ y config.json.

    Busca hasta dos niveles de profundidad para que tambien funcione con un
    ZIP extraido (BucadorDePuestos/buscador/data). Deduplica las rutas.
    """
    carpeta = Path(carpeta)
    if not carpeta.exists():
        return []
    candidatas = {carpeta}
    if carpeta.is_dir():
        for actual, dirs, _ in os.walk(carpeta):
            actual = Path(actual)
            if len(actual.relative_to(carpeta).parts) >= 2:
                dirs[:] = []
                continue
            dirs[:] = [
                d for d in dirs
                if d not in (".git", "backups", "__pycache__", "venv", "node_modules")
            ]
            candidatas.add(actual)
    resultados = []
    for base in sorted(candidatas):
        for sub in ("datos", "buscador/data"):
            if (base / sub).is_dir():
                resultados.append(base / sub)
        for config in ("config.json", "buscador/config.json"):
            if (base / config).is_file():
                resultados.append(base / config)
    return list(dict.fromkeys(resultados))


def _copiar_si_mas_nuevo(origen, destino):
    """Copia 'origen' sobre 'destino' solo si falta o es mas viejo. Devuelve 1/0."""
    origen, destino = Path(origen), Path(destino)
    if destino.exists() and destino.stat().st_mtime >= origen.stat().st_mtime:
        return 0
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(origen, destino)
    return 1


def fusionar_datos(destino, origenes):
    """Fusiona lo mas nuevo de cada origen en 'destino' y respalda lo anterior.

    Cada origen puede ser una carpeta de datos o la raiz de un proyecto del
    buscador. Devuelve (archivos_copiados, ruta_del_respaldo).
    """
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    respaldo = destino / "backups" / f"antes-de-instalar-{marca_tiempo()}"
    if any(destino.iterdir()):
        respaldo.mkdir(parents=True, exist_ok=True)
        for hijo in destino.iterdir():
            if hijo.name == "backups":
                continue
            objetivo = respaldo / hijo.name
            if hijo.is_dir():
                shutil.copytree(hijo, objetivo, dirs_exist_ok=True)
            else:
                shutil.copy2(hijo, objetivo)
    copiados = 0
    for origen in origenes:
        for ruta in _archivos_datos(origen):
            if ruta.is_file():
                copiados += _copiar_si_mas_nuevo(ruta, destino / "config.json")
                continue
            for actual, dirs, archivos in os.walk(ruta):
                relativa = Path(actual).relative_to(ruta)
                if relativa.parts and relativa.parts[0] == "backups":
                    dirs[:] = []
                    continue
                for nombre in archivos:
                    if nombre == ".buscador.lock":
                        continue
                    copiados += _copiar_si_mas_nuevo(
                        Path(actual) / nombre, destino / relativa / nombre
                    )
    return copiados, respaldo


def _origenes_de_copias(copias):
    """Convierte copias viejas en origenes de datos; extrae los ZIP a temporales.

    Devuelve (origenes, temporales) para poder borrar las extracciones al final.
    """
    origenes = []
    temporales = []
    for copia in copias:
        copia = Path(copia)
        if copia.is_file() and copia.name.lower().endswith(".zip"):
            temporal = Path(tempfile.mkdtemp(prefix="buscador_zip_"))
            try:
                with zipfile.ZipFile(copia) as paquete:
                    paquete.extractall(temporal)
                origenes.append(temporal)
                temporales.append(temporal)
            except (OSError, zipfile.BadZipFile):
                shutil.rmtree(temporal, ignore_errors=True)
        else:
            origenes.append(copia)
    return origenes, temporales


def retirar_copias(copias, respaldo):
    """Mueve cada copia al respaldo (recuperable) y devuelve las rutas movidas."""
    respaldo = Path(respaldo)
    respaldo.mkdir(parents=True, exist_ok=True)
    movidas = []
    for copia in copias:
        copia = Path(copia)
        destino = respaldo / copia.name
        contador = 1
        while destino.exists():
            destino = respaldo / f"{copia.stem}-{contador}{copia.suffix}"
            contador += 1
        shutil.move(str(copia), str(destino))
        movidas.append((copia, destino))
    return movidas


def instalar_programa(origen, destino):
    """Copia el proyecto a la carpeta de programas, respaldando la anterior."""
    origen, destino = Path(origen), Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        shutil.move(str(destino), str(destino.parent / f"{destino.name}-backup-{marca_tiempo()}"))
    ignorar = shutil.ignore_patterns(
        "data", "config.json", "__pycache__", "*.pyc", ".git", "venv",
        "build", "dist", ".ruff_cache",
    )
    shutil.copytree(origen, destino, ignore=ignorar)
    return destino


def ejecutable_pythonw():
    """Devuelve pythonw.exe si existe (en Windows no abre consola)."""
    exe = Path(sys.executable)
    candidato = exe.with_name("pythonw.exe")
    return str(candidato if candidato.exists() else exe)


def crear_acceso_directo(destino, objetivo, argumentos="", trabajo=""):
    """Crea un .lnk con PowerShell (solo Windows). Devuelve True si lo hizo."""
    if not es_windows():
        return False
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)

    def limpiar(valor):
        return str(valor).replace("'", "''")

    guion = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
        f"'{limpiar(destino)}');"
        f"$s.TargetPath='{limpiar(objetivo)}';"
        f"$s.Arguments='{limpiar(argumentos)}';"
        f"$s.WorkingDirectory='{limpiar(trabajo)}';"
        "$s.Save()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", guion], check=True)
    return True


def ya_instalado(datos):
    """True si la carpeta de datos ya tiene la marca de esta instalacion."""
    return (Path(datos) / ".instalado.json").exists()


def escribir_marca(datos, programa, version="?"):
    """Registra version, fecha y carpeta del programa instalado."""
    ruta = Path(datos) / ".instalado.json"
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(
        json.dumps(
            {
                "version": version,
                "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "programa": str(programa),
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    return ruta


def version_en(carpeta):
    """Lee la version del proyecto instalado (o '?' si no se puede)."""
    ruta = Path(carpeta) / "buscador" / "version.py"
    try:
        encontrada = re.search(
            r'__version__\s*=\s*"([^"]+)"', ruta.read_text(encoding="utf-8")
        )
    except OSError:
        return "?"
    return encontrada.group(1) if encontrada else "?"


def retirar_opcion_instalacion(paquete):
    """Renombra los scripts de instalacion para que la opcion no exista mas."""
    renombrados = []
    for nombre in ("INSTALAR.cmd", "instalar.py"):
        ruta = Path(paquete) / nombre
        if ruta.exists():
            destino = ruta.with_name(nombre + ".hecho.txt")
            ruta.rename(destino)
            renombrados.append(destino)
    return renombrados


def main(argv=None):
    """Orquesta la instalacion completa (interactiva en Windows)."""
    parser = argparse.ArgumentParser(description="Instalador de un solo uso")
    parser.add_argument("--simular", action="store_true", help="solo lista lo que haria")
    parser.add_argument("--paquete", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    paquete = Path(args.paquete).resolve() if args.paquete else raiz_paquete()
    datos = carpeta_datos()
    if ya_instalado(datos) and not args.simular:
        print(f"Ya hay una instalacion registrada en {datos}.")
        print("Las actualizaciones se piden desde la app: menu > Buscar actualizaciones.")
        return 0
    programa = carpeta_programa()
    copias = listar_copias_viejas(
        raices_de_busqueda(), excluir=[paquete, datos, programa]
    )
    print(f"Paquete:      {paquete}")
    print(f"Datos:        {datos}")
    print(f"Programa:     {programa}")
    print(f"Copias viejas: {len(copias)}")
    for copia in copias:
        print(f"  - {copia}")
    if args.simular:
        print("\nSimulacion: no se modifico nada.")
        return 0
    if input("\n¿Instalar y retirar esas copias (con respaldo)? (s/N): ").strip().lower() != "s":
        print("Cancelado.")
        return 1

    origenes, temporales = _origenes_de_copias(copias)
    try:
        copiados, respaldo = fusionar_datos(datos, [paquete / "datos"] + origenes)
    finally:
        for temporal in temporales:
            shutil.rmtree(temporal, ignore_errors=True)
    print(f"Datos fusionados: {copiados} archivo(s) actualizados; respaldo en {respaldo}")
    movidas = retirar_copias(copias, respaldo / "copias-retiradas")
    print(f"Copias retiradas (recuperables): {len(movidas)}")
    instalar_programa(paquete / "proyecto", programa)
    print(f"Programa instalado en: {programa}")

    if es_windows():
        objetivo = ejecutable_pythonw()
        argumentos = f'"{programa / "buscador" / "app.py"}"'
        escritorio = Path(os.environ.get("USERPROFILE", Path.home())) / "Desktop"
        inicio = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs"
        crear_acceso_directo(escritorio / "Buscador de Puestos.lnk", objetivo, argumentos, programa)
        crear_acceso_directo(inicio / "Buscador de Puestos.lnk", objetivo, argumentos, programa)
        print("Accesos directos creados en el escritorio y el menu Inicio.")

    escribir_marca(datos, programa, version_en(programa))
    renombrados = retirar_opcion_instalacion(paquete)
    print("Opcion de instalacion desactivada:", ", ".join(r.name for r in renombrados))
    print("\nListo. Abre 'Buscador de Puestos' desde el escritorio.")
    print("Las proximas actualizaciones: app > menu > Buscar actualizaciones.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
