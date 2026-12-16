"""Modelos de datos del motor de busqueda v2.

El resto de la aplicacion sigue trabajando con diccionarios (CSV, reporte,
compatibilidad). Estos objetos existen solo dentro del paquete `busqueda` y
se convierten a diccionario en la frontera publica.
"""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Tarea:
    """Una peticion concreta: fuente, consulta, ubicacion y pagina."""

    fuente: str
    consulta: str
    pagina: int = 1
    ubicacion: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    prioridad: int = 50

    @property
    def clave(self) -> str:
        """Clave estable para cursores y metricas."""
        return f"{self.fuente}|{self.consulta}|{self.ubicacion}"


@dataclass
class Oferta:
    """Oferta normalizada, lista para el motor de compatibilidad."""

    titulo: str
    url: str
    fuente: str
    empresa: str = ""
    ubicacion: str = ""
    titulo_crudo: str = ""
    id_externo: str = ""
    fecha_publicacion: str = ""
    modalidad: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    def como_dict(self) -> dict[str, Any]:
        """Devuelve el diccionario que consume main.py y el CSV."""
        return {
            "titulo": self.titulo,
            "empresa": self.empresa,
            "ubicacion": self.ubicacion,
            "url": self.url,
            "fuente": self.fuente,
            "titulo_crudo": self.titulo_crudo or self.titulo,
            "id_externo": self.id_externo,
            "fecha_publicacion": self.fecha_publicacion,
            "modalidad": self.modalidad,
            "meta": self.meta,
        }


@dataclass
class Resultado:
    """Lo que devuelve un adaptador al ejecutar una tarea."""

    ofertas: list[Oferta] = field(default_factory=list)
    total_paginas: int | None = None
    aviso: str = ""
    error: str = ""


@dataclass
class Resumen:
    """Resumen de una corrida para logs y pruebas."""

    ofertas: int = 0
    peticiones: int = 0
    duracion: float = 0.0
    fuentes: dict[str, dict[str, Any]] = field(default_factory=dict)
    avisos: list[str] = field(default_factory=list)
    errores: list[str] = field(default_factory=list)
