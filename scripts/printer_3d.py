"""
Script sin GUI para Impresora 3D Moonraker / Klipper / OctoPrint (`scripts/printer_3d.py`)
==========================================================================================
Uso directo desde terminal o invocado por J.A.R.V.I.S.:
    python scripts/printer_3d.py --action status
    python scripts/printer_3d.py --action preheat_pla
"""

import os
import sys
import argparse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from config_manager import load_config
from armor_controller import RealtimeHardwareController


def run_printer_3d_command(action: str = "status", value=None, controller=None) -> str:
    hw = controller or RealtimeHardwareController(app_config_getter=load_config)
    res = hw.execute_command(target="printer_3d", action=action, value=value)
    return res.get("message", str(res)) if isinstance(res, dict) else str(res)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Control sin GUI para Impresora 3D (Moonraker / OctoPrint)")
    p.add_argument("--action", default="status", help="status, pause, resume, cancel, preheat_pla, preheat_petg, cooldown, home")
    p.add_argument("--value", type=float, default=None, help="Temperatura objetivo opcional en °C")
    args = p.parse_args()
    print(run_printer_3d_command(args.action, args.value))
