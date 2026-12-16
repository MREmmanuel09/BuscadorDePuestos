"""Funciones puras y de estado de la interfaz, sin depender de Tkinter.

Viven aqui para poder probarlas sin crear una ventana: filtros, orden,
resumenes, estadisticas, estado de UI, propuestas de palabras desde el CV
y utilidades compartidas por la ventana principal y los dialogos.
"""
import os
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timedelta
from xml.etree import ElementTree

from almacen import escribir_json_atomico, leer_json
from compatibilidad import (
    CATEGORIA_COMPATIBLE,
    CATEGORIA_DESCARTADA,
    CATEGORIA_RELACIONADA,
)
from main import (
    DATA,
    cargar_config,
    cargar_lista_negra,
    cargar_ofertas,
    clave_url,
    guardar_config,
    guardar_lista_negra,
    guardar_ofertas,
    refrescar_reporte,
    registrar,
)
from texto import compilar, sin_acentos
import zonas as zonas_mod

# ---------- Paleta de colores ----------
COLORES = {
    "fondo": "#F4F6F9",
    "encabezado": "#1A5276",
    "acento": "#2E86C1",
    "acento_oscuro": "#1F6F8B",
    "peligro": "#C0392B",
    "verde": "#1E8449",
    "ambar": "#B9770E",
    "texto": "#2C3E50",
    "fila": "#EAF2F8",
    "blanco": "#FFFFFF",
}

UI_STATE_PATH = os.path.join(DATA, "ui_state.json")
VER_CATEGORIAS = {
    "Afines": "Afines",
    "Compatibles": CATEGORIA_COMPATIBLE,
    "Relacionadas": CATEGORIA_RELACIONADA,
    "Todas": "Todas",
}


# ---------- Funciones helper de modulo ----------
def cargar_estado_ui():
    """Lee la geometria, el orden y el panel de filtros de la ultima sesion."""
    datos = leer_json(UI_STATE_PATH, {})
    return datos if isinstance(datos, dict) else {}


def guardar_estado_ui(datos):
    """Guarda el estado visual sin romper la app si el archivo no se puede escribir."""
    try:
        escribir_json_atomico(UI_STATE_PATH, datos, indent=1)
    except Exception:
        pass


def _texto_busqueda(oferta):
    """Texto normalizado donde busca el filtro de la interfaz."""
    return sin_acentos(
        f"{oferta.get('titulo', '')} {oferta.get('ubicacion', '')} "
        f"{oferta.get('empresa', '')} {oferta.get('fuente', '')}"
    )


def es_remota(oferta, palabras_remoto=None):
    """Indica si el titulo o la ubicacion contienen alguna marca de trabajo remoto."""
    return zonas_mod.es_remota(oferta, palabras_remoto)


def en_zona(oferta, zonas, pais=None, ubicaciones_excluidas=None, palabras_remoto=None):
    """Indica si la oferta esta en las zonas del perfil (misma regla que la busqueda)."""
    cfg = {
        "pais": pais,
        "ubicaciones_excluidas": ubicaciones_excluidas,
        "palabras_remoto": palabras_remoto,
    }
    return zonas_mod.en_zona(oferta, zonas, cfg)


# Grupos del perfil donde se buscan palabras nuevas al importar un CV.
GRUPOS_CV = (
    "anclas_puesto",
    "palabras_fuertes",
    "palabras_clave",
    "palabras_contexto",
)
ETIQUETAS_CV = {
    "anclas_puesto": "Anclas de puesto",
    "palabras_fuertes": "Palabras fuertes (x3)",
    "palabras_clave": "Palabras medias (x2)",
    "palabras_contexto": "Contexto (x1)",
}


def proponer_palabras(texto, cfg):
    """Sugiere palabras del perfil que aparecen en un texto libre (CV o resumen).

    Normaliza el texto con sin_acentos y compara cada grupo del cfg
    (anclas_puesto, palabras_fuertes, palabras_clave y palabras_contexto)
    usando compilar, que respeta limites de palabra y admite terminaciones.
    Cada palabra se propone una sola vez, en el primer grupo donde coincide,
    para no repetir las que el cfg ya trae en varias listas. Devuelve siempre
    las cuatro claves, con lista vacia cuando no hay coincidencias.
    """
    cfg = cfg if isinstance(cfg, dict) else {}
    normalizado = sin_acentos(texto or "")
    propuestas = {}
    ya_propuestas = set()
    for grupo in GRUPOS_CV:
        valor = cfg.get(grupo)
        if not isinstance(valor, (list, tuple)):
            valor = []
        palabras = []
        for palabra in valor:
            limpia = sin_acentos(str(palabra)).strip()
            if limpia and limpia not in palabras:
                palabras.append(limpia)
        encontradas = []
        for palabra, patron in zip(palabras, compilar(tuple(palabras))):
            if palabra in ya_propuestas:
                continue
            if patron.search(normalizado):
                ya_propuestas.add(palabra)
                encontradas.append(palabra)
        propuestas[grupo] = encontradas
    return propuestas


