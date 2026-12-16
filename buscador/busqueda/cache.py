"""Cache condicional en disco para respuestas GET.

Guarda el cuerpo y los encabezados ETag/Last-Modified. En la siguiente
corrida se envia `If-None-Match` o `If-Modified-Since`; si el portal responde
304 se reutiliza el cuerpo guardado. La cache tiene TTL y se poda sola.
"""
import hashlib
import os
import time

from almacen import escribir_json_atomico, escribir_texto_atomico, leer_json


class CacheHTTP:
    """Cache pequena y segura; nunca sirve una respuesta vencida."""

    def __init__(self, carpeta, horas=6, reloj=time.time):
        self.carpeta = carpeta
        self.ruta = os.path.join(carpeta, "cache_http.json")
        self.horas = max(0.0, float(horas))
        self.reloj = reloj
        self.datos = leer_json(self.ruta, {}) or {}
        if not isinstance(self.datos, dict):
            self.datos = {}
        self.podar()

    def _archivo(self, url):
        """Nombre estable del archivo de cuerpo para una URL."""
        return hashlib.sha256(url.encode("utf-8")).hexdigest() + ".html"

    def _ruta_cuerpo(self, url):
        return os.path.join(self.carpeta, self._archivo(url))

    def _vigente(self, entrada):
        guardado = float(entrada.get("guardado", 0) or 0)
        return self.horas > 0 and (self.reloj() - guardado) <= self.horas * 3600

    def obtener(self, url):
        """Devuelve la entrada vigente con ETag o Last-Modified, o None."""
        entrada = self.datos.get(url)
        if not isinstance(entrada, dict) or not self._vigente(entrada):
            return None
        if not entrada.get("etag") and not entrada.get("last_modified"):
            return None
        if not os.path.exists(self._ruta_cuerpo(url)):
            return None
        return entrada

    def leer_cuerpo(self, url):
        """Lee el cuerpo guardado; devuelve cadena vacia si no existe."""
        try:
            with open(self._ruta_cuerpo(url), encoding="utf-8") as archivo:
                return archivo.read()
        except OSError:
            return ""

    def guardar(self, url, respuesta):
        """Guarda cuerpo y metadatos si la respuesta trae validador."""
        etag = respuesta.cabeceras.get("ETag") or respuesta.cabeceras.get("etag")
        modificado = respuesta.cabeceras.get("Last-Modified") or respuesta.cabeceras.get(
            "last-modified"
        )
        if not etag and not modificado:
            return
        os.makedirs(self.carpeta, exist_ok=True)
        escribir_texto_atomico(self._ruta_cuerpo(url), respuesta.texto)
        self.datos[url] = {
            "etag": etag or "",
            "last_modified": modificado or "",
            "guardado": self.reloj(),
            "archivo": self._archivo(url),
        }
        escribir_json_atomico(self.ruta, self.datos)

    def tocar(self, url):
        """Renueva el TTL tras un 304."""
        entrada = self.datos.get(url)
        if isinstance(entrada, dict):
            entrada["guardado"] = self.reloj()
            escribir_json_atomico(self.ruta, self.datos)

    def podar(self):
        """Elimina entradas vencidas y archivos huerfanos."""
        vigentes = {}
        for url, entrada in self.datos.items():
            if isinstance(entrada, dict) and self._vigente(entrada):
                vigentes[url] = entrada
        self.datos = vigentes
        if not os.path.isdir(self.carpeta):
            return
        usados = {entrada.get("archivo") for entrada in vigentes.values()}
        for nombre in os.listdir(self.carpeta):
            if nombre == "cache_http.json" or nombre in usados:
                continue
            if nombre.endswith(".html"):
                try:
                    os.remove(os.path.join(self.carpeta, nombre))
                except OSError:
                    pass
        escribir_json_atomico(self.ruta, self.datos)
