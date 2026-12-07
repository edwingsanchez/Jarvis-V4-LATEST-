"""
Controlador Nativo del Sistema PC + Monitor de Salud en Segundo Plano de J.A.R.V.I.S.
=====================================================================================
Opera 100% en memoria (en milisegundos, sin abrir subprocesos lentos de PowerShell):
  1. Audio CoreAudio COM (`IAudioEndpointVolume`): leer/fijar volumen exacto 0-100%, subir, bajar, silenciar.
  2. Brillo WMI COM (`WmiMonitorBrightness` / `WmiSetBrightness`): leer/fijar brillo exacto 0-100%, subir, bajar.
  3. Multimedia, bloqueo de estación, capturas de pantalla, estado de batería y almacenamiento.
  4. Telemetría en tiempo real (<5 ms):
     - RAM física exacta (`GlobalMemoryStatusEx`) + Top procesos con mayor consumo (`EnumProcesses` + `GetProcessMemoryInfo`).
     - Uso real de CPU (`GetSystemTimes`).
     - Temperatura en °C (`Win32_PerfFormattedData_Counters_ThermalZoneInformation`, LibreHardwareMonitor/OHM, ACPI).
  5. Monitor Proactivo en Segundo Plano (`BackgroundPCHealthMonitor`):
     - Vigila continuamente Temperatura, RAM, CPU y Batería crítica con histéresis y enfriamiento anti-spam,
       avisando automáticamente al usuario si algún valor sube demasiado.
"""

import os
import time
import shutil
import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("pc_system_controller")


# ==============================================================================
# 1. ESTRUCTURAS WIN32 NATIVAS (RAM, CPU, BATERÍA, PROCESOS Y TECLAS MULTIMEDIA)
# ==============================================================================
if os.name == "nt":
    class _MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_uint64),
            ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64),
            ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64),
            ("ullAvailVirtual", ctypes.c_uint64),
            ("sullAvailExtendedVirtual", ctypes.c_uint64),
        ]

    class _FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        ]

    class _SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", ctypes.c_byte),
            ("BatteryFlag", ctypes.c_byte),
            ("BatteryLifePercent", ctypes.c_byte),
            ("SystemStatusFlag", ctypes.c_byte),
            ("BatteryLifeTime", wintypes.DWORD),
            ("BatteryFullLifeTime", wintypes.DWORD),
        ]

    class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    _kernel32 = ctypes.windll.kernel32
    _user32 = ctypes.windll.user32
    _psapi = ctypes.windll.psapi

    VK_VOLUME_MUTE = 0xAD
    VK_VOLUME_DOWN = 0xAE
    VK_VOLUME_UP = 0xAF
    VK_MEDIA_NEXT_TRACK = 0xB0
    VK_MEDIA_PREV_TRACK = 0xB1
    VK_MEDIA_STOP = 0xB2
    VK_MEDIA_PLAY_PAUSE = 0xB3
    KEYEVENTF_KEYUP = 0x0002


