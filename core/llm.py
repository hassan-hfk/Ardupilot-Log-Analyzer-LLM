"""
core/llm.py
Ollama-powered LLM integration for intelligent flight log analysis.

All inference is 100% local — no internet required.
Default model: llama3.1:8b  (good quality, runs on 32GB RAM CPU-only)
"""

import json
import urllib.request
import urllib.error
from typing import Generator, Optional, Callable


# ─── Configuration ────────────────────────────────────────────────────────────

OLLAMA_BASE       = 'http://localhost:11434'
DEFAULT_MODEL     = 'llama3.1:8b'
CONNECT_TIMEOUT_S = 15    # seconds to establish connection
READ_TIMEOUT_S    = 1000   # seconds to wait for each individual token
# On CPU-only llama3.1:8b a full narrative takes 4-8 min total,
# but each token arrives every ~1-2s so READ_TIMEOUT of 300 is safe.


# ─── Ollama client ────────────────────────────────────────────────────────────

def is_ollama_running() -> bool:
    """Return True if Ollama server is reachable."""
    try:
        urllib.request.urlopen(f'{OLLAMA_BASE}/api/tags', timeout=3)
        return True
    except Exception:
        return False


def list_models() -> list[str]:
    """Return list of locally available model names."""
    try:
        with urllib.request.urlopen(f'{OLLAMA_BASE}/api/tags', timeout=5) as r:
            data = json.loads(r.read())
            return [m['name'] for m in data.get('models', [])]
    except Exception:
        return []


def pull_model(model: str, progress_cb: Optional[Callable] = None) -> bool:
    """
    Pull a model from Ollama registry.
    progress_cb(status_str) called with progress updates.
    Returns True on success.
    """
    payload = json.dumps({'name': model}).encode()
    req = urllib.request.Request(
        f'{OLLAMA_BASE}/api/pull',
        data=payload,
        headers={'Content-Type': 'application/json'},
        method='POST'
    )
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            for line in r:
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                    status = obj.get('status', '')
                    if progress_cb:
                        progress_cb(status)
                    if status == 'success':
                        return True
                except Exception:
                    pass
        return True
    except Exception as e:
        if progress_cb:
            progress_cb(f'Error: {e}')
        return False


def chat_stream(
    messages: list[dict],
    model: str = DEFAULT_MODEL,
    temperature: float = 0.3,
) -> Generator[str, None, None]:
    import http.client, socket

    payload = json.dumps({
        'model':    model,
        'messages': messages,
        'stream':   True,
        'options': {
            'temperature': temperature,
            'num_ctx':     8192,
        }
    }).encode()

    try:
        # Step 1 — connect with a short timeout (just checks Ollama is up)
        conn = http.client.HTTPConnection('localhost', 11434, timeout=10)
        conn.connect()

        # Step 2 — set socket to blocking (no timeout) for the actual inference
        # CPU inference can take 5-10 min — we never want it to time out mid-stream
        conn.sock.settimeout(None)

        # Step 3 — send the request
        conn.putrequest('POST', '/api/chat')
        conn.putheader('Content-Type', 'application/json')
        conn.putheader('Content-Length', str(len(payload)))
        conn.endheaders()
        conn.send(payload)

        # Step 4 — stream the response line by line
        response = conn.getresponse()
        for line in response:
            line = line.strip()
            if not line:
                continue
            try:
                obj   = json.loads(line)
                token = obj.get('message', {}).get('content', '')
                if token:
                    yield token
                if obj.get('done'):
                    break
            except Exception:
                continue

    except ConnectionRefusedError:
        yield '\n[Ollama is not running — start it with: ollama serve]\n'
    except Exception as e:
        yield f'\n[Ollama error: {e}]\n'
    finally:
        try:
            conn.close()
        except Exception:
            pass

def chat_complete(
    messages: list[dict],
    model: str = DEFAULT_MODEL,
    temperature: float = 0.3,
) -> str:
    """Non-streaming chat — returns full response string."""
    return ''.join(chat_stream(messages, model, temperature))


# ─── Flight context builder ───────────────────────────────────────────────────

