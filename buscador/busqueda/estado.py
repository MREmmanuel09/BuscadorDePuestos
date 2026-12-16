"""Estado persistente del motor: cursores, URLs vistas y bloqueos.

Se escribe de forma atomica. Si el archivo esta corrupto se guarda una copia
y se reinicia, de modo que una corrida nunca se cae por un JSON roto.
"""
import json
import os
import threading
from datetime import datetime, timedelta

from almacen import copia_seguridad, escribir_json_atomico


class EstadoBusqueda:
    """Estado compartido por las fuentes; todas las mutaciones usan un lock."""

    def __init__(self, ruta, retencion_dias=60, reloj=None):
        self.ruta = ruta
        self.retencion_dias = max(1, int(retencion_dias))
        self.reloj = reloj or datetime.now
        self.lock = threading.RLock()
        self.datos = self._cargar()

    def _cargar(self):
        """Lee el JSON; ante corrupcion respalda y devuelve estado vacio."""
        if not os.path.exists(self.ruta):
            return self._vacio()
        try:
            with open(self.ruta, encoding="utf-8-sig") as archivo:
                datos = json.load(archivo)
        except (OSError, ValueError, TypeError):
            carpeta = os.path.join(os.path.dirname(self.ruta) or ".", "backups")
            copia_seguridad(self.ruta, carpeta, "estado_busqueda", mantener=3)
            return self._vacio()
        if not isinstance(datos, dict):
            return self._vacio()
        datos.setdefault("version", 1)
        datos.setdefault("vistos", {})
        datos.setdefault("cursores", {})
        datos.setdefault("bloqueos", {})
        if not isinstance(datos["vistos"], dict):
            datos["vistos"] = {}
        if not isinstance(datos["cursores"], dict):
            datos["cursores"] = {}
        if not isinstance(datos["bloqueos"], dict):
            datos["bloqueos"] = {}
        return datos

    @staticmethod
    def _vacio():
        return {
            "version": 1,
            "actualizado": "",
            "vistos": {},
            "cursores": {},
            "bloqueos": {},
        }

    def guardar(self):
        """Persiste el estado de forma atomica."""
        with self.lock:
            self.datos["actualizado"] = self.reloj().isoformat(timespec="seconds")
            escribir_json_atomico(self.ruta, self.datos)

    def sembrar_vistos(self, vistas):
        """Carga las URLs ya vistas por la app (vistas.json) sin pisar fechas."""
        if not isinstance(vistas, dict):
            return
        with self.lock:
            for url, fecha in vistas.items():
                if url and url not in self.datos["vistos"]:
                    self.datos["vistos"][url] = str(fecha or "")[:10]

    def registrar_url(self, url, fecha=None):
        """Marca una URL como vista; devuelve True si era nueva."""
        if not url:
            return False
        fecha = (fecha or self.reloj()).strftime("%Y-%m-%d")
        with self.lock:
            if url in self.datos["vistos"]:
                return False
            self.datos["vistos"][url] = fecha
            return True

    def es_nuevo(self, url):
        """Indica si la URL no estaba registrada."""
        with self.lock:
            return bool(url) and url not in self.datos["vistos"]

    def cursor(self, fuente, consulta, ubicacion=""):
        """Devuelve una copia del cursor de una combinacion."""
        clave = self._clave(fuente, consulta, ubicacion)
        with self.lock:
            cursor = self.datos["cursores"].get(clave)
            if not isinstance(cursor, dict):
                return {
                    "ultima_pagina": 0,
                    "sin_nuevas": 0,
                    "actualizado": "",
                }
            return dict(cursor)

    def actualizar_cursor(self, fuente, consulta, ubicacion, pagina, hubo_nuevas):
        """Actualiza el cursor tras una pagina."""
        clave = self._clave(fuente, consulta, ubicacion)
        with self.lock:
            cursor = self.datos["cursores"].setdefault(
                clave,
                {"ultima_pagina": 0, "sin_nuevas": 0, "actualizado": ""},
            )
            cursor["actualizado"] = self.reloj().isoformat(timespec="seconds")
            if hubo_nuevas:
                cursor["ultima_pagina"] = max(int(cursor.get("ultima_pagina", 0)), int(pagina))
                cursor["sin_nuevas"] = 0
            else:
                cursor["sin_nuevas"] = int(cursor.get("sin_nuevas", 0)) + 1

    def bloquear(self, fuente, hasta):
        """Guarda un bloqueo temporal por fuente."""
        with self.lock:
            self.datos["bloqueos"][fuente] = hasta.isoformat(timespec="seconds")

    def bloqueado(self, fuente, ahora=None):
        """Indica si la fuente sigue bloqueada."""
        ahora = ahora or self.reloj()
        with self.lock:
            valor = self.datos["bloqueos"].get(fuente)
        if not valor:
            return False
        try:
            return datetime.fromisoformat(valor) > ahora
        except ValueError:
            return False

    def podar(self, dias=None):
        """Elimina URLs vistas y bloqueos vencidos."""
        dias = max(1, int(dias or self.retencion_dias))
        limite = (self.reloj() - timedelta(days=dias)).strftime("%Y-%m-%d")
        with self.lock:
            self.datos["vistos"] = {
                url: fecha
                for url, fecha in self.datos["vistos"].items()
                if str(fecha) >= limite
            }
            ahora = self.reloj().isoformat(timespec="seconds")
            self.datos["bloqueos"] = {
                fuente: hasta
                for fuente, hasta in self.datos["bloqueos"].items()
                if str(hasta) > ahora
            }

    def resumen(self):
        """Datos utiles para `--diagnostico`."""
        with self.lock:
            return {
                "vistos": len(self.datos["vistos"]),
                "cursores": len(self.datos["cursores"]),
                "bloqueos": dict(self.datos["bloqueos"]),
            }

    @staticmethod
    def _clave(fuente, consulta, ubicacion):
        return f"{fuente}|{consulta}|{ubicacion}"
