"""
Ventana de Configuración Central de J.A.R.V.I.S. (`stark_settings_window.py`)
=============================================================================
Contiene exclusivamente las 4 pestañas solicitadas:
  1. Personalización: Personalización de J.A.R.V.I.S., Cosas sobre mí, Método de Pago y API activa de J.A.R.V.I.S.
  2. Apps: Apps nativas (Reminders, Image to CAD), Apps con API (Spotify, Gmail, etc.), Scripts y Programas.
  3. Dispositivos: Scripts Python para controlar Esta PC, Impresora 3D, Domótica e Iron Man.
  4. Protocolos: Creación y activación secuencial en un solo cuadro de texto en lenguaje natural.
"""

import os
import re
import sys
import subprocess
from tkinter import filedialog, messagebox
import customtkinter as ctk

from config_manager import save_config, ALLOWED_NATIVE_IDS

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.join(PROJECT_ROOT, "scripts")

SECTION_ALIASES = {
    "personalizacion": "personalizacion",
    "personalización": "personalizacion",
    "apis": "personalizacion",
    "pay": "personalizacion",
    "pago": "personalizacion",
    "apps": "apps",
    "dispositivos": "dispositivos",
    "devices": "dispositivos",
    "hardware": "dispositivos",
    "protocolos": "protocolos",
    "protocols": "protocolos",
}


