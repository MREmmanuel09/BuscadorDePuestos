"""Nucleo del buscador: configura, consulta las fuentes, filtra, guarda y reporta.

Este modulo contiene la logica principal del sistema. La aplicacion de escritorio
(app.py) y los scripts de terminal (eliminar.py, verificar.py) importan sus
funciones; la tarea programada de Windows ejecuta main() directamente.
"""
import csv
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import bloqueo
import busqueda
import idioma
import rutas
import secretos
import zonas
from almacen import (
    copia_seguridad,
    escribir_csv_atomico,
    escribir_json_atomico,
    escribir_texto_atomico,
    leer_json,
    rotar_log,
)
from compatibilidad import (
    CASTIGO_DEFECTO,
    CATEGORIA_COMPATIBLE,
    CATEGORIA_DESCARTADA,
    CATEGORIA_RELACIONADA,
    COMPATIBILIDAD_MINIMA_DEFECTO,
    COMPATIBILIDAD_RELACIONADA_DEFECTO,
    CONTEXTO_DEFECTO,
    EXCLUIDAS_AMBIGUAS_DEFECTO,
    EXCLUIDAS_DEFECTO,
    FUERTES_DEFECTO,
    GENERICAS_DEFECTO,
    INCOMPATIBLES_DEFECTO,
    MEDIAS_DEFECTO,
    META_PUNTOS_DEFECTO,
    puntuar,
)
from notificar import enviar_correo, toast
from puestos import ANCLAS_DEFECTO
from texto import clave_url, sin_acentos

# ---------- Rutas de los archivos de datos ----------
# Datos y config viven en la carpeta del usuario (ver rutas.py), no en el repo.
DATA = rutas.directorio_datos()
CONFIG_PATH = os.path.join(rutas.directorio_config(), "config.json")
EJEMPLO_CONFIG_PATH = os.path.join(BASE, "config.example.json")
VISTAS_PATH = os.path.join(DATA, "vistas.json")
OFERTAS_PATH = os.path.join(DATA, "ofertas.csv")
REPORTE_PATH = os.path.join(DATA, "reporte.html")
LOG_PATH = os.path.join(DATA, "historial.log")
NEGRA_PATH = os.path.join(DATA, "lista_negra.json")
VERIFICADO_PATH = os.path.join(DATA, "verificado.json")

# ---------- Valores por defecto (se usan si falta alguna clave en config.json) ----------
REMOTO = ["remoto", "teletrabajo", "hibrido", "remote", "home office", "desde casa", "work from home"]
COLUMNAS = ["fecha", "fuente", "titulo", "ubicacion", "empresa", "url", "estado_envio"]


VERSION_CONFIG = 5


class DatosDeVersionFutura(RuntimeError):
    """El config o los datos los escribio una version mas nueva de la app."""


# Pasos de migracion de config: {version_destino: funcion}. Cada paso recibe y
# devuelve el diccionario crudo; normalizar_config completa lo que falte.
def _migrar_v4(datos):
    """Sube a los nuevos defectos los valores que seguian en el defecto viejo.

    No toca listas personalizadas: el vocabulario de un perfil es suyo. Solo
    cambia numeros que el usuario nunca ajusto (umbral, retencion, paginas,
    consultas por corrida) y las ubicaciones de LinkedIn del defecto anterior.
    """
    datos = dict(datos or {})
    for clave, viejo in (
        ("compatibilidad_minima", 70),
        ("dias_retencion", 15),
        ("max_paginas_por_busqueda", 1),
        ("consultas_por_corrida", 16),
    ):
        if datos.get(clave) == viejo:
            datos[clave] = DEFECTO_CONFIG[clave]
    if datos.get("linkedin_ubicaciones") == ["Costa Rica", "Alajuela, Costa Rica"]:
        datos["linkedin_ubicaciones"] = list(DEFECTO_CONFIG["linkedin_ubicaciones"])
    return datos


MIGRACIONES_CONFIG = {
    2: lambda datos: datos,  # v2: formato actual (la normalizacion lo completa)
    3: lambda datos: datos,  # v3: sin cambios de formato; reservado
    4: _migrar_v4,  # v4: motor por escala de 100, cobertura maxima y pais/zona
    5: lambda datos: datos,  # v5: seccion `busqueda` y motor nuevo
}


def _version_config(datos):
    """Version del formato de config (1 si no la trae o es invalida)."""
    try:
        return int((datos or {}).get("config_version", 1))
    except (TypeError, ValueError):
        return 1

DEFECTO_CONFIG = {
    "config_version": VERSION_CONFIG,
    "idioma": "es",
    "palabras_clave_busqueda": [
        "soporte ti",
        "soporte tecnico",
        "tecnico informatico",
        "help desk",
        "service desk",
        "mesa de ayuda",
        "soporte de redes",
        "tecnico en redes",
        "redes y telecomunicaciones",
        "administrador de sistemas",
        "infraestructura ti",
        "soporte en sitio",
        "tecnico de campo",
        "cableado estructurado",
        "data center",
        "it support",
        "technical support",
        "desktop support",
        "network technician",
        "noc analyst",
        "sysadmin",
        "field service technician",
        "application support",
        "cybersecurity analyst",
        "soporte n1",
        "soporte n2",
        "helpdesk",
        "network support",
        "noc",
        "administrador de redes",
        "soporte de infraestructura",
        "soporte microsoft 365",
        "field support technician",
        "it help desk",
        "ingeniero de soporte",
        "ingeniero de redes",
        "mesa de servicio",
        "administrador de active directory",
    ],
    "palabras_fuertes": list(FUERTES_DEFECTO),
    "palabras_clave": list(MEDIAS_DEFECTO),
    "palabras_contexto": list(CONTEXTO_DEFECTO),
    "palabras_castigo": list(CASTIGO_DEFECTO),
    "palabras_excluidas": list(EXCLUIDAS_DEFECTO),
    "palabras_excluidas_ambiguas": list(EXCLUIDAS_AMBIGUAS_DEFECTO),
    "incompatibles": list(INCOMPATIBLES_DEFECTO),
    "palabras_genericas": list(GENERICAS_DEFECTO),
    "anclas_puesto": list(ANCLAS_DEFECTO),
    "palabras_remoto": [
        "remoto", "teletrabajo", "hibrido", "remote", "home office",
        "desde casa", "work from home",
    ],
    "zonas": ["alajuela", "san jose"],
    "pais": zonas.PAIS_DEFECTO,
    "ubicaciones_excluidas": list(zonas.UBICACIONES_EXCLUIDAS_DEFECTO),
    "incluir_remoto": True,
    "tope_senior": True,
    "compatibilidad_minima": COMPATIBILIDAD_MINIMA_DEFECTO,
    "compatibilidad_relacionada": COMPATIBILIDAD_RELACIONADA_DEFECTO,
    "meta_puntos": META_PUNTOS_DEFECTO,
    "dias_retencion": 30,
    "dias_lista_negra": 15,
    "verificar_en_busqueda": True,
    "verificar_max_por_corrida": 30,
    "linkedin_ubicaciones": [
        "Costa Rica",
        "San José, Costa Rica",
        "Heredia, Costa Rica",
        "Alajuela, Costa Rica",
        "Cartago, Costa Rica",
    ],
    "max_paginas_por_busqueda": 3,
    "max_paginas_trabajo_org": 8,
    "consultas_fijas": 8,
    "consultas_por_corrida": 0,
    "meta_postulaciones_dia": 5,
    "pausa_segundos": 0.7,
    "busqueda": {
        "peticiones_por_segundo": 1.0,
        "timeout_segundos": 30,
        "reintentos": 3,
        "cache_etag": True,
        "cache_horas": 6,
        "ubicaciones_por_corrida": 2,
        "bloqueo_horas": 6,
        "max_paginas_elempleo": 2,
        "max_paginas_tecoloco": 2,
        "progreso_json": False,
        "presupuesto": dict(busqueda.PRESUPUESTO_DEFECTO),
    },
    "sinonimos": {},
    "notificar_toast": True,
    "abrir_reporte": False,
    "app_auto_minutos": 0,
    "correo": {
        "activo": False,
        "smtp": "smtp.gmail.com",
        "puerto": 465,
        "usuario": "",
        "clave_app": "",
        "clave_app_cifrada": "",
        "destino": "",
    },
}


# ---------- Configuracion ----------
def _lista_texto(valor, defecto):
    """Normaliza una lista de textos: recorta, quita vacios y repetidos."""
    if not isinstance(valor, (list, tuple)):
        return list(defecto)
    salida = []
    vistos = set()
    for item in valor:
        if not isinstance(item, str):
            continue
        texto = item.strip()
        clave = texto.casefold()
        if texto and clave not in vistos:
            salida.append(texto)
            vistos.add(clave)
    return salida


def _entero(valor, defecto, minimo=None, maximo=None):
    """Convierte a entero y aplica limites; usa el defecto si no es valido."""
    try:
        numero = int(valor)
    except (TypeError, ValueError):
        numero = defecto
    if minimo is not None:
        numero = max(minimo, numero)
    if maximo is not None:
        numero = min(maximo, numero)
    return numero


def _flotante(valor, defecto, minimo=None):
    """Convierte a flotante y aplica el minimo; usa el defecto si no es valido."""
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        numero = defecto
    if minimo is not None:
        numero = max(minimo, numero)
    return numero


def _booleano(valor, defecto):
    """Interpreta booleanos de JSON y cadenas habituales como 'true' o 'si'."""
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (int, float)):
        return bool(valor)
    if isinstance(valor, str):
        return valor.strip().lower() in ("1", "true", "si", "sí", "yes", "on")
    return defecto


def _normalizar_busqueda(valor):
    """Completa y valida la seccion `busqueda` sin romper perfiles viejos."""
    base = dict(DEFECTO_CONFIG["busqueda"])
    base["presupuesto"] = dict(DEFECTO_CONFIG["busqueda"]["presupuesto"])
    if isinstance(valor, dict):
        base.update(valor)
    base["peticiones_por_segundo"] = _flotante(
        base.get("peticiones_por_segundo"), 1.0, 0.0
    )
    base["timeout_segundos"] = _entero(base.get("timeout_segundos"), 30, 5, 120)
    base["reintentos"] = _entero(base.get("reintentos"), 3, 1, 6)
    base["cache_horas"] = _entero(base.get("cache_horas"), 6, 0, 168)
    base["ubicaciones_por_corrida"] = _entero(
        base.get("ubicaciones_por_corrida"), 2, 1, 20
    )
    base["bloqueo_horas"] = _entero(base.get("bloqueo_horas"), 6, 1, 72)
    base["max_paginas_elempleo"] = _entero(
        base.get("max_paginas_elempleo"), 2, 1, 10
    )
    base["max_paginas_tecoloco"] = _entero(
        base.get("max_paginas_tecoloco"), 2, 1, 10
    )
    for clave in ("cache_etag", "progreso_json"):
        base[clave] = _booleano(base.get(clave), DEFECTO_CONFIG["busqueda"][clave])
    presupuesto = base.get("presupuesto")
    presupuesto = dict(presupuesto) if isinstance(presupuesto, dict) else {}
    limpio = {}
    for fuente, defecto in DEFECTO_CONFIG["busqueda"]["presupuesto"].items():
        limpio[fuente] = _entero(presupuesto.get(fuente), defecto, 0, 5000)
    base["presupuesto"] = limpio
    return base


def _normalizar_sinonimos(valor):
    """Valida el mapa consulta -> variantes; descarta entradas invalidas."""
    if not isinstance(valor, dict):
        return {}
    salida = {}
    for clave, variantes in valor.items():
        clave = str(clave).strip()
        if not clave:
            continue
        if isinstance(variantes, str):
            variantes = [variantes]
        if not isinstance(variantes, (list, tuple)):
            continue
        limpias = [
            str(v).strip() for v in variantes
            if isinstance(v, str) and str(v).strip()
        ]
        if limpias:
            salida[clave] = limpias
    return salida