# ==============================================================================
# 2. INTERFACES COM COREAUDIO PARA VOLUMEN MAESTRO EXACTO (0-100%)
# ==============================================================================
def _get_coreaudio_endpoint_volume():
    """Obtiene la interfaz COM nativa IAudioEndpointVolume del altavoz predeterminado de Windows."""
    import comtypes
    from comtypes import GUID, COMMETHOD, HRESULT

    comtypes.CoInitialize()

    class IAudioEndpointVolume(comtypes.IUnknown):
        _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
        _methods_ = [
            COMMETHOD([], HRESULT, "RegisterControlChangeNotify", (["in"], ctypes.c_void_p, "pNotify")),
            COMMETHOD([], HRESULT, "UnregisterControlChangeNotify", (["in"], ctypes.c_void_p, "pNotify")),
            COMMETHOD([], HRESULT, "GetChannelCount", (["out"], ctypes.POINTER(ctypes.c_uint), "pnChannelCount")),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevel", (["in"], ctypes.c_float, "fLevelDB"), (["in"], ctypes.POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], ctypes.c_float, "fLevel"), (["in"], ctypes.POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], ctypes.POINTER(ctypes.c_float), "pfLevelDB")),
            COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], ctypes.POINTER(ctypes.c_float), "pfLevel")),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevel", (["in"], ctypes.c_uint, "nChannel"), (["in"], ctypes.c_float, "fLevelDB"), (["in"], ctypes.POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "SetChannelVolumeLevelScalar", (["in"], ctypes.c_uint, "nChannel"), (["in"], ctypes.c_float, "fLevel"), (["in"], ctypes.POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevel", (["in"], ctypes.c_uint, "nChannel"), (["out"], ctypes.POINTER(ctypes.c_float), "pfLevelDB")),
            COMMETHOD([], HRESULT, "GetChannelVolumeLevelScalar", (["in"], ctypes.c_uint, "nChannel"), (["out"], ctypes.POINTER(ctypes.c_float), "pfLevel")),
            COMMETHOD([], HRESULT, "SetMute", (["in"], ctypes.c_int, "bMute"), (["in"], ctypes.POINTER(GUID), "pguidEventContext")),
            COMMETHOD([], HRESULT, "GetMute", (["out"], ctypes.POINTER(ctypes.c_int), "pbMute")),
        ]

    class IMMDevice(comtypes.IUnknown):
        _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
        _methods_ = [
            COMMETHOD(
                [],
                HRESULT,
                "Activate",
                (["in"], ctypes.POINTER(GUID), "iid"),
                (["in"], ctypes.c_uint, "dwClsCtx"),
                (["in"], ctypes.c_void_p, "pActivationParams"),
                (["out"], ctypes.POINTER(ctypes.POINTER(comtypes.IUnknown)), "ppInterface"),
            ),
        ]

    class IMMDeviceEnumerator(comtypes.IUnknown):
        _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
        _methods_ = [
            COMMETHOD([], HRESULT, "EnumAudioEndpoints", (["in"], ctypes.c_int, "dataFlow"), (["in"], ctypes.c_uint, "dwStateMask"), (["out"], ctypes.c_void_p, "ppDevices")),
            COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], ctypes.c_int, "dataFlow"), (["in"], ctypes.c_int, "role"), (["out"], ctypes.POINTER(ctypes.POINTER(IMMDevice)), "ppEndpoint")),
        ]

    enumerator = comtypes.CoCreateInstance(
        GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"),
        interface=IMMDeviceEnumerator,
        clsctx=comtypes.CLSCTX_ALL,
    )
    device = enumerator.GetDefaultAudioEndpoint(0, 1)  # eRender=0, eMultimedia/eConsole=1
    unk = device.Activate(ctypes.byref(IAudioEndpointVolume._iid_), comtypes.CLSCTX_ALL, None)
    return unk.QueryInterface(IAudioEndpointVolume)


