"""
Única Aplicación Visual Nativa de J.A.R.V.I.S. (Estilo Iron Man 1): Image to model (CAD)
========================================================================================
Puede abrirse como ventana flotante desde el HUD de J.A.R.V.I.S. o ejecutarse de forma
independiente desde `scripts/image_to_cad.py`.
"""

import os
import glob
import time
import shutil
import logging
import threading
import subprocess
from tkinter import filedialog, messagebox
import customtkinter as ctk
from PIL import Image

from cad_generator import CADGeneratorEngine
from config_manager import load_config

logger = logging.getLogger("cad_studio_window")
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))


def resolve_cad_program_executable(config: dict, program_name: str = "", custom_path: str = "") -> str:
    custom = str(custom_path or config.get("cad_program_path", "") or "").strip().strip('"')
    if custom and os.path.exists(custom):
        return custom

    prog_low = str(program_name or config.get("cad_default_program", "FreeCAD") or "FreeCAD").lower().strip()
    if "predeterminado" in prog_low:
        return ""

    for app in config.get("apps", []):
        aname = str(app.get("name", "")).lower()
        apath = str(app.get("path", "")).strip()
        if apath and os.path.exists(apath):
            for key in ("freecad", "creality", "cura", "bambu", "prusa", "orca", "blender"):
                if key in prog_low and key in aname:
                    return apath

    local_app = os.environ.get("LOCALAPPDATA", "")
    prog_files = os.environ.get("ProgramFiles", r"C:\Program Files")
    prog_x86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")

    patterns = []
    which_names = []
    if "freecad" in prog_low:
        which_names = ["freecad"]
        patterns = [
            os.path.join(local_app, "Programs", "FreeCAD*", "bin", "freecad.exe"),
            os.path.join(prog_files, "FreeCAD*", "bin", "freecad.exe"),
            os.path.join(prog_x86, "FreeCAD*", "bin", "freecad.exe"),
        ]
    elif "creality" in prog_low:
        which_names = ["crealityprint", "CrealityPrint"]
        patterns = [
            os.path.join(local_app, "Programs", "Creality*", "**", "*Creality*.exe"),
            os.path.join(prog_files, "Creality*", "**", "*Creality*.exe"),
        ]
    elif "cura" in prog_low:
        which_names = ["UltiMaker-Cura", "cura"]
        patterns = [
            os.path.join(prog_files, "UltiMaker Cura*", "UltiMaker-Cura.exe"),
            os.path.join(local_app, "Programs", "UltiMaker Cura*", "UltiMaker-Cura.exe"),
        ]
    elif "bambu" in prog_low:
        which_names = ["bambu-studio"]
        patterns = [
            os.path.join(prog_files, "Bambu Studio*", "bambu-studio.exe"),
            os.path.join(local_app, "Programs", "Bambu Studio*", "bambu-studio.exe"),
        ]
    elif "prusa" in prog_low:
        which_names = ["prusa-slicer"]
        patterns = [os.path.join(prog_files, "Prusa3D", "PrusaSlicer", "prusa-slicer.exe")]
    elif "orca" in prog_low:
        which_names = ["orca-slicer"]
        patterns = [
            os.path.join(prog_files, "OrcaSlicer*", "orca-slicer.exe"),
            os.path.join(local_app, "Programs", "OrcaSlicer*", "orca-slicer.exe"),
        ]
    elif "blender" in prog_low:
        which_names = ["blender"]
        patterns = [os.path.join(prog_files, "Blender Foundation", "Blender*", "blender.exe")]

    for wn in which_names:
        found_w = shutil.which(wn)
        if found_w and os.path.exists(found_w):
            return found_w

    matches = []
    for pat in patterns:
        matches.extend(glob.glob(pat, recursive=("**" in pat)))
    valid_exes = [
        m for m in matches
        if os.path.isfile(m) and not any(s in os.path.basename(m).lower() for s in ("unins", "crash", "freecadcmd", "updater"))
    ]
    if valid_exes:
        valid_exes.sort(key=os.path.getmtime, reverse=True)
        return valid_exes[0]
    return ""


