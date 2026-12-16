"""Planificacion de tareas: que consultar, donde y en que orden.

El planificador no hace red. Recibe el perfil, la fecha y el estado, y produce
una lista de `Tarea` por fuente. La prioridad se aplica en dos niveles:

1. Primero todas las tareas de pagina 1 (cobertura amplia).
2. Despues las paginas 2, 3... para profundizar solo donde hay presupuesto.

Asi un presupuesto recortado nunca deja consultas enteras sin probar.
"""
from dataclasses import dataclass, field
from datetime import date

from .modelo import Tarea

# Presupuesto por fuente acordado para la v2.0.0. Se puede sobrescribir desde
# la seccion `busqueda.presupuesto` del perfil; 0 significa sin limite.
PRESUPUESTO_DEFECTO = {
    "LinkedIn": 250,
    "Computrabajo": 120,
    "Trabajo.org": 80,
    "FindJob24h": 80,
    "elempleo": 100,
    "Tecoloco": 80,
}


@dataclass
class Plan:
    """Tareas agrupadas por fuente, ya ordenadas y recortadas."""

    por_fuente: dict[str, list[Tarea]] = field(default_factory=dict)
    fecha: date = field(default_factory=date.today)

    @property
    def total(self):
        """Numero total de tareas del plan."""
        return sum(len(tareas) for tareas in self.por_fuente.values())

    def fuentes(self):
        """Nombres de las fuentes con al menos una tarea."""
        return [nombre for nombre, tareas in self.por_fuente.items() if tareas]

    def estimacion(self):
        """Peticiones estimadas; elempleo suma una para obtener el token."""
        total = self.total
        if self.por_fuente.get("elempleo"):
            total += 1
        return total


def _entero(valor, defecto):
    try:
        return int(valor)
    except (TypeError, ValueError):
        return defecto


def consultas_para(cfg, fuente="", dia=None):
    """Selecciona las consultas de una fuente para el dia.

    Conserva las primeras `consultas_fijas`, rota el resto por dia y usa un
    desplazamiento distinto por fuente. Si el perfil define `sinonimos`, las
    variantes se agregan detras de su consulta base.
    """
    cfg = cfg or {}
    base = [str(c).strip() for c in cfg.get("palabras_clave_busqueda", []) if str(c).strip()]
    if not base:
        return []
    limite = _entero(cfg.get("consultas_por_corrida", 0), 0)
    if limite <= 0 or len(base) <= limite:
        elegidas = base
    else:
        fijas = min(max(0, _entero(cfg.get("consultas_fijas", 0), 0)), limite, len(base))
        resto = base[fijas:]
        cupo = limite - fijas
        if not resto or cupo <= 0:
            elegidas = base[:fijas]
        else:
            dia = dia or date.today()
            desplazamiento = sum(ord(c) for c in str(fuente)) % len(resto)
            inicio = (dia.toordinal() + desplazamiento) % len(resto)
            elegidas = base[:fijas] + [
                resto[(inicio + i) % len(resto)] for i in range(min(cupo, len(resto)))
            ]
    return _expandir_sinonimos(cfg, elegidas)


def _expandir_sinonimos(cfg, consultas):
    """Agrega variantes configuradas sin duplicar consultas (sin distinguir caja)."""
    sinonimos = cfg.get("sinonimos")
    if not isinstance(sinonimos, dict) or not sinonimos:
        return consultas
    mapa = {str(k).strip().casefold(): v for k, v in sinonimos.items()}
    salida = []
    vistas = set()
    for consulta in consultas:
        variantes = [consulta]
        extra = mapa.get(str(consulta).strip().casefold())
        if isinstance(extra, str):
            extra = [extra]
        if isinstance(extra, (list, tuple)):
            variantes.extend(str(v) for v in extra if str(v).strip())
        for variante in variantes:
            clave = variante.casefold()
            if clave and clave not in vistas:
                salida.append(variante)
                vistas.add(clave)
    return salida


def ubicaciones_rotativas(ubicaciones, cantidad, dia=None, desplazamiento=0):
    """Toma `cantidad` ubicaciones rotando por dia; cubre la lista en varios dias."""
    lista = [str(u).strip() for u in (ubicaciones or []) if str(u).strip()]
    if not lista or cantidad <= 0 or cantidad >= len(lista):
        return lista
    dia = dia or date.today()
    # Avanzar `cantidad` por dia (no 1) evita solapamientos y cubre la lista
    # completa en ceil(len/cantidad) corridas.
    inicio = (dia.toordinal() * cantidad + int(desplazamiento)) % len(lista)
    return [lista[(inicio + i) % len(lista)] for i in range(cantidad)]


def _ordenar(tareas):
    """Ordena por pagina (cobertura primero), luego prioridad y consulta."""
    return sorted(
        tareas,
        key=lambda t: (max(1, int(t.pagina)), int(t.prioridad), t.consulta.casefold()),
    )


def _presupuesto(cfg, fuente):
    """Lee el presupuesto de la seccion `busqueda` con respaldo en el defecto."""
    busqueda = cfg.get("busqueda") if isinstance(cfg.get("busqueda"), dict) else {}
    tabla = busqueda.get("presupuesto")
    if isinstance(tabla, dict) and fuente in tabla:
        return max(0, _entero(tabla.get(fuente), PRESUPUESTO_DEFECTO.get(fuente, 0)))
    return max(0, PRESUPUESTO_DEFECTO.get(fuente, 0))


def planificar(cfg, adaptadores, estado=None, fecha=None):
    """Construye el plan de una corrida a partir de los adaptadores."""
    fecha = fecha or date.today()
    plan = Plan(fecha=fecha)
    for adaptador in adaptadores:
        try:
            tareas = list(adaptador.planificar(cfg, estado, fecha))
        except Exception:
            tareas = []
        tareas = _ordenar(tareas)
        limite = _presupuesto(cfg, adaptador.nombre)
        if limite:
            tareas = tareas[:limite]
        plan.por_fuente[adaptador.nombre] = tareas
    return plan
