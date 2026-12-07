"""
Lanzador directo y CLI de la única app gráfica nativa de Iron Man: Image to model (CAD)
    python scripts/image_to_cad.py                 # Abre la ventana gráfica Image to model (CAD)
    python scripts/image_to_cad.py --action list   # Lista los modelos CAD guardados en models/
"""

import os
import sys
import argparse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


def list_saved_models() -> str:
    models_dir = os.path.join(ROOT_DIR, "models")
    if not os.path.exists(models_dir):
        return "No existe la carpeta models/ todavía."
    found = []
    for root_d, _, files in os.walk(models_dir):
        for fn in files:
            if fn.lower().endswith((".step", ".stp", ".stl", ".glb", ".fcstd")):
                full = os.path.join(root_d, fn)
                found.append(os.path.relpath(full, models_dir))
    if not found:
        return "No hay modelos CAD guardados en models/."
    return "\n".join(sorted(found))


def launch_cad_gui():
    import customtkinter as ctk
    from cad_studio_window import ImageToCADWindow

    ctk.set_appearance_mode("dark")
    root = ctk.CTk()
    root.withdraw()
    win = ImageToCADWindow(root)
    win.protocol("WM_DELETE_WINDOW", root.destroy)
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Image to model (CAD) — Estudio Gráfico Stark y listado CLI")
    parser.add_argument("--action", choices=["gui", "list"], default="gui", help="'gui' abre la ventana CAD; 'list' lista los modelos 3D guardados")
    args = parser.parse_args()
    if args.action == "list":
        print(list_saved_models())
    else:
        launch_cad_gui()
