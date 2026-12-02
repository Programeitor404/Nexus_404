"""
satla_app.py — Panel SATLA (tkinter) para controlar el robot por BLE.

Requisitos:   pip install bleak
Ejecutar:     python satla_app.py
Antes:        el programa satla_pybricks_2.py debe estar corriendo en el hub
              (botón central del hub), y el hub debe llamarse NOMBRE_HUB.

Flujo:  - Recorrido: permite ajustar velocidad inicial, rango de detención por objeto
          y color de llegada antes o durante el recorrido.
        - Por Distancia: dispara en bucle según la tabla calibrada (10 a 190 cm) y el sensor.
        - Manual (° / Vel.): permite fijar grados y velocidad manualmente y disparar.
"""

import math
import os
import queue
import tkinter as tk
from tkinter import font as tkfont

from satla_ble import HubBLE

# ------------------------------------------------------------------ configuración
NOMBRE_HUB = "Satla"            # nombre BLE del hub (no distingue mayúsculas)
DIST_VALIDA_MAX = 1999          # el sensor da 2000 mm cuando no ve nada => sin lectura
DIST_LANZ_MIN_MM = 100          # rango calibrado de la catapulta: 10 a 190 cm
DIST_LANZ_MAX_MM = 1900

# Valores iniciales por defecto
VEL_BASE_DEFAULT = 250          # velocidad inicial del recorrido (°/s)
DIST_STOP_DEFAULT = 80          # distancia de detección de objeto para detenerse (mm)
COLOR_META_DEFAULT = "GREEN"    # color de llegada por defecto
POS_INICIAL_DEFAULT = 290       # ángulo inicial de la catapulta (°)
SENTIDO_DEFAULT = 1             # 1 = giro normal, -1 = invertido
GRADOS_MANUAL_DEFAULT = 90      # grados por defecto en el apartado manual (°)
VEL_MANUAL_DEFAULT = 950        # velocidad por defecto en el apartado manual (°/s)

INTERVALO_COLA_MS = 50          # cada cuánto se revisan los mensajes del hub
INTERVALO_PING_MS = 2000        # PING mientras el programa del hub no responde
ARCHIVO_LOGO = "logo.png"

# Colores disponibles para la marca de llegada: (clave_hub, etiqueta, fondo, texto)
COLORES_META = [
    ("GREEN", "VERDE", "#1f8a6a", "#ffffff"),
    ("RED", "ROJO", "#c0392b", "#ffffff"),
    ("BLUE", "AZUL", "#2563eb", "#ffffff"),
    ("YELLOW", "AMARILLO", "#f1c40f", "#2a1650"),
    ("WHITE", "BLANCO", "#ffffff", "#2a1650"),
    ("BLACK", "NEGRO", "#1e1b24", "#ffffff"),
]

# ------------------------------------------------------------------ paleta
C_CAB_1, C_CAB_2 = "#2e1458", "#4b2485"
C_PIE = "#2d1450"
C_FONDO = "#efe6f8"
C_TARJETA = "#ffffff"
C_TEXTO = "#2a1650"
C_TEXTO_SUAVE = "#5b4a78"
C_VERDE = "#1f8a6a"
C_ROJO = "#c0392b"
C_CAJA = "#efe7f7"
C_GRAD_1, C_GRAD_2 = "#6a2fa0", "#b02f8e"
C_DIST = "#4b2485"
C_OK_FONDO, C_OK_TEXTO = "#e2f3ed", "#146c4f"
C_AVISO_FONDO, C_AVISO_TEXTO = "#fdf1dc", "#8a5a00"
C_NO_FONDO, C_NO_TEXTO = "#eceaf0", "#6b6478"

ESTADOS = {
    "IDLE": "En Espera",
    "RUN": "En Recorrido",
    "META": "Meta alcanzada",
    "FIRE": "Lanzando…",
    "DONE": "Lanzamiento completado",
    "STOPPED": "Detenido",
}
TITULOS = {
    "recorrido": "SATLA - Panel de Recorrido",
    "lanzamiento": "SATLA - Panel de Lanzamiento",
    "manual": "SATLA - Ajuste Manual",
}
PESTANAS = [
    ("recorrido", "Recorrido"),
    ("lanzamiento", "Por Distancia"),
    ("manual", "Manual (° / Vel.)"),
]

FAMILIA = "Helvetica"


def fuente(tam, peso="normal"):
    return (FAMILIA, tam, peso) if peso != "normal" else (FAMILIA, tam)


