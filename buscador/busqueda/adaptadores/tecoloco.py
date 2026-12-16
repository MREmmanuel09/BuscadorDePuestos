"""Adaptador de Tecoloco Costa Rica.

El listado publico trae tarjetas `.job-card` con id, titulo, empresa,
ubicacion y fecha de expiracion. No se descarga el detalle de cada oferta:
el listado ya contiene la URL publica que consume el CSV.
"""
import re
import urllib.parse

from ..modelo import Resultado
from ..planificador import _entero
from .base import Adaptador, campo, sin_resultados

BASE = "https://www.tecoloco.co.cr"
TARJETA = re.compile(r'<div class="job-card">(.*?)(?=<div class="job-card">|<!-- Mobile -->|$)', re.S)
TITULO = re.compile(r'<h2[^>]*class="title"[^>]*>.*?<a[^>]*>(.*?)</a>', re.S)
EMPRESA = re.compile(r'<span class="subtitle">(.*?)</span>', re.S)
UBICACION = re.compile(
    r'<span class="sub-subtitle">\s*<i class="map-point"></i>(.*?)</span>\s*<span class="divider">',
    re.S,
)
EXPIRA = re.compile(r'<i class="clock"></i>\s*Expira en:\s*([0-9/]+)', re.S)
ENLACE = re.compile(r'href=[\'"](/\d+/[^\'"]+\.aspx)[\'"]')
ID = re.compile(r'(?:data-job-id|jobId)="?(\d+)')


class Tecoloco(Adaptador):
    """Busqueda por consulta y pagina en el listado de Tecoloco."""

    nombre = "Tecoloco"
    prioridad = 50

    def planificar(self, cfg, estado, fecha):
        self.fecha = fecha
        busqueda = cfg.get("busqueda") if isinstance(cfg.get("busqueda"), dict) else {}
        paginas = max(
            1,
            min(10, _entero(busqueda.get("max_paginas_tecoloco", 2), 2)),
        )
        return [
            self.tarea(consulta, pagina)
            for consulta in self.consultas(cfg)
            for pagina in range(1, paginas + 1)
        ]

    def url(self, tarea):
        consulta = urllib.parse.quote(tarea.consulta)
        return f"{BASE}/empleos?Keywords={consulta}&Page={tarea.pagina}"

    def parsear(self, respuesta, tarea):
        ofertas = []
        vistos = set()
        for bloque in TARJETA.findall(respuesta.texto):
            enlace = campo(ENLACE, bloque)
            titulo = campo(TITULO, bloque)
            if not enlace or not titulo:
                continue
            if enlace in vistos:
                continue
            vistos.add(enlace)
            identificador = campo(ID, bloque)
            ofertas.append(
                self.oferta(
                    titulo=titulo,
                    empresa=campo(EMPRESA, bloque),
                    ubicacion=campo(UBICACION, bloque),
                    url=enlace,
                    base=BASE,
                    id_externo=identificador,
                    fecha_publicacion="",
                    titulo_crudo=titulo,
                    meta={"expira": self.fecha_iso(campo(EXPIRA, bloque))},
                )
            )
        if not TARJETA.search(respuesta.texto):
            if sin_resultados(respuesta.texto):
                return Resultado(ofertas=[])
            return Resultado(ofertas=[], aviso="Tecoloco: sin tarjetas; posible cambio de layout")
        return Resultado(ofertas=ofertas)
