"""
Script sin GUI para Control del Traje de Iron Man y Brazo Robótico Dum-E (`scripts/iron_man_suit.py`)
=====================================================================================================
Uso directo desde terminal o invocado en tiempo real (<10 ms) por J.A.R.V.I.S.:
    python scripts/iron_man_suit.py --target helmet --action open
    python scripts/iron_man_suit.py --target protocol --action combat_mode
"""

import os
import sys
import argparse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from config_manager import load_config
from armor_controller import RealtimeHardwareController


def run_suit_command(target: str = "protocol", action: str = "status", value=None, controller=None) -> str:
    hw = controller or RealtimeHardwareController(app_config_getter=load_config)
    res = hw.execute_command(target=target, action=action, value=value)
    return res.get("message", str(res)) if isinstance(res, dict) else str(res)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Control físico en tiempo real del traje Mark de Iron Man")
    p.add_argument("--target", default="protocol", help="helmet, arc_reactor, right_arm, left_arm, both_arms, back_flaps, boots, dum_e o protocol")
    p.add_argument("--action", default="status", help="open, close, angle, power, combat_mode, standby_mode, open_suit, seal_suit, repulsor_test, status")
    p.add_argument("--value", type=float, default=None, help="Ángulo 0..180 o nivel de potencia 0..100")
    args = p.parse_args()
    print(run_suit_command(args.target, args.action, args.value))