def mezclar(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def rect_redondeado(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def dibujar_icono(cv, nombre, cx, cy, color):
    if nombre == "play":
        cv.create_polygon(cx - 9, cy - 13, cx - 9, cy + 13, cx + 13, cy,
                          fill=color, outline=color)
    elif nombre == "stop":
        cv.create_rectangle(cx - 11, cy - 11, cx + 11, cy + 11, fill=color, outline=color)
    elif nombre == "chevron":
        cv.create_line(cx + 4, cy - 8, cx - 4, cy, cx + 4, cy + 8, fill=color, width=2)
    elif nombre == "target":
        cv.create_oval(cx - 12, cy - 12, cx + 12, cy + 12, outline=color, width=2)
        cv.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, outline=color, width=2)
    elif nombre == "check":
        cv.create_oval(cx - 11, cy - 11, cx + 11, cy + 11, outline=color, width=2)
        cv.create_line(cx - 5, cy, cx - 1, cy + 4, cx + 6, cy - 4, fill=color, width=2)


def elegir_familia():
    disponibles = set(tkfont.families())
    for f in ("Montserrat", "Segoe UI", "Helvetica Neue", "Arial", "DejaVu Sans"):
        if f in disponibles:
            return f
    return "Helvetica"


class Boton(tk.Canvas):
    def __init__(self, master, texto, comando, *, estilo="contorno", borde=C_TEXTO,
                 icono=None, color_icono=None, icono_lado="izq", alineacion="centro",
                 ancho=440, alto=72, tam=14, fondo=C_TARJETA, radio=10):
        super().__init__(master, width=ancho, height=alto, bg=fondo,
                         highlightthickness=0, bd=0)
        self.texto, self.comando = texto, comando
        self.estilo, self.borde = estilo, borde
        self.icono, self.color_icono, self.icono_lado = icono, color_icono, icono_lado
        self.alineacion = alineacion
        self.ancho, self.alto, self.tam, self.fondo, self.radio = ancho, alto, tam, fondo, radio
        self.activo = True
        self._hover = False
        self.configure(cursor="hand2")
        self.bind("<Button-1>", self._clic)
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self._dibujar()

    def configurar_activo(self, activo):
        if activo != self.activo:
            self.activo = activo
            self.configure(cursor="hand2" if activo else "arrow")
            self._dibujar()

    def poner_texto(self, texto):
        self.texto = texto
        self._dibujar()

    def _set_hover(self, valor):
        self._hover = valor
        self._dibujar()

    def _clic(self, _evento):
        if self.activo and self.comando:
            self.comando()

    def _dibujar(self):
        self.delete("all")
        w, h, r = self.ancho, self.alto, self.radio
        if self.estilo == "degradado":
            c1, c2 = C_GRAD_1, C_GRAD_2
            if not self.activo:
                c1, c2 = mezclar(c1, "#ffffff", .55), mezclar(c2, "#ffffff", .55)
            for x in range(w):
                if x < r:
                    inset = r - math.sqrt(r * r - (r - x) ** 2)
                elif x >= w - r:
                    inset = r - math.sqrt(r * r - (x - (w - r - 1)) ** 2)
                else:
                    inset = 0
                self.create_line(x, inset, x, h - inset, fill=mezclar(c1, c2, x / (w - 1)))
            color_texto = color_icono = "#ffffff"
        else:
            borde = self.borde if self.activo else mezclar(self.borde, self.fondo, .55)
            relleno = "#faf6fd" if (self._hover and self.activo) else self.fondo
            rect_redondeado(self, 2, 2, w - 2, h - 2, r, fill=relleno, outline=borde, width=2)
            base_icono = self.color_icono or self.borde
            color_texto = C_TEXTO if self.activo else mezclar(C_TEXTO, self.fondo, .55)
            color_icono = base_icono if self.activo else mezclar(base_icono, self.fondo, .55)

        f = fuente(self.tam, "bold")
        cy = h / 2
        if self.alineacion == "izquierda":
            if self.icono:
                dibujar_icono(self, self.icono, 44, cy, color_icono)
            self.create_text(98, cy, text=self.texto, anchor="w", justify="left",
                             fill=color_texto, font=f)
        else:
            ancho_txt = max(tkfont.Font(font=f).measure(t) for t in self.texto.split("\n"))
            total = ancho_txt + (34 if self.icono else 0)
            x0 = (w - total) / 2
            if self.icono and self.icono_lado == "izq":
                dibujar_icono(self, self.icono, x0 + 10, cy, color_icono)
                self.create_text(x0 + 34, cy, text=self.texto, anchor="w",
                                 fill=color_texto, font=f)
            else:
                self.create_text(x0, cy, text=self.texto, anchor="w", fill=color_texto, font=f)
                if self.icono:
                    dibujar_icono(self, self.icono, x0 + ancho_txt + 24, cy, color_icono)


class SelectorColor(tk.Canvas):
    """Insignia interactiva que muestra el color de llegada seleccionado."""

    def __init__(self, master, comando, ancho=132, alto=34, fondo=C_TARJETA):
        super().__init__(master, width=ancho, height=alto, bg=fondo,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.comando = comando
        self.ancho, self.alto = ancho, alto
        self.etiqueta = "VERDE"
        self.color_bg = "#1f8a6a"
        self.color_fg = "#ffffff"
        self.bind("<Button-1>", lambda _e: self.comando())
        self._dibujar()

    def poner_color(self, etiqueta, color_bg, color_fg):
        self.etiqueta = etiqueta
        self.color_bg = color_bg
        self.color_fg = color_fg
        self._dibujar()

    def _dibujar(self):
        self.delete("all")
        w, h = self.ancho, self.alto
        borde = C_TEXTO if self.color_bg.lower() == "#ffffff" else self.color_bg
        rect_redondeado(self, 2, 2, w - 2, h - 2, 8, fill=self.color_bg, outline=borde, width=2)
        self.create_text(w / 2, h / 2, text=self.etiqueta, fill=self.color_fg, font=fuente(11, "bold"))


class Caja(tk.Canvas):
    def __init__(self, master, ancho=440, alto=64, fondo=C_TARJETA):
        super().__init__(master, width=ancho, height=alto, bg=fondo,
                         highlightthickness=0, bd=0)
        self.ancho, self.alto = ancho, alto

    def mostrar(self, principal, etiqueta=None, bg=C_CAJA, fg=C_TEXTO, icono=None):
        self.delete("all")
        w, h = self.ancho, self.alto
        rect_redondeado(self, 0, 0, w - 1, h - 1, 8, fill=bg, outline=bg)
        if etiqueta:
            self.create_text(w / 2, h * 0.31, text=etiqueta, fill=C_TEXTO_SUAVE, font=fuente(10))
            self.create_text(w / 2, h * 0.69, text=principal, fill=fg, font=fuente(15, "bold"))
        else:
            f = fuente(13, "bold")
            total = tkfont.Font(font=f).measure(principal) + (32 if icono else 0)
            x0 = (w - total) / 2
            if icono:
                dibujar_icono(self, icono, x0 + 11, h / 2, fg)
                x0 += 32
            self.create_text(x0, h / 2, text=principal, anchor="w", fill=fg, font=f)


class Cabecera(tk.Canvas):
    ALTO = 72

    def __init__(self, master, al_seleccionar_panel):
        super().__init__(master, height=self.ALTO, highlightthickness=0, bd=0)
        self.titulo = ""
        self.panel_activo = "recorrido"
        self.al_seleccionar = al_seleccionar_panel
        self._zonas = []
        self.logo = self._cargar_logo()
        self.bind("<Configure>", lambda e: self._dibujar())
        self.bind("<Button-1>", self._clic)
        self.bind("<Motion>", self._cursor)

    def _cargar_logo(self):
        if not os.path.exists(ARCHIVO_LOGO):
            return None
        try:
            img = tk.PhotoImage(file=ARCHIVO_LOGO)
            f = max(1, math.ceil(max(img.width(), img.height()) / 46))
            return img.subsample(f, f)
        except tk.TclError:
            return None

    def poner(self, titulo, panel_activo):
        self.titulo = titulo
        self.panel_activo = panel_activo
        self._dibujar()

    def _dibujar(self):
        self.delete("all")
        w, h = self.winfo_width(), self.ALTO
        for x in range(0, w, 3):
            self.create_rectangle(x, 0, x + 3, h, outline="",
                                  fill=mezclar(C_CAB_1, C_CAB_2, x / max(w - 1, 1)))
        rect_redondeado(self, 32, 10, 84, 62, 8, fill="#ffffff", outline="#ffffff")
        if self.logo:
            self.create_image(58, 36, image=self.logo)
        else:
            self.create_text(58, 36, text="NEXUS", fill=C_CAB_1, font=fuente(9, "bold"))
        self.create_text(102, h / 2, text=self.titulo, anchor="w", fill="#ffffff",
                         font=fuente(17, "bold"))

        f = fuente(10, "bold")
        medidor = tkfont.Font(font=f)
        self._zonas = []
        x2 = w - 32
        for clave, etiqueta in reversed(PESTANAS):
            ancho_txt = medidor.measure(etiqueta)
            x1 = x2 - ancho_txt - 28
            activo = (clave == self.panel_activo)
            rect_redondeado(
                self, x1, 21, x2, 51, 15,
                fill="#ffffff" if activo else "",
                outline="#ffffff",
                width=1,
            )
            self.create_text(
                (x1 + x2) / 2, 36, text=etiqueta,
                fill=C_CAB_1 if activo else "#ffffff",
                font=f,
            )
            self._zonas.append((clave, x1, 21, x2, 51))
            x2 = x1 - 8

    def _pestana_en(self, e):
        for clave, x1, y1, x2, y2 in self._zonas:
            if x1 <= e.x <= x2 and y1 <= e.y <= y2:
                return clave
        return None

    def _clic(self, e):
        clave = self._pestana_en(e)
        if clave and clave != self.panel_activo:
            self.al_seleccionar(clave)

    def _cursor(self, e):
        clave = self._pestana_en(e)
        self.configure(cursor="hand2" if (clave and clave != self.panel_activo) else "arrow")


class Pie(tk.Label):
    def __init__(self, master):
        super().__init__(master, text="", bg=C_PIE, fg="#ffffff", font=fuente(10),
                         anchor="w", padx=32, pady=8)

    def poner(self, texto):
        self.configure(text=texto)


class PanelRecorrido(tk.Frame):
    def __init__(self, master, app):
        super().__init__(master, bg=C_FONDO)
        tarjeta = tk.Frame(self, bg=C_TARJETA, padx=34, pady=20)
        tarjeta.place(relx=.5, rely=.5, anchor="center")

        tk.Label(tarjeta, text="CONTROL DE RECORRIDO", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(15, "bold")).pack(pady=(0, 12))
        self.btn_iniciar = Boton(tarjeta, "INICIAR\nRECORRIDO", app.iniciar, borde=C_VERDE,
                                 icono="play", alineacion="izquierda", alto=58, tam=13)
        self.btn_iniciar.pack(pady=(0, 10))
        self.btn_detener = Boton(tarjeta, "DETENER\nRECORRIDO", app.detener, borde=C_ROJO,
                                 icono="stop", alineacion="izquierda", alto=58, tam=13)
        self.btn_detener.pack(pady=(0, 10))
        self.caja = Caja(tarjeta, 440, 56)
        self.caja.pack(pady=(0, 12))

        # --- Ajuste 1: Velocidad inicial (°/s) ---
        fila_vel = tk.Frame(tarjeta, bg=C_TARJETA, width=440, height=36)
        fila_vel.pack(fill="x", pady=(0, 8))
        tk.Label(fila_vel, text="Velocidad inicial (°/s):", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(11, "bold")).pack(side="left")

        ctrl_vel = tk.Frame(fila_vel, bg=C_TARJETA)
        ctrl_vel.pack(side="right")
        Boton(ctrl_vel, "-25", lambda: app.ajustar_vel_base(-25), borde=C_TEXTO,
              ancho=46, alto=34, tam=10, radio=8).pack(side="left", padx=(0, 6))
        self.entry_vel_base = tk.Entry(ctrl_vel, width=6, justify="center", font=fuente(13, "bold"),
                                       fg=C_TEXTO, bg=C_CAJA, relief="flat", highlightthickness=1,
                                       highlightbackground=C_TEXTO_SUAVE, highlightcolor=C_GRAD_1,
                                       insertbackground=C_TEXTO)
        self.entry_vel_base.insert(0, str(VEL_BASE_DEFAULT))
        self.entry_vel_base.pack(side="left", ipady=3, padx=(0, 6))
        self.entry_vel_base.bind("<Return>", lambda e: app.aplicar_vel_base())
        Boton(ctrl_vel, "+25", lambda: app.ajustar_vel_base(25), borde=C_TEXTO,
              ancho=46, alto=34, tam=10, radio=8).pack(side="left")

        # --- Ajuste 2: Rango de detención al detectar objeto (mm) ---
        fila_dist = tk.Frame(tarjeta, bg=C_TARJETA, width=440, height=36)
        fila_dist.pack(fill="x", pady=(0, 8))
        tk.Label(fila_dist, text="Rango objeto (mm):", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(11, "bold")).pack(side="left")

        ctrl_dist = tk.Frame(fila_dist, bg=C_TARJETA)
        ctrl_dist.pack(side="right")
        Boton(ctrl_dist, "-10", lambda: app.ajustar_dist_stop(-10), borde=C_TEXTO,
              ancho=46, alto=34, tam=10, radio=8).pack(side="left", padx=(0, 6))
        self.entry_dist_stop = tk.Entry(ctrl_dist, width=6, justify="center", font=fuente(13, "bold"),
                                        fg=C_TEXTO, bg=C_CAJA, relief="flat", highlightthickness=1,
                                        highlightbackground=C_TEXTO_SUAVE, highlightcolor=C_GRAD_1,
                                        insertbackground=C_TEXTO)
        self.entry_dist_stop.insert(0, str(DIST_STOP_DEFAULT))
        self.entry_dist_stop.pack(side="left", ipady=3, padx=(0, 6))
        self.entry_dist_stop.bind("<Return>", lambda e: app.aplicar_dist_stop())
        Boton(ctrl_dist, "+10", lambda: app.ajustar_dist_stop(10), borde=C_TEXTO,
              ancho=46, alto=34, tam=10, radio=8).pack(side="left")

        # --- Ajuste 3: Color de llegada ---
        fila_color = tk.Frame(tarjeta, bg=C_TARJETA, width=440, height=36)
        fila_color.pack(fill="x", pady=(0, 6))
        tk.Label(fila_color, text="Color de llegada:", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(11, "bold")).pack(side="left")

        ctrl_color = tk.Frame(fila_color, bg=C_TARJETA)
        ctrl_color.pack(side="right")
        Boton(ctrl_color, "<", lambda: app.cambiar_color_meta(-1), borde=C_TEXTO,
              ancho=38, alto=34, tam=11, radio=8).pack(side="left", padx=(0, 6))
        self.badge_color = SelectorColor(ctrl_color, lambda: app.cambiar_color_meta(1),
                                         ancho=132, alto=34)
        self.badge_color.pack(side="left", padx=(0, 6))
        Boton(ctrl_color, ">", lambda: app.cambiar_color_meta(1), borde=C_TEXTO,
              ancho=38, alto=34, tam=11, radio=8).pack(side="left")

        self.lbl_cfg = tk.Label(tarjeta, text=" ", bg=C_TARJETA, fg=C_TEXTO_SUAVE,
                                font=fuente(10))
        self.lbl_cfg.pack(pady=(2, 0))

        self.poner_estado("Sin conexión")

    def poner_estado(self, texto):
        self.caja.mostrar(texto, etiqueta="Estado Actual:")

    def poner_info_cfg(self, texto):
        self.lbl_cfg.configure(text=texto or " ")


class PanelLanzamiento(tk.Frame):
    """Apartado automático basado en la distancia detectada por el sensor."""

    def __init__(self, master, app):
        super().__init__(master, bg=C_FONDO)
        tarjeta = tk.Frame(self, bg=C_TARJETA, padx=34, pady=28)
        tarjeta.place(relx=.5, rely=.5, anchor="center")

        tk.Label(tarjeta, text="PANEL DE LANZAMIENTO", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(15, "bold")).pack()
        tk.Label(tarjeta, text="Distancia detectada por el sensor", bg=C_TARJETA,
                 fg=C_TEXTO_SUAVE, font=fuente(11)).pack(pady=(10, 0))
        self.lbl_dist = tk.Label(tarjeta, text="— mm", bg=C_TARJETA, fg=C_DIST,
                                 font=fuente(34, "bold"))
        self.lbl_dist.pack(pady=(0, 6))
        self.caja = Caja(tarjeta, 440, 50)
        self.caja.pack(pady=(0, 6))
        self.lbl_tiro = tk.Label(tarjeta, text=" ", bg=C_TARJETA, fg=C_TEXTO_SUAVE,
                                 font=fuente(11))
        self.lbl_tiro.pack(pady=(0, 10))

        fila = tk.Frame(tarjeta, bg=C_TARJETA)
        fila.pack(pady=(0, 12))
        tk.Label(fila, text="Ángulo inicial (°):", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(12)).pack(side="left", padx=(0, 10))
        self.entry_pos = tk.Entry(fila, width=7, justify="center", font=fuente(14, "bold"),
                                  fg=C_TEXTO, bg=C_CAJA, relief="flat", highlightthickness=1,
                                  highlightbackground=C_TEXTO_SUAVE, highlightcolor=C_GRAD_1,
                                  insertbackground=C_TEXTO)
        self.entry_pos.insert(0, str(POS_INICIAL_DEFAULT))
        self.entry_pos.pack(side="left", ipady=4, padx=(0, 10))
        self.entry_pos.bind("<Return>", lambda e: app.aplicar_pos_inicial("lanzamiento"))
        self.btn_aplicar = Boton(fila, "APLICAR", lambda: app.aplicar_pos_inicial("lanzamiento"),
                                 borde=C_TEXTO, ancho=110, alto=36, tam=11, radio=8)
        self.btn_aplicar.pack(side="left")

        fila2 = tk.Frame(tarjeta, bg=C_TARJETA)
        fila2.pack(pady=(0, 12))
        tk.Label(fila2, text="Sentido de giro:", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(12)).pack(side="left", padx=(0, 10))
        self.btn_sentido = Boton(fila2, "NORMAL" if SENTIDO_DEFAULT > 0 else "INVERTIDO",
                                 app.alternar_sentido, borde=C_TEXTO, ancho=200, alto=36,
                                 tam=11, radio=8)
        self.btn_sentido.pack(side="left")
        self.btn_lanzar = Boton(tarjeta, "INICIAR LANZAMIENTO", app.iniciar_lanzamiento,
                                estilo="degradado", icono="play", alto=48, tam=13)
        self.btn_lanzar.pack(pady=(0, 10))
        self.btn_detener = Boton(tarjeta, "DETENER LANZAMIENTO", app.detener, borde=C_ROJO,
                                 icono="stop", alto=48, tam=13)
        self.btn_detener.pack(pady=(0, 10))
        self.btn_volver = Boton(tarjeta, "VOLVER", app.volver, borde=C_TEXTO,
                                icono="chevron", icono_lado="izq", alto=46, tam=12)
        self.btn_volver.pack()
        self.poner_modo("sin_conexion")

    def poner_distancia(self, mm):
        self.lbl_dist.configure(text="— mm" if mm is None else f"{mm} mm")

    def poner_tiro(self, texto):
        self.lbl_tiro.configure(text=texto or " ")

    def poner_modo(self, modo):
        if modo == "listo":
            self.caja.mostrar("Listo para lanzar", bg=C_OK_FONDO, fg=C_OK_TEXTO, icono="check")
        elif modo == "lanzando":
            self.caja.mostrar("Lanzando…", bg=C_AVISO_FONDO, fg=C_AVISO_TEXTO)
        elif modo == "ocupado":
            self.caja.mostrar("Robot en recorrido", bg=C_NO_FONDO, fg=C_NO_TEXTO)
        elif modo == "fuera_rango":
            self.caja.mostrar("Fuera de rango (10 a 190 cm)", bg=C_AVISO_FONDO, fg=C_AVISO_TEXTO)
        elif modo == "sin_lectura":
            self.caja.mostrar("Sin lectura del sensor", bg=C_NO_FONDO, fg=C_NO_TEXTO)
        else:
            self.caja.mostrar("Sin conexión con el hub", bg=C_NO_FONDO, fg=C_NO_TEXTO)


class PanelManual(tk.Frame):
    """Apartado para ajustar manualmente los grados y la velocidad de disparo."""

    def __init__(self, master, app):
        super().__init__(master, bg=C_FONDO)
        tarjeta = tk.Frame(self, bg=C_TARJETA, padx=34, pady=24)
        tarjeta.place(relx=.5, rely=.5, anchor="center")

        tk.Label(tarjeta, text="LANZAMIENTO MANUAL", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(15, "bold")).pack(pady=(0, 10))

        self.caja = Caja(tarjeta, 440, 48)
        self.caja.pack(pady=(0, 6))
        self.lbl_tiro = tk.Label(tarjeta, text=" ", bg=C_TARJETA, fg=C_TEXTO_SUAVE,
                                 font=fuente(11))
        self.lbl_tiro.pack(pady=(0, 10))

        # --- Fila 1: Grados de disparo ---
        fila_g = tk.Frame(tarjeta, bg=C_TARJETA, width=440, height=40)
        fila_g.pack(fill="x", pady=(0, 10))
        tk.Label(fila_g, text="Grados de disparo (°):", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(12)).pack(side="left")

        ctrl_g = tk.Frame(fila_g, bg=C_TARJETA)
        ctrl_g.pack(side="right")
        Boton(ctrl_g, "-5", lambda: app.ajustar_grados_manual(-5), borde=C_TEXTO,
              ancho=48, alto=36, tam=11, radio=8).pack(side="left", padx=(0, 6))
        self.entry_grados = tk.Entry(ctrl_g, width=6, justify="center", font=fuente(14, "bold"),
                                     fg=C_TEXTO, bg=C_CAJA, relief="flat", highlightthickness=1,
                                     highlightbackground=C_TEXTO_SUAVE, highlightcolor=C_GRAD_1,
                                     insertbackground=C_TEXTO)
        self.entry_grados.insert(0, str(GRADOS_MANUAL_DEFAULT))
        self.entry_grados.pack(side="left", ipady=4, padx=(0, 6))
        self.entry_grados.bind("<Return>", lambda e: app.aplicar_manual())
        Boton(ctrl_g, "+5", lambda: app.ajustar_grados_manual(5), borde=C_TEXTO,
              ancho=48, alto=36, tam=11, radio=8).pack(side="left")

        # --- Fila 2: Velocidad de disparo ---
        fila_v = tk.Frame(tarjeta, bg=C_TARJETA, width=440, height=40)
        fila_v.pack(fill="x", pady=(0, 10))
        tk.Label(fila_v, text="Velocidad (°/s):", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(12)).pack(side="left")

        ctrl_v = tk.Frame(fila_v, bg=C_TARJETA)
        ctrl_v.pack(side="right")
        Boton(ctrl_v, "-50", lambda: app.ajustar_vel_manual(-50), borde=C_TEXTO,
              ancho=48, alto=36, tam=11, radio=8).pack(side="left", padx=(0, 6))
        self.entry_vel = tk.Entry(ctrl_v, width=6, justify="center", font=fuente(14, "bold"),
                                  fg=C_TEXTO, bg=C_CAJA, relief="flat", highlightthickness=1,
                                  highlightbackground=C_TEXTO_SUAVE, highlightcolor=C_GRAD_1,
                                  insertbackground=C_TEXTO)
        self.entry_vel.insert(0, str(VEL_MANUAL_DEFAULT))
        self.entry_vel.pack(side="left", ipady=4, padx=(0, 6))
        self.entry_vel.bind("<Return>", lambda e: app.aplicar_manual())
        Boton(ctrl_v, "+50", lambda: app.ajustar_vel_manual(50), borde=C_TEXTO,
              ancho=48, alto=36, tam=11, radio=8).pack(side="left")

        # --- Fila 3: Ángulo inicial y sentido ---
        fila_cfg = tk.Frame(tarjeta, bg=C_TARJETA, width=440, height=40)
        fila_cfg.pack(fill="x", pady=(0, 14))
        tk.Label(fila_cfg, text="Áng. inicial (°):", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(11)).pack(side="left", padx=(0, 6))
        self.entry_pos = tk.Entry(fila_cfg, width=5, justify="center", font=fuente(13, "bold"),
                                  fg=C_TEXTO, bg=C_CAJA, relief="flat", highlightthickness=1,
                                  highlightbackground=C_TEXTO_SUAVE, highlightcolor=C_GRAD_1,
                                  insertbackground=C_TEXTO)
        self.entry_pos.insert(0, str(POS_INICIAL_DEFAULT))
        self.entry_pos.pack(side="left", ipady=3, padx=(0, 6))
        self.entry_pos.bind("<Return>", lambda e: app.aplicar_pos_inicial("manual"))
        Boton(fila_cfg, "OK", lambda: app.aplicar_pos_inicial("manual"), borde=C_TEXTO,
              ancho=48, alto=34, tam=10, radio=8).pack(side="left", padx=(0, 14))

        tk.Label(fila_cfg, text="Sentido:", bg=C_TARJETA, fg=C_TEXTO,
                 font=fuente(11)).pack(side="left", padx=(0, 6))
        self.btn_sentido = Boton(fila_cfg, "NORMAL" if SENTIDO_DEFAULT > 0 else "INVERTIDO",
                                 app.alternar_sentido, borde=C_TEXTO, ancho=104, alto=34,
                                 tam=10, radio=8)
        self.btn_sentido.pack(side="right")

        # --- Botones de acción ---
        self.btn_disparar = Boton(tarjeta, "DISPARAR (1 TIRO)", app.disparar_manual,
                                  estilo="degradado", icono="play", alto=48, tam=13)
        self.btn_disparar.pack(pady=(0, 10))
        self.btn_detener = Boton(tarjeta, "DETENER", app.detener, borde=C_ROJO,
                                 icono="stop", alto=48, tam=13)
        self.btn_detener.pack(pady=(0, 10))
        self.btn_volver = Boton(tarjeta, "VOLVER", app.volver, borde=C_TEXTO,
                                icono="chevron", icono_lado="izq", alto=46, tam=12)
        self.btn_volver.pack()
        self.poner_modo("sin_conexion")

    def poner_tiro(self, texto):
        self.lbl_tiro.configure(text=texto or " ")

    def poner_modo(self, modo):
        if modo == "listo":
            self.caja.mostrar("Listo para disparo manual", bg=C_OK_FONDO, fg=C_OK_TEXTO, icono="check")
        elif modo == "lanzando":
            self.caja.mostrar("Lanzando…", bg=C_AVISO_FONDO, fg=C_AVISO_TEXTO)
        elif modo == "ocupado":
            self.caja.mostrar("Robot en recorrido", bg=C_NO_FONDO, fg=C_NO_TEXTO)
        else:
            self.caja.mostrar("Sin conexión con el hub", bg=C_NO_FONDO, fg=C_NO_TEXTO)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        global FAMILIA
        FAMILIA = elegir_familia()
        self.title("SATLA - Panel de control")
        self.geometry("1100x650")
        self.minsize(900, 640)
        self.configure(bg=C_FONDO)

        self.ble = HubBLE(NOMBRE_HUB)
        self.conectado = False
        self.programa_ok = False
        self.texto_conexion = f"Buscando {NOMBRE_HUB}…"
        self.estado_hub = "IDLE"
        self.detalle = ""
        self.info_recorrido = ""
        self.info_tiro = ""
        self.n_tiros = 0
        self.info_tiro_manual = ""
        self.n_tiros_manual = 0

        # Parámetros sincronizados con el hub
        self.vel_base = VEL_BASE_DEFAULT
        self.dist_stop_mm = DIST_STOP_DEFAULT
        self.idx_color_meta = next(
            (i for i, c in enumerate(COLORES_META) if c[0] == COLOR_META_DEFAULT), 0
        )
        self.pos_inicial = POS_INICIAL_DEFAULT
        self.sentido = SENTIDO_DEFAULT
        self.grados_manual = GRADOS_MANUAL_DEFAULT
        self.vel_manual = VEL_MANUAL_DEFAULT
        self.distancia = None
        self.panel_actual = "recorrido"
        self._stream_enviado = None
        self._id_detalle = None

        self.cabecera = Cabecera(self, self.mostrar)
        self.cabecera.pack(fill="x")
        self.pie = Pie(self)
        self.pie.pack(side="bottom", fill="x")
        contenedor = tk.Frame(self, bg=C_FONDO)
        contenedor.pack(fill="both", expand=True)
        contenedor.grid_rowconfigure(0, weight=1)
        contenedor.grid_columnconfigure(0, weight=1)
        self.paneles = {
            "recorrido": PanelRecorrido(contenedor, self),
            "lanzamiento": PanelLanzamiento(contenedor, self),
            "manual": PanelManual(contenedor, self),
        }
        for panel in self.paneles.values():
            panel.grid(row=0, column=0, sticky="nsew")

        _, etiq_ini, bg_ini, fg_ini = COLORES_META[self.idx_color_meta]
        self.paneles["recorrido"].badge_color.poner_color(etiq_ini, bg_ini, fg_ini)

        self.protocol("WM_DELETE_WINDOW", self._cerrar)
        self.mostrar("recorrido")
        self.ble.iniciar()
        self.after(INTERVALO_COLA_MS, self._procesar_cola)
        self.after(INTERVALO_PING_MS, self._latido)

    def enviar_cmd(self, cmd):
        if not cmd.endswith("\n"):
            cmd += "\n"
        self.ble.enviar(cmd)

    def iniciar(self):
        # Asegura que los valores escritos en Recorrido se apliquen antes de arrancar
        if not self.aplicar_vel_base(silencioso=True):
            return
        if not self.aplicar_dist_stop(silencioso=True):
            return
        self.enviar_cmd("START")

    def detener(self):
        self.enviar_cmd("STOP")

    def iniciar_lanzamiento(self):
        self.enviar_cmd("LOOP")

    # ------------------------------------------------------------------ controles de recorrido
    def ajustar_vel_base(self, delta):
        panel = self.paneles["recorrido"]
        try:
            actual = int(round(float(panel.entry_vel_base.get().strip().replace(",", "."))))
        except ValueError:
            actual = self.vel_base
        nuevo = max(-1000, min(1000, actual + delta))
        panel.entry_vel_base.delete(0, "end")
        panel.entry_vel_base.insert(0, str(nuevo))
        self.aplicar_vel_base()

    def aplicar_vel_base(self, silencioso=False):
        panel = self.paneles["recorrido"]
        try:
            valor = int(round(float(panel.entry_vel_base.get().strip().replace(",", "."))))
            if not -1000 <= valor <= 1000:
                raise ValueError
        except ValueError:
            self.info_recorrido = "Velocidad inicial no válida (usa un valor entre -1000 y 1000)"
            self._refrescar()
            return False

        self.vel_base = valor
        panel.entry_vel_base.delete(0, "end")
        panel.entry_vel_base.insert(0, str(valor))
        if self._en_linea():
            self.enviar_cmd(f"SET VELOCIDAD_BASE {valor}")
            if not silencioso:
                self.info_recorrido = f"Velocidad inicial: {valor} °/s"
        elif not silencioso:
            self.info_recorrido = f"Velocidad inicial {valor} °/s (se enviará al conectar)"
        self._refrescar()
        return True

    def ajustar_dist_stop(self, delta):
        panel = self.paneles["recorrido"]
        try:
            actual = int(round(float(panel.entry_dist_stop.get().strip().replace(",", "."))))
        except ValueError:
            actual = self.dist_stop_mm
        nuevo = max(10, min(1500, actual + delta))
        panel.entry_dist_stop.delete(0, "end")
        panel.entry_dist_stop.insert(0, str(nuevo))
        self.aplicar_dist_stop()

    def aplicar_dist_stop(self, silencioso=False):
        panel = self.paneles["recorrido"]
        try:
            valor = int(round(float(panel.entry_dist_stop.get().strip().replace(",", "."))))
            if not 10 <= valor <= 1500:
                raise ValueError
        except ValueError:
            self.info_recorrido = "Rango de objeto no válido (usa un valor entre 10 y 1500 mm)"
            self._refrescar()
            return False

        self.dist_stop_mm = valor
        panel.entry_dist_stop.delete(0, "end")
        panel.entry_dist_stop.insert(0, str(valor))
        if self._en_linea():
            self.enviar_cmd(f"SET DISTANCIA_STOP_MM {valor}")
            if not silencioso:
                self.info_recorrido = f"Detención por objeto: ≤ {valor} mm"
        elif not silencioso:
            self.info_recorrido = f"Detención ≤ {valor} mm (se enviará al conectar)"
        self._refrescar()
        return True

    def cambiar_color_meta(self, paso=1):
        self.idx_color_meta = (self.idx_color_meta + paso) % len(COLORES_META)
        clave, etiqueta, bg, fg = COLORES_META[self.idx_color_meta]
        self.paneles["recorrido"].badge_color.poner_color(etiqueta, bg, fg)
        if self._en_linea():
            self.enviar_cmd(f"SET COLOR_META {clave}")
            self.info_recorrido = f"Color de llegada: {etiqueta}"
        else:
            self.info_recorrido = f"Color de llegada {etiqueta} (se enviará al conectar)"
        self._refrescar()

    # ------------------------------------------------------------------ controles catapulta
    def alternar_sentido(self):
        """Cambia entre giro normal e invertido de la catapulta y se lo manda al hub."""
        self.sentido = -self.sentido
        nombre = "invertido" if self.sentido < 0 else "normal"
        self.paneles["lanzamiento"].btn_sentido.poner_texto(nombre.upper())
        self.paneles["manual"].btn_sentido.poner_texto(nombre.upper())
        if self._en_linea():
            self.enviar_cmd(f"SET SENTIDO_CATAPULTA {self.sentido}")
            msg = f"Sentido de giro: {nombre}"
        else:
            msg = f"Sentido de giro {nombre} (se enviará al conectar)"
        self.info_tiro = msg
        self.info_tiro_manual = msg
        self._refrescar()

    def aplicar_pos_inicial(self, origen="lanzamiento"):
        """Lee el ángulo inicial escrito en el panel activo, sincroniza ambos y lo manda al hub."""
        panel = self.paneles[origen]
        try:
            valor = int(round(float(panel.entry_pos.get().strip().replace(",", "."))))
            if not -180 <= valor <= 359:
                raise ValueError
        except ValueError:
            msg = "Ángulo inicial no válido: escribe un número (ej. 290)"
            if origen == "manual":
                self.info_tiro_manual = msg
            else:
                self.info_tiro = msg
            self._refrescar()
            return

        self.pos_inicial = valor
        for nombre_panel in ("lanzamiento", "manual"):
            ent = self.paneles[nombre_panel].entry_pos
            ent.delete(0, "end")
            ent.insert(0, str(valor))

        if self._en_linea():
            self.enviar_cmd(f"SET POS_CATAPULTA {valor}")
            msg = f"Ángulo inicial aplicado: {valor}°"
        else:
            msg = f"Ángulo inicial {valor}° (se enviará al conectar)"
        self.info_tiro = msg
        self.info_tiro_manual = msg
        self._refrescar()

    # ------------------------------------------------------------------ controles manuales
    def _leer_campos_manuales(self):
        panel = self.paneles["manual"]
        try:
            g = int(round(float(panel.entry_grados.get().strip().replace(",", "."))))
            if not 10 <= g <= 180:
                raise ValueError
        except ValueError:
            self.info_tiro_manual = "Grados no válidos: usa un número entre 10 y 180"
            self._refrescar()
            return False

        try:
            v = int(round(float(panel.entry_vel.get().strip().replace(",", "."))))
            if not 100 <= v <= 1000:
                raise ValueError
        except ValueError:
            self.info_tiro_manual = "Velocidad no válida: usa un número entre 100 y 1000"
            self._refrescar()
            return False

        self.grados_manual = g
        self.vel_manual = v
        panel.entry_grados.delete(0, "end")
        panel.entry_grados.insert(0, str(g))
        panel.entry_vel.delete(0, "end")
        panel.entry_vel.insert(0, str(v))
        return True

    def ajustar_grados_manual(self, delta):
        panel = self.paneles["manual"]
        try:
            actual = int(round(float(panel.entry_grados.get().strip().replace(",", "."))))
        except ValueError:
            actual = self.grados_manual
        nuevo = max(10, min(180, actual + delta))
        self.grados_manual = nuevo
        panel.entry_grados.delete(0, "end")
        panel.entry_grados.insert(0, str(nuevo))
        self.aplicar_manual()

    def ajustar_vel_manual(self, delta):
        panel = self.paneles["manual"]
        try:
            actual = int(round(float(panel.entry_vel.get().strip().replace(",", "."))))
        except ValueError:
            actual = self.vel_manual
        nuevo = max(100, min(1000, actual + delta))
        self.vel_manual = nuevo
        panel.entry_vel.delete(0, "end")
        panel.entry_vel.insert(0, str(nuevo))
        self.aplicar_manual()

    def aplicar_manual(self):
        if not self._leer_campos_manuales():
            return
        if self._en_linea():
            self.enviar_cmd(f"SET GRADOS_MANUAL {self.grados_manual}")
            self.enviar_cmd(f"SET VEL_MANUAL {self.vel_manual}")
            self.info_tiro_manual = f"Configurado: {self.grados_manual}° · velocidad {self.vel_manual} °/s"
        else:
            self.info_tiro_manual = (f"{self.grados_manual}° · {self.vel_manual} °/s "
                                     f"(se enviará al conectar)")
        self._refrescar()

    def disparar_manual(self):
        if not self._leer_campos_manuales():
            return
        if self._en_linea():
            self.enviar_cmd(f"SET GRADOS_MANUAL {self.grados_manual}")
            self.enviar_cmd(f"SET VEL_MANUAL {self.vel_manual}")
            self.enviar_cmd("MANUAL")

    def volver(self):
        self.mostrar("recorrido")

    def mostrar(self, nombre):
        self.panel_actual = nombre
        self.paneles[nombre].tkraise()
        self.cabecera.poner(TITULOS[nombre], nombre)
        self._sincronizar_stream()
        self._refrescar()

    def _procesar_cola(self):
        try:
            while True:
                tipo, dato = self.ble.eventos.get_nowait()
                if tipo == "conexion":
                    self._al_conexion(dato)
                elif tipo == "linea":
                    self._al_linea(dato)
                elif tipo == "error":
                    print("[BLE]", dato)
        except queue.Empty:
            pass
        self.after(INTERVALO_COLA_MS, self._procesar_cola)

    def _al_conexion(self, dato):
        self.programa_ok = False
        self._stream_enviado = None
        self.distancia = None
        if dato == "conectado":
            self.conectado = True
            self.enviar_cmd("PING")
        else:
            self.conectado = False
            self.texto_conexion = (f"Buscando {NOMBRE_HUB}…" if dato == "buscando"
                                   else f"Desconectado de {NOMBRE_HUB} · reconectando…")
        self._refrescar()

    def _al_linea(self, texto):
        partes = texto.split()
        if not partes:
            return
        etiqueta = partes[0]
        if etiqueta == "RDY":
            self._handshake(reinicio=True)
        elif etiqueta == "PONG":
            if not self.programa_ok:
                self._handshake(reinicio=False)
        elif etiqueta == "ST" and len(partes) > 1:
            self._al_estado(partes[1])
        elif etiqueta == "DIST" and len(partes) > 1:
            try:
                self.distancia = int(partes[1])
            except ValueError:
                return
            self._refrescar()
        elif etiqueta == "EV":
            self._al_evento(partes[1:])
        else:
            print("[hub]", texto)

    def _handshake(self, reinicio):
        self.programa_ok = True
        if reinicio:
            self.estado_hub = "IDLE"
            self.detalle = ""
        clave_color = COLORES_META[self.idx_color_meta][0]
        self.enviar_cmd("SET AUTO_DISPARO 0")
        self.enviar_cmd(f"SET VELOCIDAD_BASE {self.vel_base}")
        self.enviar_cmd(f"SET DISTANCIA_STOP_MM {self.dist_stop_mm}")
        self.enviar_cmd(f"SET COLOR_META {clave_color}")
        self.enviar_cmd(f"SET POS_CATAPULTA {self.pos_inicial}")
        self.enviar_cmd(f"SET SENTIDO_CATAPULTA {self.sentido}")
        self.enviar_cmd(f"SET GRADOS_MANUAL {self.grados_manual}")
        self.enviar_cmd(f"SET VEL_MANUAL {self.vel_manual}")
        self._stream_enviado = None
        self._sincronizar_stream()
        self._refrescar()

    def _al_estado(self, nombre):
        self.estado_hub = nombre
        self._borrar_detalle(refrescar=False)
        if nombre == "RUN":
            self.n_tiros = 0
            self.info_tiro = ""
        elif nombre == "FIRE" and self.panel_actual == "lanzamiento":
            self.n_tiros = 0
            self.info_tiro = ""
        if nombre == "META":
            self.mostrar("lanzamiento")
        else:
            self._refrescar()

    def _al_evento(self, args):
        ev = args[0] if args else ""
        if ev == "objeto":
            mm = args[1] if len(args) > 1 else "?"
            self.detalle = f"Pausado: objeto a {mm} mm"
        elif ev == "objeto_libre":
            self.detalle = ""
        elif ev == "atasco":
            self.detalle = "Atasco: aplicando boost"
            self._programar_borrado(1500)
        elif ev == "linea_perdida":
            self.detalle = "Línea perdida"
        elif ev == "marca_detectada":
            self.detalle = "Marca detectada"
        elif ev == "catapulta_alineando":
            self.detalle = "Alineando catapulta…"
        elif ev == "catapulta_lista":
            self.detalle = "Catapulta lista"
        elif ev == "tiro" and len(args) >= 4:
            self.n_tiros += 1
            self.info_tiro = (f"Disparo {self.n_tiros}: {args[1]} cm · "
                              f"{args[2]}° · velocidad {args[3]}")
        elif ev == "tiro_manual" and len(args) >= 3:
            self.n_tiros_manual += 1
            self.info_tiro_manual = (f"Disparo manual {self.n_tiros_manual}: "
                                     f"{args[1]}° · velocidad {args[2]} °/s")
        elif ev == "fuera_rango":
            cm = args[1] if len(args) > 1 else "?"
            self.info_tiro = f"{cm} cm fuera de rango (10 a 190 cm), reintentando…"
        elif ev == "sin_lectura":
            self.info_tiro = "Sin lectura del sensor, reintentando…"
        self._refrescar()

    def _programar_borrado(self, ms):
        if self._id_detalle:
            self.after_cancel(self._id_detalle)
        self._id_detalle = self.after(ms, self._borrar_detalle)

    def _borrar_detalle(self, refrescar=True):
        if self._id_detalle:
            self.after_cancel(self._id_detalle)
            self._id_detalle = None
        self.detalle = ""
        if refrescar:
            self._refrescar()

    def _en_linea(self):
        return self.conectado and self.programa_ok

    def _sincronizar_stream(self):
        if not self._en_linea():
            return
        deseado = "ON" if self.panel_actual == "lanzamiento" else "OFF"
        if deseado != self._stream_enviado:
            self.enviar_cmd(f"STREAM {deseado}")
            self._stream_enviado = deseado
            if deseado == "OFF":
                self.distancia = None

    def _modo_lanzamiento(self):
        if not self._en_linea():
            return "sin_conexion"
        if self.estado_hub == "FIRE":
            return "lanzando"
        if self.estado_hub == "RUN":
            return "ocupado"
        if self.distancia is None or not (0 < self.distancia <= DIST_VALIDA_MAX):
            return "sin_lectura"
        if not (DIST_LANZ_MIN_MM <= self.distancia <= DIST_LANZ_MAX_MM):
            return "fuera_rango"
        return "listo"

    def _modo_manual(self):
        if not self._en_linea():
            return "sin_conexion"
        if self.estado_hub == "FIRE":
            return "lanzando"
        if self.estado_hub == "RUN":
            return "ocupado"
        return "listo"

    def _refrescar(self):
        if not self.conectado:
            self.pie.poner(self.texto_conexion)
        elif not self.programa_ok:
            self.pie.poner(f"Conectado a: {NOMBRE_HUB} · inicia el programa en el hub "
                           f"(botón central)")
        else:
            self.pie.poner(f"Conectado a: {NOMBRE_HUB}")

        rec = self.paneles["recorrido"]
        if not self.conectado:
            texto = "Sin conexión"
        elif not self.programa_ok:
            texto = "Esperando programa del hub"
        else:
            texto = self.detalle or ESTADOS.get(self.estado_hub, self.estado_hub)
        rec.poner_estado(texto)
        rec.poner_info_cfg(self.info_recorrido)
        ocupado = self.estado_hub in ("RUN", "FIRE")

        rec.btn_iniciar.configurar_activo(self._en_linea() and not ocupado)
        rec.btn_detener.configurar_activo(self._en_linea() and ocupado)

        lan = self.paneles["lanzamiento"]
        lan.poner_distancia(self.distancia)
        modo_lan = self._modo_lanzamiento()
        lan.poner_modo(modo_lan)
        lan.poner_tiro(self.info_tiro)
        lan.btn_lanzar.configurar_activo(modo_lan == "listo")
        lan.btn_detener.configurar_activo(self._en_linea() and self.estado_hub == "FIRE")

        man = self.paneles["manual"]
        modo_man = self._modo_manual()
        man.poner_modo(modo_man)
        man.poner_tiro(self.info_tiro_manual)
        man.btn_disparar.configurar_activo(modo_man == "listo")
        man.btn_detener.configurar_activo(self._en_linea() and self.estado_hub == "FIRE")

    def _latido(self):
        if self.conectado and not self.programa_ok:
            self.enviar_cmd("PING")
        self.after(INTERVALO_PING_MS, self._latido)

    def _cerrar(self):
        if self._en_linea():
            self.enviar_cmd("STOP")
        self.ble.detener()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()