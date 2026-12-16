"""Normalizacion de textos, URLs y claves de deduplicacion.

La regla de oro: la URL que se guarda en el CSV debe abrir la oferta; la clave
de estado puede ser mas agresiva. Por eso se separan `url_canonica` (limpia
parametros de seguimiento, conserva el identificador) y `clave_url` (minusculas
para comparar).
"""
import html
import re
import urllib.parse

from .modelo import Oferta
from texto import sin_acentos

ETIQUETAS = re.compile(r"<[^>]+>")
ESPACIOS = re.compile(r"\s+")
SUFIJOS_EMPRESA = (
    "s.a.", "s.a", "s.a. de c.v.", "s de rl", "s. de r.l.", "s.r.l.", "srl",
    "sas", "ltda", "limitada", "inc.", "inc", "corp.", "corp", "llc",
    "c.v.", "sa de cv", "sociedad anonima", "sociedad de responsabilidad limitada",
)


def limpiar_texto(valor: object) -> str:
    """Quita etiquetas HTML, decodifica entidades y colapsa espacios."""
    texto = ETIQUETAS.sub(" ", str(valor or ""))
    return html.unescape(ESPACIOS.sub(" ", texto)).strip()


def titulo_limpio(valor: object) -> str:
    """Limpia un titulo sin cambiar tildes ni mayusculas."""
    return limpiar_texto(valor).strip(" -|")


def empresa_limpia(valor: object) -> str:
    """Limpia una empresa para mostrarla."""
    return limpiar_texto(valor).strip(" -|")


def url_canonica(url: object, base: str = "") -> str:
    """Devuelve una URL absoluta sin fragmento ni parametros de seguimiento.

    Los seis portales identifican la oferta en la ruta; los parametros son
    campañas, filtros o `?trabajo=`. Se eliminan para que la misma oferta no
    cambie de clave entre corridas.
    """
    texto = str(url or "").strip()
    if not texto:
        return ""
    if base:
        texto = urllib.parse.urljoin(base, texto)
    if texto.startswith("//"):
        texto = "https:" + texto
    partes = urllib.parse.urlsplit(texto)
    if not partes.scheme or not partes.netloc:
        return texto
    ruta = partes.path.rstrip("/") or "/"
    return urllib.parse.urlunsplit(
        (partes.scheme.lower(), partes.netloc.lower(), ruta, "", "")
    )


def clave_url(url: object) -> str:
    """Clave de comparacion de URLs: canonica y en minusculas."""
    return url_canonica(url).lower()


def titulo_normalizado(valor: object) -> str:
    """Titulo sin tildes, puntuacion ni espacios repetidos, para comparar."""
    texto = sin_acentos(titulo_limpio(valor))
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    return ESPACIOS.sub(" ", texto).strip()


def empresa_normalizada(valor: object) -> str:
    """Empresa sin sufijos legales, solo para la clave de deduplicacion."""
    texto = sin_acentos(empresa_limpia(valor))
    texto = re.sub(r"[^a-z0-9\s.]", " ", texto)
    texto = ESPACIOS.sub(" ", texto).strip()
    for sufijo in SUFIJOS_EMPRESA:
        if texto.endswith(" " + sufijo):
            texto = texto[: -(len(sufijo) + 1)].strip()
            break
    return texto


def ubicacion_normalizada(valor: object) -> str:
    """Ubicacion sin tildes, comas repetidas ni espacios sobrantes."""
    texto = sin_acentos(limpiar_texto(valor))
    texto = re.sub(r"\s*[,;/|]\s*", ", ", texto)
    return texto.strip(" ,")


def clave_difusa(oferta: Oferta) -> tuple[str, ...] | None:
    """Clave conservadora para detectar el mismo puesto en otra fuente.

    Se exige titulo y empresa (o titulo y ubicacion si no hay empresa). No se
    fusionan titulos distintos aunque compartan ciudad.
    """
    titulo = titulo_normalizado(oferta.titulo)
    if not titulo:
        return None
    empresa = empresa_normalizada(oferta.empresa)
    ubicacion = ubicacion_normalizada(oferta.ubicacion)
    if empresa:
        return (titulo, empresa, ubicacion)
    if ubicacion:
        return (titulo, ubicacion)
    return None


def normalizar_oferta(oferta: Oferta, base: str = "") -> Oferta:
    """Limpia los campos de una oferta y canonicaliza su URL."""
    oferta.titulo_crudo = oferta.titulo_crudo or oferta.titulo
    oferta.titulo = titulo_limpio(oferta.titulo)
    oferta.empresa = empresa_limpia(oferta.empresa)
    oferta.ubicacion = limpiar_texto(oferta.ubicacion)
    oferta.url = url_canonica(oferta.url, base)
    return oferta


PRIORIDAD_FUENTE = {
    "LinkedIn": 0,
    "Computrabajo": 1,
    "Trabajo.org": 2,
    "elempleo": 3,
    "Tecoloco": 4,
    "FindJob24h": 5,
}


def deduplicar(ofertas):
    """Fusiona duplicados conservando la fuente de mayor prioridad.

    Compara primero por URL canonica y luego por una clave difusa conservadora
    (titulo + empresa + ubicacion). Al fusionar completa campos vacios, pero no
    reemplaza el titulo ni la URL de la oferta conservada.
    """
    ordenadas = sorted(
        ofertas,
        key=lambda o: (
            PRIORIDAD_FUENTE.get(o.get("fuente", ""), 99),
            str(o.get("url", "")),
        ),
    )
    salida = []
    por_url = {}
    por_clave = {}
    for oferta in ordenadas:
        url = clave_url(oferta.get("url"))
        if url and url in por_url:
            _completar(por_url[url], oferta)
            continue
        original = Oferta(
            titulo=str(oferta.get("titulo", "")),
            empresa=str(oferta.get("empresa", "")),
            ubicacion=str(oferta.get("ubicacion", "")),
            url=str(oferta.get("url", "")),
            fuente=str(oferta.get("fuente", "")),
        )
        clave = clave_difusa(original)
        if clave is not None and clave in por_clave:
            _completar(por_clave[clave], oferta)
            continue
        if url:
            por_url[url] = oferta
        if clave is not None:
            por_clave[clave] = oferta
        salida.append(oferta)
    return salida


def _completar(destino, origen):
    """Copia campos vacios de la oferta duplicada."""
    for clave in ("empresa", "ubicacion", "fecha_publicacion", "modalidad"):
        if not destino.get(clave) and origen.get(clave):
            destino[clave] = origen[clave]
    if not destino.get("id_externo") and origen.get("id_externo"):
        destino["id_externo"] = origen["id_externo"]
