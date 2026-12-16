"""Motor de busqueda v2: planificacion, ejecucion y normalizacion.

API publica:

    recolectar(cfg)              -> lista de ofertas (diccionarios)
    plan_de_corrida(cfg, fecha)  -> plan sin hacer red (diagnostico)
    diagnostico(cfg)             -> resumen serializable del estado y el plan

El motor no conoce el CSV ni el puntaje de compatibilidad. `main.py` sigue
siendo el duenio del embudo: recibe las ofertas, las deduplica, puntua y
escribe el CSV.
"""
import json
import os
import threading
import time
from datetime import date

import rutas
from almacen import leer_json

from . import adaptadores as registro
from . import informe as informe  # API: busqueda.informe
from .ejecutor import ejecutar
from .progreso import Progreso
from .estado import EstadoBusqueda
from .metricas import Metricas, leer_ultimas
from .modelo import Resumen
from .normalizar import deduplicar
from .planificador import PRESUPUESTO_DEFECTO, planificar

VERSION = "2.0.0"
NOMBRE_ESTADO = "estado_busqueda.json"
CARPETA_METRICAS = "metricas"


def _datos(datos=None):
    return datos or rutas.directorio_datos()


def _sembrar_vistas(estado, datos):
    """Carga las URLs de vistas.json para que el estado arranque poblado."""
    ruta = os.path.join(datos, "vistas.json")
    contenido = leer_json(ruta, {})
    if isinstance(contenido, dict):
        urls = contenido.get("urls", contenido)
        if isinstance(urls, dict):
            estado.sembrar_vistos(urls)


def plan_de_corrida(cfg, fecha=None, estado=None, datos=None):
    """Construye el plan sin hacer red; util para `--diagnostico` y pruebas."""
    fecha = fecha or date.today()
    datos = _datos(datos)
    if estado is None:
        estado = EstadoBusqueda(
            os.path.join(datos, NOMBRE_ESTADO),
            retencion_dias=int(cfg.get("dias_retencion", 15) or 15),
        )
        _sembrar_vistas(estado, datos)
    return planificar(cfg, registro.crear(), estado, fecha)


def recolectar(
    cfg,
    *,
    fecha=None,
    datos=None,
    cancelar=None,
    progreso=None,
    estado=None,
    sesiones=None,
    adaptadores=None,
    imprimir=True,
):
    """Ejecuta una corrida completa y devuelve ofertas normalizadas.

    `cancelar` puede ser un `threading.Event` o una funcion sin argumentos.
    `progreso` recibe eventos JSON como diccionarios; si es None y el perfil
    activa `busqueda.progreso_json`, se imprimen por stdout.
    """
    inicio = time.perf_counter()
    datos = _datos(datos)
    os.makedirs(datos, exist_ok=True)
    fecha = fecha or date.today()
    if estado is None:
        estado = EstadoBusqueda(
            os.path.join(datos, NOMBRE_ESTADO),
            retencion_dias=int(cfg.get("dias_retencion", 15) or 15),
        )
        _sembrar_vistas(estado, datos)
    metricas = Metricas(os.path.join(datos, CARPETA_METRICAS))
    # `adaptadores` es un punto de inyeccion para pruebas e integraciones.
    lista_adaptadores = adaptadores or registro.crear()
    plan = planificar(cfg, lista_adaptadores, estado, fecha)
    if imprimir:
        print(
            f"  plan: {plan.total} tareas en {len(plan.fuentes())} fuentes "
            f"(~{plan.estimacion()} peticiones)"
        )
    ofertas, conteos = ejecutar(
        plan,
        lista_adaptadores,
        estado,
        metricas,
        cfg,
        datos=datos,
        cancelar=cancelar,
        progreso_callback=progreso,
        sesiones=sesiones,
    )
    crudas = [oferta.como_dict() for oferta in ofertas]
    unicas = deduplicar(crudas)
    if imprimir:
        for nombre in plan.fuentes():
            print(f"  {nombre}: {conteos.get(nombre, 0)}")
        print(f"  crudas: {len(crudas)} | unicas: {len(unicas)}")
    estado.podar()
    estado.guardar()
    resumen = metricas.guardar()
    resumen["crudas"] = len(crudas)
    resumen["unicas"] = len(unicas)
    resumen["duracion_total"] = round(time.perf_counter() - inicio, 2)
    if progreso is not None:
        try:
            progreso({"evento": "fin", **resumen})
        except Exception:
            pass
    elif (cfg.get("busqueda") or {}).get("progreso_json"):
        print(json.dumps({"evento": "fin", **resumen}, ensure_ascii=False), flush=True)
    return unicas


def diagnostico(cfg, datos=None, fecha=None, limite_metricas=5):
    """Resumen del plan, estado y ultimas metricas, sin tocar la red."""
    datos = _datos(datos)
    fecha = fecha or date.today()
    estado = EstadoBusqueda(
        os.path.join(datos, NOMBRE_ESTADO),
        retencion_dias=int(cfg.get("dias_retencion", 15) or 15),
    )
    _sembrar_vistas(estado, datos)
    plan = planificar(cfg, registro.crear(), estado, fecha)
    return {
        "version": VERSION,
        "fecha": fecha.isoformat(),
        "total_tareas": plan.total,
        "estimacion_peticiones": plan.estimacion(),
        "por_fuente": {nombre: len(tareas) for nombre, tareas in plan.por_fuente.items()},
        "estado": estado.resumen(),
        "ultimas_metricas": leer_ultimas(os.path.join(datos, CARPETA_METRICAS), limite_metricas),
    }


def cancelador():
    """Crea un evento de cancelacion listo para pasar a `recolectar`."""
    return threading.Event()


__all__ = [
    "PRESUPUESTO_DEFECTO",
    "VERSION",
    "cancelador",
    "diagnostico",
    "plan_de_corrida",
    "recolectar",
    "Resumen",
    "Progreso",
]
