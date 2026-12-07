"""
Script sin GUI para Control Nativo y Telemetría de la PC (`scripts/pc_control.py`)
==================================================================================
Uso directo desde terminal o invocado por J.A.R.V.I.S.:
    python scripts/pc_control.py --action system_status
    python scripts/pc_control.py --action volume_set --value 65
    python scripts/pc_control.py --action brightness_set --value 50
"""

import os
import sys
import argparse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from config_manager import load_config, save_config
from pc_system_controller import StarkPCSystemController


def run_pc_command(action: str = "system_status", value=None, controller=None) -> str:
    pc = controller or StarkPCSystemController(config_getter=load_config, config_saver=save_config)
    return pc.execute_pc_action(action=action, value=value)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Control nativo de Volumen, Brillo, Multimedia y Telemetría de PC")
    p.add_argument("--action", default="system_status", help="system_status, volume_set, volume_up, volume_down, mute, unmute, brightness_set, top_processes, battery_status")
    p.add_argument("--value", type=float, default=None, help="Porcentaje o umbral numérico opcional")
    args = p.parse_args()
    print(run_pc_command(args.action, args.value))