def fusionar_palabras(actuales, nuevas):
    """Agrega 'nuevas' al final de 'actuales' sin repetir (ignora tildes).

    Devuelve (lista_fusionada, cantidad_agregada) y conserva el orden original.
    """
    actuales = actuales if isinstance(actuales, (list, tuple)) else []
    nuevas = nuevas if isinstance(nuevas, (list, tuple)) else []
    salida = [str(p).strip() for p in actuales if str(p).strip()]
    vistos = {sin_acentos(p) for p in salida}
    agregadas = 0
    for palabra in nuevas:
        limpia = str(palabra).strip()
        clave = sin_acentos(limpia)
        if limpia and clave not in vistos:
            salida.append(limpia)
            vistos.add(clave)
            agregadas += 1
    return salida, agregadas


def filtrar(ofertas, texto="", estado="Todos", categoria="Todas", compat=None,
            fuentes=None, zonas=None, estados=None, solo_nuevas=False,
            sin_postular=False, solo_remoto=False, hoy=None, palabras_remoto=None,
            familias=None, pais=None, ubicaciones_excluidas=None):
    """Devuelve las ofertas que cumplen todos los filtros pedidos.

    'compat' es el mapa {clave_url: resultado de puntuar}; si falta o la
    categoria es 'Todas', no se filtra por compatibilidad. 'Afines' acepta
    Compatibles y Relacionadas. 'estados' tiene prioridad sobre 'estado' para
    permitir seleccion multiple. 'familias' filtra por enfoque del puesto.
    """
    t = sin_acentos(texto.strip()) if texto else ""
    fuentes = {str(f) for f in fuentes} if fuentes else None
    zonas = list(zonas) if zonas else None
    estados = {str(e) for e in estados} if estados else None
    familias = {str(f) for f in familias} if familias else None
    hoy = hoy or datetime.now().strftime("%Y-%m-%d")
    salida = []
    for o in ofertas:
        if t and t not in _texto_busqueda(o):
            continue
        est = (o.get("estado_envio") or "").strip()
        if estados is not None:
            if est not in estados:
                continue
        else:
            if estado == "Sin estado" and est:
                continue
            if estado in ("Postulado", "Descartado") and est != estado:
                continue
        if sin_postular and est:
            continue
        if solo_nuevas and (o.get("fecha") or "") != hoy:
            continue
        if fuentes and (o.get("fuente") or "") not in fuentes:
            continue
        if zonas and not en_zona(
            o, zonas, pais, ubicaciones_excluidas, palabras_remoto
        ):
            continue
        if solo_remoto and not es_remota(o, palabras_remoto):
            continue
        if categoria != "Todas" and compat is not None:
            info = compat.get(clave_url(o.get("url", ""))) or {}
            actual = info.get("categoria")
            if categoria == "Afines":
                if actual not in (CATEGORIA_COMPATIBLE, CATEGORIA_RELACIONADA):
                    continue
            elif actual != categoria:
                continue
        if familias and compat is not None:
            info = compat.get(clave_url(o.get("url", ""))) or {}
            if info.get("familia") not in familias:
                continue
        salida.append(o)
    return salida


def ordenar(ofertas, criterio="compat", descendente=True, compat=None):
    """Ordena las ofertas por la columna elegida (compat, fecha, titulo...)."""
    def clave(oferta):
        """Valor de orden para una oferta segun el criterio activo."""
        if criterio == "compat":
            info = (compat or {}).get(clave_url(oferta.get("url", ""))) or {}
            return (info.get("porcentaje", 0), oferta.get("fecha") or "")
        if criterio == "enfoque":
            info = (compat or {}).get(clave_url(oferta.get("url", ""))) or {}
            return sin_acentos(info.get("familia") or "")
        if criterio in ("dias", "fecha"):
            return oferta.get("fecha") or ""
        if criterio == "estado":
            return sin_acentos(oferta.get("estado_envio") or "")
        if criterio == "empresa":
            return sin_acentos(oferta.get("empresa") or "")
        if criterio == "fuente":
            return sin_acentos(oferta.get("fuente") or "")
        if criterio == "ubicacion":
            return sin_acentos(oferta.get("ubicacion") or "")
        return sin_acentos(oferta.get("titulo") or "")

    return sorted(ofertas, key=clave, reverse=descendente)


