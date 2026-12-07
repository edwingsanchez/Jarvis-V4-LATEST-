"""
J.A.R.V.I.S. — MODO LIVE TALKING HUD (ESTILO TALLER STARK / IRON MAN)
=====================================================================
Ejecución directa desde terminal:
    python jarvis_live_hud.py
    python jarvis_live_hud.py --opacity 0.62

Características exactas del nuevo GUI:
1. Dos ventanas flotantes independientes (arrastrables libremente con el ratón):
   - VENTANA DE TEXTO (compacta, azul semitransparente con opacidad 50%-70%, por defecto 62%):
     * Sin barra lateral, sin cuadro de entrada de texto y sin nombres de remitente.
     * Muestra TODO lo que digas en tiempo real (incluso cuando no le hablas a J.A.R.V.I.S.):
       MAYÚSCULAS, texto BLANCO (#FFFFFF) y cada oración con FONDO NEGRO (#05070B).
     * Cuando J.A.R.V.I.S. responde, su texto aparece directamente debajo del tuyo (misma columna):
       MAYÚSCULAS, texto BLANCO (#FFFFFF) y cada oración con FONDO AZUL (#005FD6).
   - VENTANA DE ESFERA (orbe volumétrico cian/verde/dorado sobre marco oscuro):
     * Permanece completamente quieta en silencio (y también cuando habla J.A.R.V.I.S.).
     * Palpita en tiempo real ÚNICAMENTE cuando TÚ hablas frente al micrófono.
2. Conectado al 100% de las capacidades de J.A.R.V.I.S. V3:
   - Nueva conversación limpia en cada apertura (con memoria completa dentro de la sesión).
   - Computer Use Pro (curvas Ease-Out + Set-of-Marks), Apps/Scripts autorizados, Hardware del Traje,
     Domótica, Protocolos secuenciales estrictos y Bóveda de Pagos Stark Pay por voz ("confirmar").
"""

import os
import re
import sys
import math
import time
import json
import queue
import ctypes
import logging
import argparse
import tempfile
import threading
import subprocess
import unicodedata
from collections import deque
from typing import List, Optional, Tuple

import numpy as np
import tkinter as tk
import tkinter.font as tkfont
import customtkinter as ctk
from PIL import Image, ImageDraw, ImageTk

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

from config_manager import load_config, save_config
from deepseek_client import JarvisDeepSeekAI
from computer_controller import ComputerAgent, enable_per_monitor_dpi_awareness
from pc_system_controller import StarkPCSystemController
from memory_scheduler import (
    UserMemoryStore,
    ScheduleManager,
    ConversationHistoryStore,
    ProtocolManager,
)
from armor_controller import RealtimeHardwareController
from payment_vault import StarkPaymentVault, PurchaseSpecificityAnalyzer
from voice_stream_engine import (
    StreamingSentenceBuffer,
    SentenceStreamingSpeaker,
    BargeInDetector,
)
from proactive_guard_engine import VoiceActionGuard, ProactiveAwarenessMonitor

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

enable_per_monitor_dpi_awareness()
logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s: %(message)s", datefmt="%H:%M:%S")
logger = logging.getLogger("jarvis_live_hud")


# ==============================================================================
# 1. RENDERIZADOR VOLUMÉTRICO DE LA ESFERA STARK (PALPITA SOLO CON VOZ DEL USUARIO)
# ==============================================================================
class StarkVoiceSphereWindow(tk.Toplevel):
    """
    Ventana independiente con el orbe holográfico cian/verde/dorado de Iron Man 1.
    Permanece 100% inmóvil mientras el usuario está en silencio y palpita dinámicamente
    solo cuando el micrófono capta la voz humana del usuario.
    """

    WIN_SIZE = 188

    def __init__(self, master, x: int, y: int, on_exit_cb, on_settings_cb=None):
        super().__init__(master)
        self.title("J.A.R.V.I.S. Live HUD - Orb")
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg="#04070d")
        self.geometry(f"{self.WIN_SIZE}x{self.WIN_SIZE}+{x}+{y}")

        self._on_exit_cb = on_exit_cb
        self._on_settings_cb = on_settings_cb
        self._drag_offset = (0, 0)
        self._target_voice_level = 0.0
        self._smooth_level = 0.0
        self._phase = 0.0
        self._photo_ref: Optional[ImageTk.PhotoImage] = None
        self._last_rendered_signature: Optional[Tuple[int, int]] = None

        self.canvas = tk.Canvas(
            self,
            width=self.WIN_SIZE,
            height=self.WIN_SIZE,
            bg="#04070d",
            highlightthickness=1,
            highlightbackground="#162c42",
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)

        # Precalcular mallas normalizadas [-1..1] para renderizado vectorial ultrarrápido con NumPy
        n = self.WIN_SIZE
        coords = np.linspace(-1.0, 1.0, n, dtype=np.float32)
        self._gx, self._gy = np.meshgrid(coords, coords)
        self._r_norm = np.sqrt(self._gx ** 2 + self._gy ** 2)
        self._angle = np.arctan2(self._gy, self._gx)

        # Arrastrar ventana libremente + menú contextual rápido
        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._do_drag)
        self._ctx_menu = tk.Menu(self, tearoff=0, bg="#081422", fg="#ffffff", activebackground="#005fd6")
        if self._on_settings_cb:
            self._ctx_menu.add_command(label="⚙ Abrir Configuración Stark", command=self._on_settings_cb)
            self._ctx_menu.add_separator()
        self._ctx_menu.add_command(label="Cerrar J.A.R.V.I.S. Live HUD", command=self._on_exit_cb)
        self.canvas.bind("<Button-3>", lambda e: self._ctx_menu.tk_popup(e.x_root, e.y_root))

        # Dibujar estado inicial en reposo absoluto
        self._render_orb_frame(level=0.0, phase=0.0)
        self.after(28, self._animate_tick)

    def set_user_voice_level(self, level: float):
        """Recibe energía normalizada [0.0 .. 1.0] exclusivamente de la voz del usuario."""
        self._target_voice_level = max(0.0, min(1.0, float(level)))

    def _start_drag(self, event):
        self._drag_offset = (event.x, event.y)

    def _do_drag(self, event):
        nx = self.winfo_x() + event.x - self._drag_offset[0]
        ny = self.winfo_y() + event.y - self._drag_offset[1]
        self.geometry(f"+{nx}+{ny}")

    def _render_orb_frame(self, level: float, phase: float):
        """
        Sintetiza la esfera luminosa estilo Iron Man 1:
        - Centro profundo oscuro azulado
        - Borde izquierdo/superior cian-turquesa (#1cd8f2)
        - Borde derecho/inferior verde-lima y dorado (#d8e830)
        - Cuando level == 0.0 permanece completamente estática (sin latido).
        """
        sig = (int(round(level * 250)), int(round(phase * 20)) if level > 0.004 else 0)
        if sig == self._last_rendered_signature:
            return
        self._last_rendered_signature = sig

        n = self.WIN_SIZE
        gx = self._gx
        gy = self._gy
        r = self._r_norm

        # Radio base 0.68; SOLO se expande/ondula cuando level > 0 (cuando el usuario habla)
        if level > 0.004:
            harmonic_ripple = (
                0.032 * level * np.sin(5.0 * self._angle + phase * 2.4)
                + 0.018 * level * np.cos(3.0 * self._angle - phase * 1.7)
            )
            radius = 0.68 + 0.135 * level + harmonic_ripple
        else:
            radius = 0.68

        rn = r / np.maximum(radius, 1e-4)
        inside = rn <= 1.0

        # Gradiente anular volumétrico (oscuro al centro, brillante cerca de rn=0.86..1.0)
        rim = np.clip((rn - 0.18) / 0.82, 0.0, 1.25) ** 2.15
        inner_shell = np.exp(-((rn - 0.88) ** 2) / (0.022 + 0.018 * level))

        # Pesos direccionales como en la película: izquierda-arriba cian, derecha-abajo amarillo/lima
        dir_gold = np.clip(0.55 + 0.52 * gx + 0.22 * gy, 0.0, 1.0)
        dir_cyan = np.clip(0.62 - 0.48 * gx - 0.18 * gy, 0.0, 1.0)
        dir_green = np.clip(1.0 - np.abs(gx * 0.6 - gy * 0.5), 0.0, 1.0) * 0.45

        boost = 1.0 + 0.62 * level
        # Halo exterior suave alrededor de la esfera
        outer_glow = np.exp(-np.maximum(0.0, rn - 0.96) ** 2 / (0.014 + 0.030 * level)) * (0.38 + 0.55 * level)

        # Ondas internas concéntricas SOLO activas cuando el usuario está hablando
        if level > 0.004:
            pulse_rings = (0.5 + 0.5 * np.sin(16.0 * rn - phase * 3.8)) * (level * 0.38) * inside
        else:
            pulse_rings = 0.0

        shell_intensity = np.where(inside, 0.14 + 0.72 * rim + 0.48 * inner_shell + pulse_rings, outer_glow)
        shell_intensity = shell_intensity * boost

        # Mezcla RGB sobre fondo oscuro #04070d (4, 7, 13)
        red = 4.0 + shell_intensity * (22.0 * dir_cyan + 215.0 * dir_gold + 45.0 * dir_green)
        green = 7.0 + shell_intensity * (185.0 * dir_cyan + 212.0 * dir_gold + 150.0 * dir_green)
        blue = 13.0 + shell_intensity * (232.0 * dir_cyan + 38.0 * dir_gold + 85.0 * dir_green)

        # Sombra esférica suave en el núcleo central para dar relieve 3D real
        core_shade = np.where(inside, 0.35 + 0.65 * (rn ** 1.35), 1.0)
        red = np.clip(red * core_shade, 4.0, 255.0)
        green = np.clip(green * core_shade, 7.0, 255.0)
        blue = np.clip(blue * core_shade, 13.0, 255.0)

        rgb = np.stack([red, green, blue], axis=-1).astype(np.uint8)
        pil_img = Image.fromarray(rgb, mode="RGB")

        # Marco técnico sutil estilo monitor Stark
        draw = ImageDraw.Draw(pil_img)
        draw.rectangle([2, 2, n - 3, n - 3], outline=(18, 42, 62), width=1)
        draw.line([(6, 8), (24, 8)], fill=(38, 92, 122), width=1)

        self._photo_ref = ImageTk.PhotoImage(pil_img)
        self.canvas.delete("orb")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo_ref, tags="orb")

    def _animate_tick(self):
        if not self.winfo_exists():
            return
        target = self._target_voice_level
        # Ataque rápido al hablar y caída suave a 0.0 exacto al callar
        if target > self._smooth_level:
            self._smooth_level = self._smooth_level * 0.45 + target * 0.55
        else:
            self._smooth_level = self._smooth_level * 0.72 + target * 0.28
            if self._smooth_level < 0.005 and target == 0.0:
                self._smooth_level = 0.0

        if self._smooth_level > 0.0:
            self._phase += 0.34
        self._render_orb_frame(self._smooth_level, self._phase)
        self.after(28, self._animate_tick)