def normalizar_config(datos):
    """Valida y completa el config; nunca lanza por un valor invalido."""
    datos = datos if isinstance(datos, dict) else {}
    salida = dict(DEFECTO_CONFIG)
    salida.update(datos)
    listas = (
        "palabras_clave_busqueda", "palabras_fuertes", "palabras_clave",
        "palabras_contexto", "palabras_castigo", "palabras_excluidas",
        "palabras_excluidas_ambiguas", "incompatibles", "palabras_genericas",
        "anclas_puesto", "palabras_remoto", "zonas", "linkedin_ubicaciones",
        "ubicaciones_excluidas",
    )
    for clave in listas:
        salida[clave] = _lista_texto(salida.get(clave), DEFECTO_CONFIG[clave])
    salida["idioma"] = idioma.normalizar_idioma(salida.get("idioma"))
    salida["pais"] = (
        str(salida.get("pais") or "").strip() or zonas.PAIS_DEFECTO
    )
    salida["compatibilidad_minima"] = _entero(
        salida.get("compatibilidad_minima"), COMPATIBILIDAD_MINIMA_DEFECTO, 0, 100
    )
    salida["compatibilidad_relacionada"] = _entero(
        salida.get("compatibilidad_relacionada"),
        COMPATIBILIDAD_RELACIONADA_DEFECTO,
        0,
        salida["compatibilidad_minima"],
    )
    salida["meta_puntos"] = _entero(salida.get("meta_puntos"), META_PUNTOS_DEFECTO, 1)
    salida["dias_retencion"] = _entero(salida.get("dias_retencion"), 15, 1)
    salida["dias_lista_negra"] = _entero(salida.get("dias_lista_negra"), 15, 1)
    salida["verificar_max_por_corrida"] = _entero(
        salida.get("verificar_max_por_corrida"), 30, 1
    )
    salida["max_paginas_por_busqueda"] = _entero(
        salida.get("max_paginas_por_busqueda"), 1, 1, 20
    )
    salida["max_paginas_trabajo_org"] = _entero(
        salida.get("max_paginas_trabajo_org"), 8, 1, 30
    )
    salida["consultas_fijas"] = _entero(
        salida.get("consultas_fijas"), 8, 0, 100
    )
    salida["consultas_por_corrida"] = _entero(
        salida.get("consultas_por_corrida"), 16, 0, 100
    )
    if salida["consultas_por_corrida"] and salida["consultas_fijas"] > salida["consultas_por_corrida"]:
        salida["consultas_fijas"] = salida["consultas_por_corrida"]
    salida["meta_postulaciones_dia"] = _entero(
        salida.get("meta_postulaciones_dia"), 5, 0, 50
    )
    salida["pausa_segundos"] = _flotante(salida.get("pausa_segundos"), 0.7, 0.0)
    salida["app_auto_minutos"] = _entero(
        salida.get("app_auto_minutos"), 0, 0, 24 * 60
    )
    for clave in (
        "incluir_remoto", "verificar_en_busqueda", "notificar_toast", "abrir_reporte",
        "tope_senior",
    ):
        salida[clave] = _booleano(salida.get(clave), DEFECTO_CONFIG[clave])
    correo = salida.get("correo")
    correo = correo if isinstance(correo, dict) else {}
    correo_normalizado = dict(DEFECTO_CONFIG["correo"])
    correo_normalizado.update(correo)
    correo_normalizado["activo"] = _booleano(
        correo_normalizado.get("activo"), False
    )
    correo_normalizado["puerto"] = _entero(correo_normalizado.get("puerto"), 465, 1, 65535)
    for clave in ("smtp", "usuario", "clave_app", "clave_app_cifrada", "destino"):
        correo_normalizado[clave] = str(correo_normalizado.get(clave) or "").strip()
    salida["correo"] = correo_normalizado
    salida["busqueda"] = _normalizar_busqueda(salida.get("busqueda"))
    salida["sinonimos"] = _normalizar_sinonimos(salida.get("sinonimos"))
    # Claves que ya no se usan: FindJob24h ahora lee el listado, sin abrir detalles.
    for obsoleta in ("max_detalles_findjob24h", "max_paginas_findjob24h"):
        salida.pop(obsoleta, None)
    salida["config_version"] = VERSION_CONFIG
    return salida


def _migrar_secreto(datos):
    """Cifra la clave SMTP en texto plano y la mueve a 'clave_app_cifrada'."""
    correo = datos.get("correo")
    if not isinstance(correo, dict):
        return False
    if correo.get("clave_app") and not correo.get("clave_app_cifrada"):
        cifrada = secretos.cifrar(correo["clave_app"])
        if cifrada:
            correo["clave_app_cifrada"] = cifrada
            correo["clave_app"] = ""
            return True
    return False


def _respaldo_migracion(version):
    """Copia config y datos antes de migrar; conserva las 3 migraciones mas recientes.

    Devuelve la carpeta creada. Se guarda dentro de data/backups/ para que
    actualizar la app nunca deje al usuario sin una copia de lo anterior.
    """
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    destino = os.path.join(DATA, "backups", f"migracion-v{version}-{marca}")
    os.makedirs(destino, exist_ok=True)
    archivos = [CONFIG_PATH] + [
        os.path.join(DATA, nombre)
        for nombre in (
            "ofertas.csv", "lista_negra.json", "vistas.json",
            "verificado.json", "postulados.json", "historial.log",
        )
    ]
    for ruta in archivos:
        if os.path.isfile(ruta):
            shutil.copy2(ruta, os.path.join(destino, os.path.basename(ruta)))
    carpeta = os.path.join(DATA, "backups")
    copias = sorted(
        nombre for nombre in os.listdir(carpeta) if nombre.startswith("migracion-v")
    )
    for viejo in copias[:-3]:
        shutil.rmtree(os.path.join(carpeta, viejo), ignore_errors=True)
    return destino


def _migrar_config(datos, version):
    """Aplica en orden los pasos desde 'version' hasta VERSION_CONFIG."""
    datos = dict(datos or {})
    for destino in range(version + 1, VERSION_CONFIG + 1):
        paso = MIGRACIONES_CONFIG.get(destino)
        if paso:
            datos = paso(datos) or datos
        datos["config_version"] = destino
    return datos


