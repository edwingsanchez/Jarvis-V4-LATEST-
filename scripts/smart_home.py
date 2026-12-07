"""
Script sin GUI para Domótica / Home Assistant en Tiempo Real (`scripts/smart_home.py`)
======================================================================================
Uso directo desde terminal o invocado por J.A.R.V.I.S.:
    python scripts/smart_home.py --action status
    python scripts/smart_home.py --action turn_on --device "luces sala"
"""

import os
import sys
import argparse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from config_manager import load_config
from armor_controller import RealtimeHardwareController


def run_smart_home_command(action: str = "status", device_query: str = "", value=None, controller=None) -> str:
    hw = controller or RealtimeHardwareController(app_config_getter=load_config)
    res = hw.control_smart_home(action=action, device_query=device_query, value=value)
    return res.get("message", str(res)) if isinstance(res, dict) else str(res)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Control de Domótica Stark (Home Assistant)")
    p.add_argument("--action", default="status", help="turn_on, turn_off, toggle, set_temperature, status")
    p.add_argument("--device", default="", help="Nombre o entity_id del dispositivo (ej. 'luces de la sala')")
    p.add_argument("--value", type=float, default=None, help="Temperatura o brillo opcional")
    args = p.parse_args()
    print(run_smart_home_command(args.action, args.device, args.value))