# ==============================================================================
# 2. VENTANA COMPACTA DE TEXTO HUD (AZUL SEMITRANSPARENTE 50-70% • MAYÚSCULAS)
# ==============================================================================
class StarkTranscriptHUDWindow(ctk.CTk):
    """
    Ventana pequeña azul semitransparente (opacidad 50%-70%) sin sidebar ni caja de texto:
    - Todo lo dicho por el usuario -> MAYÚSCULAS, texto BLANCO, cada oración con FONDO NEGRO.
    - Respuestas de J.A.R.V.I.S. -> directamente debajo, MAYÚSCULAS, texto BLANCO, cada oración con FONDO AZUL.
    - Sin etiquetas de nombre ("Usuario" / "J.A.R.V.I.S.").
    """

    DEFAULT_W = 450
    DEFAULT_H = 225

    # Colores fieles a la captura de Iron Man 1
    HUD_OUTER_BG = "#081c2c"       # Marco superior/inferior oscuro azulado
    HUD_VIEWPORT_BG = "#144f6b"    # Panel central azul petróleo Stark
    HUD_BORDER_COL = "#246c8e"     # Línea fina técnica
    USER_SENTENCE_BG = "#05070b"   # Fondo NEGRO para cada oración del usuario
    JARVIS_SENTENCE_BG = "#005fd6" # Fondo AZUL para cada oración de J.A.R.V.I.S.
    TEXT_FG = "#ffffff"            # Texto BLANCO para ambos

    def __init__(self, opacity: float = 0.62, on_close_cb=None, on_settings_cb=None):
        super().__init__()
        self.title("J.A.R.V.I.S. Live HUD")
        self.overrideredirect(True)
        self.attributes("-topmost", True)

        # Garantizar estrictamente el rango solicitado por el usuario: 50% a 70% de opacidad
        self._opacity = max(0.50, min(0.70, float(opacity)))
        self.attributes("-alpha", self._opacity)
        self.configure(fg_color=self.HUD_OUTER_BG)

        sw = self.winfo_screenwidth() or 1366
        sh = self.winfo_screenheight() or 768
        pos_x = max(30, sw - self.DEFAULT_W - 60)
        pos_y = max(40, int(sh * 0.12))
        self.geometry(f"{self.DEFAULT_W}x{self.DEFAULT_H}+{pos_x}+{pos_y}")

        self._on_close_cb = on_close_cb
        self._on_settings_cb = on_settings_cb
        self._drag_offset = (0, 0)
        self._scroll_offset_px = 0
        self._max_scroll_px = 0

        # Lista de bloques de diálogo: {"role": "user"|"jarvis", "text": "...", "live": bool}
        self.entries: List[dict] = []

        self._font_text = tkfont.Font(family="Bahnschrift", size=11, weight="bold")
        self._font_micro = tkfont.Font(family="Consolas", size=7)

        self.canvas = tk.Canvas(
            self,
            width=self.DEFAULT_W,
            height=self.DEFAULT_H,
            bg=self.HUD_OUTER_BG,
            highlightthickness=1,
            highlightbackground=self.HUD_BORDER_COL,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)

        self.canvas.bind("<ButtonPress-1>", self._on_left_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<MouseWheel>", self._on_mousewheel)

        # Menú contextual discreto para abrir Configuración, ajustar opacidad (50% - 70%), limpiar pantalla o cerrar
        self._ctx_menu = tk.Menu(self, tearoff=0, bg="#081422", fg="#ffffff", activebackground="#005fd6")
        if self._on_settings_cb:
            self._ctx_menu.add_command(label="⚙ Abrir Configuración Stark", command=self._on_settings_cb)
            self._ctx_menu.add_separator()
        self._ctx_menu.add_command(label="Opacidad 50%", command=lambda: self.set_hud_opacity(0.50))
        self._ctx_menu.add_command(label="Opacidad 60%", command=lambda: self.set_hud_opacity(0.60))
        self._ctx_menu.add_command(label="Opacidad 65%", command=lambda: self.set_hud_opacity(0.65))
        self._ctx_menu.add_command(label="Opacidad 70%", command=lambda: self.set_hud_opacity(0.70))
        self._ctx_menu.add_separator()
        self._ctx_menu.add_command(label="Limpiar texto en pantalla", command=self.clear_entries)
        self._ctx_menu.add_command(label="Salir de J.A.R.V.I.S. Live HUD", command=self._trigger_close)
        self.canvas.bind("<Button-3>", lambda e: self._ctx_menu.tk_popup(e.x_root, e.y_root))

        self.redraw()

    def set_hud_opacity(self, val: float):
        self._opacity = max(0.50, min(0.70, float(val)))
        self.attributes("-alpha", self._opacity)

    def clear_entries(self):
        self.entries.clear()
        self._scroll_offset_px = 0
        self.redraw()

    def _trigger_close(self):
        if self._on_close_cb:
            self._on_close_cb()
        else:
            self.destroy()

    def _on_left_press(self, event):
        w = self.winfo_width() or self.DEFAULT_W
        # Botón circular de cierre (esquina superior derecha)
        if (w - 30) <= event.x <= (w - 8) and 6 <= event.y <= 28:
            self._trigger_close()
            return
        # Botón circular discreto de Configuración ⚙ junto al cierre
        if (w - 52) <= event.x <= (w - 32) and 6 <= event.y <= 28:
            if self._on_settings_cb:
                self._on_settings_cb()
            return
        self._drag_offset = (event.x, event.y)

    def _on_drag(self, event):
        nx = self.winfo_x() + event.x - self._drag_offset[0]
        ny = self.winfo_y() + event.y - self._drag_offset[1]
        self.geometry(f"+{nx}+{ny}")

    def _on_mousewheel(self, event):
        delta = -24 if event.delta > 0 else 24
        self._scroll_offset_px = max(0, min(self._max_scroll_px, self._scroll_offset_px + delta))
        self.redraw(stick_to_bottom=False)

    @staticmethod
    def _clean_and_uppercase(raw_text: str) -> str:
        s = str(raw_text or "")
        s = re.sub(r"```[\s\S]*?```", " ", s)
        s = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", s)
        s = re.sub(r"[`*_#~>]+", "", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s.upper()

    @classmethod
    def split_into_sentences(cls, raw_text: str) -> List[str]:
        """Divide un turno en oraciones individuales limpias en MAYÚSCULAS."""
        up = cls._clean_and_uppercase(raw_text)
        if not up:
            return []
        parts = [p.strip() for p in re.split(r"(?<=[.!?…])\s+|\n+", up) if p.strip()]
        return parts if parts else [up]

    def _wrap_sentence_lines(self, sentence: str, max_px: int) -> List[str]:
        words = sentence.split(" ")
        lines: List[str] = []
        cur = ""
        for w in words:
            if not w:
                continue
            cand = f"{cur} {w}".strip() if cur else w
            if self._font_text.measure(cand) <= max_px:
                cur = cand
            else:
                if cur:
                    lines.append(cur)
                # Si una sola palabra es larguísima, partirla por caracteres
                if self._font_text.measure(w) > max_px:
                    chunk = ""
                    for ch in w:
                        if self._font_text.measure(chunk + ch) <= max_px:
                            chunk += ch
                        else:
                            if chunk:
                                lines.append(chunk)
                            chunk = ch
                    cur = chunk
                else:
                    cur = w
        if cur:
            lines.append(cur)
        return lines or [sentence]

    def update_live_user_utterance(self, partial_text: str):
        """Actualiza en vivo lo que el usuario está diciendo ahora mismo (incluso sin decir 'Jarvis')."""
        clean = self._clean_and_uppercase(partial_text)
        if not clean:
            return
        if self.entries and self.entries[-1].get("role") == "user" and self.entries[-1].get("live"):
            self.entries[-1]["text"] = clean
        else:
            self.entries.append({"role": "user", "text": clean, "live": True})
        if len(self.entries) > 60:
            self.entries = self.entries[-60:]
        self.redraw(stick_to_bottom=True)

    def finalize_user_utterance(self, final_text: str):
        """Fija la oración final dicha por el usuario (fondo negro, texto blanco, mayúsculas)."""
        clean = self._clean_and_uppercase(final_text)
        if not clean:
            if self.entries and self.entries[-1].get("live"):
                self.entries.pop()
                self.redraw(stick_to_bottom=True)
            return
        if self.entries and self.entries[-1].get("role") == "user" and self.entries[-1].get("live"):
            self.entries[-1]["text"] = clean
            self.entries[-1]["live"] = False
        else:
            self.entries.append({"role": "user", "text": clean, "live": False})
        if len(self.entries) > 60:
            self.entries = self.entries[-60:]
        self.redraw(stick_to_bottom=True)

    def cancel_live_user_utterance(self):
        if self.entries and self.entries[-1].get("role") == "user" and self.entries[-1].get("live"):
            self.entries.pop()
            self.redraw(stick_to_bottom=True)

    def append_jarvis_response(self, response_text: str):
        """Añade la respuesta de J.A.R.V.I.S. directamente debajo del texto del usuario (fondo azul por oración)."""
        clean = self._clean_and_uppercase(response_text)
        if not clean:
            return
        self.entries.append({"role": "jarvis", "text": clean, "live": False})
        if len(self.entries) > 60:
            self.entries = self.entries[-60:]
        self.redraw(stick_to_bottom=True)

    def redraw(self, stick_to_bottom: bool = True):
        if not self.winfo_exists():
            return
        c = self.canvas
        c.delete("all")

        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 10:
            w = self.DEFAULT_W
        if h <= 10:
            h = self.DEFAULT_H

        top_bar_h = 34
        bot_bar_h = 22
        vp_top = top_bar_h
        vp_bot = h - bot_bar_h

        # 1. Marco superior e inferior + banda central azul petróleo Stark
        c.create_rectangle(0, 0, w, h, fill=self.HUD_OUTER_BG, outline="")
        c.create_rectangle(10, vp_top, w - 10, vp_bot, fill=self.HUD_VIEWPORT_BG, outline="#1e6587", width=1)

        # Micro-telemetría decorativa fiel a la esquina superior derecha y pie de la imagen de referencia
        c.create_line(10, 6, w - 10, 6, fill="#17445c", width=1)
        c.create_text(
            w - 60,
            19,
            text="DEPTH: 48.2  |  SPECTRUM: LIVE",
            fill="#5ca4c4",
            font=self._font_micro,
            anchor="e",
        )
        # Botón circular discreto ⚙ de Configuración
        gx, gy, gr = w - 41, 17, 7
        c.create_oval(gx - gr, gy - gr, gx + gr, gy + gr, fill="#144f6b", outline="#9ad9f5", width=1)
        c.create_text(gx, gy, text="⚙", fill="#ffffff", font=self._font_micro)

        # Botón circular blanco minimalista de cierre en esquina superior derecha
        cx, cy, cr = w - 19, 17, 7
        c.create_oval(cx - cr, cy - cr, cx + cr, cy + cr, fill="#d8effa", outline="#ffffff", width=1)
        c.create_line(cx - 3, cy - 3, cx + 3, cy + 3, fill="#081c2c", width=2)
        c.create_line(cx - 3, cy + 3, cx + 3, cy - 3, fill="#081c2c", width=2)

        # Pie técnico minimalista igual que en la película
        footer_labels = "DEPTH     PROFILE     SHADING     SPECTRUM          LIGHTING     SURFACE     GEOMETRY"
        c.create_text(
            w // 2,
            h - 11,
            text=footer_labels,
            fill="#569ab8",
            font=self._font_micro,
            anchor="center",
        )

        # 2. Construir geometría exacta de todas las oraciones (usuario = fondo negro, Jarvis = fondo azul)
        x_pad = 22
        max_line_px = max(140, w - (x_pad * 2) - 14)
        line_h = self._font_text.metrics("linespace") + 2
        strip_pad_x = 5
        strip_pad_y = 1

        layout_items = []
        cur_y = 0
        prev_role = None

        for entry in self.entries:
            role = entry["role"]
            bg_strip = self.USER_SENTENCE_BG if role == "user" else self.JARVIS_SENTENCE_BG
            sentences = self.split_into_sentences(entry["text"])
            if not sentences:
                continue

            if prev_role is not None:
                # Separación directa debajo como si fuera una sola columna continua
                cur_y += 6 if prev_role != role else 4

            for s_idx, sent in enumerate(sentences):
                if s_idx > 0:
                    cur_y += 4  # Separación clara entre cada oración individual
                wrapped_lines = self._wrap_sentence_lines(sent, max_line_px)
                for l_idx, ln in enumerate(wrapped_lines):
                    tw = self._font_text.measure(ln)
                    layout_items.append((cur_y, ln, tw, bg_strip))
                    cur_y += line_h + (2 if l_idx < len(wrapped_lines) - 1 else 0)

            prev_role = role

        avail_h = max(40, (vp_bot - vp_top) - 18)
        total_content_h = cur_y
        self._max_scroll_px = max(0, total_content_h - avail_h)
        if stick_to_bottom:
            self._scroll_offset_px = self._max_scroll_px
        else:
            self._scroll_offset_px = max(0, min(self._max_scroll_px, self._scroll_offset_px))

        # 3. Dibujar únicamente las franjas visibles dentro del panel azul
        origin_y = vp_top + 10 - self._scroll_offset_px
        for rel_y, ln_txt, tw, strip_col in layout_items:
            draw_y = origin_y + rel_y
            if draw_y + line_h < vp_top + 2 or draw_y > vp_bot - 4:
                continue
            rx1 = x_pad - strip_pad_x
            ry1 = draw_y - strip_pad_y
            rx2 = x_pad + tw + strip_pad_x
            ry2 = draw_y + line_h - strip_pad_y
            c.create_rectangle(rx1, ry1, rx2, ry2, fill=strip_col, outline="")
            c.create_text(
                x_pad,
                draw_y,
                text=ln_txt,
                fill=self.TEXT_FG,
                font=self._font_text,
                anchor="nw",
            )


# ==============================================================================
# 3. CONTROLADOR PRINCIPAL LIVE TALKING HUD (CONECTADO A TODO J.A.R.V.I.S. V3)
# ==============================================================================
class JarvisLiveHUDController:
    def __init__(self, opacity: float = 0.62, force_no_wake_word: bool = False):
        self.config = load_config()
        if force_no_wake_word:
            self.config["wake_word_required"] = False

        # Nueva conversación limpia cada vez que se abre J.A.R.V.I.S., con memoria completa en esta sesión
        self.memory_store = UserMemoryStore()
        self.chat_history_store = ConversationHistoryStore()
        self.chat_history_store.clear()

        self.protocol_manager = ProtocolManager()
        self.payment_vault = StarkPaymentVault()
        self.hardware_controller = RealtimeHardwareController(app_config_getter=lambda: self.config)
        self.schedule_manager = ScheduleManager(on_trigger_callback=self._on_schedule_triggered)
        self.schedule_manager.start()

        self._pending_checkout_context = None
        self._current_user_raw_message = ""
        self._current_turn_was_clarifying = False
        self._defer_actions_mode = False
        self._deferred_action_queue = []
        self._protocol_running = False
        self._protocol_abort_requested = False

        self.live_talking_active = True
        self.is_speaking_tts = False
        self.live_turn_busy = False
        self.live_wake_active_until = 0.0
        self._llm_abort_event = threading.Event()
        self.stream_speaker = SentenceStreamingSpeaker(
            rate_getter=lambda: str(self.config.get("tts_speed", "+0%") or "+0%"),
            mci_alias_prefix="jarvis_hud_stream",
        )
        self.barge_in_detector = BargeInDetector()
        self._ui_queue: "queue.Queue" = queue.Queue()

        self.models_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")
        self.images_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")
        os.makedirs(self.models_dir, exist_ok=True)
        os.makedirs(self.images_dir, exist_ok=True)

        self.pc_controller = StarkPCSystemController(
            config_getter=lambda: self.config,
            config_saver=save_config,
            on_alert_callback=self._on_pc_health_alert,
            images_dir=self.images_dir,
        )
        self.pc_controller.start_background_monitor(poll_interval_sec=12.0)

        # Ventana 1: Monitor compacto azul semitransparente (50%-70% opacidad)
        eff_opacity = float(self.config.get("hud_opacity", opacity) or opacity)
        self._settings_win = None
        self._cad_win = None
        self._reminders_win = None
        self.hud_win = StarkTranscriptHUDWindow(
            opacity=eff_opacity,
            on_close_cb=self.shutdown,
            on_settings_cb=lambda: self.open_settings_window("personalizacion"),
        )
        self.hud_win.update_idletasks()

        # Ventana 2: Esfera luminosa independiente justo debajo del monitor de texto (como en la imagen)
        hx = self.hud_win.winfo_x()
        hy = self.hud_win.winfo_y()
        hw = self.hud_win.DEFAULT_W
        hh = self.hud_win.DEFAULT_H
        orb_x = hx + (hw - StarkVoiceSphereWindow.WIN_SIZE) // 2
        orb_y = hy + hh + 12
        self.orb_win = StarkVoiceSphereWindow(
            self.hud_win,
            x=orb_x,
            y=orb_y,
            on_exit_cb=self.shutdown,
            on_settings_cb=lambda: self.open_settings_window("personalizacion"),
        )

        self.hud_win.bind("<Escape>", lambda e: self.abort_active_operations())
        self.orb_win.bind("<Escape>", lambda e: self.abort_active_operations())

        # Guardia de advertencias/confirmaciones SOLO POR VOZ (sin tarjetas y sin warnings repetidos post-acción)
        self.action_guard = VoiceActionGuard()

        # Monitor ligero de Conciencia Proactiva ("Iniciativa propia")
        self.proactive_monitor = ProactiveAwarenessMonitor(
            config_getter=lambda: self.config,
            pc_controller=self.pc_controller,
            hardware_controller=self.hardware_controller,
            schedule_manager=self.schedule_manager,
            can_speak_now_fn=self._can_speak_proactively_now,
            speak_proactive_fn=self._emit_jarvis_hud_and_voice,
        )
        self.proactive_monitor.start(poll_interval_sec=15.0)

        # Agente de Computer Use Pro + Cliente IA (con confirmación bloqueante SOLO POR VOZ)
        self.computer_agent = ComputerAgent(
            config=self.config,
            console_log_callback=lambda msg: logger.info(msg),
            confirmation_callback=self._confirm_risky_action_by_voice,
            open_app_callback=lambda app_name: self.open_app_by_name(app_name, allow_defer=False),
            payment_field_provider=self.payment_vault.get_secret_field_for_checkout,
            payment_summary_provider=self.payment_vault.get_masked_summary,
        )
        self.jarvis_ai = None
        self._init_ai_client()

        self.hud_win.after(25, self._drain_ui_queue)

    def ui_call(self, fn):
        self._ui_queue.put(fn)

    def _drain_ui_queue(self):
        try:
            if not self.hud_win.winfo_exists():
                return
            while True:
                try:
                    fn = self._ui_queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    fn()
                except Exception as ex:
                    logger.error(f"Error en callback UI: {ex}", exc_info=True)
            self.hud_win.after(25, self._drain_ui_queue)
        except Exception:
            pass

    def start(self, run_audio_loop: bool = True):
        if run_audio_loop:
            threading.Thread(target=self._live_talking_loop, daemon=True, name="hud_live_audio").start()
        logger.info("J.A.R.V.I.S. Live HUD en línea (Escucha continua activa).")
        self.hud_win.mainloop()

    def shutdown(self):
        self.live_talking_active = False
        self._protocol_abort_requested = True
        try:
            self.action_guard.clear()
        except Exception:
            pass
        self.stop_current_speech()
        try:
            self.proactive_monitor.stop()
        except Exception:
            pass
        try:
            if self.computer_agent and self.computer_agent.is_running:
                self.computer_agent.abort()
        except Exception:
            pass
        try:
            self.pc_controller.stop_background_monitor()
        except Exception:
            pass
        try:
            self.schedule_manager.stop()
        except Exception:
            pass
        try:
            for extra_w in (self._reminders_win, self._cad_win, self._settings_win):
                if extra_w is not None and extra_w.winfo_exists():
                    extra_w.destroy()
        except Exception:
            pass
        try:
            if self.orb_win and self.orb_win.winfo_exists():
                self.orb_win.destroy()
        except Exception:
            pass
        try:
            if self.hud_win and self.hud_win.winfo_exists():
                self.hud_win.destroy()
        except Exception:
            pass

    def abort_active_operations(self):
        if self._protocol_running:
            self._protocol_abort_requested = True
        if self.computer_agent and self.computer_agent.is_running:
            self.computer_agent.abort()

    # ---------------- Construcción de Prompt & Herramientas de J.A.R.V.I.S. ----------------

    def _get_address_title(self) -> str:
        user_name = str(self.config.get("user_name", "") or "").strip()
        user_title = str(self.config.get("user_title", "Señor") or "Señor").strip()
        return user_name if (user_title.lower() in ("mi nombre", "nombre") and user_name) else user_title

    def _can_speak_proactively_now(self) -> bool:
        if not self.live_talking_active:
            return False
        if self.live_turn_busy or self._protocol_running:
            return False
        if self.stream_speaker.is_playing or self.is_speaking_tts:
            return False
        if self.action_guard.has_pending() or self._pending_checkout_context is not None:
            return False
        if getattr(self.orb_win, "_target_voice_level", 0.0) > 0.02:
            return False
        return True

    def _confirm_risky_action_by_voice(self, risk_reason: str) -> bool:
        """Confirmación bloqueante 100% por voz (sin tarjetas ni diálogos emergentes)."""
        def _speak_prompt(msg: str):
            self.live_wake_active_until = time.time() + 30.0
            self._emit_jarvis_hud_and_voice(msg)
        return self.action_guard.request_blocking_voice_confirmation(risk_reason, _speak_prompt, timeout_sec=28.0)

    def _build_system_prompt(self) -> str:
        sys_prompt = self.config.get("system_prompt", "")
        user_name = str(self.config.get("user_name", "") or "").strip()
        user_title = str(self.config.get("user_title", "Señor") or "Señor").strip()
        about_me = str(self.config.get("about_me", "") or "").strip()
        personality = str(self.config.get("personality_style", "Clásico Stark (Sofisticado y leal)") or "")
        address_as = user_name if (user_title.lower() in ("mi nombre", "nombre") and user_name) else user_title

        memories_txt = self.memory_store.format_for_prompt() or "(Sin recuerdos guardados aún)"
        protocols_txt = self.protocol_manager.format_for_prompt()
        pay_summary = self.payment_vault.get_masked_summary()
        pay_line = (
            f"{pay_summary['brand']} terminada en •••• {pay_summary['last4']} ({pay_summary['cardholder_name']})"
            if pay_summary.get("has_card")
            else "Sin tarjeta guardada en Configuración"
        )

        apps_lines = []
        for a in self.config.get("apps", []):
            atype = a.get("type", "Programa externo")
            extra = ""
            if atype == "App con API":
                extra = " [API Key configurada]" if a.get("api_key") else " [API pendiente de token]"
            if a.get("instructions"):
                extra += f" — {a.get('instructions')}"
            apps_lines.append(f"- {a.get('name', '')} ({atype}){extra}")
        apps_block = "\n".join(apps_lines)

        return (
            f"{sys_prompt}\n\n"
            f"MODO LIVE TALKING HUD DE TALLER STARK:\n"
            f"- Dirígete al usuario como '{address_as}'. Estilo: {personality}.\n"
            f"- Tus respuestas se muestran en un monitor HUD compacto y se hablan en voz alta: sé conciso, ágil y natural (1 a 3 oraciones claras).\n"
            f"- Perfil permanente: {about_me}\n"
            f"- Memoria permanente:\n{memories_txt}\n\n"
            f"APLICACIONES AUTORIZADAS:\n{apps_block}\n\n"
            f"PROTOCOLOS STARK:\n{protocols_txt}\n\n"
            "CONTROL NATIVO DE LA PC (`control_pc_system`):\n"
            "- Para subir/bajar/fijar volumen, cambiar brillo de pantalla, pausar/pasar música, bloquear PC o consultar Temperatura °C, RAM %, CPU % y Batería, invoca siempre `control_pc_system` directamente.\n\n"
            "MANEJO DE ERRORES Y CONFIRMACIONES POR VOZ (REGLA ESTRICTA):\n"
            "- Si una herramienta devuelve 'Error: ...' (ej. un dispositivo como la impresora 3D, el traje o domótica no está conectado, o la pantalla/audio falló), infórmalo con honestidad y claridad en 1 oración corta sin fingir que se completó.\n"
            "- Si una herramienta devuelve 'CONFIRMACIÓN POR VOZ REQUERIDA ANTES DE EJECUTAR', pronuncia únicamente esa advertencia/pregunta breve por voz y espera la respuesta.\n"
            "- Si ya diste un warning previo y el usuario confirma ('hazlo de todos modos', 'sí', 'adelante'), CONFIRMA ÚNICAMENTE que ya se hizo; está ESTRICTAMENTE PROHIBIDO repetir advertencias o consejos después de terminar la acción.\n\n"
            f"COMPRAS Y STARK PAY ({pay_line}):\n"
            "- Si el usuario pide una compra genérica sin variedad (ej. 'compra una pizza'), NO invoques `control_computer` todavía: pregúntale qué tipo desea.\n"
            "- Si el usuario ya fue específico (ej. 'pide una pizza de peperoni'), invoca DE INMEDIATO `control_computer(target_app='Chrome', ...)` sin preguntas previas."
        )

    def _init_ai_client(self):
        provider = self.config.get("ai_provider", "DeepSeek")
        prompt = self._build_system_prompt()
        cb = dict(
            system_instruction=prompt,
            open_app_callback=self.open_app_by_name,
            generate_image_callback=self._generate_image,
            control_computer_callback=self.trigger_computer_control,
            save_memory_callback=lambda k, v, cat="preferencia": (
                self.memory_store.upsert(k, v, cat) and f"Recuerdo guardado: {k}={v}"
            ),
            delete_memory_callback=lambda k: (
                "Eliminado" if self.memory_store.delete(k) else "No encontrado"
            ),
            create_schedule_callback=self._handle_create_schedule,
            manage_schedules_callback=self._handle_manage_schedules,
            open_cad_model_callback=self._handle_open_cad_model,
            control_hardware_callback=self._handle_control_hardware,
            control_smart_home_callback=self._handle_control_smart_home,
            activate_protocol_callback=self._handle_activate_protocol,
            manage_protocols_callback=self._handle_manage_protocols,
            control_pc_system_callback=self._handle_control_pc_system,
        )

        if provider == "DeepSeek":
            key = self.config.get("deepseek_api_key")
            model = self.config.get("deepseek_model", "deepseek-v4-pro")
            if key:
                self.jarvis_ai = JarvisDeepSeekAI(api_key=key, model_name=model, **cb)
            else:
                self.jarvis_ai = None
        else:
            key = self.config.get("gemini_api_key")
            model = self.config.get("gemini_model", "gemini-3.5-flash")
            if key:
                from gemini_client import JarvisAI
                self.jarvis_ai = JarvisAI(api_key=key, model_name=model, **cb)
            else:
                self.jarvis_ai = None

        # Restaurar turnos de la sesión activa si se recargó la configuración en caliente
        if self.jarvis_ai and hasattr(self.jarvis_ai, "load_conversation_turns"):
            snap = self.chat_history_store.get_context_snapshot()
            if snap.get("turns") or snap.get("rolling_summary"):
                self.jarvis_ai.load_conversation_turns(snap.get("turns", []), rolling_summary=snap.get("rolling_summary", ""))

    def reload_ai_configuration(self):
        self._init_ai_client()

    def open_settings_window(self, section: str = "personalizacion"):
        def _show():
            from stark_settings_window import StarkSettingsWindow
            if self._settings_win is not None and self._settings_win.winfo_exists():
                self._settings_win.deiconify()
                self._settings_win.lift()
                self._settings_win.focus_force()
                self._settings_win.show_section(section)
                return
            self._settings_win = StarkSettingsWindow(self.hud_win, controller=self, initial_section=section)
        self.ui_call(_show)
        return "Éxito: Ventana de Configuración abierta."

    def open_cad_studio_window(self):
        def _show_cad():
            from cad_studio_window import ImageToCADWindow
            if self._cad_win is not None and self._cad_win.winfo_exists():
                self._cad_win.deiconify()
                self._cad_win.lift()
                self._cad_win.focus_force()
                return
            self._cad_win = ImageToCADWindow(self.hud_win, controller=self)
        self.ui_call(_show_cad)
        return "Éxito: Ventana nativa 'Image to CAD' abierta."

    def open_reminders_window(self):
        def _show_rem():
            from reminders_window import RemindersWindow
            if self._reminders_win is not None and self._reminders_win.winfo_exists():
                self._reminders_win.deiconify()
                self._reminders_win.lift()
                self._reminders_win.focus_force()
                self._reminders_win.refresh_list()
                return
            self._reminders_win = RemindersWindow(self.hud_win, controller=self)
        self.ui_call(_show_rem)
        return "Éxito: Ventana nativa 'Reminders' abierta."

    def is_app_allowed(self, app_name: str):
        q = str(app_name or "").lower().strip()
        if q in (
            "configuracion",
            "configuración",
            "ajustes",
            "settings",
            "personalizacion",
            "personalización",
            "metodo de pago",
            "método de pago",
            "dispositivos",
            "protocolos",
        ):
            return True, {"name": "Configuración", "id": "stark-settings", "type": "App nativo", "path": "[Integrada Nativamente]"}
        if q in ("recordatorios", "recordatorio", "alarmas"):
            for a in self.config.get("apps", []):
                if str(a.get("id") or "").lower() == "reminders":
                    return True, a
        for a in self.config.get("apps", []):
            an = str(a.get("name") or "").lower().strip()
            aid = str(a.get("id") or "").lower().strip()
            if q == an or q == aid or (an and (q in an or an in q)):
                return True, a
        return False, None

    def open_app_by_name(self, app_name: str, allow_defer: bool = True) -> str:
        allowed, target_app = self.is_app_allowed(app_name)
        if not allowed or not target_app:
            return f"Acceso denegado: '{app_name}' no está registrado en la pestaña Apps de Configuración."

        if allow_defer and self._defer_actions_mode:
            self._deferred_action_queue.append(lambda: self.open_app_by_name(app_name, allow_defer=False))
            return f"Éxito: '{target_app.get('name', app_name)}' se abrirá al terminar de responder en voz."

        aid = str(target_app.get("id") or "").lower().strip()
        atype = str(target_app.get("type") or "").strip()
        q_low = str(app_name or "").lower().strip()
        if aid == "stark-settings":
            if "dispositivo" in q_low:
                sec = "dispositivos"
            elif "protocolo" in q_low:
                sec = "protocolos"
            elif q_low in ("apps", "aplicaciones"):
                sec = "apps"
            else:
                sec = "personalizacion"
            return self.open_settings_window(sec)
        if aid == "reminders" or q_low in ("reminders", "recordatorios", "recordatorio"):
            return self.open_reminders_window()
        if aid == "image-to-model-cad" or "cad" in q_low:
            return self.open_cad_studio_window()

        path = str(target_app.get("path") or "").strip()
        disp = target_app.get("name", app_name)

        if atype == "App con API":
            import webbrowser
            low_disp = disp.lower()
            if "spotify" in low_disp:
                webbrowser.open("https://open.spotify.com")
                return f"Éxito: Spotify abierto ({'API Key configurada' if target_app.get('api_key') else 'modo web'})."
            if "gmail" in low_disp:
                webbrowser.open("https://mail.google.com")
                return f"Éxito: Gmail abierto ({'API Key configurada' if target_app.get('api_key') else 'modo web'})."
            if path.startswith(("http://", "https://")):
                webbrowser.open(path)
                return f"Éxito: App con API '{disp}' abierta."
            return f"Éxito: Integración API '{disp}' activa en Configuración -> Apps."

        if path and path != "[Integrada Nativamente]":
            if not os.path.exists(path):
                return f"Error: No se pudo iniciar '{disp}' porque el archivo o dispositivo no se encuentra en la ruta configurada."
            try:
                abs_path = os.path.abspath(path)
                ext = os.path.splitext(abs_path)[1].lower()
                if ext == ".py":
                    subprocess.Popen(
                        [sys.executable, abs_path],
                        cwd=os.path.dirname(abs_path),
                        creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0,
                    )
                elif ext in (".bat", ".cmd"):
                    subprocess.Popen([abs_path], cwd=os.path.dirname(abs_path), shell=True)
                elif ext == ".ps1":
                    subprocess.Popen(["powershell", "-ExecutionPolicy", "Bypass", "-File", abs_path], cwd=os.path.dirname(abs_path))
                else:
                    os.startfile(abs_path)
                return f"Éxito: '{disp}' iniciado."
            except Exception as ex:
                return f"Error: No se pudo abrir '{disp}' ({type(ex).__name__})."
        return f"Error: '{disp}' no tiene una ruta configurada en Configuración -> Apps."

    def _handle_control_pc_system(self, act: str = "system_status", val=None) -> str:
        if not self._protocol_running:
            guard_prompt = self.action_guard.evaluate_pc_action(
                action=act,
                value=val,
                pc_controller=self.pc_controller,
                address_title=self._get_address_title(),
            )
            if guard_prompt:
                self.live_wake_active_until = time.time() + 30.0
                return guard_prompt
        return self.pc_controller.execute_pc_action(act, val)

    def _handle_control_hardware(self, target: str, action: str, value=None) -> str:
        if not self._protocol_running:
            guard_prompt = self.action_guard.evaluate_hardware_action(
                target=target,
                action=action,
                value=value,
                hardware_controller=self.hardware_controller,
                address_title=self._get_address_title(),
            )
            if guard_prompt:
                self.live_wake_active_until = time.time() + 30.0
                return guard_prompt
        try:
            res = self.hardware_controller.execute_command(target=target, action=action, value=value)
            return res.get("message", str(res)) if isinstance(res, dict) else str(res)
        except Exception as ex:
            return f"Error: No se pudo completar la acción en '{target}' ({type(ex).__name__})."

    def _handle_control_smart_home(self, action: str, device_query: str = "", value=None) -> str:
        try:
            res = self.hardware_controller.control_smart_home(action=action, device_query=device_query, value=value)
            return res.get("message", str(res)) if isinstance(res, dict) else str(res)
        except Exception as ex:
            return f"Error: No se pudo comunicar con Domótica ({type(ex).__name__})."

    def _handle_create_schedule(self, title, schedule_type="reminder", delay_minutes=0.0, time_hhmm="", repeat="once", ai_action_prompt=""):
        item = self.schedule_manager.add_schedule(
            title=title,
            schedule_type=schedule_type,
            delay_minutes=delay_minutes,
            time_hhmm=time_hhmm,
            repeat=repeat,
            ai_action_prompt=ai_action_prompt,
        )
        return f"Programación creada: {item.get('title')} ({item.get('target_display', '')})."

    def _handle_manage_schedules(self, action="list", target=""):
        if str(action).lower() in ("delete", "remove", "eliminar"):
            ok = self.schedule_manager.delete_schedule(target)
            return "Programación eliminada." if ok else "No se encontró esa programación."
        items = self.schedule_manager.list_all()
        if not items:
            return "No hay programaciones activas."
        return "\n".join(f"- {i.get('title')} ({i.get('target_display', '')})" for i in items)

    def _handle_open_cad_model(self, model_name: str) -> str:
        q = str(model_name or "").lower().strip()
        candidates = []
        for root_d, _, files in os.walk(self.models_dir):
            for fn in files:
                if fn.lower().endswith((".step", ".stp", ".stl")):
                    full = os.path.join(root_d, fn)
                    candidates.append((os.path.getmtime(full), fn, full))
        if not candidates:
            return "No hay modelos CAD guardados todavía."
        candidates.sort(reverse=True)
        chosen = candidates[0][2]
        if q and q not in ("ultimo", "último", "reciente"):
            for _, fn, full in candidates:
                if q in fn.lower():
                    chosen = full
                    break
        try:
            os.startfile(chosen)
            return f"Éxito: Abriendo modelo {os.path.basename(chosen)}."
        except Exception as ex:
            return f"Error: No se pudo abrir el modelo CAD ({type(ex).__name__})."

    def _generate_image(self, prompt: str) -> str:
        import urllib.parse
        import requests
        try:
            url = f"https://image.pollinations.ai/prompt/{urllib.parse.quote(prompt.strip())}?width=768&height=768&nologo=true"
            resp = requests.get(url, timeout=45)
            if resp.status_code == 200:
                out = os.path.join(self.images_dir, f"hud_img_{int(time.time())}.png")
                with open(out, "wb") as f:
                    f.write(resp.content)
                os.startfile(out)
                return f"Imagen generada y abierta: {out}"
            return f"Error: El servicio de imagen devolvió estado HTTP {resp.status_code}."
        except Exception:
            return "Error: No se pudo generar la imagen. Verifique su conexión a Internet."

    def _handle_manage_protocols(self, action="list", name="", instructions="") -> str:
        act = str(action or "list").lower().strip()
        if act in ("create", "upsert", "crear"):
            saved = self.protocol_manager.upsert_protocol(name=name, instructions=instructions)
            return f"Protocolo '{saved['name']}' guardado."
        if act in ("delete", "eliminar", "borrar"):
            ok = self.protocol_manager.delete_protocol(name)
            return f"Protocolo '{name}' eliminado." if ok else f"No se encontró '{name}'."
        return self.protocol_manager.format_for_prompt()

    def _handle_activate_protocol(self, protocol_name: str) -> str:
        proto = self.protocol_manager.find_protocol(protocol_name)
        if not proto:
            return f"No se encontró el protocolo '{protocol_name}'."
        if self._defer_actions_mode:
            self._deferred_action_queue.append(lambda p=proto: self._run_protocol_sequentially(p))
        else:
            self._run_protocol_sequentially(proto)
        return f"Éxito: Protocolo '{proto['name']}' iniciado en orden estricto. Confirma brevemente al usuario."

    @staticmethod
    def split_protocol_steps(instructions: str) -> List[str]:
        """Descomponedor determinista de pasos en español sin omitir cláusulas y respetando el orden."""
        raw = str(instructions or "").strip()
        if not raw:
            return []
        coarse = []
        for line in re.split(r"[\r\n;]+", raw):
            c = re.sub(r"^\s*(?:paso\s*\d+\s*[:.-]?|\d+\s*[.):-]|\-|\•|\*)\s*", "", line, flags=re.IGNORECASE).strip()
            if c:
                coarse.append(c)
        seq_re = re.compile(
            r"(?:,\s*|\s+)(?:y\s+)?(?:luego|despu[eé]s|posteriormente|a\s+continuaci[oó]n|seguidamente|por\s+[uú]ltimo|finalmente)\s+"
            r"|\.\s+(?=[A-ZÁÉÍÓÚÑa-záéíóúñ])",
            flags=re.IGNORECASE,
        )
        verbs = (
            r"(?:abre|abrir|ejecuta|ejecutar|enciende|encender|apaga|apagar|activa|activar|"
            r"desactiva|desactivar|cierra|cerrar|mueve|mover|sube|subir|baja|bajar|ajusta|ajustar|"
            r"pon|poner|reproduce|reproducir|busca|buscar|escribe|escribir|crea|crear|genera|generar|"
            r"espera|esperar|aguarda|programa|programar|inicia|iniciar|silencia|silenciar|bloquea|bloquear)\b"
        )
        clause_re = re.compile(rf",\s*(?:y\s+)?(?={verbs})|\s+y\s+(?:tambi[eé]n\s+)?(?={verbs})", flags=re.IGNORECASE)
        steps: List[str] = []
        for chunk in coarse:
            for sub in seq_re.split(chunk):
                sub = sub.strip(" .,")
                if sub:
                    steps.extend([p.strip(" .,") for p in clause_re.split(sub) if p.strip(" .,")])
        return steps if steps else [raw]

    def _run_protocol_sequentially(self, proto: dict):
        steps = self.split_protocol_steps(proto.get("instructions", ""))
        pname = proto.get("name", "Protocolo")
        if not steps:
            return

        def _worker():
            self._protocol_running = True
            self._protocol_abort_requested = False
            step_errors = []
            try:
                for idx, st in enumerate(steps, 1):
                    if self._protocol_abort_requested:
                        break
                    # Espera nativa directa si el paso dice "espera X segundos"
                    m_w = re.match(r"^\s*(?:espera|esperar|aguarda)\s+(\d+(?:\.\d+)?)\s*(segundos?|s|minutos?|m)\b", st, flags=re.IGNORECASE)
                    if m_w:
                        secs = float(m_w.group(1)) * (60.0 if m_w.group(2).lower().startswith("m") else 1.0)
                        end_t = time.time() + min(secs, 300.0)
                        while time.time() < end_t and not self._protocol_abort_requested:
                            time.sleep(0.15)
                        continue

                    # Cliente aislado por paso para garantizar 0 omisiones y ejecución estricta en orden 1..N
                    invoked = []
                    def _w(fn):
                        def _in(*a, **kw):
                            res = fn(*a, **kw)
                            invoked.append(res)
                            return res
                        return _in

                    step_cb = dict(
                        system_instruction=self._build_system_prompt() + "\nEjecuta ÚNICAMENTE este paso invocando su herramienta ahora mismo sin hacer preguntas.",
                        open_app_callback=_w(lambda n: self.open_app_by_name(n, allow_defer=False)),
                        generate_image_callback=_w(self._generate_image),
                        control_computer_callback=_w(self.trigger_computer_control),
                        save_memory_callback=_w(lambda k, v, cat="preferencia": self.memory_store.upsert(k, v, cat) and "OK"),
                        delete_memory_callback=_w(lambda k: self.memory_store.delete(k)),
                        create_schedule_callback=_w(self._handle_create_schedule),
                        manage_schedules_callback=_w(self._handle_manage_schedules),
                        open_cad_model_callback=_w(self._handle_open_cad_model),
                        control_hardware_callback=_w(self._handle_control_hardware),
                        control_smart_home_callback=_w(self._handle_control_smart_home),
                        activate_protocol_callback=None,
                        manage_protocols_callback=_w(self._handle_manage_protocols),
                        control_pc_system_callback=_w(lambda act="system_status", val=None: self.pc_controller.execute_pc_action(act, val)),
                    )
                    prov = self.config.get("ai_provider", "DeepSeek")
                    step_ai = None
                    if prov == "DeepSeek" and self.config.get("deepseek_api_key"):
                        step_ai = JarvisDeepSeekAI(api_key=self.config["deepseek_api_key"], model_name=self.config.get("deepseek_model", "deepseek-v4-pro"), **step_cb)
                    elif prov != "DeepSeek" and self.config.get("gemini_api_key"):
                        from gemini_client import JarvisAI
                        step_ai = JarvisAI(api_key=self.config["gemini_api_key"], model_name=self.config.get("gemini_model", "gemini-3.5-flash"), **step_cb)

                    if step_ai is not None:
                        prev_d = self._defer_actions_mode
                        self._defer_actions_mode = False
                        try:
                            step_ai.send_message(f"[PROTOCOLO '{pname}' — PASO {idx}/{len(steps)}]: Ejecuta sin omitir: \"{st}\"")
                            if not invoked:
                                step_ai.send_message(f"OBLIGATORIO: Invoca ahora mismo la herramienta exacta para ejecutar: \"{st}\"")
                        except Exception as ex:
                            step_errors.append(f"Paso {idx} ({st}): fallo de conexión ({type(ex).__name__})")
                        finally:
                            self._defer_actions_mode = prev_d

                    for r_item in invoked:
                        if str(r_item or "").strip().lower().startswith("error:"):
                            step_errors.append(f"Paso {idx}: {re.sub(r'^error:\s*', '', str(r_item), flags=re.IGNORECASE).strip()}")

                    while self.computer_agent and self.computer_agent.is_running and not self._protocol_abort_requested:
                        time.sleep(0.2)
                    time.sleep(0.45)

                if self._protocol_abort_requested:
                    done_msg = f"Protocolo {pname} detenido."
                elif step_errors:
                    done_msg = f"Protocolo {pname} finalizó con inconvenientes: {step_errors[0]}"
                else:
                    done_msg = f"Protocolo {pname} completado, {self._get_address_title()}."
                self._emit_jarvis_hud_and_voice(done_msg)
            finally:
                self._protocol_running = False

        threading.Thread(target=_worker, daemon=True, name=f"hud_proto_{pname}").start()

    def trigger_computer_control(self, task_description: str, target_app: str = "", checkout_authorized: bool = False) -> str:
        if self.computer_agent and self.computer_agent.is_running:
            return "Ya hay una tarea de control en ejecución, Señor."

        if not checkout_authorized and not self._current_turn_was_clarifying:
            mem_txt = (self.config.get("about_me", "") or "") + "\n" + self.memory_store.format_for_prompt()
            is_ambig, cat, suggested_q = PurchaseSpecificityAnalyzer.check_ambiguous_purchase(
                self._current_user_raw_message, memory_text=mem_txt
            )
            if is_ambig:
                if self.jarvis_ai:
                    self.jarvis_ai.awaiting_clarification = True
                return (
                    f"ALTO PREVENTIVO: El usuario pidió '{cat}' sin especificar variedad. "
                    f"NO muevas el ratón aún; pregúntale brevemente: {suggested_q}"
                )

        if not target_app:
            low_t = task_description.lower()
            for a in self.config.get("apps", []):
                nm = str(a.get("name") or "")
                if nm and nm.lower() in low_t:
                    target_app = nm
                    break
            if not target_app and any(w in low_t for w in ("pizza", "compra", "youtube", "google", "web", "busca")):
                target_app = "Chrome"

        if target_app:
            allowed, _ = self.is_app_allowed(target_app)
            if not allowed:
                return f"Acceso denegado: '{target_app}' no está autorizado en la Central de Aplicaciones."

        def _launch():
            if target_app:
                try:
                    self.open_app_by_name(target_app, allow_defer=False)
                    time.sleep(0.6)
                except Exception:
                    pass

            def on_finish(summary, cancelled):
                msg = (
                    "Operación detenida por parada de emergencia, Señor."
                    if cancelled
                    else f"Tarea completada, Señor. {summary}"
                )
                self._emit_jarvis_hud_and_voice(msg)

            def on_checkout_pause(payload):
                self._pending_checkout_context = payload
                pay_info = self.payment_vault.get_masked_summary()
                card_part = (
                    f"con su tarjeta {pay_info['brand']} terminada en {pay_info['last4']}"
                    if pay_info.get("has_card")
                    else "(guarde primero su tarjeta en Configuración)"
                )
                msg = (
                    f"Resumen del carrito en {payload.get('store_name', 'tienda')}: "
                    f"{payload.get('items_summary', '')}. Total: {payload.get('total_amount', '')}. "
                    f"¿Confirma la compra {card_part}? Diga CONFIRMAR o CANCELAR."
                )
                self.live_wake_active_until = time.time() + 25.0
                self._emit_jarvis_hud_and_voice(msg)

            self.computer_agent.is_running = True

            def _run():
                try:
                    self.computer_agent.run_task(
                        task_description=task_description,
                        target_app=target_app,
                        max_steps=20,
                        on_finish_callback=on_finish,
                        checkout_authorized=checkout_authorized,
                        on_checkout_pause_callback=on_checkout_pause,
                    )
                finally:
                    self.computer_agent.is_running = False

            threading.Thread(target=_run, daemon=True).start()

        if self._defer_actions_mode:
            self._deferred_action_queue.append(_launch)
            return "Tarea en cola tras tu respuesta verbal. Confirma en 1 oración breve."
        _launch()
        return "Control autónomo iniciado."

    def _on_pc_health_alert(self, alert_obj: dict):
        msg = str(alert_obj.get("message") or "").strip()
        if msg and self.live_talking_active:
            self.proactive_monitor.enqueue_proactive_message(msg)
            self.proactive_monitor.flush_outbox_if_quiet()

    def _on_schedule_triggered(self, item: dict):
        title = item.get("title", "Recordatorio")
        prompt = str(item.get("ai_action_prompt") or "").strip()
        if prompt and self.jarvis_ai:
            threading.Thread(target=lambda: self._process_jarvis_command(prompt), daemon=True).start()
        else:
            self._emit_jarvis_hud_and_voice(f"Recordatorio programado, Señor: {title}.")

    # ---------------- Síntesis Streaming (<0.5s) & Barge-In Instantáneo en HUD ----------------

    def interrupt_jarvis_speech(self):
        """Interrumpe al instante el stream del modelo y calla cualquier audio activo de J.A.R.V.I.S."""
        self._llm_abort_event.set()
        self.stream_speaker.interrupt_now()
        self.stop_current_speech()
        self.is_speaking_tts = False

    def _emit_jarvis_hud_and_voice(self, text: str):
        clean = str(text or "").strip()
        if not clean:
            return
        if self.chat_history_store:
            self.chat_history_store.append_turn("assistant", clean)
        if self.jarvis_ai and hasattr(self.jarvis_ai, "append_assistant_context"):
            self.jarvis_ai.append_assistant_context(clean)

        def _speak_and_show():
            self.ui_call(lambda: self.orb_win.set_user_voice_level(0.0))
            self.barge_in_detector.reset()
            session = self.stream_speaker.create_turn_stream(
                on_sentence_audio_start=lambda s, _i: self.ui_call(lambda st=s: self.hud_win.append_jarvis_response(st))
            )
            buf = StreamingSentenceBuffer()
            for s_part in buf.feed(clean) + buf.flush():
                session.enqueue_sentence(s_part)
            session.finish_sentences()
            session.wait()

        threading.Thread(target=_speak_and_show, daemon=True).start()

    def stop_current_speech(self):
        self.stream_speaker.interrupt_now()
        try:
            if os.name == "nt":
                winmm = ctypes.windll.winmm
                winmm.mciSendStringW("stop jarvis_hud_tts", None, 0, None)
                winmm.mciSendStringW("close jarvis_hud_tts", None, 0, None)
        except Exception:
            pass

    def speak_text_sync(self, text: str):
        clean = str(text or "").strip()
        if not clean or not self.live_talking_active:
            return
        self.barge_in_detector.reset()
        session = self.stream_speaker.create_turn_stream()
        buf = StreamingSentenceBuffer()
        for s_part in buf.feed(clean) + buf.flush():
            session.enqueue_sentence(s_part)
        session.finish_sentences()
        session.wait()

    # ---------------- Detección de Palabra Clave & Respuesta de IA ----------------

    @staticmethod
    def _extract_wake_word(text: str) -> Tuple[bool, str, str]:
        if not text:
            return False, "", ""
        raw = str(text).strip()
        norm = "".join(ch for ch in unicodedata.normalize("NFD", raw) if unicodedata.category(ch) != "Mn").lower()
        wake_re = re.compile(
            r"(?:(?P<greet>\b(?:oye|hola|hey|ey|ok|okey|disculpa)\b[\s,.:;¡!]*))?"
            r"(?P<wake>\b(?:j\.?a\.?r\.?v\.?i\.?s\.?|jarvis|jarbis|yarvis|yarbis|harvis|llarvis|jarvi)\b)"
            r"[\s,.:;¡!¿?-]*",
            re.IGNORECASE,
        )
        m = wake_re.search(norm)
        if not m:
            return False, "", ""
        start_idx = m.start("greet") if m.group("greet") else m.start("wake")
        from_wake = raw[start_idx:].strip()
        after_wake = raw[m.end():].strip(" ,.:;¡!¿?-")
        return True, from_wake, after_wake

    def _is_wake_bypass_active(self) -> bool:
        if not self.config.get("wake_word_required", True):
            return True
        if self.action_guard.has_pending():
            return True
        if self._pending_checkout_context is not None:
            return True
        if time.time() < self.live_wake_active_until:
            return True
        if self.jarvis_ai and getattr(self.jarvis_ai, "awaiting_clarification", False):
            return True
        return False

    def _try_handle_voice_checkout_reply(self, spoken_text: str) -> bool:
        ctx = self._pending_checkout_context
        if not ctx:
            return False
        low = re.sub(r"[¡!¿?.,;]+", "", spoken_text.lower()).strip()
        if re.search(r"\b(?:confirmo|confirmar|confirmado|procede|adelante|paga|pagar|autorizo|s[ií]\s+confirmo)\b", low):
            if not self.payment_vault.has_saved_card():
                self._emit_jarvis_hud_and_voice(
                    "Señor, aún no hay una tarjeta guardada en Configuración. Regístrela primero para completar el pago."
                )
                return True
            self._pending_checkout_context = None
            pay_info = self.payment_vault.get_masked_summary()
            store = ctx.get("store_name", "la tienda")
            items = ctx.get("items_summary", "el pedido")
            self._emit_jarvis_hud_and_voice(
                f"Confirmado, Señor. Procesando el pago de {items} con su tarjeta {pay_info['brand']} terminada en {pay_info['last4']}."
            )
            phase2 = (
                f"FASE 2 DE COMPRA CONFIRMADA POR EL USUARIO: En '{store}', rellena la tarjeta guardada usando "
                f"'fill_saved_payment_field' (cardholder_name, card_number, expiry, cvv) y pulsa el botón final de pagar '{items}'."
            )
            self.trigger_computer_control(phase2, target_app=ctx.get("target_app") or "Chrome", checkout_authorized=True)
            return True

        if re.search(r"\b(?:cancela|cancelar|no\s+confirmar|abortar|olv[ií]dalo)\b", low):
            self._pending_checkout_context = None
            self._emit_jarvis_hud_and_voice("Compra cancelada, Señor. No se realizó ningún cargo.")
            return True
        return False

    def _process_jarvis_command(self, command_text: str):
        if self._try_handle_voice_checkout_reply(command_text):
            return

        # Resolución directa SOLO POR VOZ de warnings/confirmaciones previas (cero warnings repetidos después de ejecutar)
        handled_guard, guard_reply = self.action_guard.try_resolve_with_voice(command_text)
        if handled_guard:
            self.chat_history_store.append_turn("user", command_text)
            if guard_reply:
                self._emit_jarvis_hud_and_voice(guard_reply)
            return

        # Atajo directo instantáneo por voz para abrir la ventana de Configuración o cualquiera de sus 4 pestañas
        low_cmd = str(command_text or "").lower()
        if re.search(
            r"\b(?:abre|abrir|muestra|mostrar|ve\s+a)\b.*\b(?:configuraci[oó]n|ajustes|personalizaci[oó]n|m[eé]todo\s+de\s+pago|pesta[ñn]a\s+de\s+apps|dispositivos|panel\s+de\s+protocolos)\b",
            low_cmd,
        ):
            if "dispositivo" in low_cmd:
                sec = "dispositivos"
            elif "protocolo" in low_cmd:
                sec = "protocolos"
            elif "apps" in low_cmd:
                sec = "apps"
            else:
                sec = "personalizacion"
            self.open_settings_window(sec)
            self._emit_jarvis_hud_and_voice("Configuración abierta en pantalla, Señor.")
            return

        self.live_turn_busy = True
        self._llm_abort_event.clear()
        self.barge_in_detector.reset()
        speech_session = None

        try:
            if not self.jarvis_ai:
                self.ui_call(lambda: self.hud_win.append_jarvis_response(
                    "SEÑOR, CONFIGURE SU CLAVE DE API EN EL PANEL PRINCIPAL DE CONFIGURACIÓN."
                ))
                return

            self.ui_call(lambda: self.orb_win.set_user_voice_level(0.0))

            # Iniciar sesión de voz en streaming ANTES de pedir al LLM: la 1ra frase habla en <0.5s mientras genera el resto
            shown_any_sentence = [False]

            def _on_sentence_play_start(sent_str: str, _idx: int):
                shown_any_sentence[0] = True
                self.ui_call(lambda: self.orb_win.set_user_voice_level(0.0))
                self.ui_call(lambda st=sent_str: self.hud_win.append_jarvis_response(st))

            speech_session = self.stream_speaker.create_turn_stream(
                on_sentence_audio_start=_on_sentence_play_start,
            )

            pending_actions = []
            self._deferred_action_queue = []
            self._defer_actions_mode = True
            try:
                self._current_user_raw_message = command_text
                self._current_turn_was_clarifying = bool(getattr(self.jarvis_ai, "awaiting_clarification", False))
                mem_txt = (self.config.get("about_me", "") or "") + "\n" + self.memory_store.format_for_prompt()
                is_ambig, cat, suggested_q = PurchaseSpecificityAnalyzer.check_ambiguous_purchase(
                    command_text, memory_text=mem_txt
                )
                outbound = command_text
                if not self._current_turn_was_clarifying:
                    if is_ambig:
                        outbound = (
                            f"{command_text}\n\n[DIRECTIVA STARK: Orden genérica de '{cat}'. "
                            f"PROHIBIDO llamar control_computer aún; pregunta brevemente: {suggested_q}]"
                        )
                    elif PurchaseSpecificityAnalyzer.is_purchase_intent(command_text):
                        outbound = (
                            f"{command_text}\n\n[DIRECTIVA STARK: Orden específica. NO hagas preguntas previas; "
                            "invoca DE INMEDIATO control_computer(target_app='Chrome', ...) hasta el resumen del carrito.]"
                        )

                if hasattr(self.jarvis_ai, "send_message_stream"):
                    response = self.jarvis_ai.send_message_stream(
                        outbound,
                        on_sentence_callback=speech_session.enqueue_sentence,
                        abort_event=self._llm_abort_event,
                    )
                else:
                    response = self.jarvis_ai.send_message(outbound)
                    speech_session.enqueue_sentence(response)

                self.chat_history_store.append_turn("user", command_text)
                self.chat_history_store.append_turn("assistant", response or "[Interrumpido]")
            except Exception as ex:
                logger.error(f"Error consultando IA en Live HUD: {ex}")
                response = f"Señor, ocurrió una anomalía de enlace con el núcleo de inteligencia: {ex}"
                speech_session.enqueue_sentence(response)
            finally:
                self._current_user_raw_message = ""
                self._current_turn_was_clarifying = False
                self._defer_actions_mode = False
                pending_actions = list(self._deferred_action_queue)
                self._deferred_action_queue.clear()

            speech_session.finish_sentences()
            speech_session.wait()

            # Respaldo visual si el audio estuvo silenciado o vacío y no se interrumpió
            if not shown_any_sentence[0] and response and not speech_session.was_interrupted:
                self.ui_call(lambda r=response: self.hud_win.append_jarvis_response(r))

            if speech_session.was_interrupted or self._llm_abort_event.is_set():
                return

            if "?" in str(response) or getattr(self.jarvis_ai, "awaiting_clarification", False):
                self.live_wake_active_until = time.time() + 15.0

            for act_fn in pending_actions:
                try:
                    act_fn()
                except Exception as ex_a:
                    logger.error(f"Error ejecutando acción diferida HUD: {ex_a}")
        finally:
            self.live_turn_busy = False

    # ---------------- Bucle de Escucha Continua & Transcripción Universal ----------------

    def _live_talking_loop(self):
        """
        Escucha en vivo por micrófono:
        1. Alimenta la esfera (StarkVoiceSphereWindow) EXCLUSIVAMENTE cuando detecta tu voz humana.
        2. Transcribe y muestra en la ventana HUD TODO lo que digas (incluso si no mencionas 'Jarvis').
        3. Si mencionas 'Jarvis' (o hay ventana de atención activa / wake_word desactivado), J.A.R.V.I.S. responde debajo en azul.
        """
        try:
            import io
            import wave
            import sounddevice as sd
            import speech_recognition as sr
        except ImportError as ex:
            err = f"MÓDULO DE AUDIO FALTANTE: {ex}"
            self.ui_call(lambda: self.hud_win.append_jarvis_response(err))
            return

        try:
            dev = sd.query_devices(kind="input")
            fs = int(dev.get("default_samplerate", 44100))
        except Exception:
            fs = 44100

        block_samples = max(512, int(fs * 0.05))
        audio_q: "queue.Queue" = queue.Queue()

        def audio_cb(indata, frames, time_info, status):
            if self.live_talking_active:
                audio_q.put(indata.copy())

        def analyze_voice_chunk(chunk_int16, noise_floor):
            flat_f = chunk_int16.flatten().astype(np.float32)
            n_s = len(flat_f)
            if n_s < 128:
                return False, 0.0
            flat_f -= np.mean(flat_f)
            spec = np.abs(np.fft.rfft(flat_f)) + 1e-6
            freqs = np.fft.rfftfreq(n_s, 1.0 / fs)
            voice_mask = (freqs >= 200) & (freqs <= 3800)
            non_hum_mask = freqs >= 160
            if not np.any(voice_mask):
                return False, 0.0
            v_spec = spec[voice_mask]
            nh_spec = spec[non_hum_mask]
            v_rms = float(np.sqrt(2.0 * np.sum((v_spec / n_s) ** 2)))
            v_ratio = float(np.sum(v_spec ** 2)) / (float(np.sum(nh_spec ** 2)) + 1e-9)
            flatness = float(np.exp(np.mean(np.log(v_spec))) / (np.mean(v_spec) + 1e-9))
            crest = float(np.percentile(v_spec, 95) / (np.mean(v_spec) + 1e-9))
            snr = v_rms / max(noise_floor, 4.5)
            has_tonality = (flatness < 0.52) or (crest > 2.75)
            min_voice_rms = max(7.5, noise_floor * 1.65)
            is_voice = (v_rms > min_voice_rms) and (v_ratio > 0.22) and (
                (snr > 1.75 and has_tonality) or (snr > 3.50 and flatness < 0.64)
            )
            return is_voice, v_rms

        def enhance_speech_audio(raw_int16, sample_rate):
            x = raw_int16.astype(np.float32)
            if len(x) < 512:
                return raw_int16, sample_rate
            try:
                x -= np.mean(x)
                target_fs = 16000
                n_in = len(x)
                spec = np.fft.rfft(x)
                freqs = np.fft.rfftfreq(n_in, 1.0 / sample_rate)
                hp = np.clip((freqs - 70.0) / 70.0, 0.0, 1.0) ** 2
                lp = np.clip((7600.0 - freqs) / 600.0, 0.0, 1.0) ** 2
                spec *= (hp * lp)
                if sample_rate != target_fs:
                    n_out = max(512, int(round(n_in * target_fs / sample_rate)))
                    n_bins_out = n_out // 2 + 1
                    spec_out = np.zeros(n_bins_out, dtype=np.complex64)
                    copy_bins = min(len(spec), n_bins_out)
                    spec_out[:copy_bins] = spec[:copy_bins] * (n_out / n_in)
                    y = np.fft.irfft(spec_out, n=n_out)
                else:
                    y = np.fft.irfft(spec, n=n_in)
                    target_fs = sample_rate
                peak = float(np.max(np.abs(y)))
                if peak > 10.0:
                    y = y * min(16.0, 24000.0 / peak)
                return np.clip(y, -32767, 32767).astype(np.int16), target_fs
            except Exception:
                return raw_int16, sample_rate

        recognizer = sr.Recognizer()
        recognizer.energy_threshold = 150
        recognizer.dynamic_energy_threshold = False

        def frames_to_audio_data(frames_list):
            full_audio = np.concatenate(frames_list, axis=0).flatten()
            clean_audio, clean_fs = enhance_speech_audio(full_audio, fs)
            wav_buf = io.BytesIO()
            with wave.open(wav_buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(clean_fs)
                wf.writeframes(clean_audio.tobytes())
            wav_buf.seek(0)
            with sr.AudioFile(wav_buf) as src:
                return recognizer.record(src)

        def recognize_stt(audio_rec, primary_only=False):
            locales = ("es-MX",) if primary_only else ("es-MX", "es-ES")
            for loc in locales:
                try:
                    t = recognizer.recognize_google(audio_rec, language=loc)
                    if t and t.strip():
                        return t.strip()
                except sr.UnknownValueError:
                    continue
                except Exception:
                    break
            return ""

        # Calibración rápida de piso de ruido ambiente (0.35s)
        ambient_frames = []
        try:
            with sd.InputStream(samplerate=fs, blocksize=block_samples, channels=1, dtype="int16", callback=audio_cb):
                sd.sleep(350)
                while not audio_q.empty():
                    ambient_frames.append(audio_q.get())
        except Exception as ex:
            self.ui_call(lambda e=ex: self.hud_win.append_jarvis_response(f"ERROR DE MICRÓFONO: {e}"))
            return

        amb_vals = [analyze_voice_chunk(af, 15.0)[1] for af in ambient_frames]
        amb_vals = [v for v in amb_vals if v > 0]
        adaptive_noise_floor = max(4.5, float(np.median(amb_vals)) if amb_vals else 8.0)

        pre_roll = deque(maxlen=7)
        speech_frames = []
        speech_sample_count = 0
        is_speaking = False
        was_barge_in_capture = False
        voice_streak = 0
        last_speech_time = None
        speech_start_time = None
        last_interim_time = 0.0
        interim_in_progress = False
        current_live_text = ""
        silence_timeout = 1.45
        max_utterance_seconds = 26.0
        rms_window = deque(maxlen=60)

        try:
            with sd.InputStream(samplerate=fs, blocksize=block_samples, channels=1, dtype="int16", callback=audio_cb):
                while self.live_talking_active:
                    try:
                        block = audio_q.get(timeout=0.1)
                    except queue.Empty:
                        self.ui_call(lambda: self.orb_win.set_user_voice_level(0.0))
                        continue

                    is_voice, v_rms = analyze_voice_chunk(block, adaptive_noise_floor)
                    now = time.time()

                    # DETECCIÓN DE INTERRUPCIÓN POR VOZ (BARGE-IN) MIENTRAS J.A.R.V.I.S. ESTÁ HABLANDO:
                    if self.stream_speaker.is_playing or self.is_speaking_tts:
                        pre_roll.append(block)
                        tts_elapsed = now - (self.stream_speaker.playback_started_at or now)
                        if self.barge_in_detector.check_voice_barge_in(
                            is_voice_formant=is_voice,
                            v_rms=v_rms,
                            ambient_noise_floor=adaptive_noise_floor,
                            tts_elapsed_sec=tts_elapsed,
                        ):
                            logger.info("🛑 Barge-In por voz detectado: silenciando a J.A.R.V.I.S. al instante.")
                            self.interrupt_jarvis_speech()
                            # Arrancar captura inmediata de lo que dijo el usuario ("Jarvis, espera"...) sin perder sílabas
                            is_speaking = True
                            was_barge_in_capture = True
                            voice_streak = 3
                            speech_start_time = now
                            last_speech_time = now
                            current_live_text = ""
                            speech_frames = list(pre_roll)
                            speech_sample_count = sum(len(b) for b in speech_frames)
                            pre_roll.clear()
                            norm_lvl = min(1.0, max(0.22, (v_rms - adaptive_noise_floor) / max(45.0, adaptive_noise_floor * 5.0)))
                            self.ui_call(lambda lv=norm_lvl: self.orb_win.set_user_voice_level(lv))
                        else:
                            # Mientras solo suene J.A.R.V.I.S., la esfera permanece en reposo (0.0)
                            self.ui_call(lambda: self.orb_win.set_user_voice_level(0.0))
                        continue

                    rms_window.append(v_rms)

                    if is_voice:
                        voice_streak += 1
                        self.proactive_monitor.notify_user_voice_activity()
                        # Escalar amplitud de voz del usuario [0.12 .. 1.0] para hacer palpitar la esfera en tiempo real
                        norm_lvl = min(1.0, max(0.14, (v_rms - adaptive_noise_floor) / max(45.0, adaptive_noise_floor * 5.5)))
                        self.ui_call(lambda lv=norm_lvl: self.orb_win.set_user_voice_level(lv))

                        if not is_speaking:
                            if voice_streak >= 2:
                                is_speaking = True
                                speech_start_time = now
                                last_speech_time = now
                                current_live_text = ""
                                speech_frames = list(pre_roll) + [block]
                                speech_sample_count = sum(len(b) for b in speech_frames)
                                pre_roll.clear()
                            else:
                                pre_roll.append(block)
                        else:
                            last_speech_time = now
                            speech_frames.append(block)
                            speech_sample_count += len(block)

                        # Transcripción parcial en vivo cada ~0.85s (SE MUESTRA SIEMPRE, hable o no con Jarvis)
                        if (
                            is_speaking
                            and speech_sample_count >= int(fs * 0.50)
                            and (now - last_interim_time > 0.85)
                            and not interim_in_progress
                        ):
                            last_interim_time = now
                            interim_in_progress = True
                            snap = list(speech_frames)

                            def _do_interim(frames_snap):
                                nonlocal current_live_text, interim_in_progress
                                try:
                                    rec = frames_to_audio_data(frames_snap)
                                    txt = recognize_stt(rec, primary_only=True)
                                    if txt and self.live_talking_active:
                                        current_live_text = txt
                                        self.ui_call(lambda t=txt: self.hud_win.update_live_user_utterance(t))
                                except Exception:
                                    pass
                                finally:
                                    interim_in_progress = False

                            threading.Thread(target=_do_interim, args=(snap,), daemon=True).start()

                    else:
                        voice_streak = 0
                        # Usuario en silencio -> esfera vuelve de inmediato a reposo inmóvil
                        self.ui_call(lambda: self.orb_win.set_user_voice_level(0.0))

                        if v_rms > 0:
                            adaptive_noise_floor = 0.92 * adaptive_noise_floor + 0.08 * v_rms
                            if len(rms_window) >= 30:
                                adaptive_noise_floor = max(adaptive_noise_floor, float(np.percentile(rms_window, 20)) * 0.95)
                            adaptive_noise_floor = min(max(adaptive_noise_floor, 4.5), 600.0)

                        if is_speaking:
                            speech_frames.append(block)
                            speech_sample_count += len(block)
                            silence_dur = now - (last_speech_time or now)
                            utt_age = now - (speech_start_time or now)

                            if silence_dur >= silence_timeout or utt_age >= max_utterance_seconds:
                                is_speaking = False
                                last_speech_time = None
                                speech_start_time = None
                                final_frames = list(speech_frames)
                                speech_frames.clear()
                                speech_sample_count = 0

                                trim_blocks = max(0, int((silence_timeout - 0.35) / 0.05))
                                if len(final_frames) > trim_blocks + 6:
                                    final_frames = final_frames[:-trim_blocks]

                                final_text = current_live_text
                                try:
                                    rec_final = frames_to_audio_data(final_frames)
                                    parsed = recognize_stt(rec_final, primary_only=False)
                                    if parsed:
                                        final_text = parsed
                                except Exception:
                                    pass
                                current_live_text = ""

                                if final_text:
                                    barge_flag = was_barge_in_capture
                                    was_barge_in_capture = False
                                    # 1. Mostrar SIEMPRE en la ventana HUD todo lo que dijo el usuario (en negro + mayúsculas)
                                    self.ui_call(lambda t=final_text: self.hud_win.finalize_user_utterance(t))

                                    # 2. Si fue una interrupción Barge-In (ej. "Jarvis, espera"):
                                    if barge_flag:
                                        b_mode, b_cmd = BargeInDetector.classify_barge_in_phrase(final_text)
                                        if b_mode == "stop_only":
                                            # Ya se calló al instante; abrir ventana de escucha atenta de 20s sin volver a hablar encima
                                            self.live_wake_active_until = time.time() + 20.0
                                            continue
                                        elif b_cmd:
                                            self.live_wake_active_until = 0.0
                                            threading.Thread(
                                                target=self._process_jarvis_command,
                                                args=(b_cmd,),
                                                daemon=True,
                                            ).start()
                                            continue

                                    # 3. Flujo normal: verificar si iba dirigido a J.A.R.V.I.S. (o ventana de atención activa)
                                    has_wake, cleaned_cmd, after_wake = self._extract_wake_word(final_text)
                                    if has_wake:
                                        if after_wake:
                                            self.live_wake_active_until = 0.0
                                            threading.Thread(
                                                target=self._process_jarvis_command,
                                                args=(cleaned_cmd,),
                                                daemon=True,
                                            ).start()
                                        else:
                                            # Dijo solo "Jarvis" / "Oye Jarvis" -> responde breve y abre ventana de 15s
                                            self.live_wake_active_until = time.time() + 15.0
                                            self._emit_jarvis_hud_and_voice("¿Sí, Señor? Le escucho.")
                                    elif self._is_wake_bypass_active() and not self.live_turn_busy:
                                        self.live_wake_active_until = 0.0
                                        threading.Thread(
                                            target=self._process_jarvis_command,
                                            args=(final_text,),
                                            daemon=True,
                                        ).start()
                                else:
                                    was_barge_in_capture = False
                                    self.ui_call(self.hud_win.cancel_live_user_utterance)
                        else:
                            pre_roll.append(block)

        except Exception as ex:
            logger.error(f"Excepción en bucle Live HUD: {ex}")
            if self.live_talking_active:
                self.ui_call(lambda e=ex: self.hud_win.append_jarvis_response(f"ANOMALÍA DE AUDIO: {e}"))


def main():
    parser = argparse.ArgumentParser(description="J.A.R.V.I.S. Live Talking HUD (Estilo Iron Man)")
    parser.add_argument(
        "--opacity",
        type=float,
        default=0.62,
        help="Opacidad de la ventana de texto entre 0.50 y 0.70 (por defecto: 0.62)",
    )
    parser.add_argument(
        "--no-wake-word",
        action="store_true",
        help="Responder a cada oración sin requerir decir 'Jarvis'",
    )
    args = parser.parse_args()

    controller = JarvisLiveHUDController(
        opacity=args.opacity,
        force_no_wake_word=args.no_wake_word,
    )
    controller.start(run_audio_loop=True)


if __name__ == "__main__":
    main()