def guardar_config(datos):
    """Valida y guarda config.json de forma atomica, con backup de la version previa.

    Se niega a guardar datos de una version futura: un equipo con la app vieja
    no debe sobrescribir lo que escribio uno con la app nueva.
    """
    version = _version_config(datos)
    if version > VERSION_CONFIG:
        raise DatosDeVersionFutura(
            f"El perfil es de una version mas nueva (formato v{version}; "
            f"esta app entiende hasta v{VERSION_CONFIG}). Actualiza la aplicacion."
        )
    normalizado = normalizar_config(datos)
    with bloqueo.proceso(DATA, "buscador"):
        os.makedirs(DATA, exist_ok=True)
        os.makedirs(os.path.dirname(CONFIG_PATH) or ".", exist_ok=True)
        if os.path.exists(CONFIG_PATH):
            copia_seguridad(
                CONFIG_PATH, os.path.join(DATA, "backups"), "config", mantener=10
            )
        escribir_json_atomico(CONFIG_PATH, normalizado)
        if os.name == "posix":
            # El config puede guardar la clave SMTP: solo lo lee el usuario.
            os.chmod(CONFIG_PATH, 0o600)
    return normalizado


def asegurar_config():
    """Crea config.json la primera vez (copiando config.example.json o usando DEFECTO_CONFIG)."""
    if os.path.exists(CONFIG_PATH):
        return
    # Primera ejecucion: trae los datos y el perfil de versiones anteriores.
    rutas.migrar_datos_legados(DATA)
    if os.path.exists(CONFIG_PATH):
        return
    datos = leer_json(EJEMPLO_CONFIG_PATH, None)
    if not isinstance(datos, dict):
        datos = dict(DEFECTO_CONFIG)
    guardar_config(datos)


def cargar_config():
    """Lee config.json, migra versiones viejas y cifra la clave SMTP si hacia falta.

    Si el archivo lo escribio una version mas nueva lanza DatosDeVersionFutura
    sin tocarlo. Antes de migrar un formato viejo guarda un respaldo completo.
    """
    asegurar_config()
    datos = leer_json(CONFIG_PATH, {})
    if not isinstance(datos, dict):
        datos = {}
    version = _version_config(datos)
    if version > VERSION_CONFIG:
        raise DatosDeVersionFutura(
            f"El perfil es de una version mas nueva (formato v{version}; "
            f"esta app entiende hasta v{VERSION_CONFIG}). Actualiza la aplicacion."
        )
    migrado = version < VERSION_CONFIG
    if migrado:
        _respaldo_migracion(version)
        datos = _migrar_config(datos, version)
    normalizado = normalizar_config(datos)
    # Aunque la normalizacion no cambie nada, una migracion debe persistirse:
    # si no, el proximo arranque volveria a migrar y a respaldar en bucle.
    cambio = migrado or normalizado != datos
    if _migrar_secreto(normalizado):
        cambio = True
    if cambio:
        guardar_config(normalizado)
    return normalizado


# ---------- Lectura y escritura de datos ----------
def cargar_vistas():
    """Devuelve {clave_url: fecha} de las ofertas ya vistas; dict vacio si falla."""
    datos = leer_json(VISTAS_PATH, {})
    return datos.get("urls", datos) if isinstance(datos, dict) else {}


def guardar_vistas(vistas):
    """Guarda el diccionario de ofertas vistas en vistas.json de forma atomica."""
    with bloqueo.proceso(DATA, "buscador"):
        escribir_json_atomico(VISTAS_PATH, {"urls": vistas}, indent=1)


def cargar_verificado():
    """Devuelve {clave_url: fecha} de la ultima verificacion de disponibilidad."""
    datos = leer_json(VERIFICADO_PATH, {})
    return datos.get("urls", datos) if isinstance(datos, dict) else {}


def guardar_verificado(verificado):
    """Guarda el diccionario de verificaciones en verificado.json de forma atomica."""
    with bloqueo.proceso(DATA, "buscador"):
        escribir_json_atomico(VERIFICADO_PATH, {"urls": verificado}, indent=1)


def cargar_ofertas():
    """Lee ofertas.csv (separador ';') y completa columnas de versiones viejas.

    Si al encabezado le falta alguna columna esperada (y no sobran columnas de
    una version futura), respalda el archivo y lo reescribe completo antes de
    devolver las filas. Asi una actualizacion de la app nunca rompe el CSV.
    """
    if not os.path.exists(OFERTAS_PATH):
        return []
    with open(OFERTAS_PATH, encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f, delimiter=";")
        campos = lector.fieldnames or []
        filas = list(lector)
    faltan = [c for c in COLUMNAS if c not in campos]
    sobran = [c for c in campos if c not in COLUMNAS]
    if not faltan or sobran or (not campos and not filas):
        return filas
    completas = [
        {columna: (fila.get(columna) or "") for columna in COLUMNAS}
        for fila in filas
    ]
    copia_seguridad(
        OFERTAS_PATH, os.path.join(DATA, "backups"), "ofertas", mantener=10
    )
    guardar_ofertas(completas)
    registrar(f"MIGRACION csv columnas={','.join(faltan)}")
    return completas


def guardar_ofertas(ofertas):
    """Reescribe ofertas.csv completo de forma atomica con la lista dada."""
    with bloqueo.proceso(DATA, "buscador"):
        escribir_csv_atomico(OFERTAS_PATH, ofertas, COLUMNAS)


def cargar_lista_negra():
    """Lee lista_negra.json migrando al formato {hasta, titulo, fuente} si era el viejo."""
    datos = leer_json(NEGRA_PATH, {})
    urls = datos.get("urls", datos) if isinstance(datos, dict) else {}
    salida = {}
    cambiado = False
    for k, v in urls.items():
        if isinstance(v, dict) and "hasta" in v:
            salida[k] = v
        else:
            salida[k] = {
                "hasta": v if isinstance(v, str) else "",
                "titulo": "",
                "fuente": "",
            }
            cambiado = True
    if cambiado:
        guardar_lista_negra(salida)
    return salida


