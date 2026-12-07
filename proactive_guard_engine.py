"""
Motor de Confirmaciones/Warnings por Voz + Conciencia Proactiva de J.A.R.V.I.S.
===============================================================================
1. `VoiceActionGuard`:
   - Evalúa condiciones de advertencia o acciones importantes ANTES de ejecutarlas
     (ej. subir brillo cuando hay poca batería, subir volumen a nivel muy alto,
     bloquear la PC, cancelar una impresión 3D activa, protocolos de alta potencia o
     acciones sensibles de Computer Use).
   - 100% POR VOZ (sin tarjetas emergentes ni diálogos gráficos).
   - CERO WARNINGS REPETIDOS DESPUÉS DE EJECUTAR: Si J.A.R.V.I.S. ya dio el warning
     antes y el usuario responde "hazlo de todos modos" / "sí" / "adelante", ejecuta
     la acción directamente y responde ÚNICAMENTE con una confirmación breve y limpia
     de que ya quedó hecho (o el error limpio si el dispositivo falló).

2. `ProactiveAwarenessMonitor`:
   - Monitor ligero en segundo plano (<0.1% CPU) con cola educada (nunca interrumpe
     mientras el usuario habla o J.A.R.V.I.S. está respondiendo):
     a) Resumen del día la primera vez que te detecta frente a la PC en la mañana.
     b) Aviso automático cuando termina tu impresión 3D (o si entra en fallo).
     c) Aviso discreto si Temperatura / RAM / Batería crítica suben demasiado.
     d) Recordatorio de descanso si llevas horas seguidas programando o trabajando.
"""

import os
import re
import json
import time
import queue
import ctypes
import logging
import threading
import unicodedata
from ctypes import wintypes
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("proactive_guard_engine")

PROACTIVE_STATE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "proactive_state.json"
)

CODING_KEYWORDS = (
    "visual studio code",
    "vscode",
    "pycharm",
    "cursor",
    "antigravity",
    "sublime text",
    "neovim",
    "vim",
    "jupyter",
    "powershell",
    "cmd.exe",
    "terminal",
    "github",
    "freecad",
    ".py",
    ".js",
    ".ts",
    ".cpp",
)


def _strip_accents_lower(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or "").lower().strip())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"[¡!¿?.,;:]+", " ", s).strip()


# ==============================================================================
# UTILIDADES WIN32 ULTRA-LIGERAS (<0.05 ms): INACTIVIDAD Y VENTANA ACTIVA
# ==============================================================================
if os.name == "nt":
    class _LASTINPUTINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("dwTime", wintypes.DWORD),
        ]

    _u32 = ctypes.windll.user32
    _k32 = ctypes.windll.kernel32


def get_user_idle_seconds() -> float:
    """Devuelve cuántos segundos lleva el usuario sin mover mouse ni tocar teclado en Windows."""
    if os.name != "nt":
        return 0.0
    try:
        lii = _LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not _u32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        tick_now = _k32.GetTickCount()
        elapsed_ms = (int(tick_now) - int(lii.dwTime)) & 0xFFFFFFFF
        return max(0.0, float(elapsed_ms) / 1000.0)
    except Exception:
        return 0.0


def get_active_window_title() -> str:
    """Obtiene el título de la ventana activa para detectar sesiones continuas de programación."""
    if os.name != "nt":
        return ""
    try:
        hwnd = _u32.GetForegroundWindow()
        if not hwnd:
            return ""
        length = _u32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        _u32.GetWindowTextW(hwnd, buf, length + 1)
        return buf.value or ""
    except Exception:
        return ""


