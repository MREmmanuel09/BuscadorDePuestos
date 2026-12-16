"""Historial de postulaciones: guarda una ficha de cada puesto al marcarlo.

Cuando una oferta se marca como 'Postulado' (o se guarda a mano), se copia
su informacion (titulo, empresa, ubicacion, fuente, url) y la descripcion
extraida de la pagina a data/postulados.json. Asi, aunque el anuncio
original sea borrado por la empresa, la informacion sigue disponible para
la entrevista.

Solo usa la biblioteca estandar: urllib para descargar la pagina y
html.parser para convertir el HTML en texto legible.
"""

import json
import os
import re
import threading
import urllib.request
from datetime import datetime
from html.parser import HTMLParser

import rutas
from almacen import escribir_json_atomico, leer_json
from texto import clave_url

DATA = rutas.directorio_datos()
POSTULADOS_PATH = os.path.join(DATA, "postulados.json")

# Limites defensivos al leer paginas ajenas
MAX_BYTES = 600_000
MAX_DESCRIPCION = 20_000
AGENTE = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

# Serializa las escrituras del JSON entre hilos (el hilo que descarga
# descripciones y la interfaz pueden escribir a la vez).
_CANDADO = threading.Lock()


# ============================================================
# Lectura de HTML -> texto
# ============================================================
class _TextoVisible(HTMLParser):
    """Extrae el texto visible de un HTML, saltando scripts, estilos y svg."""

    _IGNORAR = {"script", "style", "noscript", "svg", "template", "head"}
    _BLOQUE = {
        "p", "div", "br", "li", "ul", "ol", "tr", "td", "th", "h1", "h2",
        "h3", "h4", "h5", "h6", "section", "article", "header", "footer",
        "table", "blockquote", "dd", "dt",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []
        self._ignorando = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._IGNORAR:
            self._ignorando += 1
        elif tag in self._BLOQUE:
            self.partes.append("\n")

    def handle_endtag(self, tag):
        if tag in self._IGNORAR and self._ignorando:
            self._ignorando -= 1
        elif tag in self._BLOQUE:
            self.partes.append("\n")

    def handle_data(self, data):
        if not self._ignorando:
            self.partes.append(data)

    def texto(self):
        """Une las partes y normaliza espacios y saltos de linea repetidos."""
        crudo = "".join(self.partes)
        crudo = re.sub(r"[ \t\r\f\v]+", " ", crudo)
        crudo = re.sub(r" *\n *", "\n", crudo)
        crudo = re.sub(r"\n{3,}", "\n\n", crudo)
        return crudo.strip()


def _html_a_texto(fragmento):
    """Convierte un fragmento HTML (por ejemplo el de un JSON-LD) en texto plano."""
    if not fragmento:
        return ""
    parser = _TextoVisible()
    try:
        parser.feed(fragmento)
    except Exception:
        return re.sub(r"<[^>]+>", " ", fragmento).strip()
    return parser.texto()


def _descripcion_json_ld(pagina):
    """Busca un JobPosting en los bloques JSON-LD y devuelve su descripcion.

    Muchos portales de empleo incluyen schema.org/JobPosting, que trae la
    descripcion completa del puesto en un campo 'description'.
    """
    for bloque in re.findall(
        r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
        pagina,
        flags=re.S | re.I,
    ):
        try:
            datos = json.loads(bloque.strip())
        except (ValueError, TypeError):
            continue
        pila = [datos]
        while pila:
            nodo = pila.pop()
            if isinstance(nodo, list):
                pila.extend(nodo)
                continue
            if not isinstance(nodo, dict):
                continue
            tipo = nodo.get("@type", "")
            tipos = tipo if isinstance(tipo, list) else [tipo]
            if any("JobPosting" in str(t) for t in tipos):
                descripcion = _html_a_texto(nodo.get("description", ""))
                if descripcion:
                    return descripcion
            pila.extend(v for v in nodo.values() if isinstance(v, (dict, list)))
    return ""


def extraer_descripcion(url, timeout=15):
    """Descarga la pagina de la oferta y devuelve su descripcion como texto.

    Intenta primero el JSON-LD JobPosting y si no hay, usa el texto visible
    de la pagina. Nunca lanza: devuelve '' si no se pudo leer.
    """
    if not url.lower().startswith(("http://", "https://")):
        return ""
    try:
        peticion = urllib.request.Request(url, headers={"User-Agent": AGENTE})
        with urllib.request.urlopen(peticion, timeout=timeout) as respuesta:
            crudo = respuesta.read(MAX_BYTES)
            charset = respuesta.headers.get_content_charset() or "utf-8"
    except Exception:
        return ""
    try:
        pagina = crudo.decode(charset, errors="replace")
    except LookupError:
        pagina = crudo.decode("utf-8", errors="replace")

    descripcion = _descripcion_json_ld(pagina)
    if not descripcion:
        parser = _TextoVisible()
        try:
            parser.feed(pagina)
        except Exception:
            return ""
        descripcion = parser.texto()
    return descripcion[:MAX_DESCRIPCION].strip()


# ============================================================
# Almacen de fichas de postulados
# ============================================================
def cargar_postulados():
    """Lee postulados.json y devuelve {clave_url: ficha}; {} si falta o esta roto."""
    datos = leer_json(POSTULADOS_PATH, {})
    return datos if isinstance(datos, dict) else {}


def _guardar(registros):
    """Escribe el diccionario completo de fichas de forma atomica."""
    os.makedirs(DATA, exist_ok=True)
    escribir_json_atomico(POSTULADOS_PATH, registros, indent=1)


def guardar_postulado(oferta, descripcion=None, notas=None):
    """Crea o actualiza la ficha de una oferta y devuelve el registro guardado.

    Conserva la fecha de la primera vez que se guardo, actualiza los datos
    de la oferta y solo reemplaza la descripcion si se pasa una no vacia.
    """
    clave = clave_url(oferta.get("url", ""))
    if not clave:
        return None
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _CANDADO:
        registros = cargar_postulados()
        ficha = registros.get(clave) or {
            "titulo": "",
            "empresa": "",
            "ubicacion": "",
            "fuente": "",
            "url": oferta.get("url", ""),
            "descripcion": "",
            "notas": "",
            "fecha_guardado": ahora,
        }
        for campo in ("titulo", "empresa", "ubicacion", "fuente", "url"):
            valor = (oferta.get(campo) or "").strip()
            if valor:
                ficha[campo] = valor
        if descripcion:
            ficha["descripcion"] = descripcion
        if notas is not None:
            ficha["notas"] = notas
        ficha["estado"] = (oferta.get("estado_envio") or ficha.get("estado") or "").strip()
        ficha["fecha_actualizado"] = ahora
        registros[clave] = ficha
        _guardar(registros)
    return ficha


def actualizar_postulado(clave, **campos):
    """Actualiza campos sueltos (por ejemplo notas) de una ficha existente."""
    with _CANDADO:
        registros = cargar_postulados()
        ficha = registros.get(clave)
        if not ficha:
            return None
        ficha.update({k: v for k, v in campos.items() if v is not None})
        ficha["fecha_actualizado"] = datetime.now().strftime("%Y-%m-%d %H:%M")
        _guardar(registros)
    return ficha


def eliminar_postulado(clave):
    """Borra la ficha indicada y devuelve True si existia."""
    with _CANDADO:
        registros = cargar_postulados()
        if clave not in registros:
            return False
        del registros[clave]
        _guardar(registros)
    return True
