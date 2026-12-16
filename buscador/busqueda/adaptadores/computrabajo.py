"""Adaptador de Computrabajo Costa Rica.

Las tarjetas del listado traen titulo, empresa, ubicacion y fecha en HTML
plano. El titulo se toma del enlace, no del slug, para conservar tildes y
mayusculas.
"""
import re
import urllib.parse

from ..modelo import Resultado
from .base import Adaptador, campo, sin_resultados

BASE = "https://cr.computrabajo.com"
TARJETA = re.compile(r"<article[^>]*class=\"[^\"]*box_offer[^\"]*\"[^>]*>.*?</article>", re.S)
ENLACE = re.compile(r'href="(/ofertas-de-trabajo/oferta-de-trabajo-de-[^"#]+)')
TITULO = re.compile(r"<h2[^>]*>.*?<a[^>]*>(.*?)</a>", re.S)
EMPRESA = re.compile(r"offer-grid-article-company-url[^>]*>(.*?)</a>", re.S)
UBICACION = re.compile(r'<p class="fs16 fc_base mt5">\s*<span class="mr10">(.*?)</span>', re.S)
FECHA = re.compile(r'<p class="fs13 fc_aux mt15">(.*?)</p>', re.S)
ID = re.compile(r"data-id=['\"]([^'\"]+)")


class Computrabajo(Adaptador):
    """Busqueda por consulta y pagina en Computrabajo."""

    nombre = "Computrabajo"
    prioridad = 10

    def planificar(self, cfg, estado, fecha):
        self.fecha = fecha
        paginas = self.paginas(cfg)
        return [
            self.tarea(consulta, pagina)
            for consulta in self.consultas(cfg)
            for pagina in range(1, paginas + 1)
        ]

    def url(self, tarea):
        slug = urllib.parse.quote(tarea.consulta.strip().replace(" ", "-"))
        url = f"{BASE}/trabajo-de-{slug}"
        if tarea.pagina > 1:
            url += f"?p={tarea.pagina}"
        return url

    def parsear(self, respuesta, tarea):
        ofertas = []
        vistos = set()
        bloques = TARJETA.findall(respuesta.texto)
        if not bloques:
            # Compatibilidad con listados antiguos o reducidos: se conserva el
            # enlace aunque falte la tarjeta completa.
            for ruta in ENLACE.findall(respuesta.texto):
                if ruta in vistos:
                    continue
                vistos.add(ruta)
                ofertas.append(
                    self.oferta(
                        titulo=self._titulo_slug(ruta),
                        url=ruta,
                        base=BASE,
                        titulo_crudo="",
                    )
                )
            if not ofertas:
                if sin_resultados(respuesta.texto):
                    return Resultado(ofertas=[])
                return Resultado(ofertas=[], aviso="Computrabajo: sin tarjetas; posible cambio de layout")
            return Resultado(ofertas=ofertas)
        for bloque in bloques:
            coincidencia = ENLACE.search(bloque)
            if not coincidencia:
                continue
            ruta = coincidencia.group(1)
            if ruta in vistos:
                continue
            titulo = campo(TITULO, bloque)
            if not titulo:
                continue
            vistos.add(ruta)
            identificador = campo(ID, bloque)
            ofertas.append(
                self.oferta(
                    titulo=titulo,
                    empresa=campo(EMPRESA, bloque),
                    ubicacion=campo(UBICACION, bloque),
                    url=ruta,
                    base=BASE,
                    id_externo=identificador,
                    fecha_publicacion=self.fecha_iso(campo(FECHA, bloque)),
                    titulo_crudo=titulo,
                )
            )
        return Resultado(ofertas=ofertas)

    @staticmethod
    def _titulo_slug(ruta):
        """Titulo de respaldo a partir del slug cuando no hay tarjeta."""
        texto = ruta.replace("/ofertas-de-trabajo/oferta-de-trabajo-de-", "")
        texto = re.sub(r"-[0-9A-F]{32}$", "", texto)
        if "-en-" in texto:
            texto = texto.rsplit("-en-", 1)[0]
        return texto.replace("-", " ").title()

