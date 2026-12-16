"""Ventanas secundarias: perfil, preferencias, postulados, lista negra,
estadisticas y asistente de bienvenida.

Se mezclan con la clase principal mediante VentanasMixin; los metodos usan
self.raiz, self.mensaje(), self.recargar(), etc.
"""
import sys
import threading
from datetime import datetime

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from actualizaciones import (
    aplicar,
    consultar_ultima,
    descargar,
    elegir_asset,
    hash_publicado,
    hay_actualizacion,
    sufijo_asset,
)
from idioma import IDIOMA_DEFECTO, IDIOMAS, normalizar_idioma
from interfaz.helpers import (
    COLORES,
    ETIQUETAS_CV,
    calcular_estadisticas,
    datetime_hoy,
    fusionar_palabras,
    fusionar_perfil,
    guardar_config_parcial,
    guardar_perfil,
    leer_cv,
    leer_perfil,
    proponer_palabras,
    restaurar_negra,
)
from main import (
    DATA,
    abrir_en_sistema,
    cargar_config,
    cargar_lista_negra,
    clave_url,
    dias_lista_negra,
    guardar_config,
    registrar,
)
from postulados import (
    actualizar_postulado,
    cargar_postulados,
    eliminar_postulado,
    extraer_descripcion,
    guardar_postulado,
)
from texto import sin_acentos
from version import __version__


