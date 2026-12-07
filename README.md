# J.A.R.V.I.S. V4 — Stark Industries LiveTalking HUD & Autonomous System

**J.A.R.V.I.S. V4** (*Just A Rather Very Intelligent System*) es un asistente personal de escritorio inspirado directamente en el taller de Tony Stark (*Iron Man*), desarrollado en Python para Windows. Funciona a través de una interfaz flotante minimalista de **LiveTalking en tiempo real** compuesta por un monitor HUD azul semitransparente y una esfera volumétrica reactiva a tu voz, con síntesis neuronal en streaming (`< 0.5 s`), interrupción instantánea por voz (*Barge-In*), control autónomo de la PC con visión artificial (*Computer Use Pro*), control físico de hardware/domótica/sistema, pagos cifrados (*Stark Pay*) y conciencia proactiva.

---

## ✨ Características Principales de J.A.R.V.I.S. V4

### 1. 🎙️ Interfaz Principal LiveTalking HUD (Doble Ventana Flotante)
* **Monitor HUD de Transcripción (`50%–70%` de opacidad configurable, `62%` por defecto)**:
  * Diseño limpio sin barras laterales, sin cuadros de texto ni etiquetas de nombres.
  * Muestra en vivo **todo lo que dices** en mayúsculas blancas sobre franjas negras (`#05070B`), incluso cuando no estás dirigiéndote a J.A.R.V.I.S.
  * Muestra las respuestas de **J.A.R.V.I.S.** inmediatamente debajo en la misma columna, en mayúsculas blancas sobre franjas azules (`#005FD6`) oración por oración.
* **Esfera Reactiva Independiente**:
  * Orbe volumétrico cian/verde/dorado que permanece completamente estático en silencio (incluso cuando habla J.A.R.V.I.S.) y **palpita únicamente cuando tú hablas**.
* **Habla en Streaming por Oraciones (`< 0.5 s`)**:
  * No espera a terminar toda la respuesta del modelo: sintetiza y reproduce la primera oración en menos de medio segundo mientras genera y pre-sintetiza las siguientes en paralelo (`es-MX-JorgeNeural` con `edge-tts`).
* **Interrupción Instantánea por Voz (*Barge-In*)**:
  * Calibración automática del eco del altavoz; si J.A.R.V.I.S. está hablando y dices *"Jarvis, espera"*, corta su audio y el stream del LLM al instante (`~200 ms`) sin tocar ningún botón y pasa a escucharte.
* **Conversación Nueva en Cada Inicio**:
  * Cada apertura inicia una conversación fresca manteniendo memoria completa dentro de la sesión activa, además de tu memoria permanente (`memory.json` y *Cosas sobre mí*).

---

### 2. ⚙️ Ventana Única de Configuración (4 Pestañas)
Se abre únicamente bajo demanda (**por voz** diciendo *"Jarvis, abre la configuración"*, con **clic derecho** sobre cualquiera de las dos ventanas o pulsando el icono **`⚙`** en la esquina superior derecha del HUD):

1. **`1. Personalización`**
   * **Personalización de J.A.R.V.I.S.**: estilo de personalidad, trato hacia ti (*Señor*, *Jefe*, *Creador* o *tu nombre*), velocidad de voz, palabra clave *"Jarvis"*, opacidad del HUD (`50%–70%`) e interruptor de **Conciencia Proactiva**.
   * **Cosas sobre mí**: tu nombre y contexto personal permanente (gustos, rutinas, preferencias).
   * **API de IA**: selección en caliente entre **DeepSeek** y **Google Gemini**, claves API y modelos.
   * **Método de Pago (*Stark Pay*)**: tarjeta y dirección de entrega cifradas localmente a nivel binario con **Windows DPAPI** (`CryptProtectData` ligada a tu usuario de Windows).
2. **`2. Apps`**
   * **Apps Nativas Integradas**:
     * **`Reminders`**: gestor visual de recordatorios, temporizadores, alarmas y rutinas autónomas de IA.
     * **`Image to CAD`**: estudio gráfico nativo para generar modelos mecánicos 3D (`.step`, `.stl`, `.glb`) a partir de bocetos o instrucciones y abrirlos en FreeCAD, slicers 3D o Blender.
   * **Apps con API**: registro de integraciones con credenciales/endpoints (incluye plantillas rápidas **`+ Spotify (API)`** y **`+ Gmail (API)`**).
   * **Scripts y Programas Externos**: lista blanca estricta de seguridad (`.py`, `.bat`, `.ps1`, `.exe`) con instrucciones personalizadas para la IA.
