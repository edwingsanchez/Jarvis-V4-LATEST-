"""
Motor de Voz en Tiempo Real de J.A.R.V.I.S. — Streaming por Oraciones (<0.5s) + Barge-In
========================================================================================
1. StreamingSentenceBuffer:
   - Recibe tokens en vivo del LLM (DeepSeek / Gemini) y emite la primera frase hablable
     en cuanto detecta la primera pausa natural (~12-28 caracteres), permitiendo empezar
     a hablar en <0.5s mientras el modelo sigue pensando el resto de la respuesta.
2. SentenceStreamingSpeaker:
   - Bucle asyncio persistente para `edge-tts` (`es-MX-JorgeNeural`) sin sobrecarga por frase.
   - Tubería doble en paralelo: mientras reproduce la Oración N por Win32 MCI, ya está
     sintetizando la Oración N+1 en segundo plano (cero silencios entre oraciones).
   - Interrupción instantánea (`interrupt_now()`) en <20 ms al detectar Barge-In.
3. BargeInDetector:
   - Calibra dinámicamente el eco del propio altavoz mientras J.A.R.V.I.S. habla.
   - Detecta al instante cuando TÚ hablas por encima ("Jarvis, espera", "Espera", "Para",
     o una nueva instrucción), calla a J.A.R.V.I.S. sin tocar ningún botón y clasifica si
     solo pediste que espere/calle o si diste una nueva orden inmediata.
"""

import os
import re
import time
import queue
import ctypes
import asyncio
import logging
import tempfile
import threading
import unicodedata
from collections import deque
from typing import Callable, List, Optional, Tuple

logger = logging.getLogger("voice_stream_engine")


# ==============================================================================
# 1. BUFFER DE STREAMING DE TOKENS A ORACIONES (<0.5s PRIMERA FRASE)
# ==============================================================================
class StreamingSentenceBuffer:
    """
    Acumula fragmentos (deltas) de texto del stream del LLM y libera oraciones listas
    para sintetizar en voz tan pronto como aparece un límite natural de frase.
    Evita cortar abreviaturas ('J.A.R.V.I.S.', 'Sr.') o decimales ('3.5', '$249.00').
    """

    # Puntuación fuerte seguida de espacio o salto de línea (no precedida por dígito.dígito ni sigla X.Y.)
    _SENTENCE_BREAK_RE = re.compile(
        r"(?<!\b[A-Za-zÁÉÍÓÚÑáéíóúñ])(?<![0-9])([.!?…:;]+)(\s+)"
    )
    # Pausa temprana por coma para disparar la PRIMERÍSIMA frase en <0.5s
    _EARLY_CLAUSE_RE = re.compile(r"(,)(\s+)")

    def __init__(self):
        self._buf = ""
        self.emitted_count = 0

    @staticmethod
    def clean_for_tts(text: str) -> str:
        if not text:
            return ""
        s = re.sub(r"```[\s\S]*?```", " ", str(text))
        s = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", s)
        s = re.sub(r"[`*_#~>]+", "", s)
        return " ".join(s.split()).strip()

    def feed(self, token_chunk: str) -> List[str]:
        if not token_chunk:
            return []
        self._buf += token_chunk
        ready: List[str] = []

        while True:
            # 1. Saltos de línea explícitos
            nl_idx = self._buf.find("\n")
            if nl_idx != -1:
                candidate = self._buf[:nl_idx].strip()
                rest = self._buf[nl_idx + 1 :]
                if len(self.clean_for_tts(candidate)) >= 4:
                    self._buf = rest
                    ready.append(candidate)
                    self.emitted_count += 1
                    continue
                elif not candidate:
                    self._buf = rest
                    continue

            # 2. Para la PRIMERA frase (emitted_count == 0), permitir corte temprano en coma tras >=22 chars
            if self.emitted_count == 0 and len(self._buf) >= 22:
                m_early = self._EARLY_CLAUSE_RE.search(self._buf, pos=16)
                m_sent0 = self._SENTENCE_BREAK_RE.search(self._buf, pos=8)
                chosen_m = None
                if m_sent0 and m_early:
                    chosen_m = m_sent0 if m_sent0.end() <= m_early.end() + 18 else m_early
                else:
                    chosen_m = m_sent0 or m_early

                if chosen_m:
                    cut = chosen_m.end(1)
                    chunk = self._buf[:cut].strip()
                    if len(self.clean_for_tts(chunk)) >= 10:
                        self._buf = self._buf[chosen_m.end() :]
                        ready.append(chunk)
                        self.emitted_count += 1
                        continue

            # 3. Corte estándar por fin de oración (. ! ? : ; …)
            min_pos = 8 if self.emitted_count == 0 else 18
            if len(self._buf) >= min_pos + 2:
                m = self._SENTENCE_BREAK_RE.search(self._buf, pos=min_pos)
                if m:
                    cut = m.end(1)
                    chunk = self._buf[:cut].strip()
                    if len(self.clean_for_tts(chunk)) >= 6:
                        self._buf = self._buf[m.end() :]
                        ready.append(chunk)
                        self.emitted_count += 1
                        continue

            # 4. Si una cláusula muy larga (>125 chars) no tiene punto, cortar en coma para no retrasar el audio
            if len(self._buf) >= 125:
                m_long = self._EARLY_CLAUSE_RE.search(self._buf, pos=70)
                if m_long:
                    cut = m_long.end(1)
                    chunk = self._buf[:cut].strip()
                    if len(self.clean_for_tts(chunk)) >= 20:
                        self._buf = self._buf[m_long.end() :]
                        ready.append(chunk)
                        self.emitted_count += 1
                        continue

            break

        return ready

    def flush(self) -> List[str]:
        rem = self._buf.strip()
        self._buf = ""
        if rem and self.clean_for_tts(rem):
            self.emitted_count += 1
            return [rem]
        return []


