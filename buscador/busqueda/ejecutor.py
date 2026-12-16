"""Ejecutor de la corrida: una conexion por host, fuentes en paralelo.

Cada fuente corre en su propio hilo y pide sus paginas en orden. El ejecutor
aplica presupuesto, cancelacion cooperativa, cortes por pagina sin novedades y
aislamiento de errores: una fuente que falla no detiene a las demas.
"""
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

from .cache import CacheHTTP
from .http import Bloqueo, CircuitoAbierto, ErrorHTTP, Sesion
from .metricas import delta, instantanea
from .normalizar import clave_url
from .progreso import Progreso

CORTE_POR_FUENTE = 6


def _cfg_busqueda(cfg):
    valor = cfg.get("busqueda")
    return valor if isinstance(valor, dict) else {}


def _numero(valor, defecto):
    try:
        return float(valor)
    except (TypeError, ValueError):
        return defecto


def _session(cfg, datos, nombre, sesiones):
    """Crea o reutiliza la sesion de un host."""
    if sesiones and nombre in sesiones:
        return sesiones[nombre]
    busqueda = _cfg_busqueda(cfg)
    pausa = _numero(cfg.get("pausa_segundos", 0), 0)
    tasa = _numero(busqueda.get("peticiones_por_segundo", 1.0), 1.0)
    if pausa > 0:
        # La pausa antigua era un intervalo; nunca superar 1 req/s.
        tasa = min(tasa, 1.0 / pausa) if tasa > 0 else 1.0 / pausa
    cache = None
    if busqueda.get("cache_etag", True):
        cache = CacheHTTP(
            os.path.join(datos, "cache_http"),
            horas=_numero(busqueda.get("cache_horas", 6), 6),
        )
    return Sesion(
        nombre,
        busqueda,
        cache=cache,
        rate=max(0.0, tasa),
        timeout=_numero(busqueda.get("timeout_segundos", 30), 30),
        reintentos=int(_numero(busqueda.get("reintentos", 3), 3)),
    )


def _cancelado(cancelar):
    if cancelar is None:
        return False
    if hasattr(cancelar, "is_set"):
        return cancelar.is_set()
    try:
        return bool(cancelar())
    except Exception:
        return False


def _bloquear(estado, fuente, cfg):
    horas = _numero(_cfg_busqueda(cfg).get("bloqueo_horas", 6), 6)
    try:
        estado.bloquear(fuente, datetime.now() + timedelta(hours=horas))
    except Exception:
        pass