def guardar_lista_negra(negra):
    """Guarda TODO el diccionario de la lista negra de forma atomica."""
    with bloqueo.proceso(DATA, "buscador"):
        escribir_json_atomico(NEGRA_PATH, {"urls": negra}, indent=1)


def purgar_lista_negra():
    """Elimina de la lista negra las entradas cuya fecha 'hasta' ya paso y devuelve las vivas."""
    negra = cargar_lista_negra()
    hoy = datetime.now().strftime("%Y-%m-%d")
    vivas = {k: v for k, v in negra.items() if (v.get("hasta") or "") >= hoy}
    if len(vivas) != len(negra):
        guardar_lista_negra(vivas)
    return vivas


# ---------- Eliminaciones y lista negra ----------
def dias_lista_negra():
    """Devuelve cuantos dias dura la lista negra (clave del config, defecto 15)."""
    try:
        return int(cargar_config().get("dias_lista_negra", 15))
    except Exception:
        return 15


def pasar_a_lista_negra(items):
    """Pone URLs en lista negra con titulo y fuente. items: dicts con url, titulo, fuente.

    Devuelve la fecha de expiracion (YYYY-MM-DD) o None si no habia URLs.
    """
    claves = {clave_url(i.get("url", "")) for i in items if i.get("url")}
    if not claves:
        return None
    info = {clave_url(i.get("url", "")): i for i in items}
    vistas = cargar_vistas()
    quitadas = [k for k in vistas if k in claves]
    for k in quitadas:
        vistas.pop(k)
    if quitadas:
        guardar_vistas(vistas)
    negra = purgar_lista_negra()
    expira = (datetime.now() + timedelta(days=dias_lista_negra())).strftime("%Y-%m-%d")
    for k in claves:
        i = info.get(k, {})
        negra[k] = {
            "hasta": expira,
            "titulo": i.get("titulo", ""),
            "fuente": i.get("fuente", ""),
        }
    guardar_lista_negra(negra)
    return expira


def purgar_ofertas(dias):
    """Borra del CSV las ofertas con mas de N dias (las marcadas con estado se conservan).

    Las borradas pasan a la lista negra. Devuelve (total_antes, cuantas_borradas).
    """
    if not dias or not os.path.exists(OFERTAS_PATH):
        return 0, 0
    with bloqueo.proceso(DATA, "buscador"):
        ofertas = cargar_ofertas()
        if not ofertas:
            return 0, 0
        limite = (datetime.now() - timedelta(days=int(dias))).strftime("%Y-%m-%d")
        conservadas = []
        borradas = 0
        items = []
        for o in ofertas:
            fecha = (o.get("fecha") or "").strip()
            marcada = (o.get("estado_envio") or "").strip()
            if fecha and fecha < limite and not marcada:
                borradas += 1
                items.append(
                    {
                        "url": o.get("url", ""),
                        "titulo": o.get("titulo", ""),
                        "fuente": o.get("fuente", ""),
                    }
                )
            else:
                conservadas.append(o)
        if borradas:
            copia_seguridad(
                OFERTAS_PATH, os.path.join(DATA, "backups"), "ofertas", mantener=10
            )
            guardar_ofertas(conservadas)
            expira = pasar_a_lista_negra(items)
            registrar(f"PURGA dias={dias} borradas={borradas} negra_hasta={expira}")
        return len(ofertas), borradas


def eliminar_ofertas(urls):
    """Elimina del CSV las ofertas indicadas y las pasa a la lista negra. Devuelve cuantas borró."""
    claves = {clave_url(u) for u in urls if u}
    if not claves:
        return 0
    with bloqueo.proceso(DATA, "buscador"):
        ofertas = cargar_ofertas()
        items = [
            {
                "url": o.get("url", ""),
                "titulo": o.get("titulo", ""),
                "fuente": o.get("fuente", ""),
            }
            for o in ofertas
            if clave_url(o.get("url", "")) in claves
        ]
        restantes = [o for o in ofertas if clave_url(o.get("url", "")) not in claves]
        borradas = len(ofertas) - len(restantes)
        if borradas:
            copia_seguridad(
                OFERTAS_PATH, os.path.join(DATA, "backups"), "ofertas", mantener=10
            )
            guardar_ofertas(restantes)
        expira = pasar_a_lista_negra(items)
        registrar(f"ELIMINADO urls={len(claves)} filas={borradas} negra_hasta={expira}")
        return borradas


# ---------- Reporte y registro ----------
def refrescar_reporte(borradas=0):
    """Regenera reporte.html con los datos actuales; los errores solo se anotan en el log."""
    try:
        cfg = cargar_config()
        todas = cargar_ofertas()
        hoy = datetime.now().strftime("%Y-%m-%d")
        nuevas = [o for o in todas if (o.get("fecha") or "") == hoy]
        escribir_reporte(
            nuevas,
            todas,
            datetime.now().strftime("%Y-%m-%d %H:%M"),
            int(cfg.get("dias_retencion", 15)),
            borradas,
        )
    except Exception as e:
        registrar(f"aviso refrescar reporte {type(e).__name__}")


def _titulo_vencido(titulo, hoy=None):
    """Detecta un 'hasta el DD/MM/YYYY' ya pasado en el titulo de la oferta.

    Algunas fuentes dejan publicadas vacantes temporales con la fecha de cierre
    en el propio titulo. Es evidencia positiva de que ya no aplica, sin abrir
    la pagina.
    """
    hoy = hoy or datetime.now().date()
    texto = sin_acentos(str(titulo or ""))
    for coincidencia in re.finditer(
        r"hasta\s+(?:el\s+)?(\d{1,2})[/-](\d{1,2})[/-](\d{4})", texto
    ):
        try:
            fecha = datetime(
                int(coincidencia.group(3)),
                int(coincidencia.group(2)),
                int(coincidencia.group(1)),
            ).date()
        except ValueError:
            continue
        if fecha < hoy:
            return True
    return False


