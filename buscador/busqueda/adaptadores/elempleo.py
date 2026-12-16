"""Adaptador de elempleo Costa Rica.

El listado se sirve por una API JSON protegida con un token anti-falsificacion
y cookies. Se obtiene el token una vez por corrida desde la pagina publica de
resultados y se reutiliza en los POST; si el portal lo invalida, se refresca.
"""
import html
import json
import math
import re
import urllib.parse

from ..http import ErrorHTTP
from ..modelo import Resultado
from ..planificador import _entero
from .base import Adaptador

BASE = "https://www.elempleo.com"
BUSCAR = BASE + "/cr/ofertas-empleo/"
API = BASE + "/cr/api/joboffers/findbyfilter"
TOKEN = re.compile(
    r'js-search-api-token.*?name="__RequestVerificationToken"[^>]*value="([^"]+)"',
    re.S,
)
INIT = re.compile(r'data-init-filters="([^"]+)"', re.S)


def _lista_ofertas(datos):
    """Encuentra la lista de ofertas dentro de la respuesta JSON."""
    if isinstance(datos, list):
        return [d for d in datos if isinstance(d, dict)]
    if not isinstance(datos, dict):
        return []
    for clave in ("jobOffers", "data", "results", "offers", "items"):
        valor = datos.get(clave)
        if isinstance(valor, list) and any(
            isinstance(item, dict) and (item.get("title") or item.get("jobOfferUrl"))
            for item in valor
        ):
            return valor
    for valor in datos.values():
        encontrada = _lista_ofertas(valor)
        if encontrada:
            return encontrada
    return []


def _texto(valor):
    """Extrae un texto de un campo que puede ser cadena u objeto."""
    if isinstance(valor, dict):
        for clave in ("name", "nombre", "description", "value"):
            if valor.get(clave):
                return str(valor[clave])
        return ""
    return str(valor or "")


class Elempleo(Adaptador):
    """Busqueda por consulta contra la API JSON de elempleo."""

    nombre = "elempleo"
    prioridad = 40

    def __init__(self):
        super().__init__()
        self._token = ""
        self._filtros = {}
        self._referer = BUSCAR

    def planificar(self, cfg, estado, fecha):
        self.fecha = fecha
        busqueda = cfg.get("busqueda") if isinstance(cfg.get("busqueda"), dict) else {}
        paginas = max(
            1,
            min(10, _entero(busqueda.get("max_paginas_elempleo", 2), 2)),
        )
        return [
            self.tarea(consulta, pagina)
            for consulta in self.consultas(cfg)
            for pagina in range(1, paginas + 1)
        ]

    def url(self, tarea):
        return API

    def preparar(self, sesion, tarea):
        """Obtiene token, cookies y filtros base desde la pagina publica."""
        if self._token and self._filtros:
            return
        consulta = urllib.parse.quote(tarea.consulta)
        self._referer = f"{BUSCAR}?trabajo={consulta}"
        respuesta = sesion.pedir(self._referer)
        coincidencia = TOKEN.search(respuesta.texto)
        if not coincidencia:
            raise ErrorHTTP("elempleo: no se encontro el token anti-falsificacion")
        self._token = html.unescape(coincidencia.group(1))
        inicial = INIT.search(respuesta.texto)
        filtros = {}
        if inicial:
            try:
                filtros = json.loads(html.unescape(inicial.group(1)))
            except ValueError:
                filtros = {}
        if not isinstance(filtros, dict):
            filtros = {}
        filtros.setdefault("pageSize", 50)
        filtros.setdefault("sortExpression", "PublishDate_Desc")
        filtros.setdefault("sortBy", "20")
        self._filtros = filtros

    def obtener(self, sesion, tarea):
        self.preparar(sesion, tarea)
        cuerpo = dict(self._filtros)
        cuerpo.update(
            {
                "query": tarea.consulta,
                "pageIndex": tarea.pagina,
                "pageSize": int(cuerpo.get("pageSize", 50) or 50),
            }
        )
        datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
        cabeceras = {
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
            "__RequestVerificationToken": self._token,
            "X-Requested-With": "XMLHttpRequest",
            "Referer": self._referer,
        }
        try:
            return sesion.pedir(self.url(tarea), metodo="POST", datos=datos, cabeceras=cabeceras)
        except ErrorHTTP as error:
            if error.codigo not in (401, 403):
                raise
            # El token pudo vencer: se refresca una sola vez.
            self._token = ""
            self._filtros = {}
            self.preparar(sesion, tarea)
            cabeceras["__RequestVerificationToken"] = self._token
            return sesion.pedir(self.url(tarea), metodo="POST", datos=datos, cabeceras=cabeceras)

    def parsear(self, respuesta, tarea):
        try:
            datos = json.loads(respuesta.texto)
        except (ValueError, TypeError):
            return Resultado(ofertas=[], aviso="elempleo: respuesta JSON invalida")
        lista = _lista_ofertas(datos)
        if not lista:
            return Resultado(ofertas=[], aviso="elempleo: respuesta sin ofertas o API cambiada")
        ofertas = []
        vistos = set()
        for item in lista:
            if not isinstance(item, dict):
                continue
            titulo = self.texto(item.get("title") or item.get("name"))
            enlace = (
                item.get("jobOfferUrl")
                or item.get("url")
                or item.get("link")
                or ""
            )
            if isinstance(enlace, dict):
                enlace = enlace.get("url") or enlace.get("href") or ""
            if not titulo or not enlace:
                continue
            if enlace in vistos:
                continue
            vistos.add(enlace)
            empresa = (
                item.get("companyName")
                or item.get("company")
                or item.get("companyTitle")
                or ""
            )
            ciudad = (
                item.get("city")
                or item.get("cityName")
                or item.get("location")
                or ""
            )
            identificador = str(item.get("id") or item.get("jobOfferId") or "")
            ofertas.append(
                self.oferta(
                    titulo=titulo,
                    empresa=_texto(empresa),
                    ubicacion=_texto(ciudad),
                    url=enlace,
                    base=BASE,
                    id_externo=identificador,
                    fecha_publicacion=self.fecha_iso(
                        item.get("publishDate") or item.get("date") or ""
                    ),
                    titulo_crudo=titulo,
                    meta={"empresa": _texto(empresa)},
                )
            )
        total = self._total_paginas(datos, len(lista), tarea)
        return Resultado(ofertas=ofertas, total_paginas=total)

    @staticmethod
    def _total_paginas(datos, encontradas, tarea):
        info = datos.get("paginationInfo") if isinstance(datos, dict) else None
        info = info if isinstance(info, dict) else datos if isinstance(datos, dict) else {}
        for clave in ("totalPages", "total_pages", "pageCount"):
            try:
                valor = int(info.get(clave))
                if valor > 0:
                    return valor
            except (TypeError, ValueError, AttributeError):
                continue
        try:
            total = int(info.get("totalRecords") or info.get("total") or 0)
            tamano = int(info.get("pageSize") or 50)
            if total and tamano:
                return max(1, math.ceil(total / tamano))
        except (TypeError, ValueError, AttributeError):
            pass
        return None
