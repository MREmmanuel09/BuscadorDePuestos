"""Adaptador de Trabajo.org: paginas por zona con tarjetas job-item."""
import html
import re

from ..modelo import Resultado
from ..normalizar import limpiar_texto
from ..planificador import _entero
from texto import sin_acentos

from .base import Adaptador, campo, sin_resultados

BASE = "https://cr.trabajo.org"
BLOQUE = re.compile(r'<li[^>]*class="[^"]*job-item[^"]*"[^>]*>.*?</li>', re.S)
ENLACE = re.compile(r'data-url="([^"]+)"')
TITULO_ATTR = re.compile(r'title="([^"]*)"')
TITULO = re.compile(r"<h2[^>]*>\s*<a[^>]*>(.*?)</a>", re.S)
EMPRESA = re.compile(r'lnr-briefcase[^>]*></i>\s*(.*?)\s*</span>', re.S)
UBICACION = re.compile(r'lnr-map-marker[^>]*></i>\s*(.*?)\s*</span>', re.S)


def _slug(zona):
    return sin_acentos(str(zona)).strip().replace(" ", "-")


class TrabajoOrg(Adaptador):
    """Recorre las zonas del perfil, no el catalogo de consultas."""

    nombre = "Trabajo.org"
    prioridad = 20

    def planificar(self, cfg, estado, fecha):
        self.fecha = fecha
        paginas = max(
            1,
            min(30, _entero(cfg.get("max_paginas_trabajo_org", 8), 8)),
        )
        tareas = []
        slugs = set()
        for zona in cfg.get("zonas") or []:
            slug = _slug(zona)
            if not slug or slug in slugs:
                continue
            slugs.add(slug)
            for pagina in range(1, paginas + 1):
                tareas.append(self.tarea(str(zona).strip(), pagina, str(zona).strip()))
        return tareas

    def url(self, tarea):
        slug = _slug(tarea.consulta)
        url = f"{BASE}/empleo-en-{slug}"
        if tarea.pagina > 1:
            url += f"?page={tarea.pagina}"
        return url

    def parsear(self, respuesta, tarea):
        ofertas = []
        vistos = set()
        for bloque in BLOQUE.findall(respuesta.texto):
            enlace = campo(ENLACE, bloque)
            if not enlace or enlace in vistos:
                continue
            titulo = campo(TITULO, bloque)
            if not titulo:
                atributo = campo(TITULO_ATTR, bloque)
                if atributo:
                    titulo = limpiar_texto(html.unescape(atributo).rsplit(" en ", 1)[0])
            if not titulo:
                continue
            vistos.add(enlace)
            ofertas.append(
                self.oferta(
                    titulo=titulo,
                    empresa=campo(EMPRESA, bloque),
                    ubicacion=campo(UBICACION, bloque) or str(tarea.ubicacion).title(),
                    url=enlace,
                    base=BASE,
                    titulo_crudo=titulo,
                )
            )
        if not BLOQUE.search(respuesta.texto):
            if sin_resultados(respuesta.texto):
                return Resultado(ofertas=[])
            return Resultado(ofertas=[], aviso="Trabajo.org: sin tarjetas o acceso bloqueado")
        return Resultado(ofertas=ofertas)
