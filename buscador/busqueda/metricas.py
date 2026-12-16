"""Metricas por corrida, fuente, consulta y pagina.

Se guardan como JSONL (una linea por corrida) en `metricas/AAAA-MM-DD.jsonl`
y se resumen en memoria para el log y `--diagnostico`.
"""
import json
import os
import threading
import time
from datetime import datetime


class Metricas:
    """Contadores acumulados de una corrida."""

    def __init__(self, carpeta, reloj=None):
        self.carpeta = carpeta
        self.reloj = reloj or time.perf_counter
        self.inicio = self.reloj()
        self.lock = threading.RLock()
        self.fuentes = {}
        self.tareas = []
        self.avisos = []
        self.errores = []

    def fuente(self, nombre):
        """Devuelve (y crea) el contador de una fuente."""
        with self.lock:
            return self.fuentes.setdefault(
                nombre,
                {
                    "peticiones": 0,
                    "codigos": {},
                    "bytes": 0,
                    "latencia": 0.0,
                    "ofertas": 0,
                    "nuevas": 0,
                    "duplicadas": 0,
                    "errores": 0,
                    "avisos": 0,
                },
            )

    def registrar_peticion(self, fuente, codigos, bytes_, latencia):
        """Suma las peticiones y codigos de una tarea."""
        with self.lock:
            contador = self.fuentes.get(fuente)
            if contador is None:
                contador = self.fuente(fuente)
            contador["peticiones"] += sum(codigos.values()) if codigos else 0
            for codigo, veces in (codigos or {}).items():
                clave = str(codigo)
                contador["codigos"][clave] = contador["codigos"].get(clave, 0) + veces
            contador["bytes"] += int(bytes_ or 0)
            contador["latencia"] += float(latencia or 0)

    def registrar_tarea(self, tarea, ofertas, nuevas, duplicadas, error=""):
        """Guarda una linea por tarea y actualiza los totales."""
        with self.lock:
            contador = self.fuentes.get(tarea.fuente)
            if contador is None:
                contador = self.fuente(tarea.fuente)
            contador["ofertas"] += ofertas
            contador["nuevas"] += nuevas
            contador["duplicadas"] += duplicadas
            if error:
                contador["errores"] += 1
            self.tareas.append(
                {
                    "fuente": tarea.fuente,
                    "consulta": tarea.consulta,
                    "ubicacion": tarea.ubicacion,
                    "pagina": tarea.pagina,
                    "ofertas": ofertas,
                    "nuevas": nuevas,
                    "duplicadas": duplicadas,
                    "error": error,
                }
            )

    def aviso(self, fuente, mensaje):
        """Registra un aviso (layout vacio, bloqueo, etc.)."""
        with self.lock:
            self.avisos.append({"fuente": fuente, "mensaje": str(mensaje)})
            contador = self.fuentes.get(fuente)
            if contador is None:
                contador = self.fuente(fuente)
            contador["avisos"] += 1

    def error(self, fuente, mensaje):
        """Registra un error de fuente."""
        with self.lock:
            self.errores.append({"fuente": fuente, "mensaje": str(mensaje)})
            contador = self.fuentes.get(fuente)
            if contador is None:
                contador = self.fuente(fuente)
            contador["errores"] += 1

    def resumen(self):
        """Diccionario serializable con el resultado de la corrida."""
        with self.lock:
            duracion = round(max(0.0, self.reloj() - self.inicio), 2)
            return {
                "inicio": datetime.now().isoformat(timespec="seconds"),
                "duracion": duracion,
                "fuentes": json.loads(json.dumps(self.fuentes)),
                "avisos": list(self.avisos),
                "errores": list(self.errores),
                "tareas": len(self.tareas),
            }

    def guardar(self):
        """Anexa el resumen al JSONL del dia; nunca lanza por un error de disco."""
        resumen = self.resumen()
        try:
            os.makedirs(self.carpeta, exist_ok=True)
            nombre = datetime.now().strftime("%Y-%m-%d") + ".jsonl"
            ruta = os.path.join(self.carpeta, nombre)
            with open(ruta, "a", encoding="utf-8") as archivo:
                archivo.write(json.dumps(resumen, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return resumen


def leer_ultimas(carpeta, limite=5):
    """Lee las ultimas lineas de metricas para `--diagnostico`."""
    if not os.path.isdir(carpeta):
        return []
    archivos = sorted(
        (nombre for nombre in os.listdir(carpeta) if nombre.endswith(".jsonl")),
        reverse=True,
    )
    salida = []
    for nombre in archivos[:3]:
        try:
            with open(os.path.join(carpeta, nombre), encoding="utf-8") as archivo:
                lineas = archivo.readlines()[-limite:]
        except OSError:
            continue
        for linea in reversed(lineas):
            try:
                salida.append(json.loads(linea))
            except ValueError:
                continue
            if len(salida) >= limite:
                return salida
    return salida


def instantanea(sesion):
    """Foto de los contadores de una sesion para medir una tarea concreta."""
    return (
        int(getattr(sesion, "peticiones", 0)),
        dict(getattr(sesion, "codigos", {}) or {}),
        int(getattr(sesion, "bytes", 0)),
        float(getattr(sesion, "latencia", 0.0)),
    )


def delta(antes, despues):
    """Diferencia (peticiones, codigos, bytes, latencia) entre dos fotos."""
    peticiones = max(0, despues[0] - antes[0])
    codigos = {}
    for codigo, veces in despues[1].items():
        diferencia = veces - antes[1].get(codigo, 0)
        if diferencia > 0:
            codigos[codigo] = diferencia
    return peticiones, codigos, max(0, despues[2] - antes[2]), max(0.0, despues[3] - antes[3])