def pasa_filtros(oferta, zonas_perfil, cfg, resultado=None):
    """Decide si una oferta cruda entra al CSV.

    Primero la puntua el motor de compatibilidad: las Descartadas (palabras
    excluidas/incompatibles, otro rubro o sin ancla del perfil) nunca entran;
    las Compatibles y Relacionadas siguen. Luego se revisa la zona con la
    misma regla que usa la interfaz (zonas.en_zona): zona aceptada o remoto
    permitido. La fuente ya no exime del filtro de zona.
    """
    if _titulo_vencido(oferta.get("titulo", "")):
        return False
    resultado = resultado if resultado is not None else puntuar(oferta, cfg)
    if resultado["categoria"] == CATEGORIA_DESCARTADA:
        return False
    if zonas.en_zona(oferta, zonas_perfil, cfg):
        return True
    remotos = cfg.get("palabras_remoto", REMOTO)
    return bool(cfg.get("incluir_remoto", True)) and zonas.es_remota(oferta, remotos)


# Al deduplicar se conserva la oferta de la fuente con mas prioridad: el
# mismo puesto en LinkedIn y en otro portal queda como LinkedIn.
PRIORIDAD_FUENTES = ("LinkedIn", "Computrabajo", "Trabajo.org", "elempleo", "Tecoloco", "FindJob24h")


def _completar(destino, origen):
    """Completa campos vacios de una oferta con los de su duplicada."""
    for clave in ("empresa", "ubicacion", "fuente"):
        if not destino.get(clave) and origen.get(clave):
            destino[clave] = origen[clave]


def deduplicar(ofertas):
    """Quita ofertas repetidas por URL o por (titulo, empresa, ubicacion).

    Se procesan primero las fuentes de mayor prioridad (LinkedIn) y, cuando
    dos ofertas son la misma, se conserva la de mayor prioridad completando
    sus campos vacios con los de la otra. Solo se compara el par titulo +
    empresa (o titulo + ubicacion si no hay empresa) para no descartar
    empleos distintos homonimos.
    """
    orden = {nombre: i for i, nombre in enumerate(PRIORIDAD_FUENTES)}
    ordenadas = sorted(
        ofertas,
        key=lambda o: (orden.get(o.get("fuente", ""), len(orden)),),
    )
    salida = []
    por_url = {}
    por_clave = {}
    for o in ordenadas:
        clave_u = clave_url(o.get("url", ""))
        if clave_u in por_url:
            _completar(por_url[clave_u], o)
            continue
        empresa = sin_acentos((o.get("empresa") or "").strip())
        titulo = sin_acentos((o.get("titulo") or "").strip())
        ubicacion = sin_acentos((o.get("ubicacion") or "").strip())
        if empresa and titulo:
            clave_e = (titulo, empresa, ubicacion)
        elif titulo and ubicacion:
            clave_e = (titulo, ubicacion)
        else:
            clave_e = None
        if clave_e and clave_e in por_clave:
            _completar(por_clave[clave_e], o)
            continue
        por_url[clave_u] = o
        if clave_e:
            por_clave[clave_e] = o
        salida.append(o)
    return salida


def recolectar(cfg, **opciones):
    """Fachada del motor de busqueda v2; conserva la salida de siempre."""
    return busqueda.recolectar(cfg, datos=DATA, **opciones)


def escribir_csv(nuevas):
    """Agrega las ofertas nuevas a ofertas.csv reescribiendo el archivo de forma atomica."""
    if not nuevas and os.path.exists(OFERTAS_PATH):
        return
    with bloqueo.proceso(DATA, "buscador"):
        existentes = cargar_ofertas()
        escribir_csv_atomico(OFERTAS_PATH, existentes + list(nuevas), COLUMNAS)


def escribir_reporte(nuevas, todas, generado, dias_retencion, borradas):
    """Genera reporte.html de solo lectura con las ofertas ordenadas por compatibilidad."""
    hoy = datetime.now().strftime("%Y-%m-%d")
    try:
        cfg = cargar_config()
    except Exception:
        cfg = {}
    try:
        dias_negra = int(cfg.get("dias_lista_negra", 15))
    except Exception:
        dias_negra = 15

    def dias_de(fecha):
        """Dias transcurridos desde la fecha de la oferta hasta hoy (o '-')."""
        try:
            d = (datetime.strptime(hoy, "%Y-%m-%d") - datetime.strptime(fecha, "%Y-%m-%d")).days
            return str(d)
        except Exception:
            return "-"

    def con_puntaje(items):
        """Empareja cada oferta con su compatibilidad, ordenada de mayor a menor."""
        pares = [(o, puntuar(o, cfg)) for o in items]
        pares.sort(key=lambda p: p[0].get("fecha") or "", reverse=True)
        pares.sort(key=lambda p: p[1]["porcentaje"], reverse=True)
        return pares

    def filas(pares):
        """Convierte pares (oferta, compatibilidad) en filas <tr> con el texto escapado."""
        out = []
        for o, r in pares:
            url = html.escape(o.get("url", ""), quote=True)
            out.append(
                "<tr>"
                f"<td>{html.escape(o.get('fecha', ''))}</td>"
                f"<td>{html.escape(o.get('fuente', ''))}</td>"
                f"<td>{html.escape(r.get('familia') or '')}</td>"
                f"<td><a href=\"{url}\" target=\"_blank\">{html.escape(o.get('titulo', ''))}</a></td>"
                f"<td>{html.escape(o.get('ubicacion', ''))}</td>"
                f"<td>{r['porcentaje']}%</td>"
                f"<td>{dias_de(o.get('fecha', ''))}</td>"
                f"<td>{html.escape(o.get('estado_envio', ''))}</td>"
                "</tr>"
            )
        return "\n".join(out)

    pares_nuevas = con_puntaje(nuevas)
    pares_todas = con_puntaje(todas)
    compatibles = [p for p in pares_todas if p[1]["categoria"] == CATEGORIA_COMPATIBLE]
    relacionadas = [p for p in pares_todas if p[1]["categoria"] == CATEGORIA_RELACIONADA]
    enfoques = {}
    for _, r in compatibles + relacionadas:
        familia = r.get("familia") or "General"
        enfoques[familia] = enfoques.get(familia, 0) + 1
    resumen_enfoques = " | ".join(
        f"{html.escape(k)}: {v}" for k, v in sorted(enfoques.items(), key=lambda kv: -kv[1])
    )
    encabezados = ("<tr><th>Fecha</th><th>Fuente</th><th>Enfoque</th><th>Puesto</th>"
                   "<th>Ubicacion</th><th>Compat</th><th>Dias</th><th>Estado</th></tr>")
    cuerpo = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8">