class StarkSettingsWindow(ctk.CTkToplevel):
    def __init__(self, master, controller, initial_section: str = "personalizacion"):
        super().__init__(master)
        self.controller = controller
        self.config_data = controller.config
        self.title("J.A.R.V.I.S. — Configuración")
        self.geometry("860x680")
        self.minsize(720, 540)
        self.configure(fg_color="#070d19")

        self.lift()
        self.focus_force()
        try:
            self.attributes("-topmost", True)
            self.after(300, lambda: self.winfo_exists() and self.attributes("-topmost", False))
        except Exception:
            pass

        self._editing_app_idx = None
        self._editing_proto_id = None
        self._pay_visible = False
        norm_init = SECTION_ALIASES.get(str(initial_section or "").lower().strip(), "personalizacion")
        self._active_section = norm_init

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Barra superior con las 4 pestañas exactas
        nav_bar = ctk.CTkFrame(self, fg_color="#0b1528", border_width=1, border_color="#1a2c47", corner_radius=0)
        nav_bar.grid(row=0, column=0, sticky="ew")

        ctk.CTkLabel(
            nav_bar,
            text="⚙ CONFIGURACIÓN",
            font=("Segoe UI", 14, "bold"),
            text_color="#00e5ff",
        ).pack(side="left", padx=(18, 16), pady=12)

        self._sec_btns = {}
        tabs = [
            ("personalizacion", "1. Personalización"),
            ("apps", "2. Apps"),
            ("dispositivos", "3. Dispositivos"),
            ("protocolos", "4. Protocolos"),
        ]
        for key, label in tabs:
            btn = ctk.CTkButton(
                nav_bar,
                text=label,
                font=("Segoe UI", 12, "bold"),
                height=32,
                corner_radius=8,
                fg_color="#132238",
                hover_color="#1d3557",
                text_color="#a5b1c2",
                command=lambda k=key: self.show_section(k),
            )
            btn.pack(side="left", padx=4, pady=10)
            self._sec_btns[key] = btn

        # Contenedor principal
        self.body_container = ctk.CTkFrame(self, fg_color="transparent")
        self.body_container.grid(row=1, column=0, sticky="nsew", padx=14, pady=12)
        self.body_container.grid_columnconfigure(0, weight=1)
        self.body_container.grid_rowconfigure(0, weight=1)

        self._frames = {
            "personalizacion": self._build_personalizacion_tab(),
            "apps": self._build_apps_tab(),
            "dispositivos": self._build_dispositivos_tab(),
            "protocolos": self._build_protocolos_tab(),
        }
        self._load_all_values()
        self.show_section(norm_init)

    def show_section(self, key: str):
        norm_key = SECTION_ALIASES.get(str(key or "").lower().strip(), "personalizacion")
        if norm_key not in self._frames:
            norm_key = "personalizacion"
        self._active_section = norm_key
        for k, f in self._frames.items():
            f.grid_forget()
            btn = self._sec_btns[k]
            if k == norm_key:
                btn.configure(fg_color="#00a8ff", text_color="#040914")
            else:
                btn.configure(fg_color="#132238", text_color="#a5b1c2")
        self._frames[norm_key].grid(row=0, column=0, sticky="nsew")
        if norm_key == "apps":
            self._refresh_apps_list()
        elif norm_key == "protocolos":
            self._refresh_protocols_list()
        elif norm_key == "personalizacion":
            self._refresh_payment_fields()

    # ==========================================================================
    # PESTAÑA 1: PERSONALIZACIÓN (Personalización de Jarvis, Cosas sobre mí,
    #            Método de Pago y la API que va a usar Jarvis)
    # ==========================================================================
    def _build_personalizacion_tab(self):
        scroll = ctk.CTkScrollableFrame(self.body_container, fg_color="#091120", border_width=1, border_color="#1a2c47")
        scroll.grid_columnconfigure(0, weight=1)

        # 1A. Personalización de J.A.R.V.I.S.
        ctk.CTkLabel(
            scroll,
            text="🤖 PERSONALIZACIÓN DE J.A.R.V.I.S.",
            font=("Segoe UI", 13, "bold"),
            text_color="#00e5ff",
        ).pack(anchor="w", padx=16, pady=(12, 6))
        box_pers = ctk.CTkFrame(scroll, fg_color="#0e192d", border_width=1, border_color="#1e3250", corner_radius=8)
        box_pers.pack(fill="x", padx=16, pady=(0, 12))

        rp1 = ctk.CTkFrame(box_pers, fg_color="transparent")
        rp1.pack(fill="x", padx=14, pady=(10, 6))
        ctk.CTkLabel(rp1, text="Personalidad:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.opt_personality = ctk.CTkOptionMenu(
            rp1,
            values=[
                "Clásico Stark (Sofisticado y leal)",
                "Conciso y táctico",
                "Sarcástico e ingenioso",
                "Formal ejecutivo",
            ],
            width=235,
        )
        self.opt_personality.pack(side="left", padx=(0, 16))
        ctk.CTkLabel(rp1, text="Trato hacia ti:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.opt_user_title = ctk.CTkOptionMenu(rp1, values=["Señor", "Jefe", "Creador", "Mi nombre"], width=120)
        self.opt_user_title.pack(side="left", padx=(0, 16))
        ctk.CTkLabel(rp1, text="Opacidad HUD:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.opt_opacity = ctk.CTkOptionMenu(
            rp1,
            values=["50%", "55%", "60%", "62%", "65%", "70%"],
            width=90,
            command=self._preview_opacity,
        )
        self.opt_opacity.pack(side="left")

        rp2 = ctk.CTkFrame(box_pers, fg_color="transparent")
        rp2.pack(fill="x", padx=14, pady=(4, 4))
        ctk.CTkLabel(rp2, text="Velocidad de voz:", font=("Segoe UI", 11), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.opt_tts_rate = ctk.CTkOptionMenu(rp2, values=["-10%", "+0%", "+15%", "+25%"], width=95)
        self.opt_tts_rate.pack(side="left", padx=(0, 20))
        self.sw_wake = ctk.CTkSwitch(
            rp2,
            text='Requerir palabra clave "Jarvis" para responder',
            font=("Segoe UI", 11),
            progress_color="#00e5ff",
        )
        self.sw_wake.pack(side="left")

        rp3 = ctk.CTkFrame(box_pers, fg_color="transparent")
        rp3.pack(fill="x", padx=14, pady=(2, 10))
        self.sw_proactive = ctk.CTkSwitch(
            rp3,
            text="Conciencia proactiva (resumen en la mañana, aviso fin impresión 3D y descanso)",
            font=("Segoe UI", 11),
            progress_color="#2ed573",
        )
        self.sw_proactive.pack(side="left", padx=(0, 14))
        ctk.CTkLabel(rp3, text="Descanso tras (min):", font=("Segoe UI", 11), text_color="#a5b1c2").pack(side="left", padx=(0, 4))
        self.ent_break_min = ctk.CTkEntry(rp3, width=58, placeholder_text="120")
        self.ent_break_min.pack(side="left")

        # 1B. Cosas sobre mí
        ctk.CTkLabel(
            scroll,
            text="👤 COSAS SOBRE MÍ",
            font=("Segoe UI", 13, "bold"),
            text_color="#00ffcc",
        ).pack(anchor="w", padx=16, pady=(2, 6))
        box_me = ctk.CTkFrame(scroll, fg_color="#0e192d", border_width=1, border_color="#1e3250", corner_radius=8)
        box_me.pack(fill="x", padx=16, pady=(0, 12))

        rm1 = ctk.CTkFrame(box_me, fg_color="transparent")
        rm1.pack(fill="x", padx=14, pady=(10, 4))
        ctk.CTkLabel(rm1, text="Mi nombre:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 8))
        self.ent_user_name = ctk.CTkEntry(rm1, width=200, placeholder_text="Ej. Mau")
        self.ent_user_name.pack(side="left")

        ctk.CTkLabel(
            box_me,
            text="Preferencias, gustos, rutinas y contexto personal que J.A.R.V.I.S. debe recordar siempre:",
            font=("Segoe UI", 11),
            text_color="#a5b1c2",
        ).pack(anchor="w", padx=14, pady=(4, 2))
        self.txt_about = ctk.CTkTextbox(box_me, height=68, fg_color="#070d19", border_width=1, border_color="#1a2c47", font=("Segoe UI", 11))
        self.txt_about.pack(fill="x", padx=14, pady=(0, 10))

        # 1C. La API que va a usar J.A.R.V.I.S.
        ctk.CTkLabel(
            scroll,
            text="🔑 API DE INTELIGENCIA ARTIFICIAL DE J.A.R.V.I.S.",
            font=("Segoe UI", 13, "bold"),
            text_color="#00a8ff",
        ).pack(anchor="w", padx=16, pady=(2, 6))
        box_ai = ctk.CTkFrame(scroll, fg_color="#0e192d", border_width=1, border_color="#1e3250", corner_radius=8)
        box_ai.pack(fill="x", padx=16, pady=(0, 10))

        r_prov = ctk.CTkFrame(box_ai, fg_color="transparent")
        r_prov.pack(fill="x", padx=14, pady=(10, 6))
        ctk.CTkLabel(r_prov, text="API activa:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 8))
        self.opt_provider = ctk.CTkOptionMenu(r_prov, values=["DeepSeek", "Gemini"], width=165)
        self.opt_provider.pack(side="left")

        r_ds = ctk.CTkFrame(box_ai, fg_color="transparent")
        r_ds.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(r_ds, text="DeepSeek API Key:", font=("Segoe UI", 11), text_color="#00d2d3", width=130, anchor="w").pack(side="left")
        self.ent_ds_key = ctk.CTkEntry(r_ds, placeholder_text="sk-...", show="*", width=340)
        self.ent_ds_key.pack(side="left", padx=(0, 10))
        self.opt_ds_model = ctk.CTkOptionMenu(r_ds, values=["deepseek-v4-pro", "deepseek-flash", "deepseek-chat", "deepseek-reasoner"], width=170)
        self.opt_ds_model.pack(side="left")

        r_gm = ctk.CTkFrame(box_ai, fg_color="transparent")
        r_gm.pack(fill="x", padx=14, pady=(4, 10))
        ctk.CTkLabel(r_gm, text="Gemini API Key:", font=("Segoe UI", 11), text_color="#00e5ff", width=130, anchor="w").pack(side="left")
        self.ent_gm_key = ctk.CTkEntry(r_gm, placeholder_text="AIzaSy...", show="*", width=340)
        self.ent_gm_key.pack(side="left", padx=(0, 10))
        self.opt_gm_model = ctk.CTkOptionMenu(
            r_gm,
            values=["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.1-pro", "gemini-1.5-flash", "gemini-1.5-pro"],
            width=170,
        )
        self.opt_gm_model.pack(side="left")

        ctk.CTkButton(
            scroll,
            text="💾 GUARDAR PERSONALIZACIÓN Y API",
            font=("Segoe UI", 12, "bold"),
            fg_color="#00a8ff",
            hover_color="#00c0ff",
            text_color="#040914",
            height=36,
            command=self._save_personalizacion_settings,
        ).pack(anchor="w", padx=16, pady=(0, 14))

        # 1D. Método de Pago (Stark Pay — DPAPI)
        ctk.CTkLabel(
            scroll,
            text="💳 MÉTODO DE PAGO (STARK PAY — CIFRADO DPAPI)",
            font=("Segoe UI", 13, "bold"),
            text_color="#ffb300",
        ).pack(anchor="w", padx=16, pady=(2, 4))
        self.lbl_pay_status = ctk.CTkLabel(scroll, text="⚪ Sin tarjeta guardada.", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2")
        self.lbl_pay_status.pack(anchor="w", padx=16, pady=(0, 6))

        box_pay = ctk.CTkFrame(scroll, fg_color="#0e192d", border_width=1, border_color="#1e3250", corner_radius=8)
        box_pay.pack(fill="x", padx=16, pady=(0, 10))

        p1 = ctk.CTkFrame(box_pay, fg_color="transparent")
        p1.pack(fill="x", padx=14, pady=(10, 4))
        ctk.CTkLabel(p1, text="Titular:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.ent_pay_holder = ctk.CTkEntry(p1, width=250, placeholder_text="NOMBRE EN LA TARJETA")
        self.ent_pay_holder.pack(side="left", padx=(0, 14))
        ctk.CTkLabel(p1, text="Teléfono:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.ent_pay_phone = ctk.CTkEntry(p1, width=160, placeholder_text="5512345678")
        self.ent_pay_phone.pack(side="left")

        p2 = ctk.CTkFrame(box_pay, fg_color="transparent")
        p2.pack(fill="x", padx=14, pady=4)
        ctk.CTkLabel(p2, text="Tarjeta:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.ent_pay_num = ctk.CTkEntry(p2, width=220, placeholder_text="16 dígitos", show="•")
        self.ent_pay_num.pack(side="left", padx=(0, 14))
        ctk.CTkLabel(p2, text="MM/AA:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.ent_pay_exp = ctk.CTkEntry(p2, width=80, placeholder_text="08/29")
        self.ent_pay_exp.pack(side="left", padx=(0, 14))
        ctk.CTkLabel(p2, text="CVV:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.ent_pay_cvv = ctk.CTkEntry(p2, width=70, placeholder_text="•••", show="•")
        self.ent_pay_cvv.pack(side="left")

        p3 = ctk.CTkFrame(box_pay, fg_color="transparent")
        p3.pack(fill="x", padx=14, pady=(4, 10))
        ctk.CTkLabel(p3, text="Dirección de entrega:", font=("Segoe UI", 11, "bold"), text_color="#a5b1c2").pack(side="left", padx=(0, 8))
        self.ent_pay_addr = ctk.CTkEntry(p3, placeholder_text="Calle, Número, Colonia, Ciudad, C.P.")
        self.ent_pay_addr.pack(side="left", fill="x", expand=True)

        p_btns = ctk.CTkFrame(box_pay, fg_color="transparent")
        p_btns.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkButton(p_btns, text="💾 Guardar Tarjeta", fg_color="#2ed573", hover_color="#26af5f", text_color="#040914", font=("Segoe UI", 11, "bold"), width=155, height=32, command=self._save_payment).pack(side="left", padx=(0, 8))
        self.btn_pay_vis = ctk.CTkButton(p_btns, text="👁 Mostrar datos", fg_color="#1c2541", hover_color="#00a8ff", font=("Segoe UI", 11, "bold"), width=135, height=32, command=self._toggle_pay_vis)
        self.btn_pay_vis.pack(side="left", padx=(0, 8))
        ctk.CTkButton(p_btns, text="🗑 Eliminar Tarjeta", fg_color="#e84118", hover_color="#c23616", font=("Segoe UI", 11, "bold"), width=140, height=32, command=self._delete_payment).pack(side="left")

        return scroll

    # ==========================================================================
    # PESTAÑA 2: APPS (Apps nativas: Reminders, Image to CAD + Apps con API:
    #            Spotify, Gmail, etc. + Scripts y Programas)
    # ==========================================================================
    def _build_apps_tab(self):
        frame = ctk.CTkFrame(self.body_container, fg_color="#091120", border_width=1, border_color="#1a2c47")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        hdr = ctk.CTkFrame(frame, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 4))
        ctk.CTkLabel(
            hdr,
            text="🧩 APPS NATIVAS, APPS CON API (SPOTIFY, GMAIL...) Y SCRIPTS",
            font=("Segoe UI", 13, "bold"),
            text_color="#00e5ff",
        ).pack(side="left")

        ctk.CTkButton(
            hdr,
            text="+ Gmail (API)",
            font=("Segoe UI", 11, "bold"),
            fg_color="#13294b",
            hover_color="#00a8ff",
            height=26,
            width=105,
            command=lambda: self._prefill_api_template("Gmail", "https://gmail.googleapis.com", "Leer, redactar o consultar correos de Gmail mediante API."),
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            hdr,
            text="+ Spotify (API)",
            font=("Segoe UI", 11, "bold"),
            fg_color="#13294b",
            hover_color="#1db954",
            height=26,
            width=115,
            command=lambda: self._prefill_api_template("Spotify", "https://api.spotify.com/v1", "Reproducir música, playlists y controlar Spotify vía API."),
        ).pack(side="right", padx=(6, 0))

        form = ctk.CTkFrame(frame, fg_color="#0e192d", border_width=1, border_color="#1e3250", corner_radius=8)
        form.grid(row=1, column=0, sticky="ew", padx=16, pady=6)

        rf1 = ctk.CTkFrame(form, fg_color="transparent")
        rf1.pack(fill="x", padx=12, pady=(8, 4))
        self.ent_app_name = ctk.CTkEntry(rf1, width=160, placeholder_text="Nombre (Spotify, Script...)")
        self.ent_app_name.pack(side="left", padx=(0, 6))
        self.opt_app_type = ctk.CTkOptionMenu(
            rf1,
            values=["App con API", "Script", "Programa externo"],
            width=150,
            command=self._on_app_type_changed,
        )
        self.opt_app_type.pack(side="left", padx=(0, 6))
        self.ent_app_path = ctk.CTkEntry(rf1, placeholder_text="Endpoint / URL de API o Ruta .py / .exe...")
        self.ent_app_path.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.btn_browse_app = ctk.CTkButton(rf1, text="📂", width=34, fg_color="#1c2541", command=self._browse_app_file)
        self.btn_browse_app.pack(side="left")

        rf2 = ctk.CTkFrame(form, fg_color="transparent")
        rf2.pack(fill="x", padx=12, pady=(2, 8))
        self.ent_app_api_key = ctk.CTkEntry(rf2, width=215, placeholder_text="API Key / Token (Spotify, Gmail...)", show="•")
        self.ent_app_api_key.pack(side="left", padx=(0, 6))
        self.ent_app_instr = ctk.CTkEntry(rf2, placeholder_text="Instrucciones opcionales para J.A.R.V.I.S...")
        self.ent_app_instr.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.btn_save_app = ctk.CTkButton(
            rf2,
            text="+ Guardar en Apps",
            fg_color="#2ed573",
            text_color="#040914",
            font=("Segoe UI", 11, "bold"),
            width=145,
            command=self._save_app_entry,
        )
        self.btn_save_app.pack(side="right")

        self.apps_list_scroll = ctk.CTkScrollableFrame(frame, fg_color="#070d19", border_width=1, border_color="#142238")
        self.apps_list_scroll.grid(row=2, column=0, sticky="nsew", padx=16, pady=(4, 12))
        return frame

    # ==========================================================================
    # PESTAÑA 3: DISPOSITIVOS (El Python para controlar esta PC, Impresora 3D,
    #            Domótica e Iron Man)
    # ==========================================================================
    def _build_dispositivos_tab(self):
        scroll = ctk.CTkScrollableFrame(self.body_container, fg_color="#091120", border_width=1, border_color="#1a2c47")
        scroll.grid_columnconfigure(0, weight=1)

        hdr = ctk.CTkFrame(scroll, fg_color="transparent")
        hdr.pack(fill="x", padx=16, pady=(10, 4))
        ctk.CTkLabel(
            hdr,
            text="🔌 DISPOSITIVOS — MÓDULOS PYTHON DE CONTROL FÍSICO",
            font=("Segoe UI", 13, "bold"),
            text_color="#00e5ff",
        ).pack(side="left")
        ctk.CTkButton(
            hdr,
            text="📂 Abrir carpeta scripts/",
            font=("Segoe UI", 11, "bold"),
            fg_color="#1c2541",
            hover_color="#00a8ff",
            height=28,
            command=lambda: os.path.exists(SCRIPTS_DIR) and os.startfile(SCRIPTS_DIR),
        ).pack(side="right")

        self.lbl_device_output = ctk.CTkLabel(
            scroll,
            text="Estado: Selecciona '▶ Probar' en cualquier dispositivo para consultar su módulo Python en vivo.",
            font=("Consolas", 11),
            text_color="#00ffcc",
            anchor="w",
            justify="left",
            wraplength=760,
        )
        self.lbl_device_output.pack(fill="x", padx=18, pady=(0, 8))

        # 3A. Esta PC (scripts/pc_control.py)
        card_pc = self._create_device_card(
            scroll,
            title="🖥️ Esta PC (Volumen, Brillo, Multimedia, Temperatura y RAM)",
            script_rel="scripts/pc_control.py",
            test_cmd=lambda: self._test_device_python("pc"),
        )
        rpc = ctk.CTkFrame(card_pc, fg_color="transparent")
        rpc.pack(fill="x", padx=14, pady=(2, 10))
        self.sw_pc_mon = ctk.CTkSwitch(rpc, text="Monitoreo segundo plano", font=("Segoe UI", 11), progress_color="#2ed573")
        self.sw_pc_mon.pack(side="left", padx=(0, 16))
        ctk.CTkLabel(rpc, text="Alerta RAM >=", font=("Segoe UI", 11), text_color="#a5b1c2").pack(side="left", padx=(0, 4))
        self.ent_ram_th = ctk.CTkEntry(rpc, width=58, placeholder_text="92")
        self.ent_ram_th.pack(side="left", padx=(0, 4))
        ctk.CTkLabel(rpc, text="%   |   Alerta Temp >=", font=("Segoe UI", 11), text_color="#a5b1c2").pack(side="left", padx=(0, 4))
        self.ent_temp_th = ctk.CTkEntry(rpc, width=58, placeholder_text="85")
        self.ent_temp_th.pack(side="left", padx=(0, 4))
        ctk.CTkLabel(rpc, text="°C", font=("Segoe UI", 11), text_color="#a5b1c2").pack(side="left")

        # 3B. Impresora 3D (scripts/printer_3d.py)
        card_prn = self._create_device_card(
            scroll,
            title="🖨️ Impresora 3D (Moonraker / Klipper / OctoPrint)",
            script_rel="scripts/printer_3d.py",
            test_cmd=lambda: self._test_device_python("printer_3d"),
        )
        rprn = ctk.CTkFrame(card_prn, fg_color="transparent")
        rprn.pack(fill="x", padx=14, pady=(2, 10))
        ctk.CTkLabel(rprn, text="URL Impresora 3D:", font=("Segoe UI", 11), text_color="#a5b1c2").pack(side="left", padx=(0, 8))
        self.ent_printer_url = ctk.CTkEntry(rprn, placeholder_text="http://192.168.1.50:7125 (vacío = simulador local)")
        self.ent_printer_url.pack(side="left", fill="x", expand=True)

        # 3C. Domótica (scripts/smart_home.py)
        card_ha = self._create_device_card(
            scroll,
            title="🏠 Domótica (Home Assistant)",
            script_rel="scripts/smart_home.py",
            test_cmd=lambda: self._test_device_python("domotica"),
        )
        rha = ctk.CTkFrame(card_ha, fg_color="transparent")
        rha.pack(fill="x", padx=14, pady=(2, 10))
        ctk.CTkLabel(rha, text="URL:", font=("Segoe UI", 11), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.ent_ha_url = ctk.CTkEntry(rha, width=210, placeholder_text="http://localhost:8123")
        self.ent_ha_url.pack(side="left", padx=(0, 12))
        ctk.CTkLabel(rha, text="Token HA:", font=("Segoe UI", 11), text_color="#a5b1c2").pack(side="left", padx=(0, 6))
        self.ent_ha_token = ctk.CTkEntry(rha, show="*", placeholder_text="Token de larga duración...")
        self.ent_ha_token.pack(side="left", fill="x", expand=True)

        # 3D. Iron Man (scripts/iron_man_suit.py)
        card_im = self._create_device_card(
            scroll,
            title="🦾 Iron Man (Traje Mark y Dum-E)",
            script_rel="scripts/iron_man_suit.py",
            test_cmd=lambda: self._test_device_python("iron_man"),
        )
        rim = ctk.CTkFrame(card_im, fg_color="transparent")
        rim.pack(fill="x", padx=14, pady=(2, 10))
        ctk.CTkLabel(rim, text="Puerto Serial USB / Endpoint ESP32:", font=("Segoe UI", 11), text_color="#a5b1c2").pack(side="left", padx=(0, 8))
        self.ent_serial_port = ctk.CTkEntry(rim, placeholder_text="COM3 o 192.168.1.51:4210 (vacío = simulador local)")
        self.ent_serial_port.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            scroll,
            text="💾 GUARDAR CONFIGURACIÓN DE DISPOSITIVOS",
            font=("Segoe UI", 12, "bold"),
            fg_color="#00a8ff",
            hover_color="#00c0ff",
            text_color="#040914",
            height=38,
            command=self._save_dispositivos_settings,
        ).pack(anchor="w", padx=16, pady=(6, 16))

        return scroll

    def _create_device_card(self, parent, title: str, script_rel: str, test_cmd):
        card = ctk.CTkFrame(parent, fg_color="#0e192d", border_width=1, border_color="#1e3250", corner_radius=8)
        card.pack(fill="x", padx=16, pady=5)
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(8, 4))
        ctk.CTkLabel(top, text=title, font=("Segoe UI", 12, "bold"), text_color="#ffffff").pack(side="left")
        ctk.CTkLabel(top, text=f"  [{script_rel}]", font=("Consolas", 11), text_color="#00d2d3").pack(side="left", padx=6)

        script_abs = os.path.join(PROJECT_ROOT, script_rel.replace("/", os.sep))
        ctk.CTkButton(
            top,
            text="▶ Probar",
            width=78,
            height=26,
            fg_color="#2ed573",
            hover_color="#26af5f",
            text_color="#040914",
            font=("Segoe UI", 11, "bold"),
            command=test_cmd,
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            top,
            text="🐍 Ver Python",
            width=98,
            height=26,
            fg_color="#1c2541",
            hover_color="#00a8ff",
            font=("Segoe UI", 11, "bold"),
            command=lambda p=script_abs: self._open_python_file(p),
        ).pack(side="right")
        return card

    # ==========================================================================
    # PESTAÑA 4: PROTOCOLOS
    # ==========================================================================
    def _build_protocolos_tab(self):
        frame = ctk.CTkFrame(self.body_container, fg_color="#091120", border_width=1, border_color="#1a2c47")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(
            frame,
            text="⚡ PROTOCOLOS — UN SOLO CUADRO EN LENGUAJE NATURAL",
            font=("Segoe UI", 13, "bold"),
            text_color="#00ffcc",
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(12, 4))

        editor = ctk.CTkFrame(frame, fg_color="#0e192d", border_width=1, border_color="#1e3250", corner_radius=8)
        editor.grid(row=1, column=0, sticky="ew", padx=16, pady=6)

        re1 = ctk.CTkFrame(editor, fg_color="transparent")
        re1.pack(fill="x", padx=12, pady=(8, 4))
        self.ent_proto_name = ctk.CTkEntry(re1, width=290, placeholder_text="Nombre (ej. Protocolo Taller / Navidad)")
        self.ent_proto_name.pack(side="left", padx=(0, 8))
        self.btn_save_proto = ctk.CTkButton(
            re1,
            text="💾 Guardar Protocolo",
            fg_color="#2ed573",
            text_color="#040914",
            font=("Segoe UI", 11, "bold"),
            width=155,
            command=self._save_protocol_entry,
        )
        self.btn_save_proto.pack(side="right")

        self.txt_proto_instr = ctk.CTkTextbox(editor, height=72, fg_color="#070d19", border_width=1, border_color="#1a2c47", font=("Segoe UI", 11))
        self.txt_proto_instr.pack(fill="x", padx=12, pady=(2, 8))

        self.proto_list_scroll = ctk.CTkScrollableFrame(frame, fg_color="#070d19", border_width=1, border_color="#142238")
        self.proto_list_scroll.grid(row=2, column=0, sticky="nsew", padx=16, pady=(4, 12))
        return frame

    # ==========================================================================
    # CARGA Y GUARDADO DE VALORES
    # ==========================================================================
    def _preview_opacity(self, choice: str):
        m = re.search(r"(\d+)", str(choice))
        if m:
            val = float(m.group(1)) / 100.0
            self.controller.hud_win.set_hud_opacity(val)

    def _load_all_values(self):
        cfg = self.config_data

        # Pestaña 1: Personalización
        if cfg.get("personality_style") in self.opt_personality._values:
            self.opt_personality.set(cfg.get("personality_style"))
        if cfg.get("user_title") in self.opt_user_title._values:
            self.opt_user_title.set(cfg.get("user_title"))
        cur_op = int(round(float(self.controller.hud_win._opacity) * 100))
        op_lbl = f"{cur_op}%"
        self.opt_opacity.set(op_lbl if op_lbl in ("50%", "55%", "60%", "62%", "65%", "70%") else "62%")
        if cfg.get("tts_speed") in self.opt_tts_rate._values:
            self.opt_tts_rate.set(cfg.get("tts_speed"))
        if cfg.get("wake_word_required", True):
            self.sw_wake.select()
        else:
            self.sw_wake.deselect()
        if cfg.get("proactive_enabled", True):
            self.sw_proactive.select()
        else:
            self.sw_proactive.deselect()
        self.ent_break_min.insert(0, str(cfg.get("proactive_break_minutes", 120)))

        self.ent_user_name.insert(0, cfg.get("user_name", ""))
        self.txt_about.insert("1.0", cfg.get("about_me", ""))

        self.opt_provider.set(cfg.get("ai_provider", "DeepSeek"))
        self.ent_ds_key.insert(0, cfg.get("deepseek_api_key", ""))
        if cfg.get("deepseek_model") in self.opt_ds_model._values:
            self.opt_ds_model.set(cfg.get("deepseek_model"))
        self.ent_gm_key.insert(0, cfg.get("gemini_api_key", ""))
        if cfg.get("gemini_model") in self.opt_gm_model._values:
            self.opt_gm_model.set(cfg.get("gemini_model"))

        self._refresh_payment_fields()

        # Pestaña 3: Dispositivos
        if cfg.get("pc_monitor_enabled", True):
            self.sw_pc_mon.select()
        else:
            self.sw_pc_mon.deselect()
        self.ent_ram_th.insert(0, str(cfg.get("ram_alert_threshold_pct", 92)))
        self.ent_temp_th.insert(0, str(cfg.get("temp_alert_threshold_c", 85)))

        self.ent_ha_url.insert(0, cfg.get("homeassistant_url", "http://localhost:8123"))
        self.ent_ha_token.insert(0, cfg.get("homeassistant_token", ""))

        hw_mods = getattr(self.controller.hardware_controller, "modules", {}) or {}
        self.ent_serial_port.insert(0, str(hw_mods.get("helmet", {}).get("endpoint", "") or ""))
        self.ent_printer_url.insert(0, str(hw_mods.get("printer_3d", {}).get("endpoint", "") or ""))

    def _save_personalizacion_settings(self):
        cfg = self.config_data
        cfg["personality_style"] = self.opt_personality.get()
        cfg["user_title"] = self.opt_user_title.get()
        cfg["tts_speed"] = self.opt_tts_rate.get()
        cfg["wake_word_required"] = bool(self.sw_wake.get())
        cfg["proactive_enabled"] = bool(self.sw_proactive.get())
        try:
            cfg["proactive_break_minutes"] = max(30, min(480, int(self.ent_break_min.get().strip() or 120)))
        except Exception:
            cfg["proactive_break_minutes"] = 120

        m_op = re.search(r"(\d+)", self.opt_opacity.get())
        if m_op:
            op_f = max(0.50, min(0.70, float(m_op.group(1)) / 100.0))
            cfg["hud_opacity"] = op_f
            self.controller.hud_win.set_hud_opacity(op_f)

        cfg["user_name"] = self.ent_user_name.get().strip()
        cfg["about_me"] = self.txt_about.get("1.0", "end").strip()

        cfg["ai_provider"] = self.opt_provider.get()
        cfg["deepseek_api_key"] = self.ent_ds_key.get().strip()
        cfg["deepseek_model"] = self.opt_ds_model.get()
        cfg["gemini_api_key"] = self.ent_gm_key.get().strip()
        cfg["gemini_model"] = self.opt_gm_model.get()

        save_config(cfg)
        self.controller.reload_ai_configuration()
        messagebox.showinfo("Personalización Guardada", "Personalización de J.A.R.V.I.S., perfil y API actualizados.")

    def _save_dispositivos_settings(self):
        cfg = self.config_data
        cfg["pc_monitor_enabled"] = bool(self.sw_pc_mon.get())
        try:
            cfg["ram_alert_threshold_pct"] = max(50, min(99, int(self.ent_ram_th.get().strip() or 92)))
        except Exception:
            cfg["ram_alert_threshold_pct"] = 92
        try:
            cfg["temp_alert_threshold_c"] = max(45, min(105, int(float(self.ent_temp_th.get().strip() or 85))))
        except Exception:
            cfg["temp_alert_threshold_c"] = 85

        cfg["homeassistant_url"] = self.ent_ha_url.get().strip() or "http://localhost:8123"
        cfg["homeassistant_token"] = self.ent_ha_token.get().strip()
        save_config(cfg)

        hw_ctrl = self.controller.hardware_controller
        hw_mods = getattr(hw_ctrl, "modules", {}) or {}
        ser_port = self.ent_serial_port.get().strip()
        prn_url = self.ent_printer_url.get().strip()
        for armor_id in ("helmet", "arc_reactor", "right_arm", "left_arm", "back_flaps", "boots", "dum_e"):
            if armor_id in hw_mods:
                hw_mods[armor_id]["endpoint"] = ser_port
                if not ser_port:
                    hw_mods[armor_id]["transport"] = "sim"
                elif ":" in ser_port and not ser_port.lower().startswith("com"):
                    hw_mods[armor_id]["transport"] = "wifi_udp"
                else:
                    hw_mods[armor_id]["transport"] = "serial"
        if "printer_3d" in hw_mods:
            hw_mods["printer_3d"]["endpoint"] = prn_url
            hw_mods["printer_3d"]["transport"] = "moonraker" if prn_url else "sim"
        if hasattr(hw_ctrl, "save_hardware_state"):
            hw_ctrl.save_hardware_state()

        self.controller.reload_ai_configuration()
        messagebox.showinfo("Dispositivos Guardados", "Configuración de Esta PC, Impresora 3D, Domótica e Iron Man actualizada.")

    # ---------------- Método de Pago (dentro de Personalización) ----------------
    def _refresh_payment_fields(self):
        card = self.controller.payment_vault.load_card()
        summary = self.controller.payment_vault.get_masked_summary()
        for e in (self.ent_pay_holder, self.ent_pay_num, self.ent_pay_exp, self.ent_pay_cvv, self.ent_pay_addr, self.ent_pay_phone):
            e.delete(0, "end")
        if summary.get("has_card"):
            self.lbl_pay_status.configure(
                text=f"🟢 Tarjeta activa: {summary['brand']} {summary['masked_number']}  |  Titular: {summary['cardholder_name']}  |  Vence: {summary['expiry_mm_yy']}",
                text_color="#2ed573",
            )
            self.ent_pay_holder.insert(0, card.get("cardholder_name", ""))
            self.ent_pay_num.insert(0, card.get("card_number", ""))
            self.ent_pay_exp.insert(0, card.get("expiry_mm_yy", ""))
            self.ent_pay_cvv.insert(0, card.get("cvv", ""))
            self.ent_pay_addr.insert(0, card.get("delivery_address", ""))
            self.ent_pay_phone.insert(0, card.get("contact_phone", ""))
        else:
            self.lbl_pay_status.configure(text="⚪ Sin tarjeta guardada actualmente.", text_color="#a5b1c2")

    def _toggle_pay_vis(self):
        self._pay_visible = not self._pay_visible
        ch = "" if self._pay_visible else "•"
        self.ent_pay_num.configure(show=ch)
        self.ent_pay_cvv.configure(show=ch)
        self.btn_pay_vis.configure(text="🙈 Ocultar datos" if self._pay_visible else "👁 Mostrar datos")

    def _save_payment(self):
        try:
            summary = self.controller.payment_vault.save_card(
                cardholder_name=self.ent_pay_holder.get().strip(),
                card_number=self.ent_pay_num.get().strip(),
                expiry_mm_yy=self.ent_pay_exp.get().strip(),
                cvv=self.ent_pay_cvv.get().strip(),
                delivery_address=self.ent_pay_addr.get().strip(),
                contact_phone=self.ent_pay_phone.get().strip(),
            )
            self._pay_visible = False
            self.ent_pay_num.configure(show="•")
            self.ent_pay_cvv.configure(show="•")
            self.btn_pay_vis.configure(text="👁 Mostrar datos")
            self._refresh_payment_fields()
            self.controller.reload_ai_configuration()
            messagebox.showinfo("Tarjeta Guardada", f"{summary['brand']} terminada en •••• {summary['last4']} cifrada con éxito.")
        except Exception as ex:
            messagebox.showerror("Error", str(ex))

    def _delete_payment(self):
        if self.controller.payment_vault.has_saved_card() and messagebox.askyesno("Eliminar Tarjeta", "¿Borrar los datos de la tarjeta guardada?"):
            self.controller.payment_vault.clear_card()
            self._refresh_payment_fields()
            self.controller.reload_ai_configuration()

    # ---------------- Pestaña 2: Apps (Nativas, Apps con API, Scripts) ----------------
    def _on_app_type_changed(self, choice: str):
        if choice == "App con API":
            self.ent_app_path.configure(placeholder_text="Endpoint / URL de API (ej. https://api.spotify.com/v1)")
        elif choice == "Script":
            self.ent_app_path.configure(placeholder_text="Ruta del script (.py, .bat, .ps1)...")
        else:
            self.ent_app_path.configure(placeholder_text="Ruta del programa (.exe)...")

    def _prefill_api_template(self, name: str, endpoint: str, instr: str):
        self._editing_app_idx = None
        self.btn_save_app.configure(text="+ Guardar en Apps")
        self.opt_app_type.set("App con API")
        self._on_app_type_changed("App con API")
        for e, val in (
            (self.ent_app_name, name),
            (self.ent_app_path, endpoint),
            (self.ent_app_instr, instr),
        ):
            e.delete(0, "end")
            e.insert(0, val)
        self.ent_app_api_key.delete(0, "end")
        self.ent_app_api_key.focus_set()

    def _browse_app_file(self):
        init_dir = SCRIPTS_DIR if os.path.exists(SCRIPTS_DIR) else PROJECT_ROOT
        p = filedialog.askopenfilename(
            initialdir=init_dir,
            title="Seleccionar Script (.py, .bat, .ps1) o Ejecutable (.exe)",
            filetypes=[("Scripts y Programas", "*.py;*.pyw;*.bat;*.cmd;*.ps1;*.exe"), ("Todos", "*.*")],
        )
        if p:
            self.ent_app_path.delete(0, "end")
            self.ent_app_path.insert(0, p)
            if p.lower().endswith((".py", ".pyw", ".bat", ".cmd", ".ps1")):
                self.opt_app_type.set("Script")
            else:
                self.opt_app_type.set("Programa externo")
            if not self.ent_app_name.get().strip():
                self.ent_app_name.insert(0, os.path.splitext(os.path.basename(p))[0])

    def _save_app_entry(self):
        name = self.ent_app_name.get().strip()
        path = self.ent_app_path.get().strip()
        atype = self.opt_app_type.get()
        api_key = self.ent_app_api_key.get().strip()
        instr = self.ent_app_instr.get().strip()
        if not name:
            messagebox.showerror("Error", "Ingresa el nombre de la App o Script (ej. Spotify, Gmail, Mi Script).")
            return
        entry = {
            "name": name,
            "path": path,
            "type": atype,
            "instructions": instr,
        }
        if api_key:
            entry["api_key"] = api_key

        apps = self.config_data.setdefault("apps", [])
        if self._editing_app_idx is not None and 0 <= self._editing_app_idx < len(apps):
            old = apps[self._editing_app_idx]
            if old.get("id") in ALLOWED_NATIVE_IDS:
                entry["id"] = old["id"]
                entry["type"] = "App nativo"
                entry["path"] = "[Integrada Nativamente]"
            apps[self._editing_app_idx] = entry
        else:
            apps.append(entry)

        self._editing_app_idx = None
        self.btn_save_app.configure(text="+ Guardar en Apps")
        for e in (self.ent_app_name, self.ent_app_path, self.ent_app_api_key, self.ent_app_instr):
            e.delete(0, "end")
        save_config(self.config_data)
        self.controller.reload_ai_configuration()
        self._refresh_apps_list()

    def _edit_app_row(self, idx: int):
        apps = self.config_data.get("apps", [])
        if not (0 <= idx < len(apps)):
            return
        a = apps[idx]
        self._editing_app_idx = idx
        for e, val in (
            (self.ent_app_name, a.get("name", "")),
            (self.ent_app_path, a.get("path", "")),
            (self.ent_app_api_key, a.get("api_key", "")),
            (self.ent_app_instr, a.get("instructions", "")),
        ):
            e.delete(0, "end")
            e.insert(0, val)
        if a.get("type") in ("App con API", "Script", "Programa externo"):
            self.opt_app_type.set(a["type"])
            self._on_app_type_changed(a["type"])
        self.btn_save_app.configure(text="💾 Actualizar")

    def _delete_app_row(self, idx: int):
        apps = self.config_data.get("apps", [])
        if 0 <= idx < len(apps):
            if apps[idx].get("id") in ALLOWED_NATIVE_IDS:
                messagebox.showinfo("App Nativa", f"'{apps[idx].get('name')}' es una aplicación nativa integrada de J.A.R.V.I.S.")
                return
            apps.pop(idx)
            save_config(self.config_data)
            self.controller.reload_ai_configuration()
            self._refresh_apps_list()

    def _on_cad_viewer_changed(self, choice: str):
        self.config_data["cad_default_program"] = choice
        save_config(self.config_data)

    def _refresh_apps_list(self):
        for w in self.apps_list_scroll.winfo_children():
            w.destroy()

        badge_colors = {
            "App nativo": "#00e5ff",
            "App con API": "#ffb300",
            "Script": "#a55eea",
            "Programa externo": "#7bed9f",
        }
        for idx, a in enumerate(self.config_data.get("apps", [])):
            row = ctk.CTkFrame(self.apps_list_scroll, fg_color="#0e192d", corner_radius=6)
            row.pack(fill="x", padx=6, pady=3)

            tag = a.get("type", "Programa externo")
            aid = str(a.get("id") or "")
            col = badge_colors.get(tag, "#a5b1c2")

            ctk.CTkLabel(
                row,
                text=a.get("name", ""),
                font=("Segoe UI", 12, "bold"),
                text_color="#ffffff",
            ).pack(side="left", padx=(10, 6), pady=7)
            ctk.CTkLabel(
                row,
                text=f"[{tag}]",
                font=("Segoe UI", 11, "bold"),
                text_color=col,
            ).pack(side="left", padx=(0, 8))

            if tag == "App con API":
                api_status = "🔑 API configurada" if a.get("api_key") else "⚪ Sin API Key"
                sub = f"{api_status}  {str(a.get('path') or '')[:34]}"
            else:
                sub = str(a.get("path") or "")[:46]
            ctk.CTkLabel(row, text=sub, font=("Consolas", 10), text_color="#7f8fa6").pack(side="left", padx=4)

            if aid not in ALLOWED_NATIVE_IDS:
                ctk.CTkButton(row, text="🗑", width=30, height=26, fg_color="#e84118", command=lambda i=idx: self._delete_app_row(i)).pack(side="right", padx=4, pady=4)
                ctk.CTkButton(row, text="✏️", width=30, height=26, fg_color="#1c2541", command=lambda i=idx: self._edit_app_row(i)).pack(side="right", padx=4, pady=4)

            btn_lbl = "Ejecutar" if tag == "Script" else "Abrir"
            ctk.CTkButton(
                row,
                text=btn_lbl,
                width=68,
                height=26,
                fg_color="#a55eea" if tag == "Script" else "#00a8ff",
                text_color="#040914",
                font=("Segoe UI", 11, "bold"),
                command=lambda n=a.get("name", ""): self.controller.open_app_by_name(n, allow_defer=False),
            ).pack(side="right", padx=4, pady=4)

            if aid == "image-to-model-cad":
                cad_menu = ctk.CTkOptionMenu(
                    row,
                    values=["FreeCAD", "Creality Print", "UltiMaker Cura", "Bambu Studio", "PrusaSlicer", "OrcaSlicer", "Blender", "Predeterminado de Windows"],
                    width=135,
                    height=26,
                    font=("Segoe UI", 10),
                    command=self._on_cad_viewer_changed,
                )
                cur_cad = self.config_data.get("cad_default_program", "FreeCAD")
                if cur_cad in cad_menu._values:
                    cad_menu.set(cur_cad)
                cad_menu.pack(side="right", padx=4, pady=4)

    # ---------------- Pestaña 3: Acciones Python de Dispositivos ----------------
    def _open_python_file(self, abs_path: str):
        if not os.path.exists(abs_path):
            messagebox.showerror("No encontrado", f"No se encontró el script:\n{abs_path}")
            return
        try:
            subprocess.Popen(["explorer", f"/select,{abs_path}"])
        except Exception:
            os.startfile(os.path.dirname(abs_path))

    def _test_device_python(self, dev_key: str):
        try:
            if dev_key == "pc":
                out = self.controller.pc_controller.execute_pc_action("system_status")
            elif dev_key == "printer_3d":
                out = self.controller._handle_control_hardware("printer_3d", "status")
            elif dev_key == "domotica":
                out = self.controller._handle_control_smart_home("status")
            else:
                out = self.controller._handle_control_hardware("protocol", "status")
            first_line = " | ".join([ln.strip() for ln in str(out).splitlines() if ln.strip()][:2])
            self.lbl_device_output.configure(text=f"✔ Respuesta Python ({dev_key}): {first_line}", text_color="#2ed573")
        except Exception as ex:
            self.lbl_device_output.configure(text=f"⚠ Error consultando {dev_key}: {ex}", text_color="#ff6b6b")

    # ---------------- Pestaña 4: Protocolos ----------------
    def _save_protocol_entry(self):
        name = self.ent_proto_name.get().strip()
        instr = self.txt_proto_instr.get("1.0", "end").strip()
        if not name or not instr:
            messagebox.showerror("Error", "Ingresa el nombre del protocolo y qué debe hacer J.A.R.V.I.S.")
            return
        self.controller.protocol_manager.upsert_protocol(name=name, instructions=instr, protocol_id=self._editing_proto_id)
        self._editing_proto_id = None
        self.btn_save_proto.configure(text="💾 Guardar Protocolo")
        self.ent_proto_name.delete(0, "end")
        self.txt_proto_instr.delete("1.0", "end")
        self.controller.reload_ai_configuration()
        self._refresh_protocols_list()

    def _edit_proto(self, proto: dict):
        self._editing_proto_id = proto.get("id")
        self.ent_proto_name.delete(0, "end")
        self.ent_proto_name.insert(0, proto.get("name", ""))
        self.txt_proto_instr.delete("1.0", "end")
        self.txt_proto_instr.insert("1.0", proto.get("instructions", ""))
        self.btn_save_proto.configure(text="💾 Actualizar Protocolo")

    def _delete_proto(self, pid: str):
        self.controller.protocol_manager.delete_protocol(pid)
        self.controller.reload_ai_configuration()
        self._refresh_protocols_list()

    def _refresh_protocols_list(self):
        for w in self.proto_list_scroll.winfo_children():
            w.destroy()
        for p in self.controller.protocol_manager.list_all():
            card = ctk.CTkFrame(self.proto_list_scroll, fg_color="#0e192d", corner_radius=6)
            card.pack(fill="x", padx=6, pady=4)
            left = ctk.CTkFrame(card, fg_color="transparent")
            left.pack(side="left", fill="x", expand=True, padx=10, pady=6)
            ctk.CTkLabel(left, text=f"⚡ {p.get('name', '')}", font=("Segoe UI", 12, "bold"), text_color="#00ffcc").pack(anchor="w")
            ctk.CTkLabel(left, text=p.get("instructions", ""), font=("Segoe UI", 11), text_color="#dfe6e9", wraplength=560, justify="left").pack(anchor="w")

            ctk.CTkButton(card, text="🗑", width=30, height=28, fg_color="#e84118", command=lambda pid=p["id"]: self._delete_proto(pid)).pack(side="right", padx=4, pady=8)
            ctk.CTkButton(card, text="✏️", width=30, height=28, fg_color="#1c2541", command=lambda pr=p: self._edit_proto(pr)).pack(side="right", padx=4, pady=8)
            ctk.CTkButton(
                card,
                text="▶ Activar",
                width=85,
                height=28,
                fg_color="#2ed573",
                text_color="#040914",
                font=("Segoe UI", 11, "bold"),
                command=lambda pr=p: self.controller._run_protocol_sequentially(pr),
            ).pack(side="right", padx=4, pady=8)