def _correr_fuente(adaptador, tareas, estado, metricas, cfg, datos, cancelar, progreso, sesiones):
    """Ejecuta las tareas de una fuente, en orden, con cortes seguros."""
    nombre = adaptador.nombre
    if estado is not None and estado.bloqueado(nombre):
        metricas.aviso(nombre, "fuente bloqueada; se omite hasta que expire el bloqueo")
        progreso.fuente(nombre, "bloqueada", detalle="bloqueo vigente")
        return []

    sesion = _session(cfg, datos, nombre, sesiones)
    ofertas = []
    cortadas = set()
    urls_por_clave = {}
    total_paginas = {}
    completadas = 0
    total = len(tareas)
    for tarea in tareas:
        if _cancelado(cancelar):
            metricas.aviso(nombre, "cancelado por el usuario")
            progreso.fuente(nombre, "cancelada", len(ofertas), "cancelacion cooperativa")
            break
        clave = (tarea.consulta, tarea.ubicacion)
        if clave in cortadas:
            completadas += 1
            progreso.tarea(nombre, completadas, total, len(ofertas), "omitida", "sin novedades")
            continue
        limite = total_paginas.get(clave)
        if limite and tarea.pagina > limite:
            cortadas.add(clave)
            completadas += 1
            progreso.tarea(nombre, completadas, total, len(ofertas), "omitida", "sin mas paginas")
            continue

        antes = instantanea(sesion)
        try:
            respuesta = adaptador.obtener(sesion, tarea)
            resultado = adaptador.parsear(respuesta, tarea)
        except Bloqueo as error:
            _, codigos, bytes_, latencia = delta(antes, instantanea(sesion))
            metricas.registrar_peticion(nombre, codigos, bytes_, latencia)
            metricas.error(nombre, str(error))
            _bloquear(estado, nombre, cfg)
            progreso.fuente(nombre, "bloqueada", len(ofertas), str(error))
            break
        except CircuitoAbierto as error:
            _, codigos, bytes_, latencia = delta(antes, instantanea(sesion))
            metricas.registrar_peticion(nombre, codigos, bytes_, latencia)
            metricas.error(nombre, str(error))
            progreso.fuente(nombre, "error", len(ofertas), str(error))
            break
        except (ErrorHTTP, OSError, ValueError, TypeError, KeyError) as error:
            _, codigos, bytes_, latencia = delta(antes, instantanea(sesion))
            metricas.registrar_peticion(nombre, codigos, bytes_, latencia)
            metricas.error(nombre, f"{tarea.consulta} p{tarea.pagina}: {error}")
            cortadas.add(clave)
            completadas += 1
            progreso.tarea(nombre, completadas, total, len(ofertas), "error", str(error))
            continue
        except Exception as error:  # nunca tumbar la corrida por un adaptador
            _, codigos, bytes_, latencia = delta(antes, instantanea(sesion))
            metricas.registrar_peticion(nombre, codigos, bytes_, latencia)
            metricas.error(nombre, f"{type(error).__name__}: {error}")
            cortadas.add(clave)
            completadas += 1
            progreso.tarea(nombre, completadas, total, len(ofertas), "error", str(error))
            continue

        _, codigos, bytes_, latencia = delta(antes, instantanea(sesion))
        metricas.registrar_peticion(nombre, codigos, bytes_, latencia)
        if resultado.aviso:
            metricas.aviso(nombre, resultado.aviso)
        if resultado.total_paginas:
            total_paginas[clave] = int(resultado.total_paginas)

        vistos = urls_por_clave.setdefault(clave, set())
        urls = []
        nuevas_estado = 0
        for oferta in resultado.ofertas:
            url = clave_url(oferta.url)
            if not url:
                continue
            urls.append(url)
            if estado is not None:
                if estado.es_nuevo(url):
                    nuevas_estado += 1
                estado.registrar_url(url)
        nuevas = [url for url in urls if url not in vistos]
        vistos.update(urls)
        ofertas.extend(resultado.ofertas)
        metricas.registrar_tarea(
            tarea,
            len(resultado.ofertas),
            nuevas_estado,
            max(0, len(resultado.ofertas) - nuevas_estado),
        )

        if estado is not None:
            estado.actualizar_cursor(
                nombre, tarea.consulta, tarea.ubicacion, tarea.pagina, bool(nuevas)
            )

        if not resultado.ofertas:
            cortadas.add(clave)
            detalle = resultado.aviso or "pagina sin ofertas"
        elif tarea.pagina > 1 and not nuevas:
            cortadas.add(clave)
            detalle = "pagina sin URLs nuevas"
        elif limite and tarea.pagina >= limite:
            cortadas.add(clave)
            detalle = "ultima pagina"
        else:
            detalle = ""
        completadas += 1
        progreso.tarea(nombre, completadas, total, len(ofertas), "ok", detalle)

    progreso.fuente(nombre, "ok", len(ofertas), f"{completadas}/{total} tareas")
    return ofertas


def ejecutar(
    plan,
    adaptadores,
    estado,
    metricas,
    cfg,
    *,
    datos,
    cancelar=None,
    progreso_callback=None,
    sesiones=None,
):
    """Ejecuta el plan y devuelve (ofertas, conteos por fuente)."""
    por_nombre = {a.nombre: a for a in adaptadores}
    emisor = Progreso(progreso_callback, bool(_cfg_busqueda(cfg).get("progreso_json", False)))
    emisor.iniciar(plan.total)
    resultados = {}
    conteos = {}
    grupos = [(nombre, por_nombre[nombre], tareas) for nombre, tareas in plan.por_fuente.items() if tareas]
    if not grupos:
        return [], {}
    with ThreadPoolExecutor(max_workers=min(CORTE_POR_FUENTE, len(grupos))) as pool:
        futuros = {
            pool.submit(
                _correr_fuente,
                adaptador,
                tareas,
                estado,
                metricas,
                cfg,
                datos,
                cancelar,
                emisor,
                sesiones,
            ): nombre
            for nombre, adaptador, tareas in grupos
        }
        for futuro in as_completed(futuros):
            nombre = futuros[futuro]
            try:
                lista = futuro.result()
            except Exception as error:
                metricas.error(nombre, f"fallo inesperado: {type(error).__name__}: {error}")
                lista = []
            resultados[nombre] = lista
            conteos[nombre] = len(lista)
    ofertas = []
    for nombre, _, _ in grupos:
        ofertas.extend(resultados.get(nombre, []))
    return ofertas, conteos