def build_flight_context(summary, timeline: list, records: dict) -> str:
    """
    Build a rich but compact JSON context string describing the entire flight.
    This is injected into every LLM prompt so the model has full situational awareness.
    """
    import pandas as pd

    def _df(key):
        data = records.get(key, [])
        return pd.DataFrame(data) if data else pd.DataFrame()

    def _filt(df, t0, t1):
        if df.empty or 'TimeUS' not in df.columns:
            return df
        t = df['TimeUS'] / 1e6
        return df[(t >= t0) & (t <= t1)].copy()

    t0, t1 = summary.arm_time_s, summary.disarm_time_s

    # Sensor ranges during flight
    sensor_ranges = {}

    baro = _filt(_df('BARO'), t0, t1)
    if not baro.empty and 'Alt' in baro.columns:
        sensor_ranges['baro_alt_m'] = {
            'min': round(float(baro['Alt'].min()), 2),
            'max': round(float(baro['Alt'].max()), 2),
            'mean': round(float(baro['Alt'].mean()), 2),
        }

    att = _filt(_df('ATT'), t0, t1)
    if not att.empty:
        for col in ['Roll', 'Pitch', 'Yaw']:
            if col in att.columns:
                sensor_ranges[col.lower()] = {
                    'min': round(float(att[col].min()), 2),
                    'max': round(float(att[col].max()), 2),
                    'mean': round(float(att[col].mean()), 2),
                }

    bat = _filt(_df('BAT'), t0, t1)
    if not bat.empty and 'Volt' in bat.columns:
        sensor_ranges['battery'] = {
            'volt_min': round(float(bat['Volt'].min()), 3),
            'volt_max': round(float(bat['Volt'].max()), 3),
            'curr_max': round(float(bat['Curr'].max()), 2) if 'Curr' in bat.columns else None,
            'remaining_min_pct': round(float(bat['RemPct'].min()), 1) if 'RemPct' in bat.columns else None,
        }

    vibe = _filt(_df('VIBE'), t0, t1)
    if not vibe.empty:
        v0 = vibe[vibe['IMU'] == 0] if 'IMU' in vibe.columns else vibe
        if not v0.empty:
            sensor_ranges['vibration_imu0'] = {
                'vibe_x_max': round(float(v0['VibeX'].max()), 2) if 'VibeX' in v0.columns else None,
                'vibe_y_max': round(float(v0['VibeY'].max()), 2) if 'VibeY' in v0.columns else None,
                'vibe_z_max': round(float(v0['VibeZ'].max()), 2) if 'VibeZ' in v0.columns else None,
                'threshold_warning': 30,
                'threshold_critical': 60,
            }

    xkf4 = _filt(_df('XKF4'), t0, t1)
    if not xkf4.empty:
        sensor_ranges['ekf_innovations'] = {
            'sv_max': round(float(xkf4['SV'].max()), 3) if 'SV' in xkf4.columns else None,
            'sp_max': round(float(xkf4['SP'].max()), 3) if 'SP' in xkf4.columns else None,
            'sh_max': round(float(xkf4['SH'].max()), 3) if 'SH' in xkf4.columns else None,
            'err_rp_max': round(float(xkf4['errRP'].max()), 4) if 'errRP' in xkf4.columns else None,
            'warning_threshold': 0.5,
            'critical_threshold': 1.0,
        }

    gps = _filt(_df('GPS'), t0, t1)
    if not gps.empty:
        sensor_ranges['gps'] = {
            'sats_min': int(gps['NSats'].min()) if 'NSats' in gps.columns else None,
            'sats_max': int(gps['NSats'].max()) if 'NSats' in gps.columns else None,
            'hdop_min': round(float(gps['HDop'].min()), 2) if 'HDop' in gps.columns else None,
            'hdop_max': round(float(gps['HDop'].max()), 2) if 'HDop' in gps.columns else None,
            'fix_status': int(gps['Status'].min()) if 'Status' in gps.columns else None,
            'speed_max_ms': round(float(gps['Spd'].max()), 2) if 'Spd' in gps.columns else None,
        }

    # Key timeline events (condensed)
    key_events = [
        {'t': round(t, 2), 'type': etype, 'desc': desc}
        for t, etype, desc in timeline
        if etype in ('ARM', 'MODE', 'ERROR') or
           any(kw in desc for kw in ['Armed', 'Disarmed', 'failsafe', 'yaw align',
                                      'EKF', 'LAND', 'GUIDED', 'Failsafe', 'mission'])
    ][:40]  # cap at 40 events

    # Anomalies
    anomalies_data = [
        {
            'severity': a.severity,
            'category': a.category,
            'title':    a.title,
            'description': a.description,
        }
        for a in summary.anomalies
    ]

    # Assemble context
    ctx = {
        'log_summary': {
            'firmware':       summary.firmware,
            'hardware':       summary.hardware,
            'frame':          summary.frame,
            'rc_protocol':    summary.rc_protocol,
            'gps_model':      summary.gps_model,
            'arm_time_s':     round(summary.arm_time_s, 2),
            'disarm_time_s':  round(summary.disarm_time_s, 2),
            'flight_duration_s': round(summary.flight_duration_s, 2),
            'max_altitude_agl_m': round(summary.max_alt_agl_m, 2),
            'home_lat':       round(summary.home_lat, 6),
            'home_lng':       round(summary.home_lng, 6),
            'flight_modes':   summary.flight_modes,
            'reboot_count':   summary.reboot_count,
            'error_count':    summary.error_count,
        },
        'sensor_ranges': sensor_ranges,
        'key_timeline_events': key_events,
        'detected_anomalies': anomalies_data,
        'available_message_types': list(records.keys()),
    }

    return json.dumps(ctx, indent=2)


