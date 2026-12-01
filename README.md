# ✈ ArduPilot Flight Log Analyzer — LLM Edition

> Drop in an ArduPilot flight log, get a full engineering report and a chat assistant, fully offline.

A fully **offline** desktop application for end-to-end analysis of ArduPilot flight logs (`.bin`, `.tlog`, `.log`), powered by a **local LLM via Ollama** for intelligent narrative generation and interactive chat.

No cloud. No API keys. Everything runs on your machine.

---

<p align="center">
  <img src="docs/sample_dashboard.jpg" width="900" alt="Flight summary dashboard produced by the analyzer"/>
  <br/><i>Flight summary dashboard drawn by the analyzer's plotting module (<code>core/plots.py</code>) for an ArduPilot SITL flight. The flight's telemetry log was mapped into the analyzer's record format for this sample, so battery and GPS are flat simulator values.</i>
</p>

**Contents:** [At a glance](#at-a-glance) · [Technical overview](#technical-overview) · [In depth](#in-depth) · [Getting started](#getting-started)

---

## At a glance

**What it is.** A desktop app that reads ArduPilot flight logs, reconstructs the flight, flags problems automatically, draws the key plots, and uses a local LLM to write the report and answer questions about the flight.

**Why it matters.** Reading a raw flight log takes an experienced engineer hours. This turns it into a readable PDF/HTML report in minutes, without sending flight data to any cloud service.

**Highlights**

- Own binary DataFlash parser driven by the log's FMT records
- Automatic anomaly detection: vibration, radio/battery/GPS/EKF failsafes, yaw alignment, attitude errors, reboots
- Nine plot types plus a one-page flight dashboard
- Local LLM (Ollama) writes the narrative, anomaly deep dives and a maintenance plan; chat tab for follow-up questions

**Stack:** Python, pandas, matplotlib, ReportLab, Tkinter, Ollama

---

## Technical overview

### How it works

```mermaid
flowchart LR
    LOG[ArduPilot log<br/>.bin] --> PARSE[Binary DataFlash parser<br/>FMT-driven, no pymavlink]
    PARSE --> REC[(Per-message tables<br/>GPS, ATT, BAT, VIBE,<br/>RCIN, RCOU, XKF, IMU)]
    REC --> AN[Analyzer<br/>flight window, timeline,<br/>anomaly rules]
    REC --> PL[Plot generator<br/>9 matplotlib figures]
    AN --> CTX[Flight context<br/>summary for the LLM]
    CTX --> LLM[Local LLM via Ollama<br/>narrative, deep dives,<br/>maintenance plan]
    AN --> OUT
    PL --> OUT
    LLM --> OUT[PDF report · HTML report · CSV export]
    CTX --> CHAT[Tab 2: chat about<br/>this flight]
```

### What It Does

#### Tab 1 — Analysis
Parses your ArduPilot log and automatically generates:

| Output | Description |
|--------|-------------|
| 📄 **PDF Report** | Full write-up with plots, anomaly table, LLM narrative, and maintenance plan |
| 🌐 **HTML Report** | Self-contained interactive report with collapsible sections and sidebar nav |
| 📊 **CSV Export** | One CSV per message type + merged in-flight dataset |

**Sensor analysis covers:**
- Flight Timeline Reconstruction
- GPS Trajectory & Ground Track
- Altitude Profile (Baro vs GPS, desired vs actual)
- Attitude — Roll / Pitch / Yaw (actual vs desired)
- Battery — Voltage, Current, Remaining %
- Vibration (VIBE) with 30/60 m/s² thresholds
- RC Inputs & Motor Outputs
- EKF3 Health & Innovations
- IMU Accelerometer & Gyroscope (dual IMU)
- Radio Failsafe Analysis

**Anomaly detection automatically flags:**
high vibration, radio failsafe, battery failsafe, GPS failsafe, EKF failsafe,
in-flight yaw alignment issues, GPS degradation, large attitude deviations,
low battery, and multiple system reboots.

**LLM sections (added to PDF/HTML if Ollama is running):**
- Full narrative analysis (executive summary → airworthiness verdict)
- Pattern detection beyond the rule-based system
- Prioritized maintenance checklist

#### Tab 2 — Chat with Log
Once a log is analyzed, ask anything about the flight in plain English:

- *"What caused the EKF yaw alignment mid-flight?"*
- *"Was the vibration level dangerous for the motors?"*
- *"Could this drone safely fly again tomorrow?"*
- *"Do a deep-dive on the battery failsafe at T+142s"*

Quick-action buttons for common queries are built in. Full conversation history is maintained across the session.

### Project Structure

```
ArduPilotAnalyzer/
├── main.py                  ← Launch this
├── requirements.txt
├── run.bat                  ← Windows one-click launcher
├── run.sh                   ← Mac/Linux launcher
└── core/
    ├── parser.py            ← Binary .bin decoder (no external deps)
    ├── analyzer.py          ← Rule-based anomaly detection engine
    ├── plots.py             ← Matplotlib chart generation (10 plots)
    ├── llm.py               ← Ollama client + prompt library
    ├── report_pdf.py        ← ReportLab PDF builder
    ├── report_html.py       ← Self-contained HTML report
    └── report_csv.py        ← CSV export (per-type + merged flight data)
```

### Tech Stack

- **GUI**: Tkinter + tkinterdnd2
- **Parsing**: Custom binary DataFlash decoder (zero external dependencies)
- **Analysis**: pandas, numpy
- **Plots**: matplotlib
- **PDF**: ReportLab
- **LLM**: Ollama (local inference — llama3.1, mistral, gemma2, qwen2.5, phi3.5)

---

## In depth

### LLM Setup (Ollama — 100% Offline)

The app works without Ollama — plots, anomaly detection, and PDF/HTML/CSV all function without it. LLM features are additive.

**To enable LLM:**

1. Download and install Ollama: https://ollama.com
2. Pull a model:
```bash
ollama pull llama3.1:8b        # recommended — good quality, runs on CPU
ollama pull llama3.2:3b        # faster, lower RAM usage
ollama pull mistral:7b         # alternative
```
3. Launch the app — it detects Ollama automatically.

**RAM requirements:**
| Model | Min RAM |
|-------|---------|
| llama3.2:3b | 8 GB |
| llama3.1:8b | 16 GB |
| mistral:7b | 16 GB |
| gemma2:9b | 20 GB |

CPU-only inference works fine. A full narrative on `llama3.1:8b` takes ~4–8 minutes on CPU with a live streaming progress bar showing token/s and ETA.

### Supported Log Formats

| Format | Notes |
|--------|-------|
| `.bin` | ArduPilot DataFlash binary — most common, from SD card |
| `.tlog` | Telemetry log (MAVLink stream) — partial support |
| `.log` | Plain-text ArduPilot log — partial support |

### Troubleshooting

**"No module named tkinter"**
→ Linux: `sudo apt-get install python3-tk`
→ Windows: reinstall Python and tick "tcl/tk" during setup

**"Drag and drop not working"**
→ `pip install tkinterdnd2` — or just use the Browse button

**Ollama not detected**
→ Make sure Ollama is running: open a terminal and run `ollama serve`
→ Then pull a model: `ollama pull llama3.1:8b`

**LLM response is very slow**
→ Normal on CPU-only. Try `llama3.2:3b` for faster responses.
→ The streaming progress bar shows token/s and estimated time remaining.

**Very large log files (>50 MB)**
→ Analysis may take 1–2 minutes. Progress bar updates throughout.

---

## Getting started

### Quick Start

#### Windows
```
Double-click run.bat
```

#### Mac / Linux
```bash
chmod +x run.sh
./run.sh
```

#### Manual
```bash
pip install -r requirements.txt
python main.py
```

### Requirements

- Python 3.9+
- `pandas`, `numpy`, `matplotlib`, `reportlab` (auto-installed by run.bat/run.sh)
- `tkinterdnd2` — optional, enables drag-and-drop
- Ollama — optional, enables LLM features

### How to Use

1. Launch the app (`run.bat` on Windows, `./run.sh` on Mac/Linux)
2. Drop a `.bin` file onto the drop zone — or click **Browse**
3. Choose your output folder
4. Select which outputs to generate (PDF / HTML / CSV)
5. Click **ANALYZE LOG** — takes 10–60 seconds depending on log size and LLM
6. Open your reports directly from the app
7. Switch to the **Chat** tab to ask questions about the flight

---

## License

MIT — free to use, modify, and distribute.