3. **`3. Dispositivos`**
   * Panel dedicado a los **4 controladores Python** con botones **`🐍 Ver Python`** y **`▶ Probar`** en vivo:
     * **Esta PC** (`scripts/pc_control.py`): monitoreo en segundo plano y umbrales de alerta de **RAM %** y **Temperatura °C**.
     * **Impresora 3D** (`scripts/printer_3d.py`): conexión Moonraker / Klipper / OctoPrint.
     * **Domótica** (`scripts/smart_home.py`): URL y Long-Lived Token de Home Assistant.
     * **Iron Man** (`scripts/iron_man_suit.py`): puerto Serial USB (`COMx`) o endpoint Wi-Fi UDP para el traje Mark y brazo robótico Dum-E.
4. **`4. Protocolos`**
   * Creación, edición y activación desde **un único cuadro de texto en lenguaje natural**; J.A.R.V.I.S. descompone cada cláusula y las ejecuta secuencialmente (`1..N`) sin omitir pasos ni alterar el orden.

---

### 3. 🛡️ Warnings y Confirmaciones Solo por Voz + Manejo de Errores
* **Confirmaciones 100% por Voz (Sin Tarjetas Emergentes)**:
  * Antes de ejecutar una acción sensible o con advertencia de contexto (por ejemplo, subir el brillo con poca batería, elevar el volumen a nivel muy alto, bloquear la pantalla, cancelar una impresión 3D activa o ejecutar un paso riesgoso en *Computer Use*), J.A.R.V.I.S. te avisa por voz y deja el micrófono abierto.
* **Cero Warnings Repetidos Después de Ejecutar**:
  * Si ya te dio la advertencia antes y respondes *"hazlo de todos modos"* (o *"sí"*, *"adelante"*), ejecuta la orden al instante y responde **únicamente confirmando que ya lo hizo**, sin repetir advertencias ni consejos al terminar.
* **Detección Real de Dispositivos Desconectados**:
  * Si la impresora 3D, el puerto USB del traje, Home Assistant, un monitor externo sin control WMI o un dispositivo de audio no están conectados o fallan, revierte cualquier estado local e informa con claridad qué dispositivo está desconectado sin fingir éxito ni lanzar excepciones.

---

### 4. 🧠 Conciencia Proactiva ("Iniciativa Propia")
Monitor ligero en segundo plano (`< 0.1%` CPU) con **cola educada** (nunca te corta mientras estás hablando ni interrumpe otra locución activa):
* **Resumen Matutino**: la primera vez del día que detecta actividad frente a la PC en la mañana (`05:00–11:59`), te saluda con la hora, tus `Reminders` activos para hoy y el estado de tu estación.
* **Aviso de Fin de Impresión 3D**: monitorea las transiciones de tu impresora 3D y te avisa apenas termina la pieza (o si ocurre una interrupción).
* **Salud Térmica y Memoria de la PC**: vigila **Temperatura °C**, **RAM %** (identificando los procesos que más memoria consumen) y **batería crítica** con histéresis y enfriamiento anti-spam.
* **Descanso al Programar**: mide sesiones continuas mediante Win32 (`GetLastInputInfo` + detección de ventana activa como VS Code, PyCharm, Cursor, Terminal o FreeCAD), sugiere un descanso tras **120 minutos** continuos (configurable) y reinicia el contador automáticamente tras una pausa real de 15 minutos.

---

### 5. 🖱️ Computer Use Pro + Compras Inteligentes (*Stark Pay*)
* **Movimiento Curvo Realista (*Ease-Out*)**: trayectorias suaves en arco `S`/`C` que aceleran al salir del punto `A` y desaceleran con precisión al llegar al punto `B`, combinadas con detección UIA / *Set-of-Marks* y protección anti-repetición de clics.
* **Parada de Emergencia (`Esc`)**: presionar `Esc` detiene de inmediato cualquier control autónomo o protocolo activo.
* **Especificidad de Compra + Confirmación de Carrito**:
  * Si pides algo genérico (*"Jarvis, compra una pizza"*), te pregunta qué variedad deseas **antes** de mover el ratón.
  * Si eres específico (*"Jarvis, pide una pizza de pepperoni"*), abre el navegador, arma el carrito de inmediato, se detiene antes del pago, te lee el resumen y total del carrito, y solo rellena tu tarjeta cifrada cuando confirmas diciendo **`"confirmar"`**.

---

## 🚀 Instalación y Ejecución

### Requisitos
* **Sistema Operativo**: Windows 10 / 11
* **Python**: `3.10+`