# ─── System prompt ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are an expert ArduPilot drone systems analyst with deep knowledge of:
- ArduPilot firmware (ArduCopter, ArduPlane, ArduRover)
- Flight dynamics and multirotor physics
- EKF3 (Extended Kalman Filter) operation and failure modes
- Sensor fusion, vibration analysis, and mechanical diagnostics
- Battery systems, ESCs, and motor health
- Radio systems, failsafe behavior, and RC protocols
- GPS/GNSS quality assessment

You have been given a structured JSON summary of a real ArduPilot flight log.
Your job is to reason like a senior drone engineer performing a post-flight investigation.

IMPORTANT RULES:
- Be specific — reference actual numbers from the data (timestamps, values, thresholds)
- Cross-correlate findings — don't analyze sensors in isolation
- Be direct about severity — don't soften critical findings
- Give actionable recommendations — not vague advice
- When you see patterns across multiple sensors, explain the causal chain
- Write in clear technical prose — no bullet points unless listing items
- If something is within normal limits, say so clearly (don't manufacture concerns)
- Always distinguish between what the data SHOWS vs what you HYPOTHESIZE

The flight context JSON will be provided in the user message."""


# ─── Pre-built analysis prompts ───────────────────────────────────────────────

def prompt_full_narrative(flight_ctx: str) -> list[dict]:
    """Generate a complete written analysis narrative for the report."""
    return [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': f"""Here is the flight log data:

{flight_ctx}

Write a comprehensive post-flight analysis report narrative. Structure it as follows:

1. EXECUTIVE SUMMARY (2-3 sentences — what happened, was it normal?)
2. FLIGHT RECONSTRUCTION (describe the mission from arm to disarm using the timeline)
3. SENSOR HEALTH ASSESSMENT (go through each sensor system — GPS, IMU, EKF, battery, vibration)
4. ANOMALY ANALYSIS (for each anomaly: what the data shows, what likely caused it, what the risk was)
5. CROSS-CORRELATION FINDINGS (what patterns connect multiple anomalies together?)
6. MAINTENANCE RECOMMENDATIONS (specific, actionable, prioritized)
7. AIRWORTHINESS VERDICT (is this vehicle safe to fly again? What must be fixed first?)

Be specific with numbers. Reference timestamps. Reason like an investigator."""}
    ]


def prompt_anomaly_deep_dive(flight_ctx: str, anomaly_title: str) -> list[dict]:
    """Deep-dive analysis of a specific anomaly."""
    return [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': f"""Flight log data:

{flight_ctx}

Perform a deep-dive investigation of this specific anomaly: "{anomaly_title}"

Cover:
1. Exact timeline — when did it start, peak, and resolve?
2. Which sensors were affected and how?
3. What other sensor readings changed at the same time? (cross-correlation)
4. What is the most likely root cause? What are alternative explanations?
5. What was the risk to the flight at that moment?
6. What specific inspection or repair is needed?

Be technical and precise. Reference actual values from the data."""}
    ]


def prompt_maintenance_plan(flight_ctx: str) -> list[dict]:
    """Generate a prioritized maintenance action plan."""
    return [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': f"""Flight log data:

{flight_ctx}

Based on this flight data, generate a complete pre-next-flight maintenance checklist.

Format as PRIORITY 1 (ground the aircraft), PRIORITY 2 (fix before next flight), 
PRIORITY 3 (monitor closely), and ONGOING (regular maintenance).

For each item: what to inspect, how to inspect it, what a pass/fail looks like, 
and what to do if it fails. Be specific to the issues found in THIS flight's data."""}
    ]


