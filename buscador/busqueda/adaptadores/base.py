"""Interfaz comun de los adaptadores de portal.

Un adaptador solo sabe tres cosas: que URLs pedir, como partir el HTML/JSON y
cuando una pagina ya no aporta nada. No conoce compatibilidad, CSV ni estado
global; el ejecutor se encarga de eso.
"""
import html
import json
import re
from datetime import date, datetime, timedelta

from ..modelo import Oferta, Resultado, Tarea
from ..normalizar import limpiar_texto, normalizar_oferta

ETIQUETAS = re.compile(r"<[^>]+>")
ESPACIOS = re.compile(r"\s+")


class Adaptador:
    """Base de todos los portales."""

    nombre = ""
    prioridad = 50
    pagina_inicial = 1

    def __init__(self):
        self.fecha = date.today()

    # ---------- contrato ----------
    def planificar(self, cfg, estado, fecha):
        """Devuelve las tareas de esta fuente para la corrida."""
        raise NotImplementedError

    def url(self, tarea):
        """URL GET de una tarea (los adaptadores con POST la ignoran)."""
        raise NotImplementedError

    def obtener(self, sesion, tarea):
        """Descarga una tarea; por defecto es un GET a `url()`."""
        return sesion.pedir(self.url(tarea))

    def parsear(self, respuesta, tarea):
        """Convierte la respuesta en un `Resultado` con ofertas normalizadas."""
        raise NotImplementedError

    # ---------- utilidades ----------
    def paginas(self, cfg, defecto=1, clave=None, maximo=20):
        """Lee el limite de paginas de la config, con topes razonables."""
        from ..planificador import _entero

        valor = cfg.get(clave or "max_paginas_por_busqueda", defecto)
        return max(1, min(maximo, _entero(valor, defecto)))

    def consultas(self, cfg):
        """Consultas del dia para esta fuente."""
        from ..planificador import consultas_para

        return consultas_para(cfg, self.nombre, self.fecha)

    def tarea(self, consulta, pagina, ubicacion="", **params):
        """Crea una tarea con la prioridad de la fuente."""
        return Tarea(
            fuente=self.nombre,
            consulta=consulta,
            pagina=pagina,
            ubicacion=ubicacion,
            params=params,
            prioridad=self.prioridad,
        )

    def oferta(self, **campos):
        """Crea y normaliza una oferta; `base` permite resolver URLs relativas."""
        base = campos.pop("base", "")
        oferta = Oferta(fuente=self.nombre, **campos)
        return normalizar_oferta(oferta, base)

    @staticmethod
    def texto(valor):
        """Quita etiquetas, entidades y espacios repetidos."""
        return limpiar_texto(valor)

    def fecha_iso(self, valor):
        """Convierte fechas habituales de los portales a ISO; si no, cadena vacia."""
        texto = self.texto(valor)
        if not texto:
            return ""
        try:
            return datetime.fromisoformat(texto.replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            pass
        # Acepta la fecha aunque venga con iconos o texto alrededor.
        for candidato in re.findall(
            r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b|\b\d{4}-\d{2}-\d{2}\b", texto
        ):
            for formato in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(candidato, formato).date().isoformat()
                except ValueError:
                    continue
        # "Hace 13 horas", "Hace 2 días", "Hace más de 30 días"
        relativo = re.search(
            r"hace\s+(?:m[áa]s de\s+)?(\d+)\s+(hora|d[íi]a|semana|mes)", texto, re.I
        )
        if relativo:
            cantidad = int(relativo.group(1))
            unidad = relativo.group(2).lower()
            dias = {"hora": 0, "día": 1, "dia": 1, "semana": 7, "mes": 30}[unidad]
            return (self.fecha - timedelta(days=cantidad * dias)).isoformat()
        return ""

    @staticmethod
    def json_ld(html_texto):
        """Extrae objetos JobPosting de los bloques JSON-LD, si existen."""
        salida = []
        for bloque in re.findall(
            r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_texto or "",
            re.S | re.I,
        ):
            try:
                datos = json.loads(html.unescape(bloque.strip()))
            except (ValueError, TypeError):
                continue
            candidatos = datos if isinstance(datos, list) else [datos]
            for candidato in candidatos:
                if isinstance(candidato, dict) and candidato.get("@type") == "JobPosting":
                    salida.append(candidato)
                elif isinstance(candidato, dict) and isinstance(candidato.get("@graph"), list):
                    salida.extend(
                        item for item in candidato["@graph"]
                        if isinstance(item, dict) and item.get("@type") == "JobPosting"
                    )
        return salida


def bloque_entre(texto, inicio, fin=None):
    """Devuelve el fragmento entre dos marcas; util para tarjetas sin parser HTML."""
    pos = texto.find(inicio)
    if pos < 0:
        return ""
    pos += len(inicio)
    if fin is None:
        return texto[pos:]
    limite = texto.find(fin, pos)
    return texto[pos:limite] if limite >= 0 else texto[pos:]


def campo(patron, texto, grupo=1, defecto=""):
    """Busca un patron y devuelve el grupo limpio, o el defecto."""
    if hasattr(patron, "search"):
        coincidencia = patron.search(texto or "")
    else:
        coincidencia = re.search(patron, texto or "", re.S | re.I)
    return limpiar_texto(coincidencia.group(grupo)) if coincidencia else defecto


SIN_RESULTADOS = re.compile(
    r"no se encontraron|no hay ofertas|sin resultados|no matching jobs|no results",
    re.I,
)


def sin_resultados(texto):
    """True si la pagina dice explicitamente que no hay ofertas.

    Distingue "la consulta no tiene resultados" de "el layout cambio o el
    portal bloqueo": solo el segundo caso merece una alerta.
    """
    return bool(SIN_RESULTADOS.search(texto or ""))


def vacio(resultado=None, aviso=""):
    """Marca un resultado sin ofertas y con aviso de posible cambio de layout."""
    return Resultado(ofertas=[], aviso=aviso or "sin tarjetas")