class VentanasMixin:
    def accion_guardar_ficha(self):
        """Guarda a mano la ficha de las ofertas seleccionadas, sin cambiar su estado."""
        sel = self.urls_seleccionadas()
        if not sel:
            return
        self._guardar_fichas(sel)

    def _guardar_fichas(self, urls):
        """Guarda la ficha de las ofertas dadas y descarga su descripcion en segundo plano."""
        claves = {clave_url(u) for u in urls}
        ofertas = [o for o in self.ofertas if clave_url(o.get("url", "")) in claves]
        if not ofertas:
            return
        for oferta in ofertas:
            guardar_postulado(oferta)
        self.mensaje(
            f"Ficha guardada de {len(ofertas)} puesto(s); descargando descripcion...",
            COLORES["acento"],
        )
        threading.Thread(
            target=self._descargar_descripciones, args=(ofertas,), daemon=True
        ).start()

    def _descargar_descripciones(self, ofertas):
        """Hilo secundario: descarga y guarda la descripcion de cada oferta.

        Nunca toca la interfaz directamente: avisa al hilo principal con after().
        """
        guardadas = 0
        for oferta in ofertas:
            try:
                descripcion = extraer_descripcion(oferta.get("url", ""))
            except Exception:
                descripcion = ""
            if descripcion:
                guardar_postulado(oferta, descripcion=descripcion)
                guardadas += 1

        def aviso():
            self.mensaje(
                f"Descripcion guardada en {guardadas}/{len(ofertas)} ficha(s). "
                "Revisalas en el menu > Postulados.",
                COLORES["verde"],
            )

        try:
            self.raiz.after(0, aviso)
        except Exception:
            pass

    def accion_postulados(self):
        """Abre el historial de postulados con la descripcion guardada de cada puesto."""
        registros = cargar_postulados()
        top = tk.Toplevel(self.raiz)
        top.title(f"Postulados guardados ({len(registros)})")
        top.geometry("1020x600")
        top.configure(bg=COLORES["fondo"])
        tk.Label(
            top,
            text="Fichas guardadas: aunque la oferta original se borre, aqui queda su informacion.",
            bg=COLORES["fondo"], fg=COLORES["texto"], font=("Segoe UI", 10), pady=8,
        ).pack(fill="x", padx=12)
        if not registros:
            tk.Label(
                top, text="Todavia no hay postulados guardados. Marca una oferta como 'Postulado'.",
                bg=COLORES["fondo"], fg=COLORES["texto"], font=("Segoe UI", 10),
            ).pack(pady=30)
            return

        panel = tk.PanedWindow(top, orient="horizontal", bg=COLORES["fondo"])
        panel.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        izquierda = tk.Frame(panel, bg=COLORES["fondo"])
        columnas = ("fecha", "puesto", "empresa")
        tabla = ttk.Treeview(
            izquierda, columns=columnas, show="headings", selectmode="browse"
        )
        for columna, texto, ancho in (
            ("fecha", "Fecha", 90), ("puesto", "Puesto", 260), ("empresa", "Empresa", 130),
        ):
            tabla.heading(columna, text=texto)
            tabla.column(columna, width=ancho, anchor="w")
        scroll = ttk.Scrollbar(izquierda, orient="vertical", command=tabla.yview)
        tabla.configure(yscrollcommand=scroll.set)
        tabla.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        panel.add(izquierda, minsize=420)

        derecha = tk.Frame(panel, bg=COLORES["fondo"])
        lbl_url = tk.Label(
            derecha, text="", bg=COLORES["fondo"], fg=COLORES["acento_oscuro"],
            font=("Segoe UI", 9), anchor="w", justify="left", wraplength=500,
        )
        lbl_url.pack(fill="x", pady=(0, 4))
        tk.Label(
            derecha, text="Descripcion del puesto:", bg=COLORES["fondo"],
            fg=COLORES["texto"], font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x")
        texto_desc = tk.Text(
            derecha, height=16, wrap="word", font=("Segoe UI", 10),
            bg=COLORES["blanco"], fg=COLORES["texto"], relief="solid", bd=1,
        )
        texto_desc.pack(fill="both", expand=True, pady=(2, 6))
        tk.Label(
            derecha, text="Notas (entrevista, contacto, salario...):", bg=COLORES["fondo"],
            fg=COLORES["texto"], font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(fill="x")
        texto_notas = tk.Text(
            derecha, height=4, wrap="word", font=("Segoe UI", 10),
            bg=COLORES["blanco"], fg=COLORES["texto"], relief="solid", bd=1,
        )
        texto_notas.pack(fill="x", pady=(2, 6))
        botones = tk.Frame(derecha, bg=COLORES["fondo"])
        botones.pack(fill="x")

        claves = sorted(
            registros,
            key=lambda k: registros[k].get("fecha_actualizado", ""),
            reverse=True,
        )
        por_item = {}

        def rellenar(clave):
            ficha = cargar_postulados().get(clave) or {}
            lbl_url.configure(text=ficha.get("url", ""))
            for widget, valor in (
                (texto_desc, ficha.get("descripcion", "")),
                (texto_notas, ficha.get("notas", "")),
            ):
                widget.delete("1.0", "end")
                widget.insert("1.0", valor or "(sin contenido)")

        def al_elegir(_evento=None):
            sel = tabla.selection()
            if sel:
                rellenar(por_item[sel[0]])

        def guardar_notas():
            sel = tabla.selection()
            if not sel:
                return
            clave = por_item[sel[0]]
            actualizar_postulado(clave, notas=texto_notas.get("1.0", "end").strip())
            self.mensaje("Notas guardadas.", COLORES["verde"])

        def abrir_oferta():
            sel = tabla.selection()
            if sel:
                url = (cargar_postulados().get(por_item[sel[0]]) or {}).get("url", "")
                if url:
                    abrir_en_sistema(url)

        def copiar_descripcion():
            top.clipboard_clear()
            top.clipboard_append(texto_desc.get("1.0", "end").strip())
            self.mensaje("Descripcion copiada al portapapeles.", COLORES["verde"])

        def borrar_ficha():
            sel = tabla.selection()
            if not sel:
                return
            clave = por_item[sel[0]]
            if not messagebox.askyesno("Eliminar ficha", "¿Borrar esta ficha guardada?"):
                return
            eliminar_postulado(clave)
            tabla.delete(sel[0])
            texto_desc.delete("1.0", "end")
            texto_notas.delete("1.0", "end")
            lbl_url.configure(text="")

        ttk.Button(botones, text="Guardar notas", style="Verde.TButton",
                   command=guardar_notas).pack(side="left", padx=(0, 6))
        ttk.Button(botones, text="Abrir oferta", style="Secundario.TButton",
                   command=abrir_oferta).pack(side="left", padx=(0, 6))
        ttk.Button(botones, text="Copiar descripcion", style="Secundario.TButton",
                   command=copiar_descripcion).pack(side="left", padx=(0, 6))
        ttk.Button(botones, text="Eliminar ficha", style="Peligro.TButton",
                   command=borrar_ficha).pack(side="left")
        panel.add(derecha, minsize=480)

        for clave in claves:
            ficha = registros[clave]
            item = tabla.insert(
                "", "end",
                values=(
                    ficha.get("fecha_guardado", "")[:10],
                    ficha.get("titulo", "(sin titulo)"),
                    ficha.get("empresa", ""),
                ),
            )
            por_item[item] = clave
        tabla.bind("<<TreeviewSelect>>", al_elegir)
        if claves:
            primero = tabla.get_children()[0]
            tabla.selection_set(primero)
            rellenar(por_item[primero])

    # ---------- Ventanas secundarias ----------
    def accion_negra(self):
        """Abre la ventana de lista negra, con sus ofertas y el boton para restaurarlas."""
        dias = dias_lista_negra()
        top = tk.Toplevel(self.raiz)
        top.title(f"Lista negra ({dias} dias)")
        top.geometry("760x420")
        top.configure(bg=COLORES["fondo"])
        tk.Label(
            top,
            text="Ofertas eliminadas: el sistema no las trae de nuevo hasta la fecha indicada.",
            bg=COLORES["fondo"], fg=COLORES["texto"], font=("Segoe UI", 10), pady=8,
        ).pack(fill="x", padx=12)
        marco = tk.Frame(top, padx=12)
        marco.pack(fill="both", expand=True)
        t = ttk.Treeview(marco, columns=("titulo", "fuente", "hasta", "restan"), show="headings",
                         selectmode="extended")
        t.heading("titulo", text="Puesto")
        t.heading("fuente", text="Fuente")
        t.heading("hasta", text="Hasta")
        t.heading("restan", text="Dias restantes")
        t.column("titulo", width=380, anchor="w")
        t.column("fuente", width=110, anchor="center")
        t.column("hasta", width=110, anchor="center")
        t.column("restan", width=100, anchor="center")
        scroll = ttk.Scrollbar(marco, orient="vertical", command=t.yview)
        t.configure(yscrollcommand=scroll.set)
        t.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        hoy = datetime_hoy()

        def pintar_negra():
            """Repuebla la tabla negra: titulo, fuente, fecha limite y dias restantes."""
            t.delete(*t.get_children())
            negra = cargar_lista_negra()
            for url, info in negra.items():
                hasta = info.get("hasta", "")
                try:
                    restan = (datetime.strptime(hasta, "%Y-%m-%d") - datetime.strptime(hoy, "%Y-%m-%d")).days
                except Exception:
                    restan = "-"
                t.insert("", "end", iid=url,
                         values=(info.get("titulo") or "(sin titulo, ver URL al restaurar)",
                                 info.get("fuente", ""), hasta, restan))

        pintar_negra()

        def restaurar():
            """Devuelve a la busqueda las filas elegidas de la lista negra, con confirmacion."""
            sel = list(t.selection())
            if not sel:
                return
            if not messagebox.askyesno("Restaurar", f"¿Devolver {len(sel)} oferta(s) a la busqueda?", parent=top):
                return
            n = restaurar_negra(sel)
            pintar_negra()
            self.recargar()
            self.mensaje(f"{n} oferta(s) fuera de la lista negra.", COLORES["verde"])

        barra = tk.Frame(top, bg=COLORES["fondo"], pady=10, padx=12)
        barra.pack(fill="x")
        ttk.Button(barra, text="Restaurar seleccionadas", style="Verde.TButton",
                   command=restaurar).pack(side="left")
        ttk.Button(barra, text="Cerrar", command=top.destroy).pack(side="right")

    def accion_perfil(self):
        """Abre el editor de perfil (busqueda y compatibilidad) y guarda en config.json."""
        cfg = cargar_config()
        top = tk.Toplevel(self.raiz)
        top.title("Editar perfil de busqueda")
        top.geometry("700x760")
        top.configure(bg=COLORES["fondo"])
        tk.Label(
            top,
            text="Define tus zonas y palabras. La compatibilidad se recalcula al guardar.",
            bg=COLORES["fondo"], fg=COLORES["texto"], font=("Segoe UI", 10), pady=8,
        ).pack(fill="x", padx=12)
        cuaderno = ttk.Notebook(top)
        cuaderno.pack(fill="both", expand=True, padx=12)
        cajas = {}

        def pestana(titulo, campos):
            """Crea una pestana con una caja de texto por campo y la agrega al cuaderno."""
            marco = tk.Frame(cuaderno, bg=COLORES["fondo"], padx=10, pady=6)
            cuaderno.add(marco, text=titulo)
            for etiqueta, clave, alto in campos:
                tk.Label(marco, text=etiqueta, bg=COLORES["fondo"], anchor="w",
                         font=("Segoe UI", 9, "bold")).pack(fill="x", pady=(6, 1))
                caja = tk.Text(marco, height=alto, wrap="none", font=("Consolas", 9))
                caja.insert("1.0", "\n".join(cfg.get(clave) or []))
                caja.pack(fill="x")
                cajas[clave] = caja
            return marco

        m_busqueda = pestana("Busqueda", (
            ("Zonas (una por linea)", "zonas", 6),
            ("Terminos de busqueda (una por linea)", "palabras_clave_busqueda", 6),
        ))
        var_remoto = tk.BooleanVar(value=bool(cfg.get("incluir_remoto", True)))
        ttk.Checkbutton(m_busqueda, text="Incluir ofertas remotas sin importar la zona",
                        variable=var_remoto).pack(anchor="w", pady=(10, 0))

        m_comp = pestana("Compatibilidad", (
            ("Palabras fuertes x3 (puestos de TI)", "palabras_fuertes", 4),
            ("Palabras medias x2 (afines a TI)", "palabras_clave", 4),
            ("Contexto x1 (tecnologias y herramientas)", "palabras_contexto", 3),
            ("Castigos -1 (bajan el puntaje: ingles avanzado...)", "palabras_castigo", 2),
            ("Palabras que descartan (ventas, aire acondicionado...)", "palabras_excluidas", 4),
        ))
        # El motor trata palabras_excluidas e incompatibles igual (anulan la
        # oferta), asi que en el editor se muestran y guardan juntas.
        cajas["palabras_excluidas"].delete("1.0", "end")
        cajas["palabras_excluidas"].insert(
            "1.0",
            "\n".join(list(cfg.get("palabras_excluidas") or []) + list(cfg.get("incompatibles") or [])),
        )

        m_enfoques = pestana("Enfoques", (
            ("Anclas de puesto (sin una, la oferta no entra)", "anclas_puesto", 12),
        ))
        tk.Label(
            m_enfoques,
            text=(
                "Son las frases que debe contener el TITULO para que la oferta sea\n"
                "del perfil: soporte, redes, infraestructura, help desk, NOC...\n"
                "La app ademas etiqueta cada oferta como Soporte, Redes,\n"
                "Infraestructura, Campo, Aplicaciones o Seguridad."
            ),
            bg=COLORES["fondo"], fg="#5D6D7E", anchor="w", justify="left",
            font=("Segoe UI", 9),
        ).pack(fill="x", pady=(8, 0))

        marco_umbral = tk.Frame(m_comp, bg=COLORES["fondo"])
        marco_umbral.pack(fill="x", pady=(10, 0))
        tk.Label(marco_umbral, text="Compatible desde (%):", bg=COLORES["fondo"]).pack(side="left")
        var_minima = tk.StringVar(value=str(cfg.get("compatibilidad_minima", 70)))
        ttk.Entry(marco_umbral, textvariable=var_minima, width=5).pack(side="left", padx=(4, 16))
        tk.Label(marco_umbral, text="Relacionada desde (%):", bg=COLORES["fondo"]).pack(side="left")
        var_relacionada = tk.StringVar(value=str(cfg.get("compatibilidad_relacionada", 40)))
        ttk.Entry(marco_umbral, textvariable=var_relacionada, width=5).pack(side="left", padx=(4, 0))

        def guardar():
            """Valida, escribe config.json con lo editado y cierra la ventana."""
            datos = cargar_config()
            for clave, caja in cajas.items():
                datos[clave] = [l.strip() for l in caja.get("1.0", "end").splitlines() if l.strip()]
            try:
                minima = int(var_minima.get().strip())
                relacionada = int(var_relacionada.get().strip())
            except ValueError:
                messagebox.showwarning(
                    "Perfil", "Los umbrales deben ser numeros entre 0 y 100.", parent=top)
                return
            if not (0 <= relacionada <= minima <= 100):
                messagebox.showwarning(
                    "Perfil",
                    "Debe cumplirse: 0 <= Relacionada <= Compatible <= 100.",
                    parent=top,
                )
                return
            datos["compatibilidad_minima"] = minima
            datos["compatibilidad_relacionada"] = relacionada
            datos["incompatibles"] = []
            datos["incluir_remoto"] = bool(var_remoto.get())
            if not datos["zonas"] and not datos["incluir_remoto"]:
                messagebox.showwarning(
                    "Perfil",
                    "Deja al menos una zona o activa 'Incluir ofertas remotas'.",
                    parent=top,
                )
                return
            try:
                guardar_config(datos)
            except Exception as e:
                messagebox.showerror(
                    "Error", f"No se pudo guardar el perfil: {e}", parent=top
                )
                return
            top.destroy()
            self.recargar()
            self.mensaje("Perfil guardado: la proxima busqueda y los puntajes ya lo usan.",
                         COLORES["verde"])

        def importar_cv():
            """Abre una ventana para pegar el CV y agregar a las cajas lo detectado."""
            ventana = tk.Toplevel(top)
            ventana.title("Importar CV o perfil")
            ventana.geometry("720x620")
            ventana.configure(bg=COLORES["fondo"])
            marco = tk.Frame(ventana, bg=COLORES["fondo"], padx=14, pady=12)
            marco.pack(fill="both", expand=True)
            tk.Label(
                marco,
                text=(
                    "Pega tu CV o perfil y la app propone palabras para tus listas.\n"
                    "Nada se agrega hasta que confirmes."
                ),
                bg=COLORES["fondo"], fg=COLORES["texto"], anchor="w",
                justify="left", font=("Segoe UI", 10),
            ).pack(fill="x")
            caja_cv = tk.Text(marco, height=14, wrap="word", font=("Consolas", 9))
            caja_cv.pack(fill="both", expand=True, pady=(8, 8))
            resumen = tk.Text(
                marco, height=7, wrap="word", font=("Segoe UI", 9),
                state="disabled", bg=COLORES["blanco"],
            )
            resumen.pack(fill="x")

            def leer_caja(caja):
                """Devuelve las lineas no vacias de una caja de texto."""
                return [
                    l.strip() for l in caja.get("1.0", "end").splitlines() if l.strip()
                ]

            def cargar_archivo():
                """Carga un CV (PDF, DOCX, TXT o MD) y lo pega en la caja."""
                ruta = filedialog.askopenfilename(
                    parent=ventana,
                    title="Cargar CV",
                    filetypes=[("CV", "*.pdf *.docx *.txt *.md"), ("Todos", "*.*")],
                )
                if not ruta:
                    return
                try:
                    contenido = leer_cv(ruta)
                except Exception as e:
                    messagebox.showerror("Cargar CV", str(e), parent=ventana)
                    return
                caja_cv.delete("1.0", "end")
                caja_cv.insert("1.0", contenido)

            def mostrar_resumen(nuevas):
                """Escribe en el resumen de solo lectura el detalle de lo detectado."""
                resumen.config(state="normal")
                resumen.delete("1.0", "end")
                if not nuevas:
                    resumen.insert("1.0", "No se detectaron palabras nuevas que agregar.")
                for clave, palabras in nuevas.items():
                    resumen.insert(
                        "end",
                        f"{ETIQUETAS_CV.get(clave, clave)}:\n  " + ", ".join(palabras) + "\n",
                    )
                resumen.config(state="disabled")

            def analizar():
                """Calcula propuestas, pide confirmacion y las agrega a las cajas."""
                texto = caja_cv.get("1.0", "end").strip()
                if not texto:
                    messagebox.showinfo(
                        "Importar CV", "Pega primero tu CV o perfil.", parent=ventana)
                    return
                cfg_cajas = {clave: leer_caja(caja) for clave, caja in cajas.items()}
                propuestas = proponer_palabras(texto, cfg_cajas)
                nuevas = {}
                total = 0
                for clave, palabras in propuestas.items():
                    if clave not in cajas or not palabras:
                        continue
                    existentes = {sin_acentos(p) for p in cfg_cajas[clave]}
                    sobrantes = [p for p in palabras if sin_acentos(p) not in existentes]
                    if sobrantes:
                        nuevas[clave] = sobrantes
                        total += len(sobrantes)
                mostrar_resumen(nuevas)
                if not total:
                    return
                detalle = "\n".join(
                    f"- {ETIQUETAS_CV.get(c, c)}: {', '.join(p)}"
                    for c, p in nuevas.items()
                )
                if not messagebox.askyesno(
                    "Importar CV",
                    f"Se agregaran {total} palabra(s):\n\n{detalle}\n\n"
                    "¿Agregarlas a las cajas del perfil?",
                    parent=ventana,
                ):
                    return
                for clave, palabras in nuevas.items():
                    caja = cajas[clave]
                    contenido = caja.get("1.0", "end-1c")
                    prefijo = ""
                    if contenido.strip():
                        prefijo = "" if contenido.endswith("\n") else "\n"
                    caja.insert("end-1c", prefijo + "\n".join(palabras))
                messagebox.showinfo(
                    "Importar CV",
                    f"Se agregaron {total} palabra(s). "
                    "Revisa las pestanas y guarda el perfil.",
                    parent=ventana,
                )

            barra_cv = tk.Frame(marco, bg=COLORES["fondo"], pady=8)
            barra_cv.pack(fill="x")
            ttk.Button(barra_cv, text="Cargar archivo", style="Secundario.TButton",
                       command=cargar_archivo).pack(side="left", padx=(0, 8))
            ttk.Button(barra_cv, text="Analizar", style="Verde.TButton",
                       command=analizar).pack(side="left")
            ttk.Button(barra_cv, text="Cerrar",
                       command=ventana.destroy).pack(side="right")

        def exportar_perfil():
            """Guarda el perfil (sin correo ni datos locales) en un JSON elegido."""
            ruta = filedialog.asksaveasfilename(
                parent=top,
                title="Exportar perfil",
                defaultextension=".json",
                initialfile="perfil-buscador.json",
                filetypes=[("Perfil JSON", "*.json")],
            )
            if not ruta:
                return
            try:
                guardar_perfil(ruta, cargar_config())
            except Exception as e:
                messagebox.showerror(
                    "Exportar perfil", f"No se pudo guardar: {e}", parent=top)
                return
            messagebox.showinfo(
                "Exportar perfil",
                f"Perfil guardado en:\n{ruta}\n\nNo incluye tu clave de correo.",
                parent=top,
            )

        def importar_perfil():
            """Carga un perfil exportado, confirma y reemplaza lo compartible."""
            ruta = filedialog.askopenfilename(
                parent=top,
                title="Importar perfil",
                filetypes=[("Perfil JSON", "*.json"), ("Todos", "*.*")],
            )
            if not ruta:
                return
            importado = leer_perfil(ruta)
            if importado is None:
                messagebox.showerror(
                    "Importar perfil", "El archivo no es un perfil valido.", parent=top)
                return
            if not messagebox.askyesno(
                "Importar perfil",
                "Se reemplazaran tus zonas, terminos, palabras y umbrales por los "
                "del archivo.\n\nTu correo y los datos de este equipo se conservan. "
                "¿Continuar?",
                parent=top,
            ):
                return
            try:
                guardar_config(fusionar_perfil(cargar_config(), importado))
            except Exception as e:
                messagebox.showerror(
                    "Importar perfil", f"No se pudo importar: {e}", parent=top)
                return
            top.destroy()
            self.recargar()
            self.mensaje("Perfil importado.", COLORES["verde"])

        barra = tk.Frame(top, bg=COLORES["fondo"], pady=10, padx=14)
        barra.pack(fill="x")
        ttk.Button(barra, text="Guardar", style="Verde.TButton", command=guardar).pack(side="left")
        ttk.Button(barra, text="Importar CV", style="Secundario.TButton",
                   command=importar_cv).pack(side="left", padx=(8, 0))
        ttk.Button(barra, text="Exportar perfil", style="Secundario.TButton",
                   command=exportar_perfil).pack(side="left", padx=(8, 0))
        ttk.Button(barra, text="Importar perfil", style="Secundario.TButton",
                   command=importar_perfil).pack(side="left", padx=(8, 0))
        ttk.Button(barra, text="Cancelar", command=top.destroy).pack(side="left", padx=(8, 0))

    def accion_bienvenida(self):
        """Asistente del primer arranque: zonas, remoto y palabras desde el CV."""
        cfg = cargar_config()
        top = tk.Toplevel(self.raiz)
        top.title(self.texto("bienvenida.ventana"))
        top.geometry("700x720")
        top.configure(bg=COLORES["fondo"])
        marco = tk.Frame(top, bg=COLORES["fondo"], padx=18, pady=14)
        marco.pack(fill="both", expand=True)
        tk.Label(
            marco,
            text=self.texto("bienvenida.titulo"),
            bg=COLORES["fondo"], fg=COLORES["encabezado"],
            font=("Segoe UI", 15, "bold"), anchor="w",
        ).pack(fill="x")
        tk.Label(
            marco,
            text=self.texto("bienvenida.descripcion"),
            bg=COLORES["fondo"], fg=COLORES["texto"], anchor="w", justify="left",
            font=("Segoe UI", 10),
        ).pack(fill="x", pady=(4, 12))

        tk.Label(
            marco, text=self.texto("bienvenida.zonas"),
            bg=COLORES["fondo"], anchor="w", font=("Segoe UI", 9, "bold"),
        ).pack(fill="x")
        var_zonas = tk.StringVar(value=", ".join(cfg.get("zonas") or []))
        ttk.Entry(marco, textvariable=var_zonas).pack(fill="x", pady=(2, 8))
        var_remoto = tk.BooleanVar(value=bool(cfg.get("incluir_remoto", True)))
        ttk.Checkbutton(
            marco, text=self.texto("bienvenida.remoto"),
            variable=var_remoto,
        ).pack(anchor="w")

        tk.Label(
            marco, text=self.texto("bienvenida.cv_titulo"),
            bg=COLORES["fondo"], anchor="w", font=("Segoe UI", 9, "bold"),
        ).pack(fill="x", pady=(12, 2))
        tk.Label(
            marco,
            text=self.texto("bienvenida.cv_ayuda"),
            bg=COLORES["fondo"], fg="#5D6D7E", anchor="w", justify="left",
            font=("Segoe UI", 9),
        ).pack(fill="x")
        caja_cv = tk.Text(marco, height=10, wrap="word", font=("Consolas", 9))
        caja_cv.pack(fill="both", expand=True, pady=(4, 8))

        resumen = tk.Text(
            marco, height=6, wrap="word", font=("Segoe UI", 9),
            state="disabled", bg=COLORES["blanco"],
        )
        resumen.pack(fill="x", pady=(0, 8))
        estado = {"propuestas": {}}

        def proponer():
            """Busca palabras del perfil en el CV pegado y muestra el resumen."""
            texto = caja_cv.get("1.0", "end").strip()
            if not texto:
                messagebox.showinfo(
                    self.texto("bienvenida.aviso_titulo"),
                    self.texto("bienvenida.pega_cv"),
                    parent=top,
                )
                return
            estado["propuestas"] = proponer_palabras(texto, cfg)
            resumen.config(state="normal")
            resumen.delete("1.0", "end")
            vacio = True
            for clave, palabras in estado["propuestas"].items():
                if palabras:
                    vacio = False
                    resumen.insert(
                        "end",
                        f"{ETIQUETAS_CV.get(clave, clave)}: " + ", ".join(palabras) + "\n",
                    )
            if vacio:
                resumen.insert("1.0", self.texto("bienvenida.sin_palabras"))
            resumen.config(state="disabled")

        def cargar_archivo():
            """Carga un CV (PDF, DOCX, TXT o MD) y lo pega en la caja."""
            ruta = filedialog.askopenfilename(
                parent=top,
                title="Cargar CV",
                filetypes=[("CV", "*.pdf *.docx *.txt *.md"), ("Todos", "*.*")],
            )
            if not ruta:
                return
            try:
                contenido = leer_cv(ruta)
            except Exception as e:
                messagebox.showerror(
                    self.texto("bienvenida.aviso_titulo"), str(e), parent=top)
                return
            caja_cv.delete("1.0", "end")
            caja_cv.insert("1.0", contenido)

        def guardar(buscar=False):
            """Guarda zonas, remoto y propuestas; recarga y busca si se pidio."""
            zonas = [z.strip() for z in var_zonas.get().split(",") if z.strip()]
            incluir = bool(var_remoto.get())
            if not zonas and not incluir:
                messagebox.showwarning(
                    self.texto("bienvenida.aviso_titulo"),
                    self.texto("bienvenida.falta_zona"),
                    parent=top,
                )
                return
            datos = cargar_config()
            datos["zonas"] = zonas
            datos["incluir_remoto"] = incluir
            for clave, palabras in estado["propuestas"].items():
                if palabras:
                    datos[clave], _ = fusionar_palabras(datos.get(clave), palabras)
            try:
                guardar_config(datos)
            except Exception as e:
                messagebox.showerror(
                    self.texto("bienvenida.aviso_titulo"),
                    self.texto("bienvenida.error_guardar", error=e),
                    parent=top,
                )
                return
            top.destroy()
            self.recargar()
            self.mensaje(
                self.texto("bienvenida.guardado"),
                COLORES["verde"],
            )
            if buscar:
                self.accion_buscar()

        barra = tk.Frame(marco, bg=COLORES["fondo"], pady=8)
        barra.pack(fill="x")
        ttk.Button(
            barra, text=self.texto("bienvenida.proponer"), style="Secundario.TButton",
            command=proponer,
        ).pack(side="left")
        ttk.Button(
            barra, text="Cargar archivo", style="Secundario.TButton",
            command=cargar_archivo,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            barra, text=self.texto("bienvenida.omitir"), command=top.destroy
        ).pack(side="right")
        ttk.Button(
            barra, text=self.texto("bienvenida.solo_guardar"), command=guardar
        ).pack(side="right", padx=(0, 8))
        ttk.Button(
            barra, text=self.texto("bienvenida.guardar_buscar"), style="Verde.TButton",
            command=lambda: guardar(True),
        ).pack(side="right", padx=(0, 8))

    # ---------- Preferencias y ayuda ----------
    def accion_preferencias(self):
        """Abre las preferencias diarias: idioma, auto-busqueda, avisos y carpeta de datos."""
        cfg = cargar_config()
        top = tk.Toplevel(self.raiz)
        top.title("Preferencias")
        top.geometry("470x560")
        top.configure(bg=COLORES["fondo"])
        marco = tk.Frame(top, bg=COLORES["fondo"], padx=16, pady=14)
        marco.pack(fill="both", expand=True)
        tk.Label(
            marco,
            text=self.texto("preferencias.idioma"),
            bg=COLORES["fondo"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w")
        fila_idioma = tk.Frame(marco, bg=COLORES["fondo"])
        fila_idioma.pack(anchor="w", pady=(6, 0))
        var_idioma = tk.StringVar(
            value=IDIOMAS[normalizar_idioma(cfg.get("idioma"))]
        )
        ttk.Combobox(
            fila_idioma,
            values=[IDIOMAS[clave] for clave in IDIOMAS],
            textvariable=var_idioma,
            state="readonly",
            width=22,
        ).pack(side="left")
        tk.Label(
            fila_idioma,
            text=self.texto("preferencias.idioma_aviso"),
            bg=COLORES["fondo"],
            fg="#5D6D7E",
        ).pack(side="left", padx=(8, 0))
        tk.Label(
            marco,
            text="Busqueda automatica",
            bg=COLORES["fondo"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", pady=(14, 0))
        fila = tk.Frame(marco, bg=COLORES["fondo"])
        fila.pack(anchor="w", pady=(6, 0))
        var_minutos = tk.StringVar(value=str(cfg.get("app_auto_minutos", 0)))
        ttk.Spinbox(
            fila, from_=0, to=180, textvariable=var_minutos, width=6
        ).pack(side="left")
        tk.Label(
            fila, text="minutos (0 = desactivada)", bg=COLORES["fondo"]
        ).pack(side="left", padx=(6, 0))
        tk.Label(
            marco,
            text="Meta diaria de postulaciones",
            bg=COLORES["fondo"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", pady=(14, 0))
        fila_meta = tk.Frame(marco, bg=COLORES["fondo"])
        fila_meta.pack(anchor="w", pady=(6, 0))
        var_meta = tk.StringVar(value=str(cfg.get("meta_postulaciones_dia", 5)))
        ttk.Spinbox(
            fila_meta, from_=0, to=50, textvariable=var_meta, width=6
        ).pack(side="left")
        tk.Label(
            fila_meta, text="postulaciones (0 = sin meta)", bg=COLORES["fondo"]
        ).pack(side="left", padx=(6, 0))
        tk.Label(
            marco,
            text="Consultas por corrida",
            bg=COLORES["fondo"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w", pady=(14, 0))
        fila_consultas = tk.Frame(marco, bg=COLORES["fondo"])
        fila_consultas.pack(anchor="w", pady=(6, 0))
        var_consultas = tk.StringVar(value=str(cfg.get("consultas_por_corrida", 16)))
        ttk.Spinbox(
            fila_consultas, from_=0, to=40, textvariable=var_consultas, width=6
        ).pack(side="left")
        tk.Label(
            fila_consultas,
            text="0 = todas (mas opciones, mas tiempo)",
            bg=COLORES["fondo"],
        ).pack(side="left", padx=(6, 0))
        var_toast = tk.BooleanVar(value=bool(cfg.get("notificar_toast", True)))
        ttk.Checkbutton(
            marco,
            text="Aviso de Windows al terminar",
            variable=var_toast,
        ).pack(anchor="w", pady=(12, 0))
        var_reporte = tk.BooleanVar(value=bool(cfg.get("abrir_reporte", False)))
        ttk.Checkbutton(
            marco,
            text="Abrir el reporte cuando haya ofertas nuevas",
            variable=var_reporte,
        ).pack(anchor="w")
        ttk.Button(
            marco,
            text="Abrir carpeta de datos",
            style="Secundario.TButton",
            command=self._abrir_datos,
        ).pack(anchor="w", pady=(14, 0))

        def guardar():
            """Valida y guarda las preferencias, reprogramando la auto-busqueda."""
            try:
                minutos = max(0, min(180, int(var_minutos.get())))
            except ValueError:
                messagebox.showwarning(
                    "Preferencias", "Los minutos deben ser un numero entre 0 y 180.",
                    parent=top,
                )
                return
            try:
                meta = max(0, min(50, int(var_meta.get())))
            except ValueError:
                messagebox.showwarning(
                    "Preferencias", "La meta diaria debe ser un numero entre 0 y 50.",
                    parent=top,
                )
                return
            try:
                limite_consultas = max(0, min(40, int(var_consultas.get())))
            except ValueError:
                messagebox.showwarning(
                    "Preferencias",
                    "Las consultas por corrida deben ser un numero entre 0 y 40.",
                    parent=top,
                )
                return
            idioma_elegido = next(
                (
                    clave
                    for clave, nombre in IDIOMAS.items()
                    if nombre == var_idioma.get()
                ),
                IDIOMA_DEFECTO,
            )
            try:
                guardar_config_parcial(
                    {
                        "idioma": idioma_elegido,
                        "app_auto_minutos": minutos,
                        "meta_postulaciones_dia": meta,
                        "consultas_por_corrida": limite_consultas,
                        "notificar_toast": bool(var_toast.get()),
                        "abrir_reporte": bool(var_reporte.get()),
                    }
                )
            except Exception as e:
                messagebox.showerror(
                    "Preferencias", f"No se pudieron guardar: {e}", parent=top
                )
                return
            self.var_auto.set(minutos > 0)
            if minutos > 0:
                self._programar_auto(minutos)
            else:
                self._cancelar_auto()
            self._actualizar_lbl_auto()
            top.destroy()
            if idioma_elegido != self.idioma:
                self.mensaje(
                    self.texto("preferencias.idioma_reinicio"), COLORES["verde"]
                )
            else:
                self.mensaje(self.texto("preferencias.guardadas"), COLORES["verde"])

        barra = tk.Frame(top, bg=COLORES["fondo"], pady=10, padx=14)
        barra.pack(fill="x")
        ttk.Button(
            barra, text="Guardar", style="Verde.TButton", command=guardar
        ).pack(side="left")
        ttk.Button(barra, text="Cancelar", command=top.destroy).pack(
            side="left", padx=(8, 0)
        )

    def _abrir_datos(self):
        """Abre la carpeta de datos en el explorador del sistema."""
        try:
            abrir_en_sistema(DATA)
        except Exception as e:
            messagebox.showerror("Error", f"No se pudo abrir la carpeta: {e}")

    def accion_atajos(self):
        """Muestra los atajos de teclado disponibles."""
        messagebox.showinfo(
            "Atajos de teclado",
            "F5\tBuscar ahora\n"
            "Ctrl+F\tEnfocar el buscador\n"
            "Ctrl+A\tSeleccionar todas las filas visibles\n"
            "Enter\tAbrir la oferta seleccionada\n"
            "Delete\tEliminar la seleccion\n"
            "Esc\tLimpiar seleccion, texto o filtros\n\n"
            "Clic derecho\tMenu contextual de la oferta",
        )

    # ---------- Actualizaciones ----------
    def accion_licencia(self):
        """Muestra la licencia y la ruta de los textos completos."""
        messagebox.showinfo(
            self.texto("licencia.titulo"),
            self.texto("licencia.texto", version=__version__),
            parent=self.raiz,
        )

    def accion_actualizar(self):
        """Busca una version nueva, la descarga en segundo plano y abre el instalador.

        Los datos del usuario no se tocan: el instalador solo reemplaza el
        programa y las migraciones de formato corren al volver a abrir la app.
        """
        try:
            datos = consultar_ultima()
        except RuntimeError as e:
            messagebox.showerror("Actualizaciones", str(e), parent=self.raiz)
            return
        if not hay_actualizacion(__version__, datos["version"]):
            messagebox.showinfo(
                "Actualizaciones",
                f"Ya tienes la ultima version ({__version__}).",
                parent=self.raiz,
            )
            return
        asset = elegir_asset(datos["assets"])
        if not asset:
            messagebox.showinfo(
                "Actualizaciones",
                f"Hay una version nueva ({datos['version']}) pero no hay paquete "
                "para este sistema. Descargalo desde GitHub.",
                parent=self.raiz,
            )
            return
        if not messagebox.askyesno(
            "Actualizar",
            f"Hay una version nueva: {datos['version']} (tienes {__version__}).\n\n"
            "Se descargara y se abrira el instalador. Tus datos NO se tocan.\n"
            "¿Continuar?",
            parent=self.raiz,
        ):
            return
        sha = hash_publicado(asset, datos["assets"])
        sufijo = sufijo_asset(asset["name"])
        version = datos["version"]

        def al_terminar(ruta):
            """Instala la actualizacion y cierra la app (en Linux la relanza)."""
            if sys.platform.startswith("linux"):
                try:
                    aplicar(ruta, version=version)
                except Exception as e:
                    registrar(f"ERROR actualizacion {type(e).__name__}: {e}")
                    messagebox.showerror(
                        "Actualizaciones",
                        f"No se pudo instalar la actualizacion:\n{e}",
                        parent=self.raiz,
                    )
                    return
                messagebox.showinfo(
                    "Actualizaciones",
                    "Actualizado. Se abrira la nueva version; tus datos se conservan.",
                    parent=self.raiz,
                )
                self.cerrar()
                return
            messagebox.showinfo(
                "Actualizaciones",
                "Se abrira el instalador. Sigue sus pasos y al terminar vuelve a "
                "abrir la app: tu perfil y tus ofertas se conservan.",
                parent=self.raiz,
            )
            self.cerrar()
            try:
                aplicar(ruta, version=version)
            except Exception as e:
                registrar(f"ERROR actualizacion {type(e).__name__}: {e}")

        self._correr_hilo(
            lambda: descargar(asset["browser_download_url"], sha256=sha, sufijo=sufijo),
            al_terminar,
        )

    # ---------- Ventana de estadisticas ----------
    def accion_estadisticas(self):
        """Abre una ventana con el resumen: estados, compatibilidad, dias y fuentes."""
        datos = calcular_estadisticas(self.ofertas, compat=self.compat)
        top = tk.Toplevel(self.raiz)
        top.title("Estadisticas")
        top.geometry("420x700")
        top.configure(bg=COLORES["fondo"])
        marco = tk.Frame(top, bg=COLORES["fondo"], padx=16, pady=14)
        marco.pack(fill="both", expand=True)

        def encabezado(texto):
            """Escribe un titulo de seccion dentro de la ventana."""
            tk.Label(marco, text=texto, bg=COLORES["fondo"], anchor="w",
                     font=("Segoe UI", 11, "bold")).pack(fill="x", pady=(12, 2))

        def linea(izq, der):
            """Escribe una fila 'concepto ... valor' dentro de la ventana."""
            fila = tk.Frame(marco, bg=COLORES["fondo"])
            fila.pack(fill="x")
            tk.Label(fila, text=izq, bg=COLORES["fondo"], anchor="w").pack(side="left")
            tk.Label(fila, text=str(der), bg=COLORES["fondo"], anchor="e",
                     font=("Segoe UI", 10, "bold")).pack(side="right")

        tk.Label(marco, text=f"Total: {datos['total']} ofertas activas",
                 bg=COLORES["fondo"], font=("Segoe UI", 12, "bold")).pack(anchor="w")
        encabezado("Por estado")
        linea("Postuladas", datos["estados"]["postuladas"])
        linea("Descartadas", datos["estados"]["descartadas"])
        linea("Sin estado", datos["estados"]["sin_estado"])
        encabezado("Por compatibilidad")
        linea("Compatibles", datos["categorias"]["compatibles"])
        linea("Relacionadas", datos["categorias"]["relacionadas"])
        linea("Descartadas", datos["categorias"]["descartadas"])
        if datos.get("familias"):
            encabezado("Por enfoque")
            for familia, conteo in datos["familias"]:
                linea(familia, conteo)
        encabezado("Nuevas por dia (ultimos 7)")
        for fecha, conteo in datos["por_dia"]:
            linea(fecha, conteo)
        encabezado("Por fuente")
        for fuente, conteo in datos["fuentes"]:
            linea(fuente, conteo)
        ttk.Button(marco, text="Cerrar", command=top.destroy).pack(pady=(16, 0))

    # ---------- Busqueda automatica ----------