# ==============================================================================
# 1. GUARDIA DE WARNINGS Y CONFIRMACIONES SOLO POR VOZ (CERO REPETICIÓN POST-ACCIÓN)
# ==============================================================================
class VoiceActionGuard:
    """
    Gestiona advertencias previas y confirmaciones 100% por voz.
    Cuando el usuario confirma ("hazlo de todos modos", "sí", "adelante"):
      - Ejecuta la acción directamente sin volver a emitir ningún warning.
      - Devuelve únicamente una confirmación limpia de finalización (o el error si falló).
    """

    CONFIRM_RE = re.compile(
        r"\b(?:"
        r"si|sii|hazlo|hazlo\s+de\s+todos\s+modos|de\s+todos\s+modos|hazlo\s+igual|igual\s+hazlo|"
        r"no\s+importa|adelante|procede|confirmo|confirmar|confirmado|autorizo|dale|"
        r"esta\s+bien|ok\s+hazlo|okey\s+hazlo|continua|ejecuta|ejecutalo|subelo|activalo|bloqueala|cancelala"
        r")\b"
    )

    CANCEL_RE = re.compile(
        r"\b(?:"
        r"no|mejor\s+no|cancela|cancelar|dejalo|dejalo\s+asi|no\s+lo\s+hagas|"
        r"olvidalo|abortar|aborta|detente|negativo"
        r")\b"
    )

    def __init__(self, ttl_seconds: float = 45.0):
        self._lock = threading.Lock()
        self.ttl_seconds = ttl_seconds
        self._pending: Optional[Dict[str, Any]] = None

    def has_pending(self) -> bool:
        with self._lock:
            if self._pending is None:
                return False
            if time.time() > self._pending.get("expires_at", 0.0):
                self._release_blocking_locked(False)
                self._pending = None
                return False
            return True

    def clear(self):
        with self._lock:
            self._release_blocking_locked(False)
            self._pending = None

    def _release_blocking_locked(self, approved: bool):
        if self._pending and self._pending.get("event") is not None:
            self._pending["decision"] = approved
            self._pending["event"].set()

    @classmethod
    def classify_voice_reply(cls, spoken_text: str) -> str:
        """Clasifica la respuesta verbal del usuario en 'confirm', 'cancel' o 'unrelated'."""
        norm = _strip_accents_lower(spoken_text)
        if not norm:
            return "unrelated"
        # Quitar mención opcional a "jarvis" al inicio
        norm_no_wake = re.sub(r"^(?:oye\s+|hola\s+|hey\s+)?(?:jarvis|jarbis|yarvis)\s*", "", norm).strip()
        target = norm_no_wake or norm

        # Priorizar frases explícitas de negación ("no lo hagas", "mejor no") antes de "hazlo"
        if re.search(r"\b(?:no\s+lo\s+hagas|mejor\s+no|no\s+confirmar|no\s+gracias)\b", target):
            return "cancel"
        if re.search(r"\b(?:de\s+todos\s+modos|hazlo\s+igual|no\s+importa\s+hazlo|hazlo)\b", target):
            return "confirm"
        if cls.CANCEL_RE.search(target) and len(target.split()) <= 6:
            return "cancel"
        if cls.CONFIRM_RE.search(target) and len(target.split()) <= 8:
            return "confirm"
        return "unrelated"

    def register_pending_action(
        self,
        warning_prompt: str,
        execute_fn: Callable[[], str],
        clean_done_fn: Callable[[str], str],
        cancel_message: str = "Entendido, Señor. Acción cancelada.",
    ) -> str:
        """
        Registra una acción pausada a la espera de confirmación verbal y devuelve la
        directiva exacta para que J.A.R.V.I.S. pronuncie SOLO la advertencia/pregunta previa.
        """
        with self._lock:
            self._release_blocking_locked(False)
            self._pending = {
                "type": "async_action",
                "warning_prompt": warning_prompt,
                "execute_fn": execute_fn,
                "clean_done_fn": clean_done_fn,
                "cancel_message": cancel_message,
                "expires_at": time.time() + self.ttl_seconds,
                "event": None,
                "decision": False,
            }
        return (
            f"CONFIRMACIÓN POR VOZ REQUERIDA ANTES DE EJECUTAR: No se ejecutó la acción todavía. "
            f"Dile al usuario exactamente esta advertencia breve y espera su respuesta por voz: \"{warning_prompt}\""
        )

    def request_blocking_voice_confirmation(
        self,
        risk_reason: str,
        speak_and_open_mic_fn: Callable[[str], None],
        timeout_sec: float = 28.0,
    ) -> bool:
        """
        Confirmación bloqueante SOLO POR VOZ (sin tarjetas ni ventanas) para hilos como ComputerAgent.
        """
        ev = threading.Event()
        prompt = f"Señor, esta acción requiere su confirmación: {risk_reason}. ¿Desea que continúe?"
        entry = {
            "type": "blocking_event",
            "warning_prompt": prompt,
            "execute_fn": None,
            "clean_done_fn": None,
            "cancel_message": "Acción cancelada, Señor.",
            "expires_at": time.time() + timeout_sec,
            "event": ev,
            "decision": False,
        }
        with self._lock:
            self._release_blocking_locked(False)
            self._pending = entry

        speak_and_open_mic_fn(prompt)
        ev.wait(timeout=timeout_sec)

        with self._lock:
            approved = bool(entry.get("decision", False))
            if self._pending is entry:
                self._pending = None
        return approved

    def try_resolve_with_voice(self, spoken_text: str) -> Tuple[bool, Optional[str]]:
        """
        Procesa la respuesta de voz si hay una confirmación pendiente.
        Retorna `(handled, final_message_to_speak)`:
          - Si el usuario confirma ("hazlo de todos modos" / "sí"): ejecuta `execute_fn()` y devuelve
            SOLO el mensaje limpio de confirmación (o el mensaje de error si falló), SIN ningún warning.
          - Si el usuario cancela ("no" / "cancela"): limpia y devuelve `cancel_message`.
          - Si el usuario dijo otro comando distinto: limpia el pendiente y retorna `(False, None)`
            para que J.A.R.V.I.S. procese el nuevo comando normalmente.
        """
        if not self.has_pending():
            return False, None

        verdict = self.classify_voice_reply(spoken_text)
        if verdict == "unrelated":
            self.clear()
            return False, None

        with self._lock:
            pending = self._pending
            self._pending = None

        if pending is None:
            return False, None

        # Caso 1: Hilo bloqueante (ej. ComputerAgent) esperando respuesta verbal
        if pending.get("type") == "blocking_event" and pending.get("event") is not None:
            approved = verdict == "confirm"
            pending["decision"] = approved
            pending["event"].set()
            if approved:
                return True, "Confirmado, Señor. Continuando."
            return True, pending.get("cancel_message", "Acción cancelada, Señor.")

        # Caso 2: Acción directa diferida (ej. subir brillo con batería baja, bloquear PC, etc.)
        if verdict == "cancel":
            return True, pending.get("cancel_message", "Entendido, Señor. Acción cancelada.")

        # Ejecución confirmada: CERO warnings posteriores
        exec_fn = pending.get("execute_fn")
        clean_done_fn = pending.get("clean_done_fn")
        try:
            raw_res = exec_fn() if exec_fn else "Éxito."
        except Exception as ex:
            logger.error(f"Error al ejecutar acción confirmada por voz: {ex}")
            return True, f"Señor, no se pudo completar la acción ({type(ex).__name__})."

        raw_str = str(raw_res or "").strip()
        if raw_str.lower().startswith("error:"):
            # Si falló el dispositivo/hardware, informar únicamente el error limpio
            clean_err = re.sub(r"^error:\s*", "", raw_str, flags=re.IGNORECASE).strip()
            return True, f"Señor, {clean_err[0].lower() + clean_err[1:] if len(clean_err) > 1 else clean_err}"

        if clean_done_fn:
            return True, clean_done_fn(raw_str)
        clean_ok = re.sub(r"^éxito:\s*", "", raw_str, flags=re.IGNORECASE).strip()
        return True, f"Hecho, Señor. {clean_ok}"

    # ---------------- Reglas Preventivas sobre PC y Dispositivos ----------------

    def evaluate_pc_action(
        self,
        action: str,
        value: Optional[float],
        pc_controller: Any,
        address_title: str = "Señor",
    ) -> Optional[str]:
        """
        Revisa si una acción sobre la PC amerita warning/confirmación previa por voz.
        Si requiere warning, registra la acción y devuelve la directiva para el LLM;
        si es segura, devuelve `None` para ejecutarla al instante.
        """
        act = str(action or "").strip().lower()
        val_num = None
        if value is not None:
            try:
                val_num = float(value)
            except Exception:
                val_num = None

        # 1. Subir brillo cuando hay poca batería (y desconectada de corriente)
        if act in ("brightness_set", "set_brightness", "brillo", "brightness_up", "subir_brillo"):
            cur_b = pc_controller.get_brightness()
            if cur_b is None:
                # Dejar que execute_pc_action devuelva de inmediato el error limpio de pantalla sin soporte
                return None

            if act in ("brightness_up", "subir_brillo"):
                step = abs(int(round(val_num))) if val_num is not None and val_num != 0 else 15
                target_b = min(100, cur_b + step)
            else:
                target_b = max(5, min(100, int(round(val_num if val_num is not None else 70))))

            if target_b > cur_b:
                bat = pc_controller.get_battery_info()
                cfg = pc_controller.config_getter() or {}
                low_bat_th = int(cfg.get("low_battery_warn_pct", 25) or 25)
                if bat.get("has_battery") and (not bat.get("plugged_in")) and int(bat.get("percent", 100)) <= low_bat_th:
                    bat_pct = int(bat["percent"])
                    return self.register_pending_action(
                        warning_prompt=(
                            f"{address_title}, la batería está al {bat_pct}% y desconectada. "
                            f"¿Desea que suba el brillo al {target_b}% de todos modos?"
                        ),
                        execute_fn=lambda t=target_b: pc_controller.execute_pc_action("brightness_set", t),
                        clean_done_fn=lambda _res, t=target_b, ttl=address_title: f"Hecho, {ttl}. Brillo ajustado al {t}%.",
                        cancel_message=f"Entendido, {address_title}. Mantengo el brillo en {cur_b}%.",
                    )

        # 2. Subir volumen a nivel muy alto (>= 85%) desde un volumen moderado (< 75%)
        if act in ("volume_set", "set_volume", "volumen", "volume_up", "subir_volumen"):
            try:
                cur_v, _ = pc_controller.get_volume()
            except Exception:
                return None

            if act in ("volume_up", "subir_volumen"):
                step = abs(int(round(val_num))) if val_num is not None and val_num != 0 else 10
                target_v = min(100, cur_v + step)
            else:
                target_v = max(0, min(100, int(round(val_num if val_num is not None else 50))))

            if target_v >= 85 and cur_v < 75:
                return self.register_pending_action(
                    warning_prompt=(
                        f"{address_title}, eso subirá el volumen al {target_v}%, un nivel bastante alto. "
                        f"¿Confirma ajustarlo de todos modos?"
                    ),
                    execute_fn=lambda t=target_v: pc_controller.execute_pc_action("volume_set", t),
                    clean_done_fn=lambda _res, t=target_v, ttl=address_title: f"Hecho, {ttl}. Volumen ajustado al {t}%.",
                    cancel_message=f"Entendido, {address_title}. Mantengo el volumen en {cur_v}%.",
                )

        # 3. Bloquear estación de trabajo
        if act in ("lock_pc", "bloquear_pc", "bloquear_pantalla"):
            return self.register_pending_action(
                warning_prompt=f"{address_title}, ¿confirma que desea bloquear la pantalla de la PC ahora?",
                execute_fn=lambda: pc_controller.execute_pc_action("lock_pc"),
                clean_done_fn=lambda _res, ttl=address_title: f"Confirmado, {ttl}. Pantalla bloqueada.",
                cancel_message=f"Entendido, {address_title}. No bloquearé la pantalla.",
            )

        return None

    def evaluate_hardware_action(
        self,
        target: str,
        action: str,
        value: Optional[Any],
        hardware_controller: Any,
        address_title: str = "Señor",
    ) -> Optional[str]:
        """
        Revisa acciones críticas sobre Impresora 3D o Traje de Iron Man (solo si el dispositivo
        está realmente conectado; si está desconectado, deja que el controlador reporte el error directo).
        """
        resolved = hardware_controller.resolve_target(target)
        act_norm = _strip_accents_lower(action)

        # Impresora 3D
        if resolved == "printer_3d":
            if not hardware_controller.is_physically_configured("printer_3d"):
                return None
            if "cancel" in act_norm or "deten" in act_norm:
                return self.register_pending_action(
                    warning_prompt=(
                        f"{address_title}, cancelar la impresión 3D detendrá la pieza en curso de forma definitiva. "
                        f"¿Confirma cancelarla?"
                    ),
                    execute_fn=lambda: hardware_controller.execute_command("printer_3d", "cancel", value),
                    clean_done_fn=lambda _res, ttl=address_title: f"Hecho, {ttl}. Impresión 3D cancelada.",
                    cancel_message=f"Entendido, {address_title}. La impresión 3D continúa.",
                )
            if ("preheat" in act_norm or "precalent" in act_norm or "calent" in act_norm) and value is not None:
                try:
                    temp_v = float(value)
                    if temp_v >= 245.0:
                        return self.register_pending_action(
                            warning_prompt=(
                                f"{address_title}, {int(temp_v)} grados supera el rango habitual de PLA. "
                                f"¿Desea precalentar la boquilla a {int(temp_v)} grados de todos modos?"
                            ),
                            execute_fn=lambda t=temp_v: hardware_controller.execute_command("printer_3d", "preheat", t),
                            clean_done_fn=lambda _res, t=temp_v, ttl=address_title: f"Hecho, {ttl}. Precalentando boquilla a {int(t)} grados.",
                        )
                except Exception:
                    pass

        # Protocolos de alta potencia del traje (solo si el traje está conectado)
        combined = f"{_strip_accents_lower(target)} {act_norm}"
        if any(k in combined for k in ("combat mode", "modo combate", "repulsor test", "prueba repulsores", "emergency off", "apagado emergencia")):
            if not hardware_controller.is_physically_configured("helmet"):
                return None
            label = "el modo combate del traje" if "combat" in combined or "combate" in combined else (
                "el corte de emergencia del traje" if "emergenc" in combined else "la prueba de repulsores al máximo"
            )
            return self.register_pending_action(
                warning_prompt=f"{address_title}, está por activar {label}. ¿Confirma la orden?",
                execute_fn=lambda: hardware_controller.execute_command(target, action, value),
                clean_done_fn=lambda _res, lbl=label, ttl=address_title: f"Hecho, {ttl}. Se activó {lbl}.",
            )

        return None