# ==============================================================================
# 2. SINTETIZADOR Y REPRODUCTOR EN PARALELO CON INTERRUPCIÓN INSTANTÁNEA
# ==============================================================================
class _PersistentAsyncTTSLoop:
    """Mantiene un único event loop asyncio en segundo plano para sintetizar con edge-tts sin latencia de arranque."""

    _instance = None
    _lock = threading.Lock()

    @classmethod
    def get(cls) -> "_PersistentAsyncTTSLoop":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="jarvis_tts_asyncio")
        self._thread.start()

    def _run_loop(self):
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def synthesize_mp3(self, clean_text: str, out_path: str, voice: str = "es-MX-JorgeNeural", rate: str = "+0%", timeout: float = 10.0):
        import edge_tts

        async def _coro():
            comm = edge_tts.Communicate(clean_text, voice, rate=rate)
            await comm.save(out_path)

        fut = asyncio.run_coroutine_threadsafe(_coro(), self.loop)
        fut.result(timeout=timeout)


class SentenceStreamingSpeaker:
    """
    Reproduce frases en tiempo real conforme llegan del LLM:
    - Hilo 1 sintetiza cada oración a MP3 en paralelo mientras suena la anterior.
    - Hilo 2 reproduce secuencialmente por Win32 MCI y se detiene en <20 ms ante `interrupt_now()`.
    """

    def __init__(
        self,
        rate_getter: Optional[Callable[[], str]] = None,
        voice: str = "es-MX-JorgeNeural",
        mci_alias_prefix: str = "jarvis_stream_tts",
    ):
        self.rate_getter = rate_getter or (lambda: "+0%")
        self.voice = voice
        self.mci_alias_prefix = mci_alias_prefix

        self.is_playing = False
        self.playback_started_at = 0.0
        self.interrupted_event = threading.Event()
        self._session_lock = threading.Lock()
        self._active_session_id = 0

    def interrupt_now(self):
        """Corta de inmediato cualquier síntesis pendiente y silencia el audio activo (<20 ms)."""
        self.interrupted_event.set()
        self.is_playing = False

    def create_turn_stream(
        self,
        on_sentence_audio_start: Optional[Callable[[str, int], None]] = None,
        on_interrupted: Optional[Callable[[], None]] = None,
    ) -> "TurnSpeechSession":
        with self._session_lock:
            self.interrupted_event.set()
            self._active_session_id += 1
            sid = self._active_session_id
            self.interrupted_event = threading.Event()
            session = TurnSpeechSession(
                parent=self,
                session_id=sid,
                interrupt_event=self.interrupted_event,
                on_sentence_audio_start=on_sentence_audio_start,
                on_interrupted=on_interrupted,
            )
            session.start()
            return session


