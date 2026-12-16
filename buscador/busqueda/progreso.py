"""Eventos de progreso del motor, seguros entre hilos.

La GUI los consume como JSON por stdout; las pruebas pasan un callback. No
depende de Tkinter ni del ejecutor.
"""
import json
import threading


class Progreso:
    """Emisor de eventos de progreso; seguro entre hilos."""

    def __init__(self, callback=None, activo=False):
        self.callback = callback
        # progreso_json controla la impresion por stdout; un callback explicito
        # (GUI o pruebas) siempre recibe eventos.
        self.activo = bool(activo or callback is not None)
        self.lock = threading.Lock()
        self.total = 0
        self.completadas = 0

    def iniciar(self, total):
        self.total = max(0, int(total))
        self.completadas = 0

    def emitir(self, evento):
        with self.lock:
            evento = dict(evento)
            evento["global_total"] = self.total
            if not self.activo:
                return
            if self.callback:
                try:
                    self.callback(evento)
                except Exception:
                    pass
            else:
                print(json.dumps(evento, ensure_ascii=False), flush=True)

    def tarea(self, fuente, completadas_fuente, total_fuente, ofertas, estado="ok", detalle=""):
        with self.lock:
            self.completadas += 1
            global_completadas = self.completadas
        self.emitir(
            {
                "evento": "progreso",
                "fuente": fuente,
                "completadas": completadas_fuente,
                "total_fuente": total_fuente,
                "global_completadas": global_completadas,
                "ofertas": ofertas,
                "estado": estado,
                "detalle": detalle,
            }
        )

    def fuente(self, fuente, estado, ofertas=0, detalle=""):
        self.emitir(
            {
                "evento": "fuente",
                "fuente": fuente,
                "estado": estado,
                "ofertas": ofertas,
                "detalle": detalle,
            }
        )