def resumen_ofertas(ofertas, compat=None, cfg=None, hoy=None):
    """Cuenta ofertas por categoria, fuente, zona, enfoque, estado y atajos."""
    cfg = cfg or {}
    hoy = hoy or datetime.now().strftime("%Y-%m-%d")
    categorias = {"compatibles": 0, "relacionadas": 0, "descartadas": 0}
    fuentes = {}
    zonas = {str(zona): 0 for zona in cfg.get("zonas", [])}
    familias = {}
    estados = {"Sin estado": 0, "Postulado": 0, "Descartado": 0}
    nuevas = 0
    remotas = 0
    sin_postular = 0
    for oferta in ofertas:
        info = (compat or {}).get(clave_url(oferta.get("url", ""))) or {}
        categoria = info.get("categoria")
        if categoria == CATEGORIA_COMPATIBLE:
            categorias["compatibles"] += 1
        elif categoria == CATEGORIA_RELACIONADA:
            categorias["relacionadas"] += 1
        elif categoria == CATEGORIA_DESCARTADA:
            categorias["descartadas"] += 1
        familia = info.get("familia")
        if familia:
            familias[familia] = familias.get(familia, 0) + 1
        fuente = (oferta.get("fuente") or "").strip() or "Otra"
        fuentes[fuente] = fuentes.get(fuente, 0) + 1
        for zona in zonas:
            if en_zona(oferta, [zona]):
                zonas[zona] += 1
        estado = (oferta.get("estado_envio") or "").strip()
        etiqueta = estado if estado in ("Postulado", "Descartado") else "Sin estado"
        estados[etiqueta] = estados.get(etiqueta, 0) + 1
        if (oferta.get("fecha") or "") == hoy:
            nuevas += 1
        if es_remota(oferta, cfg.get("palabras_remoto")):
            remotas += 1
        if not estado:
            sin_postular += 1
    return {
        "categorias": categorias,
        "fuentes": fuentes,
        "zonas": zonas,
        "familias": familias,
        "estados": estados,
        "nuevas": nuevas,
        "remotas": remotas,
        "sin_postular": sin_postular,
    }


def aplicar_estado(urls, estado):
    """Asigna 'estado' a las ofertas de las URLs dadas, guarda y devuelve cuantas toco."""
    claves = {clave_url(u) for u in urls}
    ofertas = cargar_ofertas()
    n = 0
    for o in ofertas:
        if clave_url(o.get("url", "")) in claves:
            o["estado_envio"] = estado
            n += 1
    if n:
        guardar_ofertas(ofertas)
        refrescar_reporte(0)
        registrar(f"ESTADO '{estado}' filas={n}")
    return n


def restaurar_negra(urls):
    """Quita las URLs dadas de la lista negra, guarda y devuelve cuantas se restauraron."""
    claves = {clave_url(u) for u in urls}
    negra = cargar_lista_negra()
    n = 0
    for k in claves:
        if k in negra:
            negra.pop(k)
            n += 1
    if n:
        guardar_lista_negra(negra)
        registrar(f"NEGRA restauradas={n}")
    return n


def python_consola():
    """Devuelve la ruta de python.exe (evita pythonw.exe) para lanzar subprocess con consola."""
    exe = sys.executable or ""
    if exe.lower().endswith("pythonw.exe"):
        candidato = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.exists(candidato):
            return candidato
    return exe or "python"


def dias_de(fecha, hoy):
    """Dias transcurridos entre 'fecha' y 'hoy' (YYYY-MM-DD); None si no se pueden leer."""
    try:
        return (datetime.strptime(hoy, "%Y-%m-%d") - datetime.strptime(fecha, "%Y-%m-%d")).days
    except Exception:
        return None


def calcular_estadisticas(ofertas, hoy=None, compat=None):
    """Resume las ofertas para la ventana de estadisticas.

    Recibe la lista de ofertas, 'hoy' opcional (YYYY-MM-DD) y el mapa de
    compatibilidad {clave_url: resultado}. Devuelve un dict con 'total',
    'estados' (postuladas/descartadas/sin_estado), 'por_dia' (ultimos 7 dias),
    'fuentes' (ordenadas de mayor a menor) y 'categorias' (compatibles,
    relacionadas, descartadas).
    """
    if not hoy:
        hoy = datetime.now().strftime("%Y-%m-%d")
    estados = {"postuladas": 0, "descartadas": 0, "sin_estado": 0}
    categorias = {"compatibles": 0, "relacionadas": 0, "descartadas": 0}
    familias = {}
    por_fecha = {}
    fuentes = {}
    for o in ofertas:
        est = (o.get("estado_envio") or "").strip()
        if est == "Postulado":
            estados["postuladas"] += 1
        elif est == "Descartado":
            estados["descartadas"] += 1
        else:
            estados["sin_estado"] += 1
        fecha = (o.get("fecha") or "").strip()
        if fecha:
            por_fecha[fecha] = por_fecha.get(fecha, 0) + 1
        fuente = (o.get("fuente") or "").strip() or "Otra"
        fuentes[fuente] = fuentes.get(fuente, 0) + 1
        if compat is not None:
            info = compat.get(clave_url(o.get("url", ""))) or {}
            cat = info.get("categoria")
            if cat == CATEGORIA_COMPATIBLE:
                categorias["compatibles"] += 1
            elif cat == CATEGORIA_RELACIONADA:
                categorias["relacionadas"] += 1
            elif cat == CATEGORIA_DESCARTADA:
                categorias["descartadas"] += 1
            familia = info.get("familia")
            if familia:
                familias[familia] = familias.get(familia, 0) + 1
    base = datetime.strptime(hoy, "%Y-%m-%d")
    por_dia = []
    for i in range(6, -1, -1):
        dia = (base - timedelta(days=i)).strftime("%Y-%m-%d")
        por_dia.append((dia, por_fecha.get(dia, 0)))
    fuentes_ordenadas = sorted(fuentes.items(), key=lambda kv: (-kv[1], kv[0]))
    familias_ordenadas = sorted(familias.items(), key=lambda kv: (-kv[1], kv[0]))
    return {"total": len(ofertas), "estados": estados, "por_dia": por_dia,
            "fuentes": fuentes_ordenadas, "familias": familias_ordenadas,
            "categorias": categorias}