class TurnSpeechSession:
    def __init__(
        self,
        parent: SentenceStreamingSpeaker,
        session_id: int,
        interrupt_event: threading.Event,
        on_sentence_audio_start: Optional[Callable[[str, int], None]] = None,
        on_interrupted: Optional[Callable[[], None]] = None,
    ):
        self.parent = parent
        self.session_id = session_id
        self.interrupt_event = interrupt_event
        self.on_sentence_audio_start = on_sentence_audio_start
        self.on_interrupted = on_interrupted

        self._text_q: "queue.Queue[Optional[str]]" = queue.Queue()
        self._audio_q: "queue.Queue[Optional[Tuple[int, str, str, str]]]" = queue.Queue()
        self._done_event = threading.Event()
        self._temp_files: List[str] = []
        self.first_audio_ms: Optional[float] = None
        self._t0 = time.perf_counter()
        self.spoken_sentences: List[str] = []

    @property
    def was_interrupted(self) -> bool:
        return self.interrupt_event.is_set()

    def start(self):
        threading.Thread(target=self._synth_worker, daemon=True, name=f"tts_synth_{self.session_id}").start()
        threading.Thread(target=self._play_worker, daemon=True, name=f"tts_play_{self.session_id}").start()

    def enqueue_sentence(self, raw_sentence: str):
        if self.interrupt_event.is_set():
            return
        clean = StreamingSentenceBuffer.clean_for_tts(raw_sentence)
        if clean:
            self._text_q.put(raw_sentence)

    def finish_sentences(self):
        self._text_q.put(None)

    def interrupt(self):
        self.interrupt_event.set()
        self.parent.is_playing = False
        self._text_q.put(None)
        self._audio_q.put(None)

    def wait(self, timeout: Optional[float] = None):
        self._done_event.wait(timeout=timeout)

    def _synth_worker(self):
        idx = 0
        rate = str(self.parent.rate_getter() or "+0%")
        tts_loop = _PersistentAsyncTTSLoop.get()

        while not self.interrupt_event.is_set():
            try:
                raw_s = self._text_q.get(timeout=0.25)
            except queue.Empty:
                continue
            if raw_s is None:
                break

            clean_s = StreamingSentenceBuffer.clean_for_tts(raw_s)
            if not clean_s or self.interrupt_event.is_set():
                continue

            idx += 1
            mp3_path = os.path.join(
                tempfile.gettempdir(),
                f"jarvis_s_{os.getpid()}_{self.session_id}_{idx}_{int(time.perf_counter() * 1000)}.mp3",
            )
            self._temp_files.append(mp3_path)
            try:
                tts_loop.synthesize_mp3(clean_s, mp3_path, voice=self.parent.voice, rate=rate)
                if not self.interrupt_event.is_set() and os.path.exists(mp3_path):
                    self._audio_q.put((idx, raw_s, clean_s, mp3_path))
            except Exception as ex:
                logger.warning(f"Edge-TTS chunk {idx} fallback ({ex})")
                if not self.interrupt_event.is_set():
                    self._audio_q.put((idx, raw_s, clean_s, "__PYTTSX3__"))

        self._audio_q.put(None)

    def _play_worker(self):
        alias = f"{self.parent.mci_alias_prefix}_{self.session_id}"
        winmm = ctypes.windll.winmm if os.name == "nt" else None
        buf = ctypes.create_unicode_buffer(128) if os.name == "nt" else None

        try:
            while not self.interrupt_event.is_set():
                try:
                    item = self._audio_q.get(timeout=0.25)
                except queue.Empty:
                    continue
                if item is None:
                    break

                idx, raw_s, clean_s, mp3_path = item
                if self.interrupt_event.is_set():
                    break

                if self.first_audio_ms is None:
                    self.first_audio_ms = (time.perf_counter() - self._t0) * 1000.0
                    logger.info(f"⚡ Primera frase hablada iniciada en {self.first_audio_ms:.0f} ms: '{clean_s[:48]}'")

                self.parent.is_playing = True
                if idx == 1:
                    self.parent.playback_started_at = time.time()

                if self.on_sentence_audio_start:
                    try:
                        self.on_sentence_audio_start(raw_s, idx)
                    except Exception:
                        pass

                if mp3_path == "__PYTTSX3__" or winmm is None:
                    try:
                        import pyttsx3
                        eng = pyttsx3.init()
                        eng.setProperty("rate", 170)
                        eng.say(clean_s)
                        eng.runAndWait()
                        if not self.interrupt_event.is_set():
                            self.spoken_sentences.append(raw_s)
                    except Exception:
                        pass
                    continue

                if not os.path.exists(mp3_path):
                    continue

                abs_mp3 = os.path.abspath(mp3_path)
                winmm.mciSendStringW(f"close {alias}", None, 0, None)
                winmm.mciSendStringW(f'open "{abs_mp3}" type mpegvideo alias {alias}', None, 0, None)
                winmm.mciSendStringW(f"play {alias}", None, 0, None)

                interrupted_mid_sentence = False
                while not self.interrupt_event.is_set():
                    winmm.mciSendStringW(f"status {alias} mode", buf, 128, None)
                    if buf.value != "playing":
                        break
                    time.sleep(0.018)

                if self.interrupt_event.is_set():
                    interrupted_mid_sentence = True

                winmm.mciSendStringW(f"stop {alias}", None, 0, None)
                winmm.mciSendStringW(f"close {alias}", None, 0, None)

                if not interrupted_mid_sentence:
                    self.spoken_sentences.append(raw_s)

            if self.interrupt_event.is_set() and self.on_interrupted:
                try:
                    self.on_interrupted()
                except Exception:
                    pass
        finally:
            self.parent.is_playing = False
            if winmm is not None:
                try:
                    winmm.mciSendStringW(f"stop {alias}", None, 0, None)
                    winmm.mciSendStringW(f"close {alias}", None, 0, None)
                except Exception:
                    pass
            for fp in self._temp_files:
                try:
                    if fp and fp != "__PYTTSX3__" and os.path.exists(fp):
                        os.remove(fp)
                except Exception:
                    pass
            self._done_event.set()


