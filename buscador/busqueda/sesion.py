"""Sesion HTTP de un host: rate limit, reintentos y circuit breaker.

Los adaptadores no usan esta clase directamente: el ejecutor crea una sesion
por fuente y les pasa `pedir`.
"""
import gzip
import http.cookiejar
import random
import time
import urllib.error
import urllib.request

from .http_base import (
    CABECERAS_BASE,
    CTX,
    Bloqueo,
    CircuitoAbierto,
    ErrorHTTP,
    ErrorRed,
    Respuesta,
    _retry_after,
)


class Sesion:
    """Sesion HTTP de un host, con estado de rate limit y circuit breaker."""

    def __init__(
        self,
        nombre,
        cfg=None,
        *,
        dormir=time.sleep,
        reloj=time.monotonic,
        azar=None,
        cache=None,
        timeout=None,
        reintentos=None,
        rate=None,
        max_fallos=3,
        max_bloqueos=2,
    ):
        cfg = cfg or {}
        self.nombre = nombre
        self.dormir = dormir
        self.reloj = reloj
        self.azar = azar or random.Random()
        self.rate = max(0.0, float(rate if rate is not None else cfg.get("peticiones_por_segundo", 1.0)))
        self.timeout = float(timeout if timeout is not None else cfg.get("timeout_segundos", 30))
        self.reintentos = max(1, int(reintentos if reintentos is not None else cfg.get("reintentos", 3)))
        self.max_fallos = max(1, int(max_fallos))
        self.max_bloqueos = max(1, int(max_bloqueos))
        self.cache = cache
        self.ultima = 0.0
        self.fallos = 0
        self.bloqueos = 0
        self.peticiones = 0
        self.bytes = 0
        self.codigos = {}
        self.latencia = 0.0
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.cookies),
            urllib.request.HTTPSHandler(context=CTX),
        )
        self.memoria = {}
        self.contexto = {}

    # ---------- utilidades internas ----------
    def _esperar(self):
        """Aplica el limite por host antes de cada intento."""
        if self.rate <= 0:
            return
        ahora = self.reloj()
        objetivo = self.ultima + (1.0 / self.rate)
        if ahora < objetivo:
            self.dormir(objetivo - ahora)
        self.ultima = self.reloj()

    def _dormir_reintento(self, intento, extra=0.0):
        espera = min(30.0, 1.5 * (2 ** (intento - 1))) + self.azar.uniform(0, 0.3)
        self.dormir(min(30.0, max(espera, extra)))

    def _decodificar(self, datos, cabeceras):
        """Decodifica el cuerpo segun Content-Encoding y charset."""
        if (cabeceras or {}).get("Content-Encoding", "").lower() == "gzip":
            try:
                datos = gzip.decompress(datos)
            except OSError:
                pass
        charset = "utf-8"
        tipo = (cabeceras or {}).get("Content-Type", "")
        if "charset=" in tipo:
            charset = tipo.split("charset=", 1)[1].split(";", 1)[0].strip() or "utf-8"
        try:
            return datos.decode(charset, "replace")
        except LookupError:
            return datos.decode("utf-8", "replace")

    def _registrar(self, codigo, tamano, latencia):
        self.peticiones += 1
        self.bytes += tamano
        self.latencia += latencia
        self.codigos[codigo] = self.codigos.get(codigo, 0) + 1

    def _cache_key(self, metodo, url, datos):
        return (metodo.upper(), url, datos or b"")

    # ---------- API publica ----------
    def pedir(self, url, metodo="GET", datos=None, cabeceras=None, permitir_404=True):
        """Descarga una URL y devuelve una Respuesta.

        - 404/410 se devuelven como respuesta (la pagina no existe, el host esta sano).
        - 429/999 se reintentan con Retry-After; tras varios seguidos lanzan Bloqueo.
        - 403 se considera fallo de la fuente; tras varios seguidos lanza Bloqueo.
        - 5xx y errores de red se reintentan con espera exponencial.
        """
        metodo = metodo.upper()
        datos = datos or None
        llave = self._cache_key(metodo, url, datos)
        if llave in self.memoria:
            return self.memoria[llave]

        condicional = {}
        entrada = self.cache.obtener(url) if (self.cache and metodo == "GET") else None
        if entrada:
            if entrada.get("etag"):
                condicional["If-None-Match"] = entrada["etag"]
            if entrada.get("last_modified"):
                condicional["If-Modified-Since"] = entrada["last_modified"]

        ultimo_error = None
        for intento in range(1, self.reintentos + 1):
            self._esperar()
            cabeceras_finales = dict(CABECERAS_BASE)
            cabeceras_finales.update(cabeceras or {})
            cabeceras_finales.update(condicional)
            solicitud = urllib.request.Request(
                url, data=datos, headers=cabeceras_finales, method=metodo
            )
            inicio = self.reloj()
            try:
                with self.opener.open(solicitud, timeout=self.timeout) as respuesta:
                    cuerpo = respuesta.read()
                    latencia = self.reloj() - inicio
                    tamano = len(cuerpo)
                    cabeceras_resp = dict(respuesta.headers.items())
                    texto = self._decodificar(cuerpo, cabeceras_resp)
                    self._registrar(respuesta.status, tamano, latencia)
                    self.fallos = 0
                    self.bloqueos = 0
                    resultado = Respuesta(
                        respuesta.status, respuesta.geturl(), texto, tamano,
                        cabeceras_resp, latencia,
                    )
                    if self.cache and metodo == "GET":
                        self.cache.guardar(url, resultado)
                    self.memoria[llave] = resultado
                    return resultado
            except urllib.error.HTTPError as error:
                latencia = self.reloj() - inicio
                cuerpo = b""
                try:
                    cuerpo = error.read() or b""
                except Exception:
                    pass
                cabeceras_resp = dict(error.headers.items()) if error.headers else {}
                self._registrar(error.code, len(cuerpo), latencia)
                if error.code == 304 and entrada:
                    texto = self.cache.leer_cuerpo(url) if self.cache else ""
                    if texto:
                        self.cache.tocar(url)
                        self.fallos = 0
                        self.bloqueos = 0
                        resultado = Respuesta(
                            200, url, texto, len(texto.encode("utf-8")),
                            cabeceras_resp, latencia, desde_cache=True,
                        )
                        self.memoria[llave] = resultado
                        return resultado
                    condicional = {}
                    continue
                if error.code in (404, 410):
                    self.fallos = 0
                    texto = self._decodificar(cuerpo, cabeceras_resp)
                    return Respuesta(
                        error.code, url, texto, len(cuerpo), cabeceras_resp, latencia
                    )
                if error.code in (429, 999):
                    self.bloqueos += 1
                    espera = _retry_after(cabeceras_resp)
                    if self.bloqueos >= self.max_bloqueos:
                        raise Bloqueo(
                            f"{self.nombre}: bloqueo persistente HTTP {error.code}"
                        ) from error
                    self._dormir_reintento(intento, espera)
                    ultimo_error = error
                    continue
                if error.code == 403:
                    self.fallos += 1
                    if self.fallos >= self.max_fallos:
                        raise Bloqueo(f"{self.nombre}: HTTP 403 repetido") from error
                    raise ErrorHTTP(f"{self.nombre}: HTTP 403", 403) from error
                if 500 <= error.code < 600:
                    self.fallos += 1
                    if self.fallos >= self.max_fallos:
                        raise CircuitoAbierto(
                            f"{self.nombre}: demasiados HTTP {error.code}"
                        ) from error
                    self._dormir_reintento(intento)
                    ultimo_error = error
                    continue
                raise ErrorHTTP(f"{self.nombre}: HTTP {error.code}", error.code) from error
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                latencia = self.reloj() - inicio
                self._registrar(0, 0, latencia)
                self.fallos += 1
                if self.fallos >= self.max_fallos:
                    raise CircuitoAbierto(f"{self.nombre}: sin conexion") from error
                self._dormir_reintento(intento)
                ultimo_error = error
        if isinstance(ultimo_error, urllib.error.HTTPError):
            raise ErrorHTTP(
                f"{self.nombre}: HTTP {ultimo_error.code}", ultimo_error.code
            ) from ultimo_error
        raise ErrorRed(f"{self.nombre}: no se pudo conectar") from ultimo_error
