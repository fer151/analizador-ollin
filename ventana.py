import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, font, messagebox, scrolledtext, ttk

import analizador as az
import sintactico as st

RUTA_LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo_ollin.png")
RETRASO_ANALISIS_MS = 600


class Ventana:
    def __init__(self, raiz):
        self.raiz = raiz
        self.ultimo = None
        self.pendiente = None
        self.reporte_lexico = ""
        self.reporte_sintactico = ""
        self._construir()

    def _construir(self):
        r = self.raiz
        r.title(az.NOMBRE)
        r.geometry("1200x760")
        r.minsize(840, 590)

        cab = tk.Frame(r)
        cab.pack(fill="x", padx=8, pady=(6, 0))
        if os.path.exists(RUTA_LOGO):
            self.logo = tk.PhotoImage(file=RUTA_LOGO)
            factor = max(1, -(-self.logo.height() // 66))
            self.logo = self.logo.subsample(factor, factor)
            tk.Label(cab, image=self.logo).pack(side="right")
        tk.Label(cab, text=az.NOMBRE, font=("Arial", 12, "bold")).pack(side="left")
        tk.Label(cab, text=f"Autores: {az.AUTORES}", fg="#555").pack(side="left", padx=12)

        barra = tk.Frame(r)
        barra.pack(fill="x", padx=8, pady=6)
        for columna, (texto, cmd) in enumerate([("Cargar programa", self.cargar), ("Guardar programa", self.guardar_programa),
                           ("Analizar léxico", self.analizar), ("Sintáctico Top-Down", self.analizar_sintaxis),
                           ("Cargar tokens", self.cargar_tokens), ("Guardar resultado", self.guardar_resultado),
                           ("Guardar UML", self.guardar_uml)]):
            barra.columnconfigure(columna, weight=1)
            ttk.Button(barra, text=texto, command=cmd).grid(row=0, column=columna, padx=2, sticky="ew")

        centro = tk.Frame(r)
        centro.pack(fill="both", expand=True, padx=8)
        for columna in (0, 1):
            centro.columnconfigure(columna, weight=1, uniform="panel")
        for fila, peso in enumerate((4, 2, 2)):
            centro.rowconfigure(fila, weight=peso)

        self.programa, self.numeros = self._panel_numerado(centro, "Programa fuente", 0, editable=True)
        self.tokens, self.numeros_tokens = self._panel_numerado(centro, "Archivo de tokens", 1)
        self.programa.tag_configure("error", background="#ffd6d6", foreground="#b00020", underline=True)
        self.programa.bind("<<Modified>>", self._al_editar)

        self.errores_lexicos = self._panel_texto(centro, "Errores léxicos", 1, 0)
        marco_tabla = self._panel(centro, "Tabla de símbolos", 1, 1)
        campos = ("numero", "nombre", "tipo", "valor", "linea")
        self.tabla = ttk.Treeview(marco_tabla, columns=campos, show="headings", height=4)
        for campo, titulo, ancho in zip(campos, ("Núm.", "Nombre", "Tipo", "Valor", "Línea"),
                                       (39, 86, 151, 52, 42)):
            self.tabla.heading(campo, text=titulo)
            self.tabla.column(campo, width=ancho, stretch=campo in ("nombre", "valor"))
        scroll = ttk.Scrollbar(marco_tabla, command=self.tabla.yview)
        self.tabla.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tabla.pack(fill="both", expand=True)
        marco_errores = self._panel(centro, "Errores sintácticos", 2, 0)
        self.errores_sintacticos = ttk.Treeview(marco_errores, columns=("linea", "error"),
                                                 show="headings", height=3)
        self.errores_sintacticos.heading("linea", text="Línea")
        self.errores_sintacticos.heading("error", text="Error")
        self.errores_sintacticos.column("linea", anchor="center", stretch=False, width=55)
        self.errores_sintacticos.column("error", width=220)
        self.errores_sintacticos.tag_configure("error", foreground="#b00020")
        desplazamiento = ttk.Scrollbar(marco_errores, orient="horizontal",
                                       command=self.errores_sintacticos.xview)
        self.errores_sintacticos.configure(xscrollcommand=desplazamiento.set)
        desplazamiento.pack(side="bottom", fill="x")
        self.errores_sintacticos.pack(fill="both", expand=True)
        self.sintaxis = self._panel_texto(centro, "Sintaxis", 2, 1)
        self._poner(self.sintaxis, "El primer token esperado es START (PR1).")
        self._poner(self.errores_lexicos, "Análisis pendiente.")
        self._poner_error_sintactico("Análisis pendiente.")

        self.estado = tk.Label(r, text="Tokens: 0   Errores: 0",
                               anchor="w", relief="sunken")
        self.estado.pack(fill="x", padx=8, pady=(0, 6))

        self._actualizar_numeros(self.programa, self.numeros)

    @staticmethod
    def _panel(padre, titulo, fila, columna):
        marco = ttk.LabelFrame(padre, text=titulo, padding=4)
        marco.grid(row=fila, column=columna, padx=4, pady=3, sticky="nsew")
        return marco

    def _panel_texto(self, padre, titulo, fila, columna):
        marco = self._panel(padre, titulo, fila, columna)
        campo = scrolledtext.ScrolledText(marco, height=4, width=1, font=("Consolas", 10),
                                          wrap="word", state="disabled")
        campo.pack(fill="both", expand=True)
        return campo

    def _panel_numerado(self, padre, titulo, columna, editable=False):
        marco = self._panel(padre, titulo, 0, columna)
        marco.rowconfigure(0, weight=1)
        marco.columnconfigure(1, weight=1)
        numeros = tk.Text(marco, width=4, height=5, padx=3, takefocus=0, border=0,
                          background="#eee", foreground="#666", font=("Consolas", 11),
                          state="disabled")
        campo = tk.Text(marco, width=1, height=5, wrap="none", font=("Consolas", 11),
                        undo=editable, state="normal" if editable else "disabled")
        vertical = ttk.Scrollbar(marco, command=campo.yview)
        horizontal = ttk.Scrollbar(marco, orient="horizontal", command=campo.xview)

        def sincronizar(inicio, fin):
            vertical.set(inicio, fin)
            numeros.yview_moveto(inicio)

        campo.configure(yscrollcommand=sincronizar, xscrollcommand=horizontal.set)
        numeros.grid(row=0, column=0, sticky="ns")
        campo.grid(row=0, column=1, sticky="nsew")
        vertical.grid(row=0, column=2, sticky="ns")
        horizontal.grid(row=1, column=1, sticky="ew")
        return campo, numeros

    @staticmethod
    def _poner(campo, contenido):
        campo.configure(state="normal")
        campo.delete("1.0", "end")
        campo.insert("1.0", contenido)
        campo.configure(state="disabled")

    def _actualizar_numeros(self, campo, numeros):
        lineas = int(campo.index("end-1c").split(".")[0])
        self._poner(numeros, "\n".join(str(n) for n in range(1, lineas + 1)))
        numeros.yview_moveto(campo.yview()[0])

    def _poner_error_sintactico(self, mensaje, linea=""):
        tabla = self.errores_sintacticos
        tabla.delete(*tabla.get_children())
        ancho = font.nametofont("TkDefaultFont").measure(mensaje) + 16
        tabla.column("error", width=max(220, ancho))
        tabla.insert("", "end", values=(linea, mensaje), tags=("error",) if linea else ())
        tabla.xview_moveto(0)

    def _al_editar(self, _evento):
        if self.programa.edit_modified():
            self.programa.edit_modified(False)
            self._actualizar_numeros(self.programa, self.numeros)
            self.ultimo = None
            self.reporte_lexico = ""
            self.reporte_sintactico = ""
            self._poner_error_sintactico("Análisis pendiente.")
            self._poner(self.sintaxis, "Revisando el orden de los tokens…")
            self._programar_analisis()

    def _programar_analisis(self):
        if self.pendiente:
            self.raiz.after_cancel(self.pendiente)
        self.pendiente = self.raiz.after(RETRASO_ANALISIS_MS, self.analizar_sintaxis)

    def analizar(self):
        if self.pendiente is not None:
            self.raiz.after_cancel(self.pendiente)
        self.pendiente = None
        texto = self.programa.get("1.0", "end-1c")
        try:
            self.ultimo = az.analizar(texto)
            self._resaltar_errores(self.ultimo["errores"])
            r = self.ultimo
            self.reporte_lexico = az.reporte(texto, r)
            self._mostrar_lexico(r, texto)
            return r
        except Exception as ex:
            self.ultimo = None
            self.reporte_lexico = ""
            self._poner(self.errores_lexicos, f"No se pudo analizar: {ex}")
            self._poner(self.tokens, "")
            self._poner(self.numeros_tokens, "")
            self.tabla.delete(*self.tabla.get_children())
            self.estado.config(text=f"No se pudo analizar: {ex}")
            return None

    def analizar_sintaxis(self):
        self.reporte_sintactico = ""
        lexico = self.analizar()
        if lexico is None:
            self._poner_error_sintactico("Análisis pendiente. Consulta Errores léxicos.")
            self._poner(self.sintaxis, "El recorrido espera un análisis léxico.")
        elif lexico["errores"]:
            self._poner_error_sintactico("Análisis pendiente. Corrige los errores léxicos.")
            self._poner(self.sintaxis, "El recorrido espera tokens sin errores léxicos.")
        elif not self.programa.get("1.0", "end-1c").strip():
            self._poner_error_sintactico("Análisis pendiente.")
            self._poner(self.sintaxis, "El primer token esperado es START (PR1).")
        else:
            lineas = self.programa.get("1.0", "end-1c").split("\n")
            fin = (len(lineas), len(lineas[-1]) + 1)
            resultado = st.analizar(lexico["tokens"], fin, programa_completo=True)
            self._mostrar_diagnostico(resultado, "Programa fuente")

    def cargar_tokens(self):
        ruta = filedialog.askopenfilename(filetypes=[("Reporte de tokens", "*.txt"), ("Todos", "*.*")])
        if not ruta:
            return
        archivo = Path(ruta)
        try:
            contenido = archivo.read_text(encoding="utf-8-sig")
            tokens = [az.normalizar_token(t) for t in st.leer_tokens(contenido)]
        except (OSError, ValueError) as ex:
            self.estado.config(text=f"No se pudo cargar el reporte: {ex}")
        else:
            if self.pendiente is not None:
                self.raiz.after_cancel(self.pendiente)
                self.pendiente = None
            self.ultimo = {"tokens": tokens, "errores": [], "simbolos": az.construir_tabla(tokens)}
            self.reporte_lexico = "\n\n".join((
                az.formatear_tokens(tokens),
                "ERRORES LÉXICOS (0)\n  Sin errores léxicos.",
                az.formatear_tabla(tokens, self.ultimo["simbolos"]),
            ))
            self.programa.tag_remove("error", "1.0", "end")
            self._mostrar_lexico(self.ultimo, None)
            self._mostrar_diagnostico(st.analizar(tokens), archivo.name)

    def _mostrar_lexico(self, resultado, texto):
        errores = resultado["errores"]
        self.estado.config(text=f"Tokens: {len(resultado['tokens'])}   Errores: {len(errores)}")
        self._poner(self.tokens, az.tokens_por_linea(texto, resultado["tokens"], errores))
        self._actualizar_numeros(self.tokens, self.numeros_tokens)
        detalle = "\n".join(f"Línea {e.linea}, col. {e.columna} · {e.fragmento!r}\n{e.sugerencia}"
                            for e in errores)
        self._poner(self.errores_lexicos, detalle or "Sin errores léxicos.")
        self.tabla.delete(*self.tabla.get_children())
        for simbolo in az.filas_tabla(resultado["tokens"], resultado["simbolos"]):
            valores = tuple(simbolo[campo] for campo in ("numero", "nombre", "tipo", "valor", "linea"))
            self.tabla.insert("", "end", values=valores)

    def _mostrar_diagnostico(self, resultado, origen):
        self.reporte_sintactico = st.formatear(resultado, origen)
        if resultado.fila_error is not None:
            linea, mensaje = resultado.fila_error
            self._poner_error_sintactico(mensaje, linea)
        else:
            self._poner_error_sintactico("Sin errores sintácticos.")
        self._poner(self.sintaxis, st.formatear_reglas(resultado))

    def _resaltar_errores(self, errores):
        self.programa.tag_remove("error", "1.0", "end")
        for e in errores:
            self.programa.tag_add("error", f"{e.linea}.{e.columna - 1}",
                                  f"{e.linea}.{e.columna - 1 + len(e.fragmento)}")

    def cargar(self):
        ruta = filedialog.askopenfilename(filetypes=[("Texto", "*.txt"), ("Todos", "*.*")])
        if ruta:
            try:
                contenido = Path(ruta).read_text(encoding="utf-8-sig")
            except (OSError, ValueError) as ex:
                messagebox.showerror("Error al cargar", str(ex))
                return
            self.programa.delete("1.0", "end")
            self.programa.insert("1.0", contenido)
            self._al_editar(None)
            self.analizar_sintaxis()

    def guardar_programa(self):
        self._guardar_texto(self.programa.get("1.0", "end-1c"), "programa")

    def guardar_resultado(self):
        if self.pendiente is not None:
            self.analizar_sintaxis()
        if not self.reporte_lexico:
            self.estado.config(text="Primero analiza un programa o carga un reporte de tokens.")
            return
        resultado = "\n\n".join(filter(None, (self.reporte_lexico, self.reporte_sintactico)))
        self._guardar_texto(resultado, "resultado")

    def guardar_uml(self):
        self._guardar_texto(az.diagrama_uml(), "diagrama UML", ".mmd")

    def _guardar_texto(self, contenido, que, extension=".txt"):
        ruta = filedialog.asksaveasfilename(defaultextension=extension)
        if not ruta:
            return
        try:
            with open(ruta, "w", encoding="utf-8") as f:
                f.write(contenido)
            self.estado.config(text=f"{que.capitalize()} guardado en {ruta}")
        except OSError as ex:
            messagebox.showerror("Error al guardar", str(ex))


def abrir():
    raiz = tk.Tk()
    Ventana(raiz)
    raiz.mainloop()


if __name__ == "__main__":
    abrir()