# ==============================================================================
# 3. DETECTOR ACÚSTICO Y SEMÁNTICO DE BARGE-IN ("JARVIS, ESPERA")
# ==============================================================================
class BargeInDetector:
    """
    Permite interrumpir a J.A.R.V.I.S. con la voz mientras está hablando sin que el
    propio audio del altavoz provoque auto-interrupciones falsas:
    - Mide continuamente el nivel de eco del altavoz (`echo_rms_window`).
    - Exige un pico de voz cercana por encima del eco durante >=3 bloques (~150 ms).
    - Clasifica la frase capturada en:
      * 'stop_only'   -> ej. 'Jarvis, espera', 'Espera', 'Silencio', 'Para', 'Detente'
      * 'new_command' -> ej. 'Jarvis espera, mejor abre Chrome'
    """

    _PURE_STOP_WORDS_RE = re.compile(
        r"^(?:"
        r"oye|hola|hey|ey|ok|okey|por\s+favor|porfa|"
        r"j\.?a\.?r\.?v\.?i\.?s\.?|jarvis|jarbis|yarvis|harvis|jarvi|"
        r"espera(?:te)?|esp[eé]rame|para|p[aá]rate|detente|basta|silencio|"
        r"c[aá]llate|alto|aguanta|pausa|un\s+momento|momento|ya|no"
        r"|\s|[,.:;¡!¿?-])+$",
        flags=re.IGNORECASE,
    )

    _LEADING_STOP_PREFIX_RE = re.compile(
        r"^(?:(?:oye|hey|hola)\s+)?(?:(?:jarvis|jarbis|yarvis|harvis)\s*,?\s*)?"
        r"(?:espera(?:te)?|esp[eé]rame|para|detente|alto|aguanta|un\s+momento)\s*[,.:;¡!¿?-]*\s*",
        flags=re.IGNORECASE,
    )

    def __init__(self):
        self.echo_rms_window: deque = deque(maxlen=35)
        self.surge_streak = 0

    def reset(self):
        self.echo_rms_window.clear()
        self.surge_streak = 0

    def check_voice_barge_in(
        self,
        is_voice_formant: bool,
        v_rms: float,
        ambient_noise_floor: float,
        tts_elapsed_sec: float,
    ) -> bool:
        """
        Devuelve True en cuanto detecta que el usuario está hablando encima de J.A.R.V.I.S.
        """
        # Calibrar durante los primeros 280 ms (~5-6 bloques) el volumen real del propio altavoz de J.A.R.V.I.S.
        if tts_elapsed_sec < 0.28 or len(self.echo_rms_window) < 5:
            if v_rms > 0:
                self.echo_rms_window.append(v_rms)
            self.surge_streak = 0
            return False

        sorted_vals = sorted(self.echo_rms_window)
        p75_idx = min(len(sorted_vals) - 1, int(len(sorted_vals) * 0.75))
        echo_floor = float(sorted_vals[p75_idx])

        # Caso A: Audífonos / bajo eco en micrófono -> umbral sensible (3 bloques = 150 ms)
        low_echo_mode = echo_floor <= max(18.0, ambient_noise_floor * 1.9)
        if low_echo_mode:
            threshold = max(14.0, ambient_noise_floor * 2.2, echo_floor * 1.65)
            required_streak = 3
        else:
            # Caso B: Altavoces abiertos -> exigir pico claro de voz cercana sobre el eco del altavoz (4 bloques = 200 ms)
            threshold = max(30.0, ambient_noise_floor * 3.0, echo_floor * 2.15)
            required_streak = 4

        if is_voice_formant and v_rms >= threshold:
            self.surge_streak += 1
            if self.surge_streak >= required_streak:
                self.surge_streak = 0
                return True
        else:
            self.surge_streak = max(0, self.surge_streak - 1)
            # Solo actualizar piso de eco con cuadros que NO son un pico del usuario
            if v_rms > 0:
                self.echo_rms_window.append(v_rms)

        return False

    @classmethod
    def classify_barge_in_phrase(cls, raw_text: str) -> Tuple[str, str]:
        """
        Retorna (modo, comando_limpio):
          - ('stop_only', '') si dijo ej. 'Jarvis, espera', 'Espera', 'Silencio', 'Para'
          - ('new_command', '<orden>') si dijo ej. 'Jarvis espera, mejor abre Chrome'
        """
        txt = str(raw_text or "").strip()
        if not txt:
            return "stop_only", ""

        norm = "".join(
            ch for ch in unicodedata.normalize("NFD", txt) if unicodedata.category(ch) != "Mn"
        ).strip()

        if cls._PURE_STOP_WORDS_RE.match(norm):
            return "stop_only", ""

        # Si empezó con "Jarvis espera, <nueva orden>", extraer la nueva orden limpia
        stripped = cls._LEADING_STOP_PREFIX_RE.sub("", txt).strip(" ,.:;¡!¿?-")
        return "new_command", (stripped if stripped else txt)