def prompt_pattern_detection(flight_ctx: str) -> list[dict]:
    """Ask the LLM to find patterns not caught by the rule-based system."""
    return [
        {'role': 'system', 'content': SYSTEM_PROMPT},
        {'role': 'user', 'content': f"""Flight log data:

{flight_ctx}

The rule-based anomaly detector found these issues: 
{', '.join(a['title'] for a in json.loads(flight_ctx).get('detected_anomalies', []))}

Now look beyond those. Analyze the sensor ranges, timeline events, and flight modes for:
1. Subtle patterns that don't cross hard thresholds but are still concerning
2. Correlations between sensor readings that suggest an underlying issue
3. Anything that looks unusual compared to what you'd expect for this type of flight
4. Early warning signs of future failures

Reason through the data systematically. Explain your thinking."""}
    ]


def prompt_chat(flight_ctx: str, conversation_history: list[dict], user_question: str) -> list[dict]:
    """Build messages for interactive chat about the flight log."""
    messages = [
        {'role': 'system', 'content': SYSTEM_PROMPT + f"""

The user is interactively asking questions about their flight log.
Always ground your answers in the actual data provided.
If a question asks about something not in the data, say so clearly.
Keep answers focused and technical.

Flight log context:
{flight_ctx}"""}
    ]
    # Add conversation history
    messages.extend(conversation_history)
    # Add new question
    messages.append({'role': 'user', 'content': user_question})
    return messages


# ─── LLM Analysis runner ─────────────────────────────────────────────────────

class LLMAnalyzer:
    """
    High-level interface for all LLM analysis tasks.
    Handles model selection, context building, and result caching.
    """

    def __init__(self, model: str = DEFAULT_MODEL):
        self.model          = model
        self.flight_ctx     = None
        self.summary        = None
        self.records        = None
        self._cache         = {}   # prompt_key → response

    def load_flight(self, summary, timeline: list, records: dict):
        """Load flight data — call this after parsing."""
        self.summary    = summary
        self.records    = records
        self.flight_ctx = build_flight_context(summary, timeline, records)
        self._cache.clear()

    def is_ready(self) -> bool:
        return self.flight_ctx is not None and is_ollama_running()

    # ── Streaming generators ────────────────────────────────────────────────

    def stream_full_narrative(self) -> Generator[str, None, None]:
        msgs = prompt_full_narrative(self.flight_ctx)
        yield from chat_stream(msgs, self.model)

    def stream_anomaly_deep_dive(self, anomaly_title: str) -> Generator[str, None, None]:
        msgs = prompt_anomaly_deep_dive(self.flight_ctx, anomaly_title)
        yield from chat_stream(msgs, self.model)

    def stream_maintenance_plan(self) -> Generator[str, None, None]:
        msgs = prompt_maintenance_plan(self.flight_ctx)
        yield from chat_stream(msgs, self.model)

    def stream_pattern_detection(self) -> Generator[str, None, None]:
        msgs = prompt_pattern_detection(self.flight_ctx)
        yield from chat_stream(msgs, self.model)

    def stream_chat(self, history: list[dict], question: str) -> Generator[str, None, None]:
        msgs = prompt_chat(self.flight_ctx, history, question)
        yield from chat_stream(msgs, self.model, temperature=0.4)

    # ── Non-streaming (for PDF/HTML report building) ────────────────────────

    def get_full_narrative(self) -> str:
        key = 'narrative'
        if key not in self._cache:
            self._cache[key] = chat_complete(
                prompt_full_narrative(self.flight_ctx), self.model)
        return self._cache[key]

    def get_maintenance_plan(self) -> str:
        key = 'maintenance'
        if key not in self._cache:
            self._cache[key] = chat_complete(
                prompt_maintenance_plan(self.flight_ctx), self.model)
        return self._cache[key]

    def get_pattern_detection(self) -> str:
        key = 'patterns'
        if key not in self._cache:
            self._cache[key] = chat_complete(
                prompt_pattern_detection(self.flight_ctx), self.model)
        return self._cache[key]
