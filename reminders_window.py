"""
Ventana Nativa de Recordatorios y Rutinas Stark (`reminders_window.py`)
=======================================================================
App nativa 'Reminders' integrada en la pestaña 'Apps' de Configuración Stark
y accesible por voz ("Jarvis, abre Reminders" / "abre recordatorios").
"""

import customtkinter as ctk
from tkinter import messagebox
from memory_scheduler import ScheduleManager


class RemindersWindow(ctk.CTkToplevel):
    def __init__(self, master, controller=None):
        super().__init__(master)
        self.controller = controller
        self.schedule_manager = (
            controller.schedule_manager
            if controller is not None and hasattr(controller, "schedule_manager")
            else ScheduleManager()
        )

        self.title("J.A.R.V.I.S. — Reminders")
        self.geometry("720x540")
        self.minsize(600, 440)
        self.configure(fg_color="#070d19")

        self.lift()
        self.focus_force()
        try:
            self.attributes("-topmost", True)
            self.after(300, lambda: self.winfo_exists() and self.attributes("-topmost", False))
        except Exception:
            pass

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        hdr = ctk.CTkFrame(self, fg_color="#0b1528", border_width=1, border_color="#1a2c47", corner_radius=0)
        hdr.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(
            hdr,
            text="⏰ REMINDERS — RECORDATORIOS, ALARMAS Y RUTINAS",
            font=("Segoe UI", 14, "bold"),
            text_color="#00e5ff",
        ).pack(side="left", padx=18, pady=12)

        # Formulario de nuevo recordatorio
        form = ctk.CTkFrame(self, fg_color="#0e192d", border_width=1, border_color="#1e3250", corner_radius=8)
        form.grid(row=1, column=0, sticky="ew", padx=16, pady=(12, 6))

        r1 = ctk.CTkFrame(form, fg_color="transparent")
        r1.pack(fill="x", padx=12, pady=(10, 4))
        self.ent_title = ctk.CTkEntry(r1, placeholder_text="Recordatorio (ej. Revisar impresión 3D / Reunión)")
        self.ent_title.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.ent_time = ctk.CTkEntry(r1, width=105, placeholder_text="Hora HH:MM")
        self.ent_time.pack(side="left", padx=(0, 6))
        self.ent_delay = ctk.CTkEntry(r1, width=95, placeholder_text="o en X min")
        self.ent_delay.pack(side="left", padx=(0, 6))
        self.opt_repeat = ctk.CTkOptionMenu(
            r1,
            values=["Una vez", "Todos los días", "Lun–Vie", "Sáb–Dom"],
            width=130,
        )
        self.opt_repeat.pack(side="left")

        r2 = ctk.CTkFrame(form, fg_color="transparent")
        r2.pack(fill="x", padx=12, pady=(4, 10))
        self.ent_ai_action = ctk.CTkEntry(
            r2,
            placeholder_text="Acción opcional para J.A.R.V.I.S. al sonar (ej. 'dime el estado de la PC y pon música')...",
        )
        self.ent_ai_action.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(
            r2,
            text="+ Agregar Reminder",
            fg_color="#2ed573",
            hover_color="#26af5f",
            text_color="#040914",
            font=("Segoe UI", 12, "bold"),
            width=155,
            command=self._add_reminder,
        ).pack(side="right")

        self.list_scroll = ctk.CTkScrollableFrame(self, fg_color="#091120", border_width=1, border_color="#142238")
        self.list_scroll.grid(row=2, column=0, sticky="nsew", padx=16, pady=(6, 14))

        self.refresh_list()
        self._schedule_live_tick()

    def _schedule_live_tick(self):
        if not self.winfo_exists():
            return
        self.refresh_list()
        self.after(5000, self._schedule_live_tick)

    def _add_reminder(self):
        title = self.ent_title.get().strip()
        if not title:
            messagebox.showerror("Error", "Escribe el título del recordatorio.")
            return
        hhmm = self.ent_time.get().strip()
        delay_raw = self.ent_delay.get().strip()
        delay_min = 0.0
        if delay_raw:
            try:
                delay_min = max(0.1, float(delay_raw))
            except Exception:
                messagebox.showerror("Error", "Ingresa un número válido de minutos (ej. 15).")
                return

        rep_map = {
            "Una vez": "once",
            "Todos los días": "daily",
            "Lun–Vie": "weekdays",
            "Sáb–Dom": "weekends",
        }
        repeat = rep_map.get(self.opt_repeat.get(), "once")
        ai_cmd = self.ent_ai_action.get().strip()

        self.schedule_manager.add_schedule(
            title=title,
            schedule_type="routine" if ai_cmd else ("timer" if delay_min > 0 else "reminder"),
            delay_minutes=delay_min,
            time_hhmm=hhmm,
            repeat=repeat,
            ai_action_prompt=ai_cmd,
        )
        for e in (self.ent_title, self.ent_time, self.ent_delay, self.ent_ai_action):
            e.delete(0, "end")
        self.refresh_list()

    def _toggle_item(self, sid: str):
        self.schedule_manager.toggle_schedule(sid)
        self.refresh_list()

    def _delete_item(self, sid: str):
        self.schedule_manager.delete_schedule(sid)
        self.refresh_list()

    def refresh_list(self):
        if not self.winfo_exists():
            return
        for w in self.list_scroll.winfo_children():
            w.destroy()
        items = self.schedule_manager.list_all()
        if not items:
            ctk.CTkLabel(
                self.list_scroll,
                text="No hay recordatorios activos. Agrégalos arriba o pídeselos por voz a J.A.R.V.I.S.",
                font=("Segoe UI", 12),
                text_color="#7f8fa6",
            ).pack(pady=28)
            return

        for item in items:
            row = ctk.CTkFrame(self.list_scroll, fg_color="#0e192d", corner_radius=6)
            row.pack(fill="x", padx=6, pady=4)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=12, pady=8)

            rem_txt = ScheduleManager.format_remaining(item)
            enabled = item.get("enabled", True)
            ctk.CTkLabel(
                info,
                text=f"⏰ {item.get('title', 'Recordatorio')}   •   {rem_txt}",
                font=("Segoe UI", 12, "bold"),
                text_color="#ffffff" if enabled else "#718093",
            ).pack(anchor="w")

            ai_p = str(item.get("ai_action_prompt") or "").strip()
            if ai_p:
                ctk.CTkLabel(
                    info,
                    text=f"Acción IA: {ai_p}",
                    font=("Segoe UI", 11),
                    text_color="#00e5ff",
                ).pack(anchor="w")

            sid = item.get("id", "")
            ctk.CTkButton(
                row,
                text="🗑",
                width=32,
                height=28,
                fg_color="#e84118",
                hover_color="#c23616",
                command=lambda i=sid: self._delete_item(i),
            ).pack(side="right", padx=(4, 8), pady=8)
            ctk.CTkButton(
                row,
                text="⏸ Pausar" if enabled else "▶ Activar",
                width=82,
                height=28,
                fg_color="#1c2541",
                hover_color="#00a8ff",
                font=("Segoe UI", 11, "bold"),
                command=lambda i=sid: self._toggle_item(i),
            ).pack(side="right", padx=4, pady=8)