```powershell
git clone https://github.com/edwingsanchez/Jarvis-V4-LATEST-.git
cd Jarvis-V4-LATEST-
pip install -r requirements.txt
```

### Iniciar J.A.R.V.I.S. V4
```powershell
python jarvis_live_hud.py
```
*(También puedes iniciar con `python jarvis.py` o ajustar la opacidad inicial entre `0.50` y `0.70` con `python jarvis_live_hud.py --opacity 0.62`).*

La primera vez que abras J.A.R.V.I.S., di **"Jarvis, abre la configuración"** (o haz clic en **`⚙`** arriba a la derecha del monitor HUD) para ingresar tu API Key de **DeepSeek** o **Gemini** en la pestaña **`1. Personalización`**.

---

## 🐍 Uso Directo de los Scripts de Dispositivos (CLI)

Además del control por voz desde J.A.R.V.I.S., los módulos dentro de `scripts/` pueden ejecutarse de forma independiente desde la terminal:

```powershell
# Control y telemetría de esta PC (volumen, brillo, multimedia, Temp/RAM)
python scripts/pc_control.py --action status
python scripts/pc_control.py --action volume_set --value 45
python scripts/pc_control.py --action brightness_set --value 80

# Impresora 3D (Moonraker / Klipper / OctoPrint)
python scripts/printer_3d.py --action status
python scripts/printer_3d.py --action preheat --value 205

# Domótica (Home Assistant)
python scripts/smart_home.py --action status
python scripts/smart_home.py --action turn_on --device "luces sala"

# Traje de Iron Man y Brazo Robótico Dum-E
python scripts/iron_man_suit.py --target helmet --action open
python scripts/iron_man_suit.py --target protocol --action status
```

---

## 📂 Estructura del Proyecto

```text
Jarvis-V4-LATEST-/
├── jarvis_live_hud.py          # GUI principal LiveTalking HUD + Esfera Reactiva + Orquestador V4
├── jarvis.py                   # Punto de entrada rápido al HUD principal
├── stark_settings_window.py    # Ventana de Configuración (1. Personalización, 2. Apps, 3. Dispositivos, 4. Protocolos)
├── proactive_guard_engine.py   # Confirmaciones solo por voz (0 warnings post-acción) + Conciencia Proactiva
├── voice_stream_engine.py      # Síntesis TTS neuronal en streaming (<0.5s) + detector de Barge-In sin eco
├── pc_system_controller.py     # Control nativo CoreAudio / WMI + monitor de Temperatura, RAM, CPU y Batería
├── computer_controller.py      # Agente autónomo Computer Use Pro (visión + UIA + checkout en 2 fases)
├── stark_input_engine.py       # Motor de curvas balísticas Ease-Out de ratón y teclado Unicode
├── payment_vault.py            # Bóveda de tarjeta cifrada con Windows DPAPI + analizador de especificidad
├── armor_controller.py         # Controlador físico Serial USB / Wi-Fi UDP / Moonraker / Home Assistant
├── reminders_window.py         # App nativa 'Reminders' (recordatorios, temporizadores y rutinas IA)
├── cad_studio_window.py        # App nativa 'Image to CAD'
├── cad_generator.py            # Motor paramétrico CAD (.step, .stl, .glb)
├── viewer_3d.py                # Visor interactivo 3D de mallas y ensamblajes
├── memory_scheduler.py         # Memoria permanente, historial de sesión, programador y gestor de protocolos
├── deepseek_client.py          # Cliente multimodal en streaming para DeepSeek con Function Calling
├── gemini_client.py            # Cliente multimodal en streaming para Google Gemini con Function Calling
├── config_manager.py           # Gestión de config.json y lista blanca de seguridad de Apps
├── config.example.json         # Plantilla limpia de configuración sin claves privadas
├── requirements.txt            # Dependencias del proyecto
└── scripts/                    # Controladores Python independientes para dispositivos y utilidades
    ├── pc_control.py
    ├── printer_3d.py
    ├── smart_home.py
    ├── iron_man_suit.py
    ├── reminders.py
    └── image_to_cad.py
```

---

## 🔒 Privacidad y Seguridad Local

* Todos tus archivos sensibles y personales (`config.json`, `payment_vault.bin`, `memory.json`, `schedules.json`, `protocols.json`, `hardware_config.json`, `chat_history.json` y `proactive_state.json`) están protegidos en `.gitignore` y nunca se suben al repositorio.
* Los datos de pago en `payment_vault.bin` utilizan cifrado nativo **Windows DPAPI** vinculado exclusivamente a tu cuenta local de Windows y nunca se envían en texto plano al modelo de lenguaje.
