"""Registro de adaptadores de la v2.0.0."""
from .computrabajo import Computrabajo
from .elempleo import Elempleo
from .findjob24h import FindJob24h
from .linkedin import LinkedIn
from .tecoloco import Tecoloco
from .trabajo_org import TrabajoOrg

CLASES = (
    LinkedIn,
    Computrabajo,
    TrabajoOrg,
    FindJob24h,
    Elempleo,
    Tecoloco,
)


def crear():
    """Crea una instancia nueva de cada adaptador, en orden de prioridad."""
    return [clase() for clase in CLASES]


def por_nombre():
    """Mapa nombre publico -> clase, para `--replay` y pruebas."""
    return {clase.nombre: clase for clase in CLASES}


__all__ = [
    "CLASES",
    "Computrabajo",
    "Elempleo",
    "FindJob24h",
    "LinkedIn",
    "Tecoloco",
    "TrabajoOrg",
    "crear",
    "por_nombre",
]