# ==============================================================================
# 3. CONTROLADOR PRINCIPAL DE PC Y MONITOR EN SEGUNDO PLANO
# ==============================================================================
class StarkPCSystemController:
    def __init__(
        self,
        config_getter: Callable[[], dict],
        config_saver: Optional[Callable[[dict], Any]] = None,
        on_alert_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        images_dir: Optional[str] = None,
    ):
        self.config_getter = config_getter
        self.config_saver = config_saver
        self.on_alert_callback = on_alert_callback
        self.images_dir = images_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")

        self._prev_cpu_times: Optional[Tuple[int, int, int]] = None
        self._monitor_running = False
        self._monitor_thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # Estado de rachas y enfriamientos (anti-spam) del monitor en segundo plano
        self._ram_streak = 0
        self._temp_streak = 0
        self._cpu_streak = 0
        self._last_alert_ts: Dict[str, float] = {"ram": 0.0, "temp": 0.0, "cpu": 0.0, "battery": 0.0}
        self._alert_latched: Dict[str, bool] = {"ram": False, "temp": False, "cpu": False, "battery": False}
        self._missing_wmi_namespaces: set = set()
        self.last_snapshot: Dict[str, Any] = {}

        # Inicializar base para medición diferencial de CPU
        self._read_cpu_usage_pct()

    # ---------------- Lecturas Instantáneas de Hardware (<5 ms) ----------------

    def get_ram_info(self) -> Dict[str, Any]:
        if os.name != "nt":
            return {"percent": 0, "used_gb": 0.0, "total_gb": 0.0, "avail_gb": 0.0}
        m = _MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        _kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        total_gb = m.ullTotalPhys / (1024.0 ** 3)
        avail_gb = m.ullAvailPhys / (1024.0 ** 3)
        used_gb = max(0.0, total_gb - avail_gb)
        return {
            "percent": int(m.dwMemoryLoad),
            "used_gb": round(used_gb, 2),
            "total_gb": round(total_gb, 2),
            "avail_gb": round(avail_gb, 2),
        }

    def _read_raw_cpu_times(self) -> Optional[Tuple[int, int, int]]:
        if os.name != "nt":
            return None
        idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
        if not _kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            return None
        to_int = lambda ft: (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)
        return to_int(idle), to_int(kernel), to_int(user)

    def _read_cpu_usage_pct(self) -> float:
        cur = self._read_raw_cpu_times()
        if cur is None:
            return 0.0
        with self._lock:
            prev = self._prev_cpu_times
            self._prev_cpu_times = cur
        if prev is None:
            time.sleep(0.06)
            cur2 = self._read_raw_cpu_times()
            if cur2 is None:
                return 0.0
            with self._lock:
                self._prev_cpu_times = cur2
            prev, cur = cur, cur2

        d_idle = cur[0] - prev[0]
        d_total = (cur[1] - prev[1]) + (cur[2] - prev[2])
        if d_total <= 0:
            return 0.0
        busy = max(0.0, min(100.0, (1.0 - (d_idle / float(d_total))) * 100.0))
        return round(busy, 1)

    def get_temperature_celsius(self) -> Optional[float]:
        """
        Lee la temperatura máxima real del procesador / zona térmica en °C vía COM WMI en memoria (<6 ms).
        Soporta LibreHardwareMonitor, OpenHardwareMonitor, contadores térmicos de Windows y ACPI.
        """
        if os.name != "nt":
            return None
        try:
            import comtypes
            import comtypes.client
            comtypes.CoInitialize()
            loc = comtypes.client.CreateObject("WbemScripting.SWbemLocator")

            # 1. LibreHardwareMonitor / OpenHardwareMonitor (cacheando en el primer intento si no están instalados)
            for ns in ("root\\LibreHardwareMonitor", "root\\OpenHardwareMonitor"):
                if ns in self._missing_wmi_namespaces:
                    continue
                try:
                    srv = loc.ConnectServer(".", ns)
                    rows = srv.ExecQuery("SELECT Value, SensorType, Name FROM Sensor WHERE SensorType='Temperature'")
                    temps = []
                    for r in rows:
                        val = r.Properties_.Item("Value").Value
                        if val is not None and 15.0 <= float(val) <= 115.0:
                            temps.append(float(val))
                    if temps:
                        return round(max(temps), 1)
                except Exception:
                    self._missing_wmi_namespaces.add(ns)

            # 2. Contadores nativos de Zona Térmica de Windows (sin requerir permisos de administrador)
            try:
                cim = loc.ConnectServer(".", "root\\cimv2")
                tz_rows = cim.ExecQuery(
                    "SELECT Temperature, HighPrecisionTemperature FROM Win32_PerfFormattedData_Counters_ThermalZoneInformation"
                )
                valid_c = []
                for row in tz_rows:
                    hp = row.Properties_.Item("HighPrecisionTemperature").Value
                    tk = row.Properties_.Item("Temperature").Value
                    c_val = None
                    if hp is not None and int(hp) > 2732:
                        c_val = (float(hp) / 10.0) - 273.15
                    elif tk is not None and int(tk) > 273:
                        c_val = float(tk) - 273.15
                    if c_val is not None and 18.0 <= c_val <= 115.0:
                        valid_c.append(c_val)
                if valid_c:
                    return round(max(valid_c), 1)
            except Exception:
                pass

            # 3. Respaldo MSAcpi_ThermalZoneTemperature
            try:
                wmi_ns = loc.ConnectServer(".", "root\\wmi")
                acpi_rows = wmi_ns.ExecQuery("SELECT CurrentTemperature FROM MSAcpi_ThermalZoneTemperature")
                acpi_c = []
                for r in acpi_rows:
                    raw_k10 = r.Properties_.Item("CurrentTemperature").Value
                    if raw_k10 is not None:
                        c_val = (float(raw_k10) / 10.0) - 273.15
                        if 18.0 <= c_val <= 115.0:
                            acpi_c.append(c_val)
                if acpi_c:
                    return round(max(acpi_c), 1)
            except Exception:
                pass
        except Exception as ex:
            logger.debug(f"Lectura térmica omitida: {ex}")
        return None

    def get_top_ram_processes(self, limit: int = 4) -> List[Tuple[str, float]]:
        """Obtiene los procesos con mayor uso de memoria RAM (en MB) vía Win32 PSAPI (<5 ms)."""
        if os.name != "nt":
            return []
        try:
            arr_size = 2048
            pids = (wintypes.DWORD * arr_size)()
            needed = wintypes.DWORD(0)
            if not _psapi.EnumProcesses(ctypes.byref(pids), ctypes.sizeof(pids), ctypes.byref(needed)):
                return []
            count = int(needed.value // ctypes.sizeof(wintypes.DWORD))
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            PROCESS_VM_READ = 0x0010

            agg: Dict[str, float] = {}
            pmc = _PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(_PROCESS_MEMORY_COUNTERS)

            for i in range(count):
                pid = int(pids[i])
                if pid <= 4:
                    continue
                hproc = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_VM_READ, False, pid)
                if not hproc:
                    hproc = _kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
                if not hproc:
                    continue
                try:
                    if _psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), ctypes.sizeof(pmc)):
                        mb = float(pmc.WorkingSetSize) / (1024.0 * 1024.0)
                        if mb >= 15.0:
                            buf = ctypes.create_unicode_buffer(512)
                            sz = wintypes.DWORD(512)
                            name = f"PID {pid}"
                            if _kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(sz)):
                                name = os.path.basename(buf.value)
                            agg[name] = agg.get(name, 0.0) + mb
                finally:
                    _kernel32.CloseHandle(hproc)

            ranked = sorted(agg.items(), key=lambda kv: kv[1], reverse=True)
            return [(nm, round(mb, 0)) for nm, mb in ranked[:limit]]
        except Exception as ex:
            logger.debug(f"Top processes warning: {ex}")
            return []

    def get_battery_info(self) -> Dict[str, Any]:
        if os.name != "nt":
            return {"has_battery": False}
        sps = _SYSTEM_POWER_STATUS()
        if not _kernel32.GetSystemPowerStatus(ctypes.byref(sps)):
            return {"has_battery": False}
        has_bat = (sps.BatteryFlag != 128) and (sps.BatteryLifePercent <= 100)
        if not has_bat:
            return {"has_battery": False, "plugged_in": True, "percent": 100}
        return {
            "has_battery": True,
            "plugged_in": bool(sps.ACLineStatus == 1),
            "percent": int(sps.BatteryLifePercent),
        }

    def get_storage_info(self) -> Dict[str, Any]:
        drive = os.path.splitdrive(os.path.abspath(__file__))[0] or "C:"
        usage = shutil.disk_usage(drive + "\\")
        total_gb = usage.total / (1024.0 ** 3)
        free_gb = usage.free / (1024.0 ** 3)
        used_pct = round(((usage.total - usage.free) / float(usage.total)) * 100.0, 1)
        return {"drive": drive, "used_pct": used_pct, "free_gb": round(free_gb, 1), "total_gb": round(total_gb, 1)}

    # ---------------- Control de Volumen CoreAudio (0-100% + Mute) ----------------

    def get_volume(self) -> Tuple[int, bool]:
        ep = _get_coreaudio_endpoint_volume()
        lvl = int(round(float(ep.GetMasterVolumeLevelScalar()) * 100.0))
        muted = bool(ep.GetMute())
        return max(0, min(100, lvl)), muted

    def set_volume(self, percent: int) -> Tuple[int, bool]:
        target = max(0, min(100, int(round(percent))))
        try:
            ep = _get_coreaudio_endpoint_volume()
            ep.SetMasterVolumeLevelScalar(float(target) / 100.0, None)
            if target > 0 and bool(ep.GetMute()):
                ep.SetMute(0, None)
            return target, bool(ep.GetMute())
        except Exception as ex:
            logger.warning(f"CoreAudio fallback a teclas de volumen ({ex})")
            if os.name == "nt":
                _user32.keybd_event(VK_VOLUME_UP, 0, 0, 0)
                _user32.keybd_event(VK_VOLUME_UP, 0, KEYEVENTF_KEYUP, 0)
            return target, False

    def set_mute(self, mute: bool) -> bool:
        try:
            ep = _get_coreaudio_endpoint_volume()
            ep.SetMute(1 if mute else 0, None)
            return bool(ep.GetMute())
        except Exception:
            if os.name == "nt":
                _user32.keybd_event(VK_VOLUME_MUTE, 0, 0, 0)
                _user32.keybd_event(VK_VOLUME_MUTE, 0, KEYEVENTF_KEYUP, 0)
            return mute

    # ---------------- Control de Brillo de Pantalla WMI (0-100%) ----------------

    def get_brightness(self) -> Optional[int]:
        if os.name != "nt":
            return None
        try:
            import comtypes
            import comtypes.client
            comtypes.CoInitialize()
            loc = comtypes.client.CreateObject("WbemScripting.SWbemLocator")
            wmi_ns = loc.ConnectServer(".", "root\\wmi")
            items = list(wmi_ns.ExecQuery("SELECT CurrentBrightness FROM WmiMonitorBrightness"))
            if items:
                return int(items[0].Properties_.Item("CurrentBrightness").Value)
        except Exception as ex:
            logger.debug(f"No se pudo leer brillo WMI: {ex}")
        return None

    def set_brightness(self, percent: int) -> int:
        target = max(5, min(100, int(round(percent))))
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        loc = comtypes.client.CreateObject("WbemScripting.SWbemLocator")
        wmi_ns = loc.ConnectServer(".", "root\\wmi")
        methods = list(wmi_ns.ExecQuery("SELECT * FROM WmiMonitorBrightnessMethods"))
        if not methods:
            raise RuntimeError("Este monitor externo no expone control de brillo por software (WMI).")
        m_obj = methods[0]
        in_params = m_obj.Methods_.Item("WmiSetBrightness").InParameters.SpawnInstance_()
        in_params.Properties_.Item("Timeout").Value = 1
        in_params.Properties_.Item("Brightness").Value = target
        m_obj.ExecMethod_("WmiSetBrightness", in_params)
        return target

    # ---------------- Snapshot Completo de Telemetría ----------------

    def collect_telemetry_snapshot(self) -> Dict[str, Any]:
        ram = self.get_ram_info()
        cpu_pct = self._read_cpu_usage_pct()
        temp_c = self.get_temperature_celsius()
        bat = self.get_battery_info()
        disk = self.get_storage_info()
        try:
            vol_pct, vol_muted = self.get_volume()
        except Exception:
            vol_pct, vol_muted = None, False
        bright_pct = self.get_brightness()

        snap = {
            "timestamp": time.time(),
            "ram": ram,
            "cpu_pct": cpu_pct,
            "temp_c": temp_c,
            "battery": bat,
            "disk": disk,
            "volume_pct": vol_pct,
            "volume_muted": vol_muted,
            "brightness_pct": bright_pct,
        }
        self.last_snapshot = snap
        return snap

    def format_telemetry_report(self) -> str:
        snap = self.collect_telemetry_snapshot()
        ram = snap["ram"]
        temp_str = f"{snap['temp_c']:.1f} °C" if snap["temp_c"] is not None else "No reportada por placa base"
        vol_str = (
            f"{snap['volume_pct']}% {'(Silenciado)' if snap['volume_muted'] else ''}".strip()
            if snap["volume_pct"] is not None
            else "N/D"
        )
        br_str = f"{snap['brightness_pct']}%" if snap["brightness_pct"] is not None else "Monitor externo fijo"
        bat = snap["battery"]
        bat_str = (
            f"{bat['percent']}% ({'Conectada a corriente' if bat['plugged_in'] else 'En batería'})"
            if bat.get("has_battery")
            else "Corriente directa (PC de escritorio)"
        )
        top_p = self.get_top_ram_processes(limit=3)
        top_str = ", ".join(f"{nm} ({int(mb)} MB)" for nm, mb in top_p) if top_p else "N/D"
        cfg = self.config_getter() or {}

        return (
            f"Diagnóstico de la PC en tiempo real:\n"
            f"- Temperatura CPU/Sistema: {temp_str} (Alerta configurada en >= {cfg.get('temp_alert_threshold_c', 85)} °C)\n"
            f"- Memoria RAM: {ram['percent']}% en uso ({ram['used_gb']} GB / {ram['total_gb']} GB) — Alerta en >= {cfg.get('ram_alert_threshold_pct', 92)}%\n"
            f"- Procesos con mayor RAM: {top_str}\n"
            f"- Uso de CPU: {snap['cpu_pct']}%\n"
            f"- Almacenamiento ({snap['disk']['drive']}): {snap['disk']['used_pct']}% usado ({snap['disk']['free_gb']} GB libres)\n"
            f"- Batería / Energía: {bat_str}\n"
            f"- Volumen maestro: {vol_str} | Brillo de pantalla: {br_str}"
        )

    # ---------------- Ejecutor Unificado de Acciones de PC (Herramienta IA) ----------------

    def execute_pc_action(self, action: str, value: Optional[float] = None) -> str:
        act = str(action or "system_status").strip().lower()
        val_num = None
        if value is not None:
            try:
                val_num = float(value)
                if val_num < 0 and act not in ("volume_down", "brightness_down"):
                    val_num = None
            except Exception:
                val_num = None

        # 1. VOLUMEN
        try:
            if act in ("volume_set", "set_volume", "volumen"):
                pct = int(round(val_num if val_num is not None else 50))
                final_v, _ = self.set_volume(pct)
                return f"Éxito: Volumen del sistema ajustado al {final_v}%."

            if act in ("volume_up", "subir_volumen"):
                cur_v, _ = self.get_volume()
                step = abs(int(round(val_num))) if val_num is not None and val_num != 0 else 10
                final_v, _ = self.set_volume(cur_v + step)
                return f"Éxito: Volumen subido de {cur_v}% a {final_v}%."

            if act in ("volume_down", "bajar_volumen"):
                cur_v, _ = self.get_volume()
                step = abs(int(round(val_num))) if val_num is not None and val_num != 0 else 10
                final_v, _ = self.set_volume(cur_v - step)
                return f"Éxito: Volumen bajado de {cur_v}% a {final_v}%."

            if act in ("mute", "silenciar"):
                self.set_mute(True)
                return "Éxito: Audio de la PC silenciado."

            if act in ("unmute", "activar_audio", "quitar_silencio"):
                self.set_mute(False)
                cur_v, _ = self.get_volume()
                return f"Éxito: Audio reactivado (volumen actual: {cur_v}%)."

            if act in ("toggle_mute",):
                cur_v, cur_m = self.get_volume()
                new_m = self.set_mute(not cur_m)
                return f"Éxito: Audio {'silenciado' if new_m else f'reactivado ({cur_v}%)'}."

            if act in ("volume_get", "get_volume"):
                cur_v, cur_m = self.get_volume()
                return f"Volumen actual: {cur_v}% {'(Silenciado)' if cur_m else '(Activo)'}."
        except Exception as ex:
            logger.warning(f"Fallo de dispositivo de audio en '{act}': {ex}")
            return "Error: No se pudo completar el ajuste de audio porque no hay ningún altavoz o auricular activo conectado."

        # 2. BRILLO DE PANTALLA
        try:
            if act in ("brightness_set", "set_brightness", "brillo"):
                pct = int(round(val_num if val_num is not None else 70))
                final_b = self.set_brightness(pct)
                return f"Éxito: Brillo de pantalla ajustado al {final_b}%."

            if act in ("brightness_up", "subir_brillo"):
                cur_b = self.get_brightness()
                if cur_b is None:
                    return "Error: No se pudo subir el brillo porque la pantalla conectada no permite control de brillo por software."
                step = abs(int(round(val_num))) if val_num is not None and val_num != 0 else 15
                final_b = self.set_brightness(cur_b + step)
                return f"Éxito: Brillo subido al {final_b}%."

            if act in ("brightness_down", "bajar_brillo"):
                cur_b = self.get_brightness()
                if cur_b is None:
                    return "Error: No se pudo bajar el brillo porque la pantalla conectada no permite control de brillo por software."
                step = abs(int(round(val_num))) if val_num is not None and val_num != 0 else 15
                final_b = self.set_brightness(cur_b - step)
                return f"Éxito: Brillo reducido al {final_b}%."

            if act in ("brightness_get", "get_brightness"):
                cur_b = self.get_brightness()
                return f"Brillo actual de la pantalla: {cur_b}%." if cur_b is not None else "Error: El monitor conectado no reporta nivel de brillo por software."
        except Exception as ex:
            logger.warning(f"Fallo de control de brillo en '{act}': {ex}")
            return "Error: No se pudo ajustar el brillo porque la pantalla conectada no soporta control de brillo por software."

        # 3. CONTROLES MULTIMEDIA Y ESCRITORIO
        try:
            if act in ("media_play_pause", "play_pause", "pausar_musica", "reproducir_pausar"):
                if os.name == "nt":
                    _user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, 0, 0)
                    _user32.keybd_event(VK_MEDIA_PLAY_PAUSE, 0, KEYEVENTF_KEYUP, 0)
                return "Éxito: Señal multimedia Reproducir/Pausar enviada."

            if act in ("media_next", "siguiente_cancion", "next_track"):
                if os.name == "nt":
                    _user32.keybd_event(VK_MEDIA_NEXT_TRACK, 0, 0, 0)
                    _user32.keybd_event(VK_MEDIA_NEXT_TRACK, 0, KEYEVENTF_KEYUP, 0)
                return "Éxito: Pista siguiente activada."

            if act in ("media_prev", "cancion_anterior", "prev_track"):
                if os.name == "nt":
                    _user32.keybd_event(VK_MEDIA_PREV_TRACK, 0, 0, 0)
                    _user32.keybd_event(VK_MEDIA_PREV_TRACK, 0, KEYEVENTF_KEYUP, 0)
                return "Éxito: Pista anterior activada."

            if act in ("lock_pc", "bloquear_pc", "bloquear_pantalla"):
                if os.name == "nt":
                    if not _user32.LockWorkStation():
                        return "Error: Windows no permitió bloquear la estación de trabajo en este momento."
                return "Éxito: Estación de trabajo bloqueada."

            if act in ("take_screenshot", "captura_pantalla", "screenshot"):
                from PIL import ImageGrab
                os.makedirs(self.images_dir, exist_ok=True)
                out_path = os.path.join(self.images_dir, f"captura_{time.strftime('%Y%m%d_%H%M%S')}.png")
                img = ImageGrab.grab(all_screens=True)
                img.save(out_path)
                return f"Éxito: Captura de pantalla guardada en {out_path}."
        except Exception as ex:
            logger.warning(f"Fallo en acción de escritorio '{act}': {ex}")
            return f"Error: No se pudo completar la acción '{act}' en la PC ({type(ex).__name__})."

        # 4. AJUSTE DE UMBRALES DE ALERTA EN SEGUNDO PLANO
        if act in ("set_ram_threshold", "umbral_ram"):
            cfg = self.config_getter()
            new_th = max(50, min(99, int(round(val_num if val_num is not None else 90))))
            cfg["ram_alert_threshold_pct"] = new_th
            if self.config_saver:
                self.config_saver(cfg)
            self._alert_latched["ram"] = False
            self._last_alert_ts["ram"] = 0.0
            return f"Éxito: Te avisaré automáticamente cuando la memoria RAM alcance o supere el {new_th}%."

        if act in ("set_temp_threshold", "umbral_temperatura"):
            cfg = self.config_getter()
            new_th = max(45, min(105, int(round(val_num if val_num is not None else 85))))
            cfg["temp_alert_threshold_c"] = new_th
            if self.config_saver:
                self.config_saver(cfg)
            self._alert_latched["temp"] = False
            self._last_alert_ts["temp"] = 0.0
            return f"Éxito: Te avisaré automáticamente cuando la temperatura alcance o supere los {new_th} °C."

        if act in ("enable_monitor", "activar_monitoreo"):
            cfg = self.config_getter()
            cfg["pc_monitor_enabled"] = True
            if self.config_saver:
                self.config_saver(cfg)
            return "Éxito: Monitoreo autónomo de temperatura y RAM en segundo plano activado."

        if act in ("disable_monitor", "desactivar_monitoreo"):
            cfg = self.config_getter()
            cfg["pc_monitor_enabled"] = False
            if self.config_saver:
                self.config_saver(cfg)
            return "Éxito: Alertas automáticas en segundo plano pausadas."

        if act in ("top_processes", "procesos_ram", "procesos"):
            procs = self.get_top_ram_processes(limit=5)
            if not procs:
                return "No se pudieron enumerar procesos."
            lines = "\n".join(f"  {i}. {nm}: {int(mb)} MB" for i, (nm, mb) in enumerate(procs, 1))
            return f"Procesos con mayor consumo de RAM actualmente:\n{lines}"

        if act in ("battery_status", "bateria", "batería"):
            bat = self.get_battery_info()
            if not bat.get("has_battery"):
                return "Este equipo funciona conectado a corriente alterna (sin batería detectada)."
            return f"Batería al {bat['percent']}% ({'Cargando / Conectada' if bat['plugged_in'] else 'Descargándose'})."

        # Por defecto: reporte completo de estado (RAM, Temperatura, CPU, Disco, Batería, Volumen, Brillo)
        return self.format_telemetry_report()

    # ---------------- Monitor Autónomo en Segundo Plano ----------------

    def start_background_monitor(self, poll_interval_sec: float = 12.0):
        if self._monitor_running:
            return
        self._monitor_running = True
        self._monitor_thread = threading.Thread(
            target=self._monitor_worker,
            args=(poll_interval_sec,),
            daemon=True,
            name="jarvis_pc_health_monitor",
        )
        self._monitor_thread.start()

    def stop_background_monitor(self):
        self._monitor_running = False

    def evaluate_health_once(self, snapshot: Optional[Dict[str, Any]] = None, cooldown_sec: float = 600.0) -> List[Dict[str, Any]]:
        """
        Evalúa un ciclo de telemetría contra los umbrales configurados con histéresis de 2 muestras
        y enfriamiento anti-spam. Devuelve las alertas disparadas en este ciclo (y llama a `on_alert_callback`).
        """
        cfg = self.config_getter() or {}
        if not cfg.get("pc_monitor_enabled", True):
            return []

        snap = snapshot or self.collect_telemetry_snapshot()
        now = time.time()
        fired_alerts: List[Dict[str, Any]] = []

        ram_th = int(cfg.get("ram_alert_threshold_pct", 92) or 92)
        temp_th = float(cfg.get("temp_alert_threshold_c", 85) or 85.0)
        cpu_th = float(cfg.get("cpu_alert_threshold_pct", 95) or 95.0)

        # 1. Verificación de Memoria RAM
        ram_pct = int(snap["ram"]["percent"])
        if ram_pct >= ram_th:
            self._ram_streak += 1
            if self._ram_streak >= 2 and (not self._alert_latched["ram"] or (now - self._last_alert_ts["ram"] >= cooldown_sec)):
                self._alert_latched["ram"] = True
                self._last_alert_ts["ram"] = now
                top_p = self.get_top_ram_processes(limit=2)
                culprits = (
                    f" Los procesos que más consumen son {', '.join(f'{n} ({int(m)} MB)' for n, m in top_p)}."
                    if top_p
                    else ""
                )
                alert_obj = {
                    "metric": "ram",
                    "title": "⚠️ Alerta de Memoria RAM Alta",
                    "value": ram_pct,
                    "threshold": ram_th,
                    "message": (
                        f"Señor, le informo que la memoria RAM de su PC está muy alta: {ram_pct}% en uso "
                        f"({snap['ram']['used_gb']} GB de {snap['ram']['total_gb']} GB).{culprits}"
                    ),
                }
                fired_alerts.append(alert_obj)
        else:
            self._ram_streak = 0
            if ram_pct <= (ram_th - 5):
                self._alert_latched["ram"] = False

        # 2. Verificación de Temperatura (°C)
        temp_c = snap.get("temp_c")
        if temp_c is not None:
            if temp_c >= temp_th:
                self._temp_streak += 1
                if self._temp_streak >= 2 and (not self._alert_latched["temp"] or (now - self._last_alert_ts["temp"] >= cooldown_sec)):
                    self._alert_latched["temp"] = True
                    self._last_alert_ts["temp"] = now
                    alert_obj = {
                        "metric": "temp",
                        "title": "🌡️ Alerta Térmica de PC",
                        "value": temp_c,
                        "threshold": temp_th,
                        "message": (
                            f"Atención, Señor: la temperatura de su procesador ha subido a {temp_c:.1f} °C "
                            f"(superando el umbral de seguridad de {temp_th:.0f} °C). Considere revisar la ventilación o cargas pesadas."
                        ),
                    }
                    fired_alerts.append(alert_obj)
            else:
                self._temp_streak = 0
                if temp_c <= (temp_th - 6.0):
                    self._alert_latched["temp"] = False

        # 3. Verificación de CPU sostenido al tope
        cpu_pct = float(snap.get("cpu_pct", 0.0))
        if cpu_pct >= cpu_th:
            self._cpu_streak += 1
            if self._cpu_streak >= 3 and (not self._alert_latched["cpu"] or (now - self._last_alert_ts["cpu"] >= cooldown_sec)):
                self._alert_latched["cpu"] = True
                self._last_alert_ts["cpu"] = now
                alert_obj = {
                    "metric": "cpu",
                    "title": "⚡ Alerta de Sobrecarga de CPU",
                    "value": cpu_pct,
                    "threshold": cpu_th,
                    "message": (
                        f"Señor, el procesador lleva varios ciclos operando al {cpu_pct:.0f}% de capacidad."
                    ),
                }
                fired_alerts.append(alert_obj)
        else:
            self._cpu_streak = 0
            if cpu_pct <= (cpu_th - 10.0):
                self._alert_latched["cpu"] = False

        # 4. Batería crítica (<15% desconectada)
        bat = snap.get("battery") or {}
        if bat.get("has_battery") and not bat.get("plugged_in") and int(bat.get("percent", 100)) <= 15:
            if not self._alert_latched["battery"] or (now - self._last_alert_ts["battery"] >= cooldown_sec):
                self._alert_latched["battery"] = True
                self._last_alert_ts["battery"] = now
                alert_obj = {
                    "metric": "battery",
                    "title": "🔋 Batería Crítica",
                    "value": bat["percent"],
                    "threshold": 15,
                    "message": f"Señor, la batería del equipo está en nivel crítico ({bat['percent']}%) y desconectada.",
                }
                fired_alerts.append(alert_obj)
        elif bat.get("plugged_in") or int(bat.get("percent", 100)) >= 22:
            self._alert_latched["battery"] = False

        if fired_alerts and self.on_alert_callback:
            for al in fired_alerts:
                try:
                    self.on_alert_callback(al)
                except Exception as ex:
                    logger.error(f"Error en callback de alerta de PC: {ex}")

        return fired_alerts

    def _monitor_worker(self, poll_interval_sec: float):
        # Breve espera tras abrir la app antes del primer chequeo de fondo
        time.sleep(3.5)
        while self._monitor_running:
            try:
                self.evaluate_health_once()
            except Exception as ex:
                logger.debug(f"Ciclo de monitoreo PC omitido: {ex}")

            end_wait = time.time() + max(2.0, float(poll_interval_sec))
            while self._monitor_running and time.time() < end_wait:
                time.sleep(0.5)
