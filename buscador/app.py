"""Buscador de Puestos: app de escritorio Tkinter.

Gestiona ofertas de trabajo en una tabla filtrable. Botones principales:
Buscar ahora, Verificar disponibilidad, Eliminar seleccionadas, Lista negra,
Marcar estados y Editar perfil.
"""
import ctypes
import json
import os
import queue
import tempfile
import subprocess
import sys
import threading
from datetime import datetime, timedelta

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
if sys.stdout is not None and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import tkinter as tk
from tkinter import messagebox, ttk

import idioma
from compatibilidad import (
    CATEGORIA_COMPATIBLE,
    CATEGORIA_DESCARTADA,
    CATEGORIA_RELACIONADA,
    puntuar,
)
from interfaz.helpers import (  # noqa: F401  (los ultimos nombres los usan las pruebas)
    COLORES,
    GRUPOS_CV,
    UI_STATE_PATH,
    VER_CATEGORIAS,
    aplicar_estado,
    calcular_estadisticas,
    cargar_estado_ui,
    datetime_hoy,
    dias_de,
    filtrar,
    fusionar_perfil,
    guardar_config_parcial,
    guardar_estado_ui,
    guardar_perfil,
    leer_cv,
    leer_perfil,
    ordenar,
    perfil_exportable,
    proponer_palabras,
    python_consola,
    resumen_ofertas,
)
from interfaz.ventanas import VentanasMixin
from main import (
    CONFIG_PATH,
    DatosDeVersionFutura,
    abrir_en_sistema,
    cargar_config,
    cargar_ofertas,
    clave_url,
    dias_lista_negra,
    eliminar_ofertas,
    postulaciones_hoy,
    purgar_lista_negra,
    refrescar_reporte,
    registrar,
)
from puestos import FAMILIAS
from version import __version__