<title>Buscador de Puestos - Reporte</title>
<style>
body {{ font-family: Segoe UI, Arial, sans-serif; margin: 24px; color: #222; }}
h1 {{ color: #1a5276; }}
table {{ border-collapse: collapse; width: 100%; margin-bottom: 28px; }}
th, td {{ border: 1px solid #ccc; padding: 6px 8px; font-size: 14px; text-align: left; }}
th {{ background: #1a5276; color: #fff; }}
tr:nth-child(even) {{ background: #eaf2f8; }}
.nuevas tr {{ background: #d4efdf; }}
.nota {{ background: #fef9e7; border: 1px solid #f9e79f; padding: 10px 14px; font-size: 13px; }}
</style></head><body>
<h1>Buscador de Puestos</h1>
<p>Generado: {html.escape(generado)} | Ofertas nuevas: {len(nuevas)} | Total acumulado: {len(todas)}
   | Compatibles: {len(compatibles)} | Relacionadas: {len(relacionadas)} | Purgadas hoy: {borradas}</p>
<p><b>Enfoques:</b> {resumen_enfoques or 'sin ofertas activas'}</p>
<p class="nota">Visor de solo lectura. Para eliminar ofertas (lista negra de {dias_negra} dias),
marcar estados o buscar, usa la aplicacion: doble clic en <b>Abrir Ofertas</b>.
Las ofertas con mas de {int(dias_retencion)} dias se retiran solas.</p>
<h2>Nuevas de hoy</h2>
<table class="nuevas">{encabezados}
{filas(pares_nuevas)}
</table>
<h2>Compatibles ({len(compatibles)})</h2>
<table>{encabezados}
{filas(compatibles)}
</table>
<h2>Relacionadas ({len(relacionadas)})</h2>
<table>{encabezados}
{filas(relacionadas)}
</table>
</body></html>"""
    escribir_texto_atomico(REPORTE_PATH, cuerpo)


def registrar(mensaje):
    """Agrega una linea con fecha y hora a data/historial.log (con rotacion)."""
    os.makedirs(DATA, exist_ok=True)
    rotar_log(LOG_PATH)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {mensaje}\n")


def postulaciones_hoy(hoy=None, ruta=None):
    """Cuenta las postulaciones marcadas hoy sumando los eventos del historial.

    Cada vez que la app marca ofertas como 'Postulado' registra una linea
    'ESTADO 'Postulado' filas=N'; aqui se suman las de la fecha indicada.
    Sirve para la meta diaria sin cambiar el formato de ofertas.csv.
    """
    hoy = hoy or datetime.now().strftime("%Y-%m-%d")
    ruta = ruta or LOG_PATH
    total = 0
    try:
        with open(ruta, encoding="utf-8", errors="replace") as f:
            for linea in f:
                if not linea.startswith(f"[{hoy}") or "ESTADO 'Postulado'" not in linea:
                    continue
                coincidencia = re.search(r"filas=(\d+)", linea)
                if coincidencia:
                    total += int(coincidencia.group(1))
    except OSError:
        return 0
    return total


# ---------- Ejecucion principal ----------
def abrir_en_sistema(ruta):
    """Abre una ruta, carpeta o URL con la aplicacion predeterminada del sistema.

    Usa os.startfile en Windows, open en macOS y xdg-open en Linux, de modo
    que la app y la busqueda funcionan igual en los tres sistemas.
    """
    if sys.platform == "win32":
        os.startfile(ruta)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", ruta])
    else:
        subprocess.Popen(["xdg-open", ruta])


def main():
    """Corre una busqueda completa con bloqueo de proceso."""
    # Migra antes del bloqueo: la copia no debe competir con otra instancia.
    rutas.migrar_datos_legados(DATA)
    try:
        with bloqueo.proceso(DATA, "buscador"):
            _correr()
    except DatosDeVersionFutura as e:
        mensaje = f"AVISO: {e}"
        print(mensaje)
        registrar(mensaje)
        raise SystemExit(2)


def _correr():
    """Corre una busqueda completa: purga, consulta, filtra, guarda, verifica y reporta.

    Orden: (1) purga por antiguedad, (2) recolectar de las 4 fuentes en paralelo,
    (3) deduplicar, (4) filtrar por compatibilidad y zona, (5) descartar
    vistas/negra y guardar nuevas, (6) verificar ofertas cerradas, (7) reporte,
    vistas, avisos y log (con duracion y embudo del filtro).
    """
    inicio = time.perf_counter()
    os.makedirs(DATA, exist_ok=True)
    cfg = cargar_config()
    # La GUI activa el progreso JSON y la cancelacion cooperativa por entorno.
    if os.environ.get("BUSCADOR_PROGRESO_JSON"):
        cfg = dict(cfg)
        cfg["busqueda"] = dict(cfg.get("busqueda") or {}, progreso_json=True)
    ruta_cancelar = os.environ.get("BUSCADOR_CANCELAR")
    cancelar = (
        (lambda: os.path.exists(ruta_cancelar)) if ruta_cancelar else None
    )
    zonas = [sin_acentos(z) for z in cfg.get("zonas", [])]
    dias_retencion = int(cfg.get("dias_retencion", 15))
    _, borradas = purgar_ofertas(dias_retencion)
    if borradas:
        print(f"  purgadas (>{dias_retencion} dias): {borradas}")
    print("Buscando ofertas...")
    crudas = deduplicar(recolectar(cfg, cancelar=cancelar))
    print(f"  crudas: {len(crudas)}")
    resultados = [puntuar(o, cfg) for o in crudas]
    compatibles = sum(1 for r in resultados if r["categoria"] == CATEGORIA_COMPATIBLE)
    relacionadas = sum(1 for r in resultados if r["categoria"] == CATEGORIA_RELACIONADA)
    descartadas = sum(1 for r in resultados if r["categoria"] == CATEGORIA_DESCARTADA)
    familias = {}
    motivos = {}
    for resultado in resultados:
        if resultado["categoria"] == CATEGORIA_DESCARTADA:
            motivo = resultado.get("motivo") or "otro"
            motivos[motivo] = motivos.get(motivo, 0) + 1
        else:
            familia = resultado.get("familia") or "General"
            familias[familia] = familias.get(familia, 0) + 1
    filtradas = [
        o for o, r in zip(crudas, resultados)
        if pasa_filtros(o, zonas, cfg, r)
    ]
    print(f"  coinciden: {len(filtradas)} (compatibles {compatibles}, relacionadas {relacionadas}, descartadas {descartadas})")
    if familias:
        print("  enfoques: " + ", ".join(f"{k} {v}" for k, v in sorted(familias.items())))
    if motivos:
        top = sorted(motivos.items(), key=lambda kv: -kv[1])[:4]
        print("  descartes: " + ", ".join(f"{k} {v}" for k, v in top))
    vistas = cargar_vistas()
    negra = purgar_lista_negra()
    previas = {clave_url(o["url"]) for o in cargar_ofertas()}
    hoy = datetime.now().strftime("%Y-%m-%d")
    nuevas = []
    for o in filtradas:
        clave = clave_url(o["url"])
        if clave in negra or clave in vistas or clave in previas:
            continue
        vistas[clave] = hoy
        nuevas.append(
            {
                "fecha": hoy,
                "fuente": o["fuente"],
                "titulo": o["titulo"],
                "ubicacion": o["ubicacion"],
                "empresa": o.get("empresa", ""),
                "url": o["url"],
                "estado_envio": "",
            }
        )
    escribir_csv(nuevas)
    cerradas = 0
    if cfg.get("verificar_en_busqueda", True):
        try:
            from verificar import verificar_ofertas

            retiradas, revisadas = verificar_ofertas(cfg)
            cerradas = len(retiradas)
            if retiradas:
                print(f"  ofertas cerradas retiradas: {cerradas} (revisadas {revisadas})")
        except Exception as e:
            print(f"  aviso: verificación falló ({type(e).__name__})")
    todas = cargar_ofertas()
    generado = datetime.now().strftime("%Y-%m-%d %H:%M")
    escribir_reporte(nuevas, todas, generado, dias_retencion, borradas)
    negra_actual = purgar_lista_negra()
    # Las vistas viejas ya no protegen nada (la oferta se purga antes) y
    # crecerian sin limite con la cobertura maxima: se podan por fecha.
    limite_vistas = (
        datetime.now() - timedelta(days=max(dias_retencion * 2, 60))
    ).strftime("%Y-%m-%d")
    guardar_vistas({
        clave: fecha
        for clave, fecha in vistas.items()
        if fecha >= limite_vistas and clave not in negra_actual
    })
    duracion = round(time.perf_counter() - inicio, 1)
    print(f"  nuevas: {len(nuevas)} | acumuladas: {len(todas)} | duracion: {duracion} s")
    for o in nuevas:
        print(f"   + [{o['fuente']}] {o['titulo']} ({o['ubicacion']})")
    print(f"Reporte: {REPORTE_PATH}")
    if nuevas and cfg.get("notificar_toast", True):
        titulo = "Buscador de Puestos"
        mensaje = f"{len(nuevas)} oferta(s) nueva(s). Revisa postulaciones/ofertas.csv"
        toast(titulo, mensaje)
    if nuevas:
        try:
            enviar_correo(cfg.get("correo", {}), f"{len(nuevas)} ofertas nuevas", f"<p>Revisa el reporte en {REPORTE_PATH}</p>")
        except Exception as e:
            print(f"  aviso: correo falló ({type(e).__name__})")
    motivos_log = dict(sorted(motivos.items(), key=lambda kv: -kv[1])[:10])
    familias_log = dict(sorted(familias.items(), key=lambda kv: -kv[1]))
    registrar(
        f"OK segundos={duracion} crudas={len(crudas)} compatibles={compatibles} "
        f"relacionadas={relacionadas} descartadas={descartadas} coinciden={len(filtradas)} "
        f"nuevas={len(nuevas)} borradas={borradas} cerradas={cerradas} acumuladas={len(todas)} "
        f"familias={familias_log} motivos={motivos_log}"
    )
    if cfg.get("abrir_reporte") and nuevas:
        abrir_en_sistema(REPORTE_PATH)


def _cli(argv):
    """Comandos de diagnostico, auditoria y replay (sin red salvo el normal)."""
    args = list(argv or [])
    if not args:
        return False
    cfg = cargar_config()
    if "--diagnostico" in args:
        print(json.dumps(busqueda.diagnostico(cfg, datos=DATA), ensure_ascii=False, indent=2))
        return True
    if "--auditar" in args:
        limite = 15
        try:
            posicion = args.index("--auditar")
            limite = int(args[posicion + 1])
        except (ValueError, IndexError):
            pass
        for fila in busqueda.informe.auditar(DATA, cfg, limite):
            print(
                f"{fila['porcentaje']:3d} {fila['categoria']:<12} "
                f"[{fila['fuente']}] {fila['titulo']}"
            )
        return True
    if "--replay" in args:
        try:
            posicion = args.index("--replay")
            portal = args[posicion + 1]
            archivo = args[posicion + 2]
            consulta = args[posicion + 3] if len(args) > posicion + 3 else "soporte tecnico"
        except IndexError:
            print("Uso: main.py --replay PORTAL ARCHIVO [CONSULTA]")
            return True
        for oferta in busqueda.informe.replay(portal, archivo, consulta):
            print(json.dumps(oferta, ensure_ascii=False))
        return True
    return False


if __name__ == "__main__":
    try:
        if _cli(sys.argv[1:]):
            raise SystemExit(0)
        main()
    except SystemExit:
        raise
    except Exception:
        import traceback

        registrar("ERROR " + traceback.format_exc().replace("\n", " | "))
        raise
