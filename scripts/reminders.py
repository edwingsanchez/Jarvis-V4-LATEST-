"""
Script sin GUI para Recordatorios, Temporizadores, Alarmas y Rutinas (`scripts/reminders.py`)
=============================================================================================
Uso directo desde terminal o invocado por J.A.R.V.I.S.:
    python scripts/reminders.py --action list
    python scripts/reminders.py --action add --title "Revisar impresión 3D" --minutes 15
"""

import os
import sys
import argparse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from memory_scheduler import ScheduleManager


def run_reminders_command(action: str = "list", title: str = "", minutes: float = 0.0, time_hhmm: str = "", target: str = "") -> str:
    mgr = ScheduleManager()
    act = (action or "list").lower().strip()
    if act == "add":
        stype = "timer" if minutes > 0 else "reminder"
        item = mgr.add_schedule(title=title or "Recordatorio Stark", schedule_type=stype, delay_minutes=minutes, time_hhmm=time_hhmm)
        return f"Recordatorio creado: {item.get('title')} ({item.get('target_display', '')})"
    if act in ("delete", "remove"):
        ok = mgr.delete_schedule(target)
        return "Recordatorio eliminado." if ok else "No se encontró ese recordatorio."
    items = mgr.list_all()
    if not items:
        return "No hay recordatorios ni alarmas activas."
    return "\n".join(f"- [{i.get('id')}] {i.get('title')} -> {i.get('target_display', '')}" for i in items)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Gestor sin GUI de Recordatorios y Alarmas Stark")
    p.add_argument("--action", default="list", help="list, add, delete")
    p.add_argument("--title", default="", help="Título del recordatorio")
    p.add_argument("--minutes", type=float, default=0.0, help="Minutos a partir de ahora")
    p.add_argument("--time", default="", help="Hora fija HH:MM")
    p.add_argument("--target", default="", help="ID o título a eliminar")
    args = p.parse_args()
    print(run_reminders_command(args.action, args.title, args.minutes, args.time, args.target))