class Aplicacion(VentanasMixin):
    def __init__(self, raiz):
        """Monta la ventana: estado visual, estilos, interfaz, cola y carga inicial."""
        self.raiz = raiz
        self.cola = queue.Queue()
        self.trabajando = False
        self.ofertas = []
        self.ofertas_por_url = {}
        self.negra = {}
        self.cfg = {}
        self.compat = {}
        self._auto_id = None
        self._pintar_id = None
        self._proxima_auto = None
        self.estado_ui = cargar_estado_ui()
        self.orden_criterio = self.estado_ui.get("orden_criterio", "compat")
        self.orden_desc = bool(self.estado_ui.get("orden_desc", True))
        self._filtros_abiertos = bool(self.estado_ui.get("filtros_abiertos", False))
        # La busqueda corre en un subproceso: un archivo bandera la cancela de
        # forma cooperativa y terminate() queda como respaldo.
        self._cancelar_ruta = os.path.join(
            tempfile.gettempdir(), f"buscador-cancelar-{os.getpid()}.flag"
        )
        self._proceso_busqueda = None
        self.var_texto = tk.StringVar()
        self.var_categoria = tk.StringVar(value="Afines")
        self.var_nuevas = tk.BooleanVar(value=False)
        self.var_sin_postular = tk.BooleanVar(value=False)
        self.var_remoto = tk.BooleanVar(value=False)
        self.var_auto = tk.BooleanVar(value=False)
        self.var_fuentes = {}
        self.var_zonas = {}
        self.var_estados = {}
        self.var_familias = {}
        self.chips = []
        self.idioma = cargar_config().get("idioma", "es")
        self._estilos()
        self._construir()
        self.recargar()
        minutos_auto = int(cargar_config().get("app_auto_minutos", 0) or 0)
        self.var_auto.set(minutos_auto > 0)
        if minutos_auto > 0:
            self._programar_auto(minutos_auto)
        self._actualizar_lbl_auto()

    def texto(self, clave, **valores):
        """Devuelve la cadena traducida de 'clave' en el idioma de la app."""
        return idioma.t(clave, self.idioma, **valores)

    def _estilos(self):
        """Configura el tema 'clam' y los estilos ttk (botones, tabla, entradas, barra)."""
        s = ttk.Style()
        s.theme_use("clam")
        s.configure(".", font=("Segoe UI", 10), background=COLORES["fondo"], foreground=COLORES["texto"])
        s.configure("TFrame", background=COLORES["fondo"])
        s.configure("Fondo.TFrame", background=COLORES["encabezado"])
        s.configure("Toolbar.TFrame", background=COLORES["fondo"])
        s.configure(
            "TButton",
            background=COLORES["acento"],
            foreground=COLORES["blanco"],
            borderwidth=0,
            padding=(12, 7),
            font=("Segoe UI", 10, "bold"),
        )
        s.map("TButton", background=[("active", COLORES["acento_oscuro"]), ("disabled", "#AAB7C4")],
              foreground=[("disabled", "#EEF2F5")])
        s.configure("Peligro.TButton", background=COLORES["peligro"])
        s.map("Peligro.TButton", background=[("active", "#96281B"), ("disabled", "#AAB7C4")])
        s.configure("Verde.TButton", background=COLORES["verde"])
        s.map("Verde.TButton", background=[("active", "#196F3D"), ("disabled", "#AAB7C4")])
        s.configure("Secundario.TButton", background="#DCE4EC", foreground=COLORES["texto"])
        s.map(
            "Secundario.TButton",
            background=[("active", "#C9D6E3"), ("disabled", "#E5E8EB")],
            foreground=[("disabled", "#8C9AA8")],
        )
        s.configure("Pequeno.TButton", padding=(8, 4), font=("Segoe UI", 9))
        s.configure(
            "TMenubutton",
            background="#DCE4EC",
            foreground=COLORES["texto"],
            padding=(10, 7),
            font=("Segoe UI", 10, "bold"),
        )
        s.map("TMenubutton", background=[("active", "#C9D6E3")])
        s.configure(
            "Panel.TCheckbutton",
            background=COLORES["fondo"],
            font=("Segoe UI", 9),
        )
        s.map(
            "Panel.TCheckbutton",
            background=[("active", COLORES["fondo"])],
        )
        s.configure("Treeview", background=COLORES["blanco"], fieldbackground=COLORES["blanco"],
                    foreground=COLORES["texto"], rowheight=27, font=("Segoe UI", 10))
        s.map("Treeview", background=[("selected", COLORES["acento"])],
              foreground=[("selected", COLORES["blanco"])])
        s.configure("Treeview.Heading", background=COLORES["encabezado"], foreground=COLORES["blanco"],
                    font=("Segoe UI", 10, "bold"), padding=(8, 7))
        s.map("Treeview.Heading", background=[("active", COLORES["encabezado"])])
        s.configure("TEntry", fieldbackground=COLORES["blanco"], padding=(8, 6))
        s.configure("TCombobox", padding=(8, 6))
        s.configure("TCheckbutton", background="#DCE4EC")
        s.map("TCheckbutton", background=[("active", "#DCE4EC")],
              foreground=[("active", COLORES["acento_oscuro"])])
        s.configure("Horizontal.TProgressbar", background=COLORES["acento"], troughcolor="#DCE4EC")

    # ---------- Construccion de la ventana ----------
    def _construir(self):
        """Crea encabezado, acciones, filtros, tabla y pie con jerarquia clara."""
        r = self.raiz
        r.title(self.texto("ventana.titulo"))
        geometria = self.estado_ui.get("geometry") or "1180x700"
        try:
            r.geometry(geometria)
        except Exception:
            r.geometry("1180x700")
        r.minsize(1000, 560)
        r.configure(bg=COLORES["fondo"])
        r.protocol("WM_DELETE_WINDOW", self.cerrar)

        cab = tk.Frame(r, bg=COLORES["encabezado"], padx=16, pady=12)
        cab.pack(fill="x")
        tk.Label(
            cab,
            text="\U0001F4CB " + self.texto("encabezado.titulo"),
            bg=COLORES["encabezado"],
            fg=COLORES["blanco"],
            font=("Segoe UI", 15, "bold"),
        ).pack(side="left")
        self.badges = tk.Label(
            cab, text="", bg=COLORES["encabezado"], fg="#D6EAF8", font=("Segoe UI", 10)
        )
        self.badges.pack(side="left", padx=(16, 0))
        self.menu_btn = ttk.Menubutton(cab, text="\u22ee", style="TMenubutton")
        self.menu_btn.pack(side="right")
        self.btn_perfil = ttk.Button(
            cab,
            text="\u2699 " + self.texto("encabezado.perfil"),
            style="Secundario.TButton",
            command=self.accion_perfil,
        )
        self.btn_perfil.pack(side="right", padx=(0, 8))

        barra = tk.Frame(r, bg=COLORES["fondo"], padx=12, pady=10)
        barra.pack(fill="x")
        self.btn_buscar = ttk.Button(
            barra,
            text="\U0001F504 " + self.texto("barra.buscar"),
            command=self.accion_buscar,
        )
        self.btn_buscar.pack(side="left", padx=(0, 8))
        self.btn_verificar = ttk.Button(
            barra,
            text="\U0001F50E " + self.texto("barra.verificar"),
            style="Secundario.TButton",
            command=self.accion_verificar,
        )
        self.btn_verificar.pack(side="left")
        self.progreso = ttk.Progressbar(barra, mode="indeterminate", length=160)
        self.btn_cancelar = ttk.Button(
            barra,
            text="\u25A0 " + self.texto("barra.cancelar"),
            style="Secundario.TButton",
            command=self.accion_cancelar,
        )

        filtro = tk.Frame(r, bg=COLORES["fondo"], padx=12)
        filtro.pack(fill="x", pady=(0, 4))
        fila1 = tk.Frame(filtro, bg=COLORES["fondo"])
        fila1.pack(fill="x")
        tk.Label(fila1, text="\U0001F50D", bg=COLORES["fondo"]).pack(side="left")
        self.entrada_busqueda = ttk.Entry(fila1, textvariable=self.var_texto)
        self.entrada_busqueda.pack(side="left", fill="x", expand=True, padx=(6, 4))
        ttk.Button(
            fila1,
            text="\u00d7",
            width=3,
            style="Pequeno.TButton",
            command=self.limpiar_texto,
        ).pack(side="left", padx=(0, 6))
        self.btn_filtros = ttk.Button(
            fila1,
            text=self.texto("filtros.boton"),
            style="Secundario.TButton",
            command=self._alternar_panel_filtros,
        )
        self.btn_filtros.pack(side="left", padx=(0, 6))
        self.btn_limpiar = ttk.Button(
            fila1,
            text=self.texto("filtros.limpiar"),
            style="Pequeno.TButton",
            command=self.limpiar_filtros,
        )
        self.btn_limpiar.pack(side="left")
        self.var_texto.trace_add("write", lambda *a: self._programar_pintar())

        self.fila_chips = tk.Frame(filtro, bg=COLORES["fondo"])
        self.fila_chips.pack(fill="x", pady=(8, 0))
        self._crear_chip(
            self.fila_chips, self.texto("chips.afines"),
            self.var_categoria, "Afines", True,
        )
        self._crear_chip(
            self.fila_chips, self.texto("chips.compatibles"),
            self.var_categoria, "Compatibles", True,
        )
        self._crear_chip(
            self.fila_chips, self.texto("chips.relacionadas"),
            self.var_categoria, "Relacionadas", True,
        )
        self._crear_chip(
            self.fila_chips, self.texto("chips.todas"), self.var_categoria, "Todas", True
        )
        tk.Frame(self.fila_chips, width=12, bg=COLORES["fondo"]).pack(side="left")
        self._crear_chip(self.fila_chips, self.texto("chips.nuevas_hoy"), self.var_nuevas)
        self._crear_chip(
            self.fila_chips, self.texto("chips.sin_postular"), self.var_sin_postular
        )
        self._crear_chip(self.fila_chips, self.texto("chips.remoto"), self.var_remoto)
        self.lbl_filtros_activos = tk.Label(
            filtro,
            text="",
            bg=COLORES["fondo"],
            fg="#5D6D7E",
            font=("Segoe UI", 8),
            anchor="w",
        )
        self.lbl_filtros_activos.pack(fill="x", pady=(2, 0))

        self.panel_filtros = tk.Frame(r, bg=COLORES["fondo"], padx=12, pady=4)
        self._construir_panel_filtros()

        self.barra_sel = tk.Frame(r, bg="#E8EEF4", padx=12, pady=6)
        self.lbl_sel = tk.Label(
            self.barra_sel,
            text="",
            bg="#E8EEF4",
            fg=COLORES["texto"],
            font=("Segoe UI", 10, "bold"),
        )
        self.lbl_sel.pack(side="left", padx=(0, 10))
        self.combo_estado_accion = ttk.Combobox(
            self.barra_sel,
            values=["Postulado", "Descartado", "(vacio)"],
            state="readonly",
            width=12,
        )
        self.combo_estado_accion.set("Postulado")
        self.combo_estado_accion.pack(side="left", padx=(0, 4))
        self.btn_marcar = ttk.Button(
            self.barra_sel,
            text=self.texto("seleccion.marcar"),
            style="Verde.TButton",
            command=self.accion_marcar,
        )
        self.btn_marcar.pack(side="left", padx=(0, 8))
        self.btn_eliminar = ttk.Button(
            self.barra_sel,
            text=self.texto("seleccion.eliminar"),
            style="Peligro.TButton",
            command=self.accion_eliminar,
        )
        self.btn_eliminar.pack(side="left", padx=(0, 8))
        self.btn_copiar = ttk.Button(
            self.barra_sel,
            text=self.texto("seleccion.copiar"),
            style="Secundario.TButton",
            command=self.copiar_enlace,
        )
        self.btn_copiar.pack(side="left", padx=(0, 8))
        self.btn_abrir = ttk.Button(
            self.barra_sel,
            text=self.texto("seleccion.abrir"),
            style="Secundario.TButton",
            command=self.abrir_oferta,
        )
        self.btn_abrir.pack(side="left")
        self._set_habilitado(
            False, self.btn_eliminar, self.btn_marcar, self.btn_copiar, self.btn_abrir
        )

        self.marco_tabla = tk.Frame(r, padx=12, pady=0)
        self.marco_tabla.pack(fill="both", expand=True)
        cols = ("titulo", "empresa", "enfoque", "compat", "ubicacion", "dias", "estado")
        self.tabla = ttk.Treeview(
            self.marco_tabla, columns=cols, show="headings", selectmode="extended"
        )
        for columna, texto, ancho, anclaje in (
            ("titulo", self.texto("tabla.columna.puesto"), 320, "w"),
            ("empresa", self.texto("tabla.columna.empresa"), 135, "w"),
            ("enfoque", self.texto("tabla.columna.enfoque"), 100, "center"),
            ("compat", self.texto("tabla.columna.compat"), 70, "center"),
            ("ubicacion", self.texto("tabla.columna.ubicacion"), 175, "w"),
            ("dias", self.texto("tabla.columna.dias"), 45, "center"),
            ("estado", self.texto("tabla.columna.estado"), 90, "center"),
        ):
            self.tabla.heading(
                columna,
                text=texto,
                command=lambda c=columna: self.ordenar_por(c),
            )
            self.tabla.column(
                columna, width=ancho, anchor=anclaje, stretch=(columna == "titulo")
            )
        self._actualizar_encabezados()
        scroll = ttk.Scrollbar(
            self.marco_tabla, orient="vertical", command=self.tabla.yview
        )
        self.tabla.configure(yscrollcommand=scroll.set)
        self.tabla.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tabla.tag_configure("nueva", font=("Segoe UI", 10, "bold"))
        self.tabla.tag_configure("postulado", foreground="#1F618D")
        self.tabla.tag_configure("descartado", foreground="#7F8C8D")
        self.tabla.tag_configure("compat", foreground=COLORES["verde"])
        self.tabla.tag_configure("rel", foreground=COLORES["ambar"])
        self.tabla.tag_configure("alt", background=COLORES["fila"])
        self.tabla.bind("<Double-1>", self.abrir_oferta)
        self.tabla.bind("<<TreeviewSelect>>", self.al_seleccionar)
        self.tabla.bind("<Control-a>", self.seleccionar_todo)
        self.tabla.bind("<Control-A>", self.seleccionar_todo)
        self.tabla.bind("<Return>", self.abrir_oferta)
        self.tabla.bind("<Delete>", lambda _e: self.accion_eliminar())
        self.tabla.bind("<Button-3>", self._menu_contextual)
        self._construir_menu_tabla()

        pie = tk.Frame(r, bg="#DCE4EC", padx=12, pady=7)
        pie.pack(fill="x", side="bottom")
        self.lbl_mensaje = tk.Label(
            pie,
            text=self.texto("pie.listo"),
            bg="#DCE4EC",
            fg=COLORES["texto"],
            font=("Segoe UI", 10),
        )
        self.lbl_mensaje.pack(side="left")
        self.lbl_detalle = tk.Label(
            pie, text="", bg="#DCE4EC", fg="#5D6D7E", font=("Segoe UI", 9)
        )
        self.lbl_detalle.pack(side="left", padx=(16, 0))
        self.lbl_cuentas = tk.Label(
            pie, text="", bg="#DCE4EC", fg="#5D6D7E", font=("Segoe UI", 10)
        )
        self.lbl_cuentas.pack(side="right")
        self.lbl_auto = tk.Label(
            pie, text="", bg="#DCE4EC", fg="#5D6D7E", font=("Segoe UI", 9)
        )
        self.lbl_auto.pack(side="right", padx=(0, 8))
        self.chk_auto = ttk.Checkbutton(
            pie, text=self.texto("pie.auto"), variable=self.var_auto, command=self.alternar_auto
        )
        self.chk_auto.pack(side="right", padx=(0, 6))

        self._construir_menu()
        self._aplicar_visibilidad_panel()
        self._al_cambiar_chip()
        self._actualizar_resumen_filtros()
        self._actualizar_lbl_auto()

        r.bind("<F5>", lambda _e: self.accion_buscar())
        r.bind("<Control-f>", lambda _e: self._enfocar_busqueda())
        r.bind("<Control-F>", lambda _e: self._enfocar_busqueda())
        r.bind("<Escape>", lambda _e: self._escape())

    def _construir_menu(self):
        """Crea el menu de mantenimiento y lo asocia al boton de tres puntos."""
        self.menu = tk.Menu(self.raiz, tearoff=0)
        self.menu.add_command(
            label=self.texto("menu.verificar"), command=self.accion_verificar
        )
        self.menu.add_command(
            label=self.texto("menu.lista_negra"), command=self.accion_negra
        )
        self.menu.add_command(
            label=self.texto("menu.postulados"), command=self.accion_postulados
        )
        self.menu.add_command(
            label=self.texto("menu.depurar"), command=self.accion_depurar
        )
        self.menu.add_separator()
        self.menu.add_command(
            label=self.texto("menu.estadisticas"), command=self.accion_estadisticas
        )
        self.menu.add_command(
            label=self.texto("menu.preferencias"), command=self.accion_preferencias
        )
        self.menu.add_command(
            label=self.texto("menu.atajos"), command=self.accion_atajos
        )
        self.menu.add_command(
            label=self.texto("menu.actualizar"), command=self.accion_actualizar
        )
        self.menu.add_command(
            label=self.texto("menu.licencia"), command=self.accion_licencia
        )
        self.menu.add_separator()
        self.menu.add_command(label=self.texto("menu.salir"), command=self.cerrar)
        self.menu_btn.configure(menu=self.menu)

    def _construir_menu_tabla(self):
        """Crea el menu contextual de la tabla."""
        self.menu_tabla = tk.Menu(self.raiz, tearoff=0)
        self.menu_tabla.add_command(
            label=self.texto("menu_tabla.abrir"), command=self.abrir_oferta
        )
        self.menu_tabla.add_command(
            label=self.texto("menu_tabla.copiar"), command=self.copiar_enlace
        )
        self.menu_tabla.add_separator()
        self.menu_tabla.add_command(
            label=self.texto("menu_tabla.marcar_postulado"),
            command=lambda: self.accion_marcar_valor("Postulado"),
        )
        self.menu_tabla.add_command(
            label=self.texto("menu_tabla.guardar_ficha"),
            command=self.accion_guardar_ficha,
        )
        self.menu_tabla.add_command(
            label=self.texto("menu_tabla.marcar_descartado"),
            command=lambda: self.accion_marcar_valor("Descartado"),
        )
        self.menu_tabla.add_command(
            label=self.texto("menu_tabla.quitar_estado"),
            command=lambda: self.accion_marcar_valor(""),
        )
        self.menu_tabla.add_separator()
        self.menu_tabla.add_command(
            label=self.texto("menu_tabla.eliminar"), command=self.accion_eliminar
        )

    def _construir_panel_filtros(self):
        """Crea las cuatro secciones de filtros avanzados (fuente, zona, estado y enfoque)."""
        for indice in range(4):
            self.panel_filtros.columnconfigure(indice, weight=1)
        self._secciones = {
            "fuentes": self._crear_seccion_filtro(
                self.texto("filtros.seccion.fuente"), 0, "fuentes"
            ),
            "zonas": self._crear_seccion_filtro(
                self.texto("filtros.seccion.zona"), 1, "zonas"
            ),
            "estados": self._crear_seccion_filtro(
                self.texto("filtros.seccion.estado"), 2, "estados"
            ),
            "familias": self._crear_seccion_filtro(
                self.texto("filtros.seccion.enfoque"), 3, "familias"
            ),
        }

    def _crear_seccion_filtro(self, titulo, columna, clave):
        """Crea una seccion con titulo, boton Todas y un contenedor de opciones."""
        marco = tk.LabelFrame(
            self.panel_filtros,
            text=titulo,
            bg=COLORES["fondo"],
            fg=COLORES["texto"],
            font=("Segoe UI", 9, "bold"),
            padx=8,
            pady=4,
        )
        marco.grid(
            row=0, column=columna, sticky="nsew", padx=(0, 8), pady=(0, 4)
        )
        cabecera = tk.Frame(marco, bg=COLORES["fondo"])
        cabecera.pack(fill="x")
        tk.Label(
            cabecera,
            text=self.texto("filtros.ninguno"),
            bg=COLORES["fondo"],
            fg="#7F8C8D",
            font=("Segoe UI", 8),
        ).pack(side="left")
        ttk.Button(
            cabecera,
            text=self.texto("filtros.todas"),
            style="Pequeno.TButton",
            command=lambda c=clave: self._marcar_todas(c),
        ).pack(side="right")
        contenido = tk.Frame(marco, bg=COLORES["fondo"])
        contenido.pack(fill="both", expand=True)
        return contenido

    def _crear_chip(self, padre, texto, variable, valor=None, radio=False):
        """Crea un chip de filtro rapido y lo registra para actualizar sus conteos."""
        opciones = {
            "text": texto,
            "indicatoron": 0,
            "bd": 0,
            "relief": "flat",
            "highlightthickness": 0,
            "padx": 10,
            "pady": 4,
            "font": ("Segoe UI", 9, "bold"),
            "cursor": "hand2",
            "command": self._al_cambiar_chip,
            "bg": "#DCE4EC",
            "fg": COLORES["texto"],
            "activebackground": "#C9D6E3",
            "activeforeground": COLORES["texto"],
            "selectcolor": "#DCE4EC",
        }
        if radio:
            widget = tk.Radiobutton(
                padre, variable=variable, value=valor, **opciones
            )
        else:
            widget = tk.Checkbutton(padre, variable=variable, **opciones)
        widget.pack(side="left", padx=(0, 6))
        self.chips.append(
            {
                "widget": widget,
                "variable": variable,
                "valor": valor,
                "base": texto,
                "radio": radio,
            }
        )
        self._pintar_chip(widget, False)
        return widget

    def _pintar_chip(self, widget, activo):
        """Aplica el color de seleccion o reposo a un chip."""
        widget.configure(
            bg=COLORES["acento"] if activo else "#DCE4EC",
            fg=COLORES["blanco"] if activo else COLORES["texto"],
            activebackground=COLORES["acento_oscuro"] if activo else "#C9D6E3",
            activeforeground=COLORES["blanco"] if activo else COLORES["texto"],
            selectcolor=COLORES["acento"] if activo else "#DCE4EC",
        )

    def _al_cambiar_chip(self):
        """Repinta los chips, actualiza el resumen y agenda el filtrado."""
        for chip in self.chips:
            if chip["radio"]:
                activo = chip["variable"].get() == chip["valor"]
            else:
                activo = bool(chip["variable"].get())
            self._pintar_chip(chip["widget"], activo)
        self._actualizar_resumen_filtros()
        self._programar_pintar()

    def _actualizar_chips(self):
        """Actualiza los conteos que muestran los chips."""
        resumen = resumen_ofertas(self.ofertas, self.compat, self.cfg, datetime_hoy())
        conteos = {
            self.texto("chips.afines"): (
                resumen["categorias"]["compatibles"]
                + resumen["categorias"]["relacionadas"]
            ),
            self.texto("chips.compatibles"): resumen["categorias"]["compatibles"],
            self.texto("chips.relacionadas"): resumen["categorias"]["relacionadas"],
            self.texto("chips.todas"): len(self.ofertas),
            self.texto("chips.nuevas_hoy"): resumen["nuevas"],
            self.texto("chips.sin_postular"): resumen["sin_postular"],
            self.texto("chips.remoto"): resumen["remotas"],
        }
        for chip in self.chips:
            if chip["base"] in conteos:
                chip["widget"].configure(
                    text=f"{chip['base']} ({conteos[chip['base']]})"
                )

    def _sincronizar_vars(self, variables, claves):
        """Conserva las selecciones y crea las opciones nuevas seleccionadas."""
        for clave in list(variables):
            if clave not in claves:
                del variables[clave]
        for clave in claves:
            if clave not in variables:
                variables[clave] = tk.BooleanVar(value=True)

    def _poblar_opciones(self, clave, variables, opciones):
        """Repuebla una seccion de filtros con checkbuttons y sus conteos."""
        contenido = self._secciones[clave]
        for hijo in contenido.winfo_children():
            hijo.destroy()
        claves = [opcion[0] for opcion in opciones]
        self._sincronizar_vars(variables, claves)
        if not opciones:
            tk.Label(
                contenido,
                text=self.texto("filtros.sin_datos"),
                bg=COLORES["fondo"],
                fg="#7F8C8D",
                font=("Segoe UI", 9),
            ).pack(anchor="w")
            return
        for valor, etiqueta, conteo in opciones:
            ttk.Checkbutton(
                contenido,
                text=f"{etiqueta} ({conteo})",
                variable=variables[valor],
                style="Panel.TCheckbutton",
                command=lambda c=clave: self._al_cambiar_opcion(c),
            ).pack(anchor="w")

    def _refrescar_opciones_filtros(self):
        """Recalcula las opciones disponibles de fuente, zona y estado."""
        resumen = resumen_ofertas(self.ofertas, self.compat, self.cfg, datetime_hoy())
        fuentes = sorted(
            ((nombre, nombre, conteo) for nombre, conteo in resumen["fuentes"].items()),
            key=lambda opcion: (-opcion[2], opcion[1]),
        )
        zonas = sorted(
            (
                (zona, zona.title(), conteo)
                for zona, conteo in resumen["zonas"].items()
                if conteo > 0
            ),
            key=lambda opcion: (-opcion[2], opcion[1]),
        )
        estados = [
            (estado, estado, resumen["estados"].get(estado, 0))
            for estado in ("Sin estado", "Postulado", "Descartado")
        ]
        orden_familias = {familia: indice for indice, familia in enumerate(FAMILIAS)}
        familias = sorted(
            (
                (familia, familia, conteo)
                for familia, conteo in resumen["familias"].items()
                if conteo > 0
            ),
            key=lambda opcion: (orden_familias.get(opcion[0], 99), -opcion[2]),
        )
        self._poblar_opciones("fuentes", self.var_fuentes, fuentes)
        self._poblar_opciones("zonas", self.var_zonas, zonas)
        self._poblar_opciones("estados", self.var_estados, estados)
        self._poblar_opciones("familias", self.var_familias, familias)

    def _al_cambiar_opcion(self, clave):
        """Evita dejar una seccion sin opciones y agenda el filtrado."""
        variables = getattr(self, "var_" + clave)
        if not any(variable.get() for variable in variables.values()):
            for variable in variables.values():
                variable.set(True)
        self._actualizar_resumen_filtros()
        self._programar_pintar()

    def _marcar_todas(self, clave):
        """Marca todas las opciones de una seccion de filtros."""
        for variable in getattr(self, "var_" + clave).values():
            variable.set(True)
        self._actualizar_resumen_filtros()
        self._programar_pintar()

    def _seleccion_parcial(self, variables, etiqueta):
        """Describe una seleccion parcial de filtros (o None si estan todos)."""
        elegidas = [clave for clave, variable in variables.items() if variable.get()]
        if not elegidas or len(elegidas) == len(variables):
            return None
        if len(elegidas) <= 2:
            return f"{etiqueta}: {', '.join(elegidas)}"
        return f"{etiqueta}: {len(elegidas)}"

    def _leer_filtros(self):
        """Devuelve los filtros activos listos para pasar a filtrar()."""
        fuentes = {clave for clave, variable in self.var_fuentes.items() if variable.get()}
        zonas = {clave for clave, variable in self.var_zonas.items() if variable.get()}
        estados = {clave for clave, variable in self.var_estados.items() if variable.get()}
        familias = {clave for clave, variable in self.var_familias.items() if variable.get()}
        return {
            "texto": self.var_texto.get(),
            "categoria": VER_CATEGORIAS.get(self.var_categoria.get(), "Todas"),
            "fuentes": None if len(fuentes) == len(self.var_fuentes) else fuentes,
            "zonas": None if len(zonas) == len(self.var_zonas) else zonas,
            "estados": (
                None
                if len(estados) == len(self.var_estados)
                else {"" if estado == "Sin estado" else estado for estado in estados}
            ),
            "familias": (
                None
                if len(familias) == len(self.var_familias)
                else familias
            ),
            "solo_nuevas": bool(self.var_nuevas.get()),
            "sin_postular": bool(self.var_sin_postular.get()),
            "solo_remoto": bool(self.var_remoto.get()),
            "hoy": datetime_hoy(),
            "palabras_remoto": self.cfg.get("palabras_remoto"),
            "pais": self.cfg.get("pais"),
            "ubicaciones_excluidas": self.cfg.get("ubicaciones_excluidas"),
        }

    def _actualizar_resumen_filtros(self):
        """Muestra los filtros activos y actualiza el boton y el boton Limpiar."""
        partes = []
        texto = self.var_texto.get().strip()
        if texto:
            partes.append(self.texto("filtros.texto", texto=texto[:28]))
        if self.var_nuevas.get():
            partes.append(self.texto("chips.nuevas_hoy"))
        if self.var_sin_postular.get():
            partes.append(self.texto("chips.sin_postular"))
        if self.var_remoto.get():
            partes.append(self.texto("chips.remoto"))
        for variables, etiqueta in (
            (self.var_fuentes, self.texto("filtros.seccion.fuente")),
            (self.var_zonas, self.texto("filtros.seccion.zona")),
            (self.var_estados, self.texto("filtros.seccion.estado")),
            (self.var_familias, self.texto("filtros.seccion.enfoque")),
        ):
            resumen = self._seleccion_parcial(variables, etiqueta)
            if resumen:
                partes.append(resumen)
        self.btn_filtros.config(
            text=(
                self.texto("filtros.boton_con", total=len(partes))
                if partes
                else self.texto("filtros.boton")
            )
        )
        self.lbl_filtros_activos.config(text="  \u00b7  ".join(partes))
        if partes and not self.lbl_filtros_activos.winfo_manager():
            self.lbl_filtros_activos.pack(fill="x", pady=(2, 0))
        elif not partes:
            self.lbl_filtros_activos.pack_forget()
        self._set_habilitado(bool(partes), self.btn_limpiar)

    def _alternar_panel_filtros(self):
        """Muestra u oculta el panel de filtros avanzados y guarda la preferencia."""
        self._filtros_abiertos = not self._filtros_abiertos
        self._aplicar_visibilidad_panel()
        self._guardar_estado_ui()

    def _aplicar_visibilidad_panel(self):
        """Aplica si el panel de filtros avanzados debe estar visible."""
        if self._filtros_abiertos:
            ancla = (
                self.barra_sel
                if self.barra_sel.winfo_manager()
                else self.marco_tabla
            )
            self.panel_filtros.pack(
                fill="x", padx=12, pady=(0, 8), before=ancla
            )
        else:
            self.panel_filtros.pack_forget()

    def _programar_pintar(self):
        """Agenda un repintado con debounce para no repintar en cada tecla."""
        if self._pintar_id is not None:
            self.raiz.after_cancel(self._pintar_id)
        self._pintar_id = self.raiz.after(250, self._pintar_ahora)

    def _pintar_ahora(self):
        """Ejecuta el repintado pendiente y actualiza el resumen de filtros."""
        self._pintar_id = None
        self._actualizar_resumen_filtros()
        self.pintar()

    def _enfocar_busqueda(self):
        """Lleva el foco al buscador y selecciona su contenido."""
        self.entrada_busqueda.focus_set()
        self.entrada_busqueda.select_range(0, "end")

    def _escape(self):
        """Limpia la seleccion, el texto o los filtros, en ese orden."""
        if self.urls_seleccionadas():
            self.limpiar_seleccion()
        elif self.var_texto.get():
            self.limpiar_texto()
        else:
            self.limpiar_filtros()

    def _menu_contextual(self, evento):
        """Selecciona la fila bajo el cursor y abre el menu contextual."""
        fila = self.tabla.identify_row(evento.y)
        if fila and fila not in self.tabla.selection():
            self.tabla.selection_set(fila)
            self.tabla.focus(fila)
        try:
            self.menu_tabla.tk_popup(evento.x_root, evento.y_root)
        finally:
            self.menu_tabla.grab_release()

    def ordenar_por(self, columna):
        """Ordena por la columna clicada y alterna ascendente/descendente."""
        if self.orden_criterio == columna:
            self.orden_desc = not self.orden_desc
        else:
            self.orden_criterio = columna
            self.orden_desc = columna in ("compat", "dias")
        self._actualizar_encabezados()
        self.pintar()
        self._guardar_estado_ui()

    def _actualizar_encabezados(self):
        """Pinta los encabezados con la flecha del orden activo."""
        titulos = {
            "titulo": self.texto("tabla.columna.puesto"),
            "empresa": self.texto("tabla.columna.empresa"),
            "enfoque": self.texto("tabla.columna.enfoque"),
            "compat": self.texto("tabla.columna.compat"),
            "ubicacion": self.texto("tabla.columna.ubicacion"),
            "dias": self.texto("tabla.columna.dias"),
            "estado": self.texto("tabla.columna.estado"),
        }
        for columna, texto in titulos.items():
            if columna == self.orden_criterio:
                texto += " \u25bc" if self.orden_desc else " \u25b2"
            self.tabla.heading(columna, text=texto)

    def _guardar_estado_ui(self):
        """Guarda geometria, orden y panel de filtros para la proxima sesion."""
        guardar_estado_ui(
            {
                "geometry": self.raiz.geometry(),
                "orden_criterio": self.orden_criterio,
                "orden_desc": self.orden_desc,
                "filtros_abiertos": self._filtros_abiertos,
            }
        )

    def _actualizar_lbl_auto(self):
        """Muestra el estado y la proxima ejecucion de la busqueda automatica."""
        if self.var_auto.get() and self._proxima_auto:
            self.lbl_auto.config(
                text=self.texto(
                    "pie.auto_proxima", hora=self._proxima_auto.strftime("%H:%M")
                )
            )
        elif self.var_auto.get():
            self.lbl_auto.config(text=self.texto("pie.auto_activa"))
        else:
            self.lbl_auto.config(text=self.texto("pie.auto_apagada"))

    def cerrar(self):
        """Cancela temporizadores, guarda el estado visual y cierra la ventana."""
        self._cancelar_auto()
        if self._pintar_id is not None:
            self.raiz.after_cancel(self._pintar_id)
            self._pintar_id = None
        self._guardar_estado_ui()
        self.raiz.destroy()

    def _set_habilitado(self, activo, *botones):
        """Habilita o deshabilita los botones ttk recibidos segun el flag 'activo'."""
        for b in botones:
            if activo:
                b.state(["!disabled"])
            else:
                b.state(["disabled"])

    def mensaje(self, texto, color=None):
        """Escribe un aviso (y color opcional) en la barra de estado del pie."""
        self.lbl_mensaje.config(text=texto, fg=color or COLORES["texto"])
        self.raiz.update_idletasks()

    def recargar(self):
        """Relee ofertas, lista negra y compatibilidad; actualiza chips y repinta."""
        self.ofertas = cargar_ofertas()
        self.ofertas_por_url = {
            clave_url(o.get("url", "")): o for o in self.ofertas
        }
        self.negra = purgar_lista_negra()
        self.cfg = cargar_config()
        self.compat = {
            clave_url(o.get("url", "")): puntuar(o, self.cfg) for o in self.ofertas
        }
        resumen = resumen_ofertas(self.ofertas, self.compat, self.cfg, datetime_hoy())
        meta = int(self.cfg.get("meta_postulaciones_dia", 5) or 0)
        postuladas = postulaciones_hoy()
        texto_meta = (
            self.texto("encabezado.meta", postuladas=postuladas, meta=meta)
            if meta
            else self.texto("encabezado.meta_sin", postuladas=postuladas)
        )
        self.badges.config(
            text=self.texto(
                "encabezado.badges", activas=len(self.ofertas), nuevas=resumen["nuevas"]
            )
            + texto_meta
        )
        self._actualizar_chips()
        self._refrescar_opciones_filtros()
        self._actualizar_resumen_filtros()
        self.pintar()

    def pintar(self):
        """Vuelca la lista filtrada y ordenada, conservando seleccion y scroll."""
        if self._pintar_id is not None:
            self.raiz.after_cancel(self._pintar_id)
            self._pintar_id = None
        seleccion = set(self.tabla.selection())
        posicion = self.tabla.yview()[0] if self.tabla.get_children() else 0
        self.tabla.delete(*self.tabla.get_children())
        hoy = datetime_hoy()
        visibles = filtrar(self.ofertas, **self._leer_filtros(), compat=self.compat)
        visibles = ordenar(
            visibles, self.orden_criterio, self.orden_desc, self.compat
        )
        for i, o in enumerate(visibles):
            est = (o.get("estado_envio") or "").strip()
            info = self.compat.get(clave_url(o.get("url", ""))) or {}
            pct = info.get("porcentaje")
            dias = dias_de(o.get("fecha", ""), hoy)
            etiquetas = []
            if (o.get("fecha") or "") == hoy:
                etiquetas.append("nueva")
            if est == "Postulado":
                etiquetas.append("postulado")
            elif est == "Descartado":
                etiquetas.append("descartado")
            elif info.get("categoria") == CATEGORIA_COMPATIBLE:
                etiquetas.append("compat")
            elif info.get("categoria") == CATEGORIA_RELACIONADA:
                etiquetas.append("rel")
            if i % 2 == 1:
                etiquetas.append("alt")
            self.tabla.insert(
                "",
                "end",
                iid=o.get("url", f"fila{i}"),
                values=(
                    o.get("titulo", ""),
                    o.get("empresa") or "\u2014",
                    info.get("familia") or "\u2014",
                    f"{pct}%" if pct is not None else "-",
                    o.get("ubicacion", ""),
                    dias if dias is not None else "-",
                    est or "\u2014",
                ),
                tags=tuple(etiquetas),
            )
        presentes = [url for url in seleccion if self.tabla.exists(url)]
        if presentes:
            self.tabla.selection_set(presentes)
        if posicion:
            self.tabla.yview_moveto(posicion)
        if not self.ofertas:
            self.mensaje(self.texto("pie.sin_ofertas"))
        elif not visibles:
            self.mensaje(self.texto("pie.sin_resultados"))
        else:
            self.mensaje(self.texto("pie.listo"))
        self._actualizar_contadores()

    def urls_seleccionadas(self):
        """Devuelve las URLs (ids de fila) seleccionadas en la tabla."""
        return list(self.tabla.selection())

    def _actualizar_contadores(self):
        """Actualiza el resumen del pie y el detalle de la seleccion."""
        total = len(self.ofertas)
        visibles = len(self.tabla.get_children())
        n = len(self.urls_seleccionadas())
        texto = (
            self.texto("pie.mostrando", visibles=visibles, total=total)
            if total
            else self.texto("pie.cero_ofertas")
        )
        if n:
            texto += "   \u2022   " + self.texto("pie.seleccionadas", n=n)
        self.lbl_cuentas.config(text=texto)
        self._actualizar_detalle_seleccion()

    def _actualizar_detalle_seleccion(self):
        """Muestra fuente y antiguedad de la oferta seleccionada."""
        seleccion = self.urls_seleccionadas()
        if len(seleccion) != 1:
            self.lbl_detalle.config(text="")
            return
        oferta = self.ofertas_por_url.get(clave_url(seleccion[0]))
        if not oferta:
            self.lbl_detalle.config(text="")
            return
        dias = dias_de(oferta.get("fecha", ""), datetime_hoy())
        info = self.compat.get(clave_url(seleccion[0])) or {}
        fuente = oferta.get("fuente") or "\u2014"
        partes = [self.texto("pie.detalle_fuente", fuente=fuente)]
        if info.get("familia"):
            partes.append(self.texto("pie.detalle_enfoque", enfoque=info["familia"]))
        if dias is not None:
            partes.append(self.texto("pie.detalle_dias", dias=dias))
        self.lbl_detalle.config(text="  \u00b7  ".join(partes))

    def al_seleccionar(self, _=None):
        """Muestra la barra contextual y habilita sus acciones."""
        n = len(self.urls_seleccionadas())
        self._set_habilitado(
            n > 0,
            self.btn_eliminar,
            self.btn_marcar,
            self.btn_copiar,
            self.btn_abrir,
        )
        if n:
            self.lbl_sel.config(text=self.texto("seleccion.contador", n=n))
            if not self.barra_sel.winfo_manager():
                self.barra_sel.pack(
                    fill="x", padx=12, pady=(0, 6), before=self.marco_tabla
                )
        else:
            self.barra_sel.pack_forget()
        self._actualizar_contadores()

    def seleccionar_todo(self, _=None):
        """Marca todas las filas visibles (atajo Ctrl+A)."""
        hijos = self.tabla.get_children()
        if hijos:
            self.tabla.selection_set(hijos)
            self.tabla.focus(hijos[-1])
            self.tabla.see(hijos[0])
        self.al_seleccionar()

    def limpiar_seleccion(self, _=None):
        """Quita toda la seleccion de la tabla y actualiza contadores/botones."""
        self.tabla.selection_remove(self.tabla.selection())
        self.al_seleccionar()

    def abrir_oferta(self, _=None):
        """Abre en el navegador la URL de la fila elegida."""
        sel = self.urls_seleccionadas()
        if not sel:
            return
        url = sel[0]
        if not url.lower().startswith(("http://", "https://")):
            messagebox.showerror("Error", "La URL de la oferta no es valida.")
            return
        try:
            abrir_en_sistema(url)
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo abrir la oferta: {e}")

    def copiar_enlace(self):
        """Copia al portapapeles la URL o URLs seleccionadas."""
        sel = self.urls_seleccionadas()
        if not sel:
            return
        self.raiz.clipboard_clear()
        self.raiz.clipboard_append("\n".join(sel))
        self.mensaje(f"{len(sel)} enlace(s) copiado(s).", COLORES["verde"])

    def limpiar_texto(self):
        """Limpia solo el texto del buscador."""
        self.var_texto.set("")
        self._actualizar_resumen_filtros()

    def limpiar_filtros(self):
        """Restablece la categoria, los chips y los filtros avanzados."""
        self.var_texto.set("")
        self.var_categoria.set("Afines")
        self.var_nuevas.set(False)
        self.var_sin_postular.set(False)
        self.var_remoto.set(False)
        for variables in (self.var_fuentes, self.var_zonas, self.var_estados, self.var_familias):
            for variable in variables.values():
                variable.set(True)
        self._al_cambiar_chip()
        self._actualizar_resumen_filtros()

    def _ocupado(self, activo):
        """Marca ocupada la app: bloquea acciones lentas y muestra el progreso."""
        self.trabajando = activo
        estado = ["disabled"] if activo else ["!disabled"]
        for boton in (self.btn_buscar, self.btn_verificar, self.btn_perfil):
            boton.state(estado)
        self.al_seleccionar()
        if activo:
            self.progreso.pack(side="right")
            self.progreso.start(12)
        else:
            self.progreso.stop()
            self.progreso.config(mode="indeterminate", value=0)
            self.progreso.pack_forget()
            self.btn_cancelar.pack_forget()

    # ---------- Acciones de la toolbar ----------
    def accion_eliminar(self):
        """Borra las ofertas seleccionadas con confirmacion y las pasa a lista negra."""
        if self.trabajando:
            return
        sel = self.urls_seleccionadas()
        if not sel:
            return
        dias = dias_lista_negra()
        if not messagebox.askyesno(
            "Eliminar ofertas",
            f"¿Eliminar {len(sel)} oferta(s) seleccionada(s)?\n\n"
            f"No volveran a aparecer por {dias} dias (lista negra).",
        ):
            return
        try:
            n = eliminar_ofertas(sel)
            refrescar_reporte(0)
            self.recargar()
            self.mensaje(
                f"{n} oferta(s) eliminada(s). Lista negra: {dias} dias.",
                COLORES["verde"],
            )
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo eliminar: {e}")
            self.mensaje("Error al eliminar.", COLORES["peligro"])

    def accion_depurar(self):
        """Retira del CSV las ofertas que quedaron bajo el umbral de compatibilidad."""
        if self.trabajando:
            return
        urls = [
            o.get("url", "")
            for o in self.ofertas
            if (self.compat.get(clave_url(o.get("url", ""))) or {}).get("categoria")
            == CATEGORIA_DESCARTADA
        ]
        if not urls:
            self.mensaje("No hay ofertas incompatibles que depurar.", COLORES["verde"])
            return
        dias = dias_lista_negra()
        if not messagebox.askyesno(
            "Depurar incompatibles",
            f"¿Retirar {len(urls)} oferta(s) que no son compatibles con tu perfil?\n\n"
            f"No volveran a aparecer por {dias} dias (lista negra).",
        ):
            return
        try:
            n = eliminar_ofertas(urls)
            refrescar_reporte(0)
            self.recargar()
            self.mensaje(f"{n} oferta(s) incompatibles depuradas.", COLORES["verde"])
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo depurar: {e}")
            self.mensaje("Error al depurar.", COLORES["peligro"])

    def accion_marcar(self):
        """Aplica a la seleccion el estado del combo (Postulado, Descartado o vacio)."""
        valor = self.combo_estado_accion.get()
        estado = "" if valor == "(vacio)" else valor
        self.accion_marcar_valor(estado, etiqueta=estado or "Sin estado")

    def accion_marcar_valor(self, estado, etiqueta=None):
        """Aplica un estado concreto a la seleccion actual."""
        if self.trabajando:
            return
        sel = self.urls_seleccionadas()
        if not sel:
            return
        etiqueta = etiqueta or (estado or "Sin estado")
        try:
            n = aplicar_estado(sel, estado)
            self.recargar()
            self.mensaje(
                f"{n} oferta(s) marcada(s) como '{etiqueta}'.", COLORES["verde"]
            )
            if estado == "Postulado":
                self._guardar_fichas(sel)
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo marcar: {e}")

    def alternar_auto(self):
        """Activa o desactiva la busqueda periodica y guarda la preferencia."""
        try:
            if self.var_auto.get():
                minutos = int(cargar_config().get("app_auto_minutos", 0) or 0)
                if minutos <= 0:
                    minutos = 10
                    guardar_config_parcial({"app_auto_minutos": minutos})
                self._programar_auto(minutos)
                self.mensaje(f"Busqueda automatica cada {minutos} min.")
            else:
                self._cancelar_auto()
                guardar_config_parcial({"app_auto_minutos": 0})
                self.mensaje("Busqueda automatica desactivada.")
        except Exception as e:
            self.var_auto.set(False)
            self._cancelar_auto()
            messagebox.showerror(
                "Busqueda automatica", f"No se pudo guardar la preferencia: {e}"
            )

    def _programar_auto(self, minutos):
        """Agenda _auto_tick a 'minutos' y muestra la proxima ejecucion."""
        self._cancelar_auto()
        self._auto_id = self.raiz.after(int(minutos) * 60000, self._auto_tick)
        self._proxima_auto = datetime.now() + timedelta(minutes=int(minutos))
        self._actualizar_lbl_auto()

    def _cancelar_auto(self):
        """Cancela el timer de busqueda automatica si esta pendiente."""
        if getattr(self, "_auto_id", None) is not None:
            self.raiz.after_cancel(self._auto_id)
            self._auto_id = None
        self._proxima_auto = None
        if hasattr(self, "lbl_auto"):
            self._actualizar_lbl_auto()

    def _auto_tick(self):
        """Corre una busqueda si no hay trabajo en curso y agenda la siguiente."""
        self._auto_id = None
        self._proxima_auto = None
        minutos = int(cargar_config().get("app_auto_minutos", 0) or 0)
        if minutos <= 0 or not self.var_auto.get():
            self._actualizar_lbl_auto()
            return
        if not self.trabajando:
            self.accion_buscar()
        self._programar_auto(minutos)

    # ---------- Cola de hilos (trabajo en segundo plano) ----------
    def _correr_hilo(self, funcion, al_terminar=None):
        """Ejecuta 'funcion' en un hilo daemon y encola el resultado para la UI."""
        if self.trabajando:
            return
        self._ocupado(True)

        def trabajador():
            """Corre la funcion y encola ('fin', resultado, error, callback) al terminar."""
            resultado = None
            error = None
            try:
                resultado = funcion()
            except Exception as e:
                error = e
            self.cola.put(("fin", resultado, error, al_terminar))

        threading.Thread(target=trabajador, daemon=True).start()
        # Tk solo admite llamadas desde su hilo principal: el hilo encola y after() lo drena.
        self.raiz.after(120, self._procesar_cola)

    def _procesar_cola(self):
        """Drena los eventos 'linea'/'fin' en el hilo principal y se reprograma si sigue el trabajo."""
        try:
            while True:
                evento = self.cola.get_nowait()
                if evento[0] == "linea":
                    self.mensaje(evento[1])
                elif evento[0] == "progreso":
                    self._actualizar_progreso(evento[1])
                elif evento[0] == "fin":
                    _, resultado, error, al_terminar = evento
                    self._ocupado(False)
                    if error is not None:
                        messagebox.showerror("Error", f"Fallo la operacion: {error}")
                        self.mensaje(f"Error: {error}", COLORES["peligro"])
                    elif al_terminar:
                        al_terminar(resultado)
        except queue.Empty:
            pass
        if self.trabajando:
            self.raiz.after(150, self._procesar_cola)

    # ---------- Buscar y verificar en subprocess ----------
    def accion_buscar(self):
        """Lanza la busqueda en un subprocess, muestra su salida y refresca al terminar."""
        if self.trabajando:
            return
        self._ocupado(True)
        try:
            if os.path.exists(self._cancelar_ruta):
                os.remove(self._cancelar_ruta)
        except OSError:
            pass
        self.btn_cancelar.state(["!disabled"])
        self.btn_cancelar.pack(side="right", padx=(0, 8))

        def trabajador():
            """Ejecuta la busqueda, encola cada linea de salida y luego el evento 'fin'."""
            error = None
            codigo = None
            entorno = dict(os.environ)
            entorno["BUSCADOR_PROGRESO_JSON"] = "1"
            entorno["BUSCADOR_CANCELAR"] = self._cancelar_ruta
            try:
                proc = subprocess.Popen(
                    comando_busqueda(),
                    cwd=BASE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    encoding="utf-8", errors="replace", env=entorno,
                )
                self._proceso_busqueda = proc
                for linea in proc.stdout:
                    linea = linea.strip()
                    if not linea:
                        continue
                    evento = None
                    if linea.startswith("{"):
                        try:
                            evento = json.loads(linea)
                        except ValueError:
                            evento = None
                    if isinstance(evento, dict) and evento.get("evento"):
                        self.cola.put(("progreso", evento))
                    else:
                        self.cola.put(("linea", linea[:130]))
                proc.wait()
                codigo = proc.returncode
            except Exception as e:
                error = e
            finally:
                self._proceso_busqueda = None
            self.cola.put(("fin", codigo, error, self._fin_buscar))

        threading.Thread(target=trabajador, daemon=True).start()
        self.raiz.after(120, self._procesar_cola)

    def accion_cancelar(self):
        """Pide detener la busqueda: bandera cooperativa y terminate de respaldo."""
        if not self.trabajando:
            return
        try:
            with open(self._cancelar_ruta, "w", encoding="utf-8") as archivo:
                archivo.write("cancelar")
        except OSError:
            pass
        self.btn_cancelar.state(["disabled"])
        self.mensaje(self.texto("barra.cancelando"), COLORES["ambar"])
        self.raiz.after(1500, self._forzar_cancelar)

    def _forzar_cancelar(self):
        """Si el subproceso sigue vivo 1.5 s despues, se termina a la fuerza."""
        proceso = self._proceso_busqueda
        if proceso is not None and proceso.poll() is None:
            try:
                proceso.terminate()
            except OSError:
                pass

    def _actualizar_progreso(self, evento):
        """Pinta los eventos JSON del motor en la barra de progreso."""
        tipo = evento.get("evento")
        if tipo == "progreso":
            total = int(evento.get("global_total") or 0)
            hechas = int(evento.get("global_completadas") or 0)
            self.progreso.stop()
            self.progreso.config(
                mode="determinate", maximum=max(1, total), value=hechas
            )
            self.mensaje(
                self.texto(
                    "barra.progreso",
                    fuente=evento.get("fuente", ""),
                    hechas=hechas,
                    total=total,
                )
            )
        elif tipo == "fuente":
            self.mensaje(
                self.texto(
                    "barra.fuente",
                    fuente=evento.get("fuente", ""),
                    ofertas=evento.get("ofertas", 0),
                )
            )
        elif tipo == "fin":
            self.mensaje(
                self.texto(
                    "barra.fin",
                    unicas=evento.get("unicas", 0),
                    duracion=evento.get("duracion_total", 0),
                )
            )

    def _fin_buscar(self, codigo):
        """Recarga tras la busqueda y avisa si termino con errores (codigo distinto de 0)."""
        try:
            if os.path.exists(self._cancelar_ruta):
                os.remove(self._cancelar_ruta)
        except OSError:
            pass
        self._proceso_busqueda = None
        self.recargar()
        if codigo == 0:
            self.mensaje("Busqueda finalizada. Tabla actualizada.", COLORES["verde"])
        else:
            self.mensaje("La busqueda termino con errores (revisa la consola).", COLORES["peligro"])

    def accion_verificar(self):
        """Comprueba disponibilidad en un hilo y retira las ofertas que ya no existen."""
        def verificar_directo():
            """Corre verificar_ofertas con la config actual y devuelve (retiradas, revisadas)."""
            from verificar import verificar_ofertas

            retiradas, revisadas = verificar_ofertas(cargar_config())
            return retiradas, revisadas

        def al_terminar(resultado):
            """Recarga y avisa cuantas ofertas se retiraron o que todas siguen activas."""
            retiradas, revisadas = resultado
            self.recargar()
            if retiradas:
                self.mensaje(
                    f"{len(retiradas)} oferta(s) ya no disponibles retiradas "
                    f"(revisadas {revisadas}).",
                    COLORES["verde"],
                )
            else:
                self.mensaje(
                    f"Verificadas {revisadas}: todas siguen disponibles.",
                    COLORES["verde"],
                )

        self._correr_hilo(verificar_directo, al_terminar)