def guardar_config_parcial(actualizacion):
    """Fusiona las claves de 'actualizacion' en config.json y lo guarda."""
    datos = cargar_config()
    datos.update(actualizacion)
    return guardar_config(datos)


# Claves que nunca viajan en un perfil exportado: secretos y datos de la maquina.
CLAVES_LOCALES = ("correo",)


def perfil_exportable(cfg):
    """Devuelve el perfil sin datos locales ni secretos (por ejemplo el correo)."""
    cfg = cfg if isinstance(cfg, dict) else {}
    return {clave: valor for clave, valor in cfg.items() if clave not in CLAVES_LOCALES}


def fusionar_perfil(actual, importado):
    """Fusiona un perfil importado conservando lo local (correo, version).

    Los valores del perfil importado reemplazan a los locales, salvo las
    claves que nunca se comparten. Devuelve el diccionario combinado.
    """
    actual = dict(actual or {})
    importado = importado if isinstance(importado, dict) else {}
    for clave, valor in importado.items():
        if clave in CLAVES_LOCALES or clave == "config_version":
            continue
        actual[clave] = valor
    return actual


def guardar_perfil(ruta, cfg):
    """Escribe el perfil exportable en 'ruta' de forma atomica."""
    return escribir_json_atomico(ruta, perfil_exportable(cfg), indent=1)


def leer_perfil(ruta):
    """Lee un perfil exportado; None si el archivo no es un objeto JSON."""
    datos = leer_json(ruta, None)
    return datos if isinstance(datos, dict) else None


def _texto_pdf(ruta):
    """Extrae el texto de un PDF con pypdf (extra 'cv') o el comando pdftotext."""
    try:
        from pypdf import PdfReader
    except ImportError:
        PdfReader = None
    if PdfReader is not None:
        lector = PdfReader(ruta)
        return "\n".join(
            (pagina.extract_text() or "") for pagina in lector.pages
        ).strip()
    if shutil.which("pdftotext"):
        proceso = subprocess.run(
            ["pdftotext", "-layout", ruta, "-"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if proceso.returncode == 0:
            return proceso.stdout.strip()
    raise ValueError(
        "Para leer PDF instala pypdf: pip install \".[cv]\" "
        "(o pega el texto del CV a mano)."
    )


def _texto_docx(ruta):
    """Extrae los parrafos de un .docx usando solo la biblioteca estandar."""
    espacio = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(ruta) as paquete:
        xml = paquete.read("word/document.xml")
    raiz = ElementTree.fromstring(xml)
    parrafos = []
    for parrafo in raiz.iter(espacio + "p"):
        texto = "".join(nodo.text or "" for nodo in parrafo.iter(espacio + "t"))
        parrafos.append(texto)
    return "\n".join(parrafos).strip()


def leer_cv(ruta):
    """Devuelve el texto de un CV en .txt/.md, .pdf o .docx.

    PDF necesita pypdf (extra 'cv') o el comando pdftotext; DOCX se lee con
    la biblioteca estandar. Lanza ValueError con un mensaje claro si el
    formato no se puede leer.
    """
    ruta = str(ruta or "")
    if not ruta or not os.path.isfile(ruta):
        raise ValueError("El archivo no existe.")
    extension = os.path.splitext(ruta)[1].lower()
    if extension == ".pdf":
        return _texto_pdf(ruta)
    if extension == ".docx":
        return _texto_docx(ruta)
    with open(ruta, encoding="utf-8-sig", errors="replace") as f:
        return f.read().strip()


def datetime_hoy():
    """Devuelve la fecha de hoy en formato YYYY-MM-DD."""
    return datetime.now().strftime("%Y-%m-%d")
