"""Adaptador de FindJob24h (cr.findjob24h.com).

El listado es AMP y devuelve lotes de ~36 tarjetas. El parametro `p` no es una
pagina clasica: cada valor devuelve una muestra distinta del catalogo. Se pide
siempre la primera muestra y se continua solo si aporta URLs nuevas.
"""
import re

from ..modelo import Resultado
from .base import Adaptador, campo

BASE = "https://cr.findjob24h.com"
BLOQUE = re.compile(r"<li[^>]*\bid=(\d+)[^>]*>(.*?)</li>", re.S)
ENLACE = re.compile(r'href=(?:"([^"]+)"|\'([^\']+)\'|([^\s>]+))')
TITULO = re.compile(r"<p class=entry-title>\s*<a[^>]*>(.*?)</a>", re.S)
EMPRESA = re.compile(r"<p class=company>\s*<a[^>]*>(.*?)</a>", re.S)
UBICACION = re.compile(r"<div class=location>\s*(.*?)</div>", re.S)
FECHA = re.compile(r"<div class=time>\s*(.*?)</div>", re.S)


class FindJob24h(Adaptador):
    """Busqueda por consulta en el listado AMP de FindJob24h."""

    nombre = "FindJob24h"
    prioridad = 30

    def planificar(self, cfg, estado, fecha):
        self.fecha = fecha
        paginas = self.paginas(cfg)
        return [
            self.tarea(consulta, pagina)
            for consulta in self.consultas(cfg)
            for pagina in range(1, paginas + 1)
        ]

    def url(self, tarea):
        from urllib.parse import quote

        return (
            f"{BASE}/list-job-search?search-query={quote(tarea.consulta)}"
            f"&search-job=1&p={tarea.pagina}"
        )

    def parsear(self, respuesta, tarea):
        ofertas = []
        vistos = set()
        for identificador, bloque in BLOQUE.findall(respuesta.texto):
            enlace = self._enlace(bloque)
            if not enlace or "-job" not in enlace:
                continue
            if enlace in vistos:
                continue
            vistos.add(enlace)
            titulo = campo(TITULO, bloque) or self._titulo_slug(enlace)
            if not titulo:
                continue
            ofertas.append(
                self.oferta(
                    titulo=titulo,
                    empresa=campo(EMPRESA, bloque),
                    ubicacion=self._ubicacion(campo(UBICACION, bloque)),
                    url=enlace,
                    base=BASE + "/",
                    id_externo=identificador,
                    fecha_publicacion=self.fecha_iso(campo(FECHA, bloque)),
                    titulo_crudo=campo(TITULO, bloque),
                )
            )
        if not BLOQUE.search(respuesta.texto):
            return Resultado(ofertas=[], aviso="FindJob24h: sin tarjetas; posible cambio de layout")
        return Resultado(ofertas=ofertas, total_paginas=None)

    @staticmethod
    def _ubicacion(valor):
        """Quita iconos iniciales (el listado usa un emoji de globo)."""
        return re.sub(r"^[^\w]+", "", valor or "").strip()

    @staticmethod
    def _enlace(bloque):
        coincidencia = ENLACE.search(bloque)
        if not coincidencia:
            return ""
        return next((g for g in coincidencia.groups() if g), "")

    @staticmethod
    def _titulo_slug(enlace):
        parte = enlace.rstrip("/").split("/")[-1]
        parte = re.sub(r"-job\d+$", "", parte)
        return parte.replace("-", " ").title()