def comando_busqueda():
    """Devuelve el comando que corre una busqueda completa.

    Empaquetada (PyInstaller) la app se relanza a si misma con `--buscar`;
    desde el codigo fuente se ejecuta main.py con el interprete actual.
    """
    if getattr(sys, "frozen", False):
        return [sys.executable, "--buscar"]
    return [python_consola(), os.path.join(BASE, "main.py")]


def _activar_dpi():
    """Activa el escalado nitido de Windows en pantallas de alta densidad."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def ejecutar():
    """Crea la ventana raiz, monta la Aplicacion y arranca el bucle mainloop de Tk.

    Si config.json aun no existe, agenda el asistente de bienvenida justo
    despues de montar la ventana (Aplicacion.recargar crea el archivo).
    """
    _activar_dpi()
    raiz = tk.Tk()
    primera = not os.path.exists(CONFIG_PATH)
    try:
        app = Aplicacion(raiz)
    except DatosDeVersionFutura as e:
        messagebox.showerror("Version de datos", str(e), parent=raiz)
        raiz.destroy()
        return
    if primera:
        raiz.after(200, app.accion_bienvenida)
    raiz.mainloop()


def main_entrada(argv=None):
    """Punto de entrada: ventana normal o `--buscar` para una corrida sin GUI.

    El modo `--buscar` lo usa la app empaquetada para lanzar la busqueda como
    subprocess del mismo ejecutable; desde el codigo fuente se usa main.py.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--version" in argv:
        print(f"Buscador de Puestos {__version__}")
        return
    if "--buscar" in argv:
        from main import main as correr_busqueda

        correr_busqueda()
        return
    try:
        ejecutar()
    except Exception:
        import traceback

        try:
            registrar("ERROR app " + traceback.format_exc().replace("\n", " | "))
            messagebox.showerror("Error inesperado", traceback.format_exc()[-600:])
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main_entrada()
