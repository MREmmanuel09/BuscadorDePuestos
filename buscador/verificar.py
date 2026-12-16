"""Detección de ofertas cerradas en las fuentes del buscador.

Descarga cada oferta y busca evidencia positiva de cierre (marcas de
texto, fecha de expiración o ID ausente); las cerradas se retiran del
CSV y pasan a la lista negra.
"""

import os
import re
import sys
import urllib.error
from datetime import datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import bloqueo
from busqueda.http import descargar, pausar
from main import (
    DATA,
    cargar_config,
    cargar_ofertas,
    cargar_verificado,
    clave_url,
    eliminar_ofertas,
    guardar_verificado,
    registrar,
)

# frases en minúsculas y sin tildes que indican que la oferta ya no existe
MARCAS_CIERRE = [
    "ya no se acepta",
    "no se aceptan solicitudes",
    "la oferta ha sido cerrada",
    "oferta cerrada",
    "oferta finalizada",
    "esta oferta ya no",
    "ya no esta disponible",
    "esta oferta no existe",
    "no longer accepting",
    "job has expired",
    "this job has expired",
    "job not found",
    "position has been filled",
    "job has been filled",
    "application period has ended",
    "oferta expirada",
    "la oferta ha expirado",
    "vacante cerrada",
]


def obtener(url, timeout=25):
    """Descarga la página y devuelve (codigo HTTP, url final, HTML).

    Recibe la URL y un timeout opcional; reintenta ante fallos transitorios
    (ver busqueda.http.descargar) y devuelve el codigo HTTP, que el
    clasificador usa como evidencia de cierre.
    """
    return descargar(url, timeout)


def _texto(html):
    """Normaliza el HTML: quita etiquetas, colapsa espacios y baja a minúsculas.

    Recibe el HTML crudo y devuelve el texto plano para buscar marcas de cierre.
    """
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).lower()


def _validthrough(html):
    """Extrae la fecha de expiración (metadato validthrough) del HTML.

    Recibe el HTML y devuelve la fecha como 'AAAA-MM-DD' o None si no aparece.
    Tolera los formatos de las distintas fuentes: con o sin comillas, ISO con
    hora ('2026-11-05T23:59:59+01:00') o con espacio ('2026-10-22 05:22:19').
    """
    m = re.search(r'"?validthrough"?\s*[:=]\s*"?(\d{4}-\d{2}-\d{2})', html, re.I)
    return m.group(1) if m else None


def _id_computrabajo(url):
    """Extrae el ID de la oferta de una URL de Computrabajo.

    Recibe la URL y devuelve el ID hexadecimal final (16+ dígitos) o None.
    """
    # la URL termina en "-<id hex>", p. ej. .../empleo-oferta-01ABCDEF...
    ultimo = url.rstrip("/").rsplit("-", 1)[-1]
    return ultimo if re.fullmatch(r"[0-9A-Fa-f]{16,}", ultimo) else None


def estado_oferta(oferta, obtener_fn=obtener):
    """Clasifica la oferta como 'viva', 'cerrada' o 'desconocida'.

    Recibe la oferta y la función de descarga; solo 'cerrada' exige evidencia
    positiva: ante errores de red o páginas dudosas devuelve 'desconocida'.
    """
    url = oferta.get("url", "")
    fuente = oferta.get("fuente", "")
    try:
        codigo, final, html = obtener_fn(url)
    except urllib.error.HTTPError as e:
        return "cerrada" if e.code in (404, 410) else "desconocida"
    except Exception:
        return "desconocida"
    if codigo in (404, 410):
        return "cerrada"
    if codigo and codigo >= 400:
        return "desconocida"
    if len(html) < 2000:
        return "desconocida"
    texto = _texto(html)
    if any(m in texto for m in MARCAS_CIERRE):
        return "cerrada"
    vt = _validthrough(html)
    if vt and vt < datetime.now().strftime("%Y-%m-%d"):
        return "cerrada"
    if fuente == "Computrabajo":
        # si el ID desaparece tras la redirección o del HTML, la oferta ya no existe
        ident = _id_computrabajo(url)
        if ident and ident.lower() not in final.lower() and ident.lower() not in html.lower():
            return "cerrada"
    return "viva"


def verificar_ofertas(cfg=None, obtener_fn=obtener):
    """Revisa ofertas anteriores a hoy y retira las cerradas del CSV.

    Recibe la configuración (o None para cargarla) y la función de descarga;
    devuelve (retiradas, revisadas), limitando a verificar_max_por_corrida.
    Las ofertas ya revisadas hoy no se vuelven a descargar: dentro del cupo
    se priorizan las verificadas hace mas tiempo (o nunca).
    """
    if cfg is None:
        cfg = cargar_config()
    hoy = datetime.now().strftime("%Y-%m-%d")
    maximo = int(cfg.get("verificar_max_por_corrida", 30))
    pausa = max(cfg.get("pausa_segundos", 0.7), 0.8)
    verificado = cargar_verificado()

    def fecha_verificado(oferta):
        """Fecha de la ultima verificacion de la oferta ('' si nunca se reviso)."""
        return verificado.get(clave_url(oferta.get("url", "")), "")

    pendientes = [
        o
        for o in cargar_ofertas()
        if (o.get("fecha") or "") < hoy and fecha_verificado(o) < hoy
    ]
    pendientes.sort(key=lambda o: (fecha_verificado(o), o.get("fecha", "")))
    candidatas = pendientes[:maximo]
    retiradas = []
    revisadas = 0
    for o in candidatas:
        revisadas += 1
        estado = estado_oferta(o, obtener_fn)
        if estado == "cerrada":
            retiradas.append(o)
        elif estado == "viva":
            verificado[clave_url(o.get("url", ""))] = hoy
        pausar(pausa)
    if retiradas:
        eliminar_ofertas([o.get("url", "") for o in retiradas])
        detalle = "; ".join(f"{o.get('titulo', '')[:40]} ({o.get('fuente', '')})" for o in retiradas)
        registrar(f"VERIFICACION cerradas={len(retiradas)} revisadas={revisadas}: {detalle}")
    vigentes = {clave_url(o.get("url", "")) for o in cargar_ofertas()}
    guardar_verificado({k: v for k, v in verificado.items() if k in vigentes})
    return retiradas, revisadas


if __name__ == "__main__":
    try:
        with bloqueo.proceso(DATA, "buscador"):
            cfg = cargar_config()
            retiradas, revisadas = verificar_ofertas(cfg)
            print(f"Revisadas: {revisadas} | cerradas retiradas: {len(retiradas)}")
            for o in retiradas:
                print(f"  - {o.get('titulo', '')} ({o.get('fuente', '')})")
            if retiradas and cfg.get("notificar_toast", True):
                from notificar import toast

                toast(
                    "Buscador de Puestos",
                    f"{len(retiradas)} oferta(s) ya no disponibles retiradas",
                )
    except Exception:
        import traceback

        registrar("ERROR verificar " + traceback.format_exc().replace("\n", " | "))
        raise
