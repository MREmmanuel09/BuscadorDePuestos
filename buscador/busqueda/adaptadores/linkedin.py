"""Adaptador de LinkedIn por el endpoint publico de invitados.

LinkedIn devuelve 25 tarjetas por peticion. Las ubicaciones rotan por dia para
no multiplicar peticiones: con 2 por corrida se cubren las 5 en 3 dias.
"""
import re
import urllib.parse

from ..modelo import Resultado
from ..planificador import _entero, ubicaciones_rotativas
from .base import Adaptador, campo

BASE = "https://www.linkedin.com"
PLANTILLA = (
    BASE
    + "/jobs-guest/jobs/api/seeMoreJobPostings/search"
    "?keywords={kw}&location={loc}&start={start}"
)
TARJETA = re.compile(r"<li>(.*?)</li>", re.S)
TITULO = re.compile(r'class="base-search-card__title">\s*(.*?)\s*</h3>', re.S)
EMPRESA = re.compile(r'class="base-search-card__subtitle">.*?<a[^>]*>\s*(.*?)\s*</a>', re.S)
UBICACION = re.compile(r'class="job-search-card__location">\s*(.*?)\s*</span>', re.S)
ENLACE = re.compile(r'href="(https://[a-z]{2,3}\.linkedin\.com/jobs/view/[^"?]+)')
FECHA = re.compile(r'<time[^>]*datetime="([^"]+)"', re.S)
ID = re.compile(r"/jobs/view/(?:[^/]*-)?(\d+)")


class LinkedIn(Adaptador):
    """Busca por consulta y ubicacion rotativa en el API de invitados."""

    nombre = "LinkedIn"
    prioridad = 0

    def planificar(self, cfg, estado, fecha):
        self.fecha = fecha
        busqueda = cfg.get("busqueda") if isinstance(cfg.get("busqueda"), dict) else {}
        cantidad = _entero(busqueda.get("ubicaciones_por_corrida", 2), 2)
        ubicaciones = ubicaciones_rotativas(
            cfg.get("linkedin_ubicaciones") or [cfg.get("pais") or "Costa Rica"],
            cantidad,
            fecha,
        )
        paginas = self.paginas(cfg, maximo=10)
        return [
            self.tarea(consulta, pagina, ubicacion)
            for consulta in self.consultas(cfg)
            for ubicacion in ubicaciones
            for pagina in range(1, paginas + 1)
        ]

    def url(self, tarea):
        return PLANTILLA.format(
            kw=urllib.parse.quote(tarea.consulta),
            loc=urllib.parse.quote(tarea.ubicacion or "Costa Rica"),
            start=(tarea.pagina - 1) * 25,
        )

    def parsear(self, respuesta, tarea):
        ofertas = []
        vistos = set()
        for bloque in TARJETA.findall(respuesta.texto):
            enlace = campo(ENLACE, bloque)
            titulo = campo(TITULO, bloque)
            if not enlace or not titulo or enlace in vistos:
                continue
            vistos.add(enlace)
            identificador = campo(ID, bloque)
            ofertas.append(
                self.oferta(
                    titulo=titulo,
                    empresa=campo(EMPRESA, bloque),
                    ubicacion=campo(UBICACION, bloque) or tarea.ubicacion,
                    url=enlace,
                    base=BASE,
                    id_externo=identificador,
                    fecha_publicacion=self.fecha_iso(campo(FECHA, bloque)),
                    titulo_crudo=titulo,
                )
            )
        if not TARJETA.search(respuesta.texto):
            return Resultado(
                ofertas=[],
                aviso="LinkedIn: sin tarjetas (posible bloqueo o cambio de layout)",
            )
        return Resultado(ofertas=ofertas)