def open_cad_in_configured_app(
    config: dict,
    step_path=None,
    stl_path=None,
    glb_path=None,
    model_name: str = "Modelo CAD",
):
    prog_name = str(config.get("cad_default_program", "FreeCAD") or "FreeCAD").strip()
    custom_exe = str(config.get("cad_program_path", "") or "").strip()
    prog_low = prog_name.lower()

    is_slicer = any(k in prog_low for k in ("creality", "cura", "prusa", "orca"))
    is_blender = "blender" in prog_low

    if is_blender:
        candidates = [glb_path, stl_path, step_path]
    elif is_slicer:
        candidates = [stl_path, step_path, glb_path]
    else:
        candidates = [step_path, stl_path, glb_path]

    target_file = next((os.path.abspath(p) for p in candidates if p and os.path.exists(p)), None)
    if not target_file:
        return False, f"No se encontró archivo válido (.step/.stl/.glb) para '{model_name}'."

    exe_path = resolve_cad_program_executable(config, prog_name, custom_exe)
    if exe_path and os.path.exists(exe_path):
        subprocess.Popen([exe_path, target_file])
        return True, f"Abierto en {prog_name}"
    os.startfile(target_file)
    return True, f"Abierto con visor del sistema ({prog_name})"


class ImageToCADWindow(ctk.CTkToplevel):
    """Ventana holográfica 'Image to model (CAD)' ('NÚCLEO CAD PARAMÉTRICO')."""

    def __init__(self, master, controller=None):
        super().__init__(master)
        self.controller = controller
        self.config_data = getattr(controller, "config", None) or load_config()
        self.title("Image to model (CAD)")
        self.geometry("500x575")
        self.minsize(420, 480)
        self.resizable(True, True)
        self.configure(fg_color="#070d1f")

        self.lift()
        self.focus_force()
        try:
            self.attributes("-topmost", True)
            self.after(350, lambda: self.winfo_exists() and self.attributes("-topmost", False))
        except Exception:
            pass

        self.image_path = None
        self.generating = False
        self.models_dir = os.path.join(PROJECT_ROOT, "models")
        self.images_dir = os.path.join(PROJECT_ROOT, "images")
        os.makedirs(self.models_dir, exist_ok=True)
        os.makedirs(self.images_dir, exist_ok=True)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        main_f = ctk.CTkFrame(self, fg_color="#0b132b", border_width=1, border_color="#1c2541")
        main_f.grid(row=0, column=0, sticky="nsew", padx=15, pady=15)
        main_f.grid_columnconfigure(0, weight=1)
        main_f.pack_propagate(False)

        hdr_row = ctk.CTkFrame(main_f, fg_color="transparent")
        hdr_row.pack(fill="x", padx=20, pady=(18, 6))
        ctk.CTkLabel(
            hdr_row,
            text="NÚCLEO CAD PARAMÉTRICO",
            font=("Segoe UI", 16, "bold"),
            text_color="#00ffcc",
        ).pack(side="left")

        cad_prog_lbl = self.config_data.get("cad_default_program", "FreeCAD")
        ctk.CTkLabel(
            hdr_row,
            text=f"Auto: {cad_prog_lbl}",
            font=("Consolas", 10, "bold"),
            text_color="#00e5ff",
        ).pack(side="right", pady=2)

        form_f = ctk.CTkFrame(main_f, fg_color="transparent")
        form_f.pack(fill="both", expand=True, padx=20, pady=(0, 15))

        ctk.CTkLabel(form_f, text="Nombre del Modelo:", font=("Segoe UI", 11), text_color="#a5b1c2").pack(anchor="w", pady=(4, 2))
        self.ent_name = ctk.CTkEntry(form_f, placeholder_text="ej. soporte de celular")
        self.ent_name.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(
            form_f,
            text="Especificaciones / Medidas en mm (ej. soporte de celular, ángulos, grosor):",
            font=("Segoe UI", 11),
            text_color="#a5b1c2",
        ).pack(anchor="w", pady=(2, 2))
        self.ent_specs = ctk.CTkEntry(
            form_f,
            placeholder_text="ej. Soporte de celular 80mm ancho, ranura 15mm, ángulo 65° con pasacables",
        )
        self.ent_specs.pack(fill="x", pady=(0, 8))

        ctk.CTkLabel(
            form_f,
            text="Boceto de Referencia (Crayón, Dibujo, Imagen o Blueprint):",
            font=("Segoe UI", 11),
            text_color="#a5b1c2",
        ).pack(anchor="w", pady=(2, 2))

        self.preview_frame = ctk.CTkFrame(form_f, fg_color="#03071e", border_width=1, border_color="#3a0ca3", height=150)
        self.preview_frame.pack(fill="x", pady=(0, 6))
        self.preview_frame.pack_propagate(False)

        self.lbl_preview = ctk.CTkLabel(
            self.preview_frame,
            text="🖍️ Clic para adjuntar boceto con crayón, imagen o blueprint\n(Soporta PNG, JPG, WEBP — Opcional si describes la pieza arriba)",
            font=("Segoe UI", 11, "italic"),
            text_color="#718093",
            justify="center",
            wraplength=410,
        )
        self.lbl_preview.pack(expand=True)
        self.preview_frame.bind("<Button-1>", lambda e: self.select_image())
        self.lbl_preview.bind("<Button-1>", lambda e: self.select_image())

        quick_bar = ctk.CTkFrame(form_f, fg_color="transparent")
        quick_bar.pack(fill="x", pady=(0, 12))

        self.ent_img_path = ctk.CTkEntry(quick_bar, placeholder_text="Ruta opcional de boceto/imagen...", height=28, font=("Segoe UI", 10))
        self.ent_img_path.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.ent_img_path.bind("<Return>", lambda e: self.load_image_from_path(self.ent_img_path.get().strip()))
        self.ent_img_path.bind("<FocusOut>", lambda e: self.load_image_from_path(self.ent_img_path.get().strip(), silent=True))

        ctk.CTkButton(
            quick_bar,
            text="📋 Pegar",
            font=("Segoe UI", 10, "bold"),
            width=74,
            height=28,
            fg_color="#1c2541",
            hover_color="#3a0ca3",
            text_color="#ffffff",
            command=self.paste_sketch_from_clipboard,
        ).pack(side="left", padx=(2, 0))

        self.btn_create = ctk.CTkButton(
            form_f,
            text="Crear Modelo CAD",
            font=("Segoe UI", 13, "bold"),
            fg_color="#00ffcc",
            hover_color="#00b894",
            text_color="#03071e",
            height=40,
            command=self.start_generation,
        )
        self.btn_create.pack(fill="x", pady=(4, 10))

        self.status_lbl = ctk.CTkLabel(
            form_f,
            text="Estado: Listo",
            font=("Segoe UI", 11, "bold"),
            text_color="#a5b1c2",
            wraplength=420,
            justify="left",
        )
        self.status_lbl.pack(anchor="w", pady=(2, 4))

        self.progress_bar = ctk.CTkProgressBar(form_f, progress_color="#00ffcc", fg_color="#1c2541")
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", pady=(0, 8))

    def load_image_from_path(self, path: str, silent: bool = False):
        clean_p = str(path or "").strip().strip('"')
        if not clean_p:
            self.image_path = None
            return False
        if not os.path.exists(clean_p):
            if not silent:
                messagebox.showerror("Archivo no encontrado", f"No existe la imagen en:\n{clean_p}")
            return False
        self.image_path = clean_p
        self.ent_img_path.delete(0, "end")
        self.ent_img_path.insert(0, clean_p)
        try:
            pil_img = Image.open(clean_p)
            pil_img.thumbnail((240, 130))
            self.photo = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=pil_img.size)
            self.lbl_preview.configure(image=self.photo, text="")
        except Exception:
            self.lbl_preview.configure(image=None, text=f"📎 {os.path.basename(clean_p)}")
        return True

    def select_image(self):
        if self.generating:
            return
        path = filedialog.askopenfilename(
            title="Seleccionar Boceto, Dibujo a Crayón, Imagen o Blueprint",
            filetypes=[("Archivos de Imagen", "*.png *.jpg *.jpeg *.webp *.bmp")],
        )
        if path:
            self.load_image_from_path(path)

    def paste_sketch_from_clipboard(self):
        if self.generating:
            return
        try:
            from PIL import ImageGrab
            clip = ImageGrab.grabclipboard()
            if isinstance(clip, Image.Image):
                save_p = os.path.join(self.images_dir, f"boceto_clip_{time.strftime('%Y%m%d_%H%M%S')}.png")
                clip.save(save_p)
                self.load_image_from_path(save_p)
                self.update_status("Boceto pegado desde el portapapeles.", 0.0)
            elif isinstance(clip, list) and clip and os.path.exists(str(clip[0])):
                self.load_image_from_path(str(clip[0]))
            else:
                self.update_status("El portapapeles no contiene una imagen.", 0.0)
        except Exception as ex:
            self.update_status(f"No se pudo leer el portapapeles: {ex}", 0.0)

    def start_generation(self):
        if self.generating:
            return
        proj_name = self.ent_name.get().strip()
        specs_txt = self.ent_specs.get().strip()
        typed_path = self.ent_img_path.get().strip()
        if typed_path and typed_path != (self.image_path or ""):
            self.load_image_from_path(typed_path, silent=True)
        if not proj_name:
            proj_name = f"pieza_cad_{time.strftime('%H%M%S')}"
            self.ent_name.insert(0, proj_name)
        if not specs_txt and not self.image_path:
            self.update_status("⚠️ Adjunta un boceto/imagen o escribe las especificaciones de la pieza.", 0.0)
            return

        self.generating = True
        self.btn_create.configure(state="disabled", text="PROCESANDO CAD...")
        self.update_status("Iniciando motor CAD paramétrico...", 0.08)
        threading.Thread(target=self.generation_worker, args=(proj_name, specs_txt, self.image_path), daemon=True).start()

    def generation_worker(self, proj_name, specs_txt, sketch_path):
        try:
            cfg = getattr(self.controller, "config", None) or load_config()
            engine = CADGeneratorEngine(config=cfg, cad_dir=self.models_dir)
            info = engine.generate_cad(
                description=specs_txt or f"Modelo CAD mecánico funcional '{proj_name}' basado en el boceto adjunto.",
                sketch_image_path=sketch_path,
                model_name=proj_name,
                status_callback=self.update_status,
            )
            dims = info["dimensions_mm"]
            _, launch_note = open_cad_in_configured_app(
                cfg,
                step_path=info.get("step_path"),
                stl_path=info.get("stl_path"),
                glb_path=info.get("glb_path"),
                model_name=info["name"],
            )
            done_msg = f"✅ ¡Listo! '{info['name']}' ({dims['width_x']}×{dims['depth_y']}×{dims['height_z']} mm) — {launch_note}"
            self.after(0, lambda: self.winfo_exists() and self.status_lbl.configure(text=f"Estado: {done_msg}", text_color="#2ed573"))
            self.after(0, lambda: self.winfo_exists() and self.progress_bar.set(1.0))
        except Exception as e:
            err_short = (str(e)[:127] + "...") if len(str(e)) > 130 else str(e)
            self.after(0, lambda m=err_short: self.winfo_exists() and self.status_lbl.configure(text=f"Estado: ❌ Error — {m}", text_color="#ff4757"))
            self.after(0, lambda: self.winfo_exists() and self.progress_bar.set(0.0))
        finally:
            self.generating = False
            self.after(0, lambda: self.winfo_exists() and self.btn_create.configure(state="normal", text="Crear Modelo CAD"))

    def update_status(self, text, progress_val):
        self.after(0, lambda: self.winfo_exists() and (
            self.status_lbl.configure(text=f"Estado: {text}", text_color="#a5b1c2"),
            self.progress_bar.set(progress_val),
        ))
