"""Herramientas de observabilidad sin red: diagnostico, auditoria y replay.

`--diagnostico` muestra el plan y el estado. `--auditar` puntua una muestra de
titulos ya guardados para revisar el motor de compatibilidad. `--replay` vuelve
a parsear HTML/JSON guardado, de modo que un cambio de layout se reproduce sin
depender del portal.
"""
import os
import random

from almacen import leer_csv
from compatibilidad import puntuar

from .adaptadores import por_nombre
from .modelo import Tarea


def auditar(datos, cfg, limite=15, semilla=None):
    """Puntua una muestra aleatoria de las ofertas del CSV."""
    ruta = os.path.join(datos, "ofertas.csv")
    filas = leer_csv(ruta)
    if not filas:
        return []
    azar = random.Random(semilla)
    muestra = filas if len(filas) <= limite else azar.sample(filas, limite)
    salida = []
    for fila in muestra:
        resultado = puntuar(fila, cfg)
        salida.append(
            {
                "titulo": fila.get("titulo", ""),
                "fuente": fila.get("fuente", ""),
                "porcentaje": resultado.get("porcentaje", 0),
                "categoria": resultado.get("categoria", ""),
                "familia": resultado.get("familia", ""),
                "motivo": resultado.get("motivo", ""),
                "fuertes": resultado.get("fuertes", []),
                "medias": resultado.get("medias", []),
                "contexto": resultado.get("contexto", []),
                "castigos": resultado.get("castigos", []),
            }
        )
    return salida


def replay(portal, ruta_archivo, consulta="soporte tecnico", pagina=1, ubicacion=""):
    """Parsea un archivo guardado con el adaptador indicado, sin tocar la red."""
    clase = por_nombre().get(portal)
    if clase is None:
        raise ValueError(f"portal desconocido: {portal}")
    adaptador = clase()
    tarea = Tarea(
        fuente=adaptador.nombre,
        consulta=consulta,
        pagina=pagina,
        ubicacion=ubicacion or consulta,
    )
    with open(ruta_archivo, encoding="utf-8-sig", errors="replace") as archivo:
        texto = archivo.read()

    class Respuesta:
        codigo = 200
        url = ruta_archivo

    respuesta = Respuesta()
    respuesta.texto = texto
    resultado = adaptador.parsear(respuesta, tarea)
    return [oferta.como_dict() for oferta in resultado.ofertas]