# ==============================================================================
# 2. MOTOR DE CONCIENCIA PROACTIVA ("INICIATIVA PROPIA")
# ==============================================================================
class ProactiveAwarenessMonitor:
    """
    Monitor ligero y discreto que da iniciativa propia a J.A.R.V.I.S.:
      1. Resumen matutino la primera vez que detecta al usuario frente a la PC en la mañana.
      2. Aviso automático cuando finaliza una impresión 3D (o si entra en estado de error).
      3. Entrega educada de alertas de Temperatura / RAM / Batería crítica de la PC.
      4. Recordatorio de descanso si el usuario lleva horas seguidas programando o trabajando.
    """

    def __init__(
        self,
        config_getter: Callable[[], Dict[str, Any]],
        pc_controller: Any,
        hardware_controller: Any,
        schedule_manager: Any,
        can_speak_now_fn: Callable[[], bool],
        speak_proactive_fn: Callable[[str], None],
        state_filepath: str = PROACTIVE_STATE_FILE,
    ):
        self.config_getter = config_getter
        self.pc_controller = pc_controller
        self.hardware_controller = hardware_controller
        self.schedule_manager = schedule_manager
        self.can_speak_now_fn = can_speak_now_fn
        self.speak_proactive_fn = speak_proactive_fn
        self.state_filepath = state_filepath

        self._lock = threading.Lock()
        self._outbox: "queue.Queue[str]" = queue.Queue()
        self._running = False
        self._thread: Optional[threading.Thread] = None

        self._last_voice_activity_ts = 0.0
        self._last_tick_ts = time.time()
        self._continuous_active_sec = 0.0
        self._coding_detected_sec = 0.0
        self._next_break_threshold_sec = 7200.0  # Se sincroniza con config (default 120 min)

        self._prev_printer_state = self._read_initial_printer_state()
        self._last_printer_poll_ts = 0.0
        self._state = self._load_state()

    def _read_initial_printer_state(self) -> str:
        try:
            mod = self.hardware_controller.modules.get("printer_3d", {})
            return str(mod.get("state", {}).get("printer_state", "standby") or "standby").lower()
        except Exception:
            return "standby"

    def _load_state(self) -> Dict[str, Any]:
        if os.path.exists(self.state_filepath):
            try:
                with open(self.state_filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {"last_morning_brief_date": ""}

    def _save_state(self):
        try:
            with open(self.state_filepath, "w", encoding="utf-8") as f:
                json.dump(self._state, f, indent=2, ensure_ascii=False)
        except Exception as ex:
            logger.debug(f"No se pudo guardar proactive_state.json: {ex}")

    def notify_user_voice_activity(self):
        """Llamado por el HUD cada vez que el micrófono detecta voz real del usuario."""
        self._last_voice_activity_ts = time.time()

    def enqueue_proactive_message(self, message: str):
        clean = str(message or "").replace("**", "").strip()
        if clean:
            self._outbox.put(clean)

    def start(self, poll_interval_sec: float = 15.0):
        if self._running:
            return
        self._running = True
        self._last_tick_ts = time.time()
        self._thread = threading.Thread(
            target=self._loop,
            args=(poll_interval_sec,),
            daemon=True,
            name="jarvis_proactive_awareness",
        )
        self._thread.start()

    def stop(self):
        self._running = False

    def _address_title(self) -> str:
        cfg = self.config_getter() or {}
        uname = str(cfg.get("user_name", "") or "").strip()
        utitle = str(cfg.get("user_title", "Señor") or "Señor").strip()
        if utitle.lower() in ("mi nombre", "nombre") and uname:
            return uname
        return utitle

    def _is_user_present_now(self, idle_sec: Optional[float] = None) -> bool:
        val_idle = get_user_idle_seconds() if idle_sec is None else float(idle_sec)
        recent_voice = (time.time() - self._last_voice_activity_ts) < 45.0
        return (val_idle < 45.0) or recent_voice

    # ---------------- Evaluadores Individuales (Testeables Determinísticamente) ----------------

    def check_morning_briefing(
        self,
        now_dt: Optional[datetime] = None,
        idle_sec: Optional[float] = None,
    ) -> Optional[str]:
        cfg = self.config_getter() or {}
        if not cfg.get("proactive_enabled", True) or not cfg.get("proactive_morning_brief", True):
            return None

        now = now_dt or datetime.now()
        if not (5 <= now.hour < 12):
            return None

        today_str = now.strftime("%Y-%m-%d")
        if self._state.get("last_morning_brief_date") == today_str:
            return None

        if not self._is_user_present_now(idle_sec=idle_sec):
            return None

        self._state["last_morning_brief_date"] = today_str
        self._save_state()

        title = self._address_title()
        hhmm = now.strftime("%H:%M")

        # Recordatorios activos para hoy
        active_scheds = [
            s for s in (self.schedule_manager.list_all() if self.schedule_manager else [])
            if s.get("enabled", True)
        ]
        if active_scheds:
            top_titles = ", ".join(
                f"{s.get('title', 'Recordatorio')} ({s.get('time_hhmm', '')})".strip()
                for s in active_scheds[:3]
            )
            agenda_part = f"Tiene {len(active_scheds)} programación{'es' if len(active_scheds) != 1 else ''} activa{'s' if len(active_scheds) != 1 else ''}: {top_titles}."
        else:
            agenda_part = "No tiene recordatorios pendientes por ahora."

        # Estado rápido de batería / PC
        bat = self.pc_controller.get_battery_info() if self.pc_controller else {}
        if bat.get("has_battery") and not bat.get("plugged_in") and int(bat.get("percent", 100)) <= 30:
            pc_part = f"Su batería está al {bat['percent']}%, por si desea conectar el cargador."
        else:
            pc_part = "Todos los sistemas de su estación operan con normalidad."

        msg = f"Buenos días, {title}. Son las {hhmm}. {agenda_part} {pc_part}"
        return msg

    def check_3d_printer_transition(self, poll_network: bool = True) -> Optional[str]:
        cfg = self.config_getter() or {}
        if not cfg.get("proactive_enabled", True):
            return None

        mod = self.hardware_controller.modules.get("printer_3d") if self.hardware_controller else None
        if not mod:
            return None

        # Si hay impresora Moonraker/OctoPrint configurada, consultar su estado cada >=20s
        now_ts = time.time()
        if (
            poll_network
            and self.hardware_controller.is_physically_configured("printer_3d")
            and str(mod.get("transport", "sim")).lower() in ("moonraker", "octoprint")
            and (now_ts - self._last_printer_poll_ts >= 20.0)
        ):
            self._last_printer_poll_ts = now_ts
            try:
                self.hardware_controller._transmit_payload(mod, {"action": "status"})
            except Exception:
                pass

        cur_state = str(mod.get("state", {}).get("printer_state", "standby") or "standby").strip().lower()
        prog = float(mod.get("state", {}).get("progress_pct", 0.0) or 0.0)
        prev = self._prev_printer_state
        self._prev_printer_state = cur_state

        title = self._address_title()
        was_printing = prev in ("printing", "imprimiendo", "busy")
        is_finished = cur_state in ("complete", "completed", "finished", "done") or (
            was_printing and cur_state in ("standby", "operational", "ready") and prog >= 99.5
        )
        if was_printing and is_finished:
            return f"{title}, le informo que su impresión 3D ha finalizado y la pieza está lista para retirarse."

        if was_printing and cur_state in ("error", "fault", "offline"):
            return f"Atención, {title}: la impresora 3D reportó una interrupción durante la impresión."

        return None

    def check_continuous_work_break(
        self,
        dt_seconds: float,
        idle_sec: Optional[float] = None,
        active_window_title: Optional[str] = None,
    ) -> Optional[str]:
        cfg = self.config_getter() or {}
        if not cfg.get("proactive_enabled", True) or not cfg.get("proactive_break_reminder", True):
            return None

        base_min = max(30, int(cfg.get("proactive_break_minutes", 120) or 120))
        base_sec = float(base_min) * 60.0

        cur_idle = get_user_idle_seconds() if idle_sec is None else float(idle_sec)

        # Si el usuario descansó >= 15 minutos reales lejos del teclado/ratón, reiniciar contador continuo
        if cur_idle >= 900.0:
            self._continuous_active_sec = 0.0
            self._coding_detected_sec = 0.0
            self._next_break_threshold_sec = base_sec
            return None

        if self._continuous_active_sec == 0.0 and self._next_break_threshold_sec != base_sec:
            self._next_break_threshold_sec = base_sec

        # Solo acumular tiempo continuo si hubo actividad en los últimos 5 minutos
        if cur_idle < 300.0 and dt_seconds > 0:
            self._continuous_active_sec += dt_seconds
            win_t = (get_active_window_title() if active_window_title is None else active_window_title).lower()
            if any(k in win_t for k in CODING_KEYWORDS):
                self._coding_detected_sec += dt_seconds

        if self._continuous_active_sec >= self._next_break_threshold_sec:
            hours = self._continuous_active_sec / 3600.0
            # Posponer siguiente recordatorio 60 minutos si decide seguir trabajando
            self._next_break_threshold_sec = self._continuous_active_sec + 3600.0
            title = self._address_title()

            if hours >= 1.95 and abs(hours - round(hours)) < 0.2:
                dur_txt = f"{int(round(hours))} horas"
            elif self._continuous_active_sec >= 3600:
                dur_txt = f"{hours:.1f} horas"
            else:
                dur_txt = f"{int(round(self._continuous_active_sec / 60.0))} minutos"

            is_coding = self._coding_detected_sec >= (self._continuous_active_sec * 0.30)
            activity_lbl = "programando" if is_coding else "trabajando frente a la PC"
            return (
                f"{title}, lleva {dur_txt} seguidas {activity_lbl} sin pausa. "
                f"Le sugiero descansar la vista y estirar las piernas unos minutos."
            )

        return None

    def evaluate_cycle(self):
        now = time.time()
        dt = max(0.0, min(60.0, now - self._last_tick_ts))
        self._last_tick_ts = now

        m1 = self.check_morning_briefing()
        if m1:
            self.enqueue_proactive_message(m1)

        m2 = self.check_3d_printer_transition(poll_network=True)
        if m2:
            self.enqueue_proactive_message(m2)

        m3 = self.check_continuous_work_break(dt_seconds=dt)
        if m3:
            self.enqueue_proactive_message(m3)

        self.flush_outbox_if_quiet()

    def flush_outbox_if_quiet(self) -> bool:
        if self._outbox.empty():
            return False
        if not self.can_speak_now_fn():
            return False
        try:
            msg = self._outbox.get_nowait()
        except queue.Empty:
            return False
        self.speak_proactive_fn(msg)
        return True

    def _loop(self, poll_interval_sec: float):
        time.sleep(4.0)
        while self._running:
            try:
                self.evaluate_cycle()
            except Exception as ex:
                logger.debug(f"Ciclo proactivo omitido: {ex}")

            end_t = time.time() + max(3.0, float(poll_interval_sec))
            while self._running and time.time() < end_t:
                time.sleep(1.0)
                if not self._outbox.empty():
                    try:
                        self.flush_outbox_if_quiet()
                    except Exception:
                        pass
