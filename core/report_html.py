"""
core/report_html.py
Generates a fully self-contained, interactive HTML report.
All plots are embedded as base64 PNGs. No internet connection required.
"""

from datetime import datetime


SEV_COLOR = {
    'CRITICAL': ('#ffd0d0', '#8b0000', '🔴'),
    'WARNING':  ('#fff3cd', '#7a3000', '🟡'),
    'INFO':     ('#e8f4fd', '#154360', 'ℹ️'),
}


def _badge(severity):
    bg, fg, icon = SEV_COLOR.get(severity, ('#eee','#333','?'))
    return (f'<span style="background:{bg};color:{fg};padding:2px 8px;'
            f'border-radius:12px;font-size:0.8em;font-weight:bold">{icon} {severity}</span>')


def generate_html(summary, timeline, plot_b64: dict, out_path: str, log_filename: str, llm_content: dict = None):
    """
    Build and write the self-contained HTML report.
    plot_b64 : {plot_name: base64_png_string}
    """
    llm = llm_content or {}
    dur = summary.flight_duration_s
    crit_count = sum(1 for a in summary.anomalies if a.severity == 'CRITICAL')
    warn_count = sum(1 for a in summary.anomalies if a.severity == 'WARNING')
    info_count = sum(1 for a in summary.anomalies if a.severity == 'INFO')

    def plot_section(title, key, description, fig_label):
        if key not in plot_b64:
            return ''
        return f'''
        <div class="section" id="{key}">
          <h2>{title}</h2>
          <p>{description}</p>
          <div class="plot-wrap">
            <img src="data:image/png;base64,{plot_b64[key]}" alt="{title}" loading="lazy"/>
            <p class="caption">{fig_label}</p>
          </div>
        </div>'''

    # Timeline rows
    timeline_rows = ''.join(
        f'<tr><td>{t:.2f}</td><td><span class="tag tag-{etype.lower()}">{etype}</span></td>'
        f'<td>{desc}</td></tr>'
        for t, etype, desc in timeline[:80]
    )

    # Anomaly rows
    anom_rows = ''
    for i, a in enumerate(summary.anomalies, 1):
        bg, fg, icon = SEV_COLOR.get(a.severity, ('#eee','#333','?'))
        anom_rows += f'''
        <tr style="background:{bg}">
          <td>{i}</td>
          <td>{_badge(a.severity)}</td>
          <td>{a.category}</td>
          <td><strong>{a.title}</strong><br><small>{a.description}</small></td>
          <td><em>{a.hypothesis}</em></td>
        </tr>'''

    # Stat cards
    def card(label, value, unit='', color='#2c7bb6', note=''):
        return f'''
        <div class="stat-card" style="border-top: 4px solid {color}">
          <div class="stat-value">{value}<span class="stat-unit"> {unit}</span></div>
          <div class="stat-label">{label}</div>
          {f'<div class="stat-note">{note}</div>' if note else ''}
        </div>'''

    max_vibe = max(summary.max_vibe_x, summary.max_vibe_y, summary.max_vibe_z)
    vibe_color = '#d7191c' if max_vibe > 60 else '#fdae61' if max_vibe > 30 else '#1a9641'

    cards = (
        card('Flight Duration', f'{dur:.1f}', 's', '#1a9641') +
        card('Max Altitude AGL', f'{summary.max_alt_agl_m:.1f}', 'm', '#2c7bb6') +
        card('Max Speed', f'{summary.max_speed_ms:.1f}', 'm/s', '#7b2d8b') +
        card('Battery Min', f'{summary.volt_min:.2f}', 'V', '#1a9641' if summary.volt_min > 14 else '#d7191c') +
        card('Max Vibration', f'{max_vibe:.1f}', 'm/s²', vibe_color,
             '⚠ CRITICAL' if max_vibe > 60 else '⚠ WARNING' if max_vibe > 30 else '✓ OK') +
        card('GPS Satellites', f'{summary.gps_sats_min}–{summary.gps_sats_max}', '', '#2c7bb6') +
        card('Anomalies', f'{crit_count}C / {warn_count}W / {info_count}I', '',
             '#d7191c' if crit_count else '#fdae61' if warn_count else '#1a9641') +
        card('Boot Cycles', str(summary.reboot_count), '', '#888')
    )

    # Nav items
    nav_links = ''.join(f'<a href="#{k}">{k.replace("_"," ").title()}</a>'
                        for k in plot_b64 if k != 'dashboard')

    html = f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
  <title>Flight Analysis — {log_filename}</title>
  <style>
    :root {{
      --bg: #f4f7fb; --card: #fff; --primary: #1a3a5c;
      --accent: #2c7bb6; --border: #dde4ee; --text: #222;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ font-family: 'Segoe UI', Arial, sans-serif; background: var(--bg);
            color: var(--text); font-size: 15px; }}

    /* Top bar */
    .topbar {{ background: var(--primary); color: #fff; padding: 18px 32px;
               display: flex; justify-content: space-between; align-items: center; }}
    .topbar h1 {{ font-size: 1.3em; font-weight: 700; }}
    .topbar .meta {{ font-size: 0.8em; opacity: 0.8; text-align: right; }}

    /* Side nav */
    .layout {{ display: flex; min-height: calc(100vh - 60px); }}
    .sidenav {{ width: 200px; background: #fff; border-right: 1px solid var(--border);
                position: sticky; top: 0; height: 100vh; overflow-y: auto;
                padding: 16px 0; flex-shrink: 0; }}
    .sidenav a {{ display: block; padding: 8px 20px; color: var(--accent);
                  text-decoration: none; font-size: 0.85em; border-left: 3px solid transparent; }}
    .sidenav a:hover {{ background: var(--bg); border-left-color: var(--accent); }}

    /* Main content */
    .main {{ flex: 1; padding: 32px; max-width: 1100px; }}

    /* Stat cards */
    .cards {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
              gap: 16px; margin: 24px 0; }}
    .stat-card {{ background: var(--card); border: 1px solid var(--border);
                  border-radius: 8px; padding: 16px; text-align: center; }}
    .stat-value {{ font-size: 1.8em; font-weight: 700; color: var(--primary); }}
    .stat-unit  {{ font-size: 0.6em; font-weight: normal; color: #666; }}
    .stat-label {{ color: #666; font-size: 0.8em; margin-top: 4px; }}
    .stat-note  {{ font-size: 0.75em; margin-top: 4px; font-weight: bold; }}

    /* Section */
    .section {{ background: var(--card); border: 1px solid var(--border);
                border-radius: 10px; padding: 24px; margin-bottom: 28px; }}
    .section h2 {{ color: var(--primary); font-size: 1.2em; margin-bottom: 12px;
                   padding-bottom: 8px; border-bottom: 2px solid var(--border); }}
    .section p  {{ line-height: 1.7; color: #444; margin-bottom: 12px; }}

    /* Plot */
    .plot-wrap {{ text-align: center; margin: 16px 0; }}
    .plot-wrap img {{ max-width: 100%; border: 1px solid var(--border);
                      border-radius: 6px; box-shadow: 0 2px 8px rgba(0,0,0,.08); }}
    .caption {{ font-size: 0.82em; color: #777; margin-top: 6px; font-style: italic; }}

    /* Tables */
    table {{ width: 100%; border-collapse: collapse; font-size: 0.88em; }}
    th {{ background: var(--primary); color: #fff; padding: 8px 10px; text-align: left; }}
    td {{ padding: 7px 10px; border-bottom: 1px solid var(--border); vertical-align: top; }}
    tr:nth-child(even) td {{ background: var(--bg); }}

    /* Tags */
    .tag {{ display: inline-block; padding: 2px 7px; border-radius: 10px;
            font-size: 0.78em; font-weight: bold; }}
    .tag-arm   {{ background: #d4edda; color: #155724; }}
    .tag-event {{ background: #cce5ff; color: #004085; }}
    .tag-mode  {{ background: #e2d9f3; color: #4a235a; }}
    .tag-msg   {{ background: #f0f0f0; color: #444; }}
    .tag-error {{ background: #f8d7da; color: #721c24; }}

    /* Anomaly banner */
    .anom-banner {{ border-radius: 8px; padding: 14px 18px; margin-bottom: 16px; }}
    .anom-critical {{ background: #ffd0d0; border-left: 5px solid #d7191c; }}
    .anom-warning  {{ background: #fff3cd; border-left: 5px solid #fdae61; }}
    .anom-ok       {{ background: #d4edda; border-left: 5px solid #1a9641; }}

    /* Collapsible */
    details {{ margin-bottom: 12px; }}
    summary  {{ cursor: pointer; padding: 8px; background: var(--bg);
                border-radius: 6px; font-weight: 600; }}
    summary:hover {{ background: #e4ecf7; }}
    details[open] summary {{ border-bottom: 1px solid var(--border); }}
    .detail-body {{ padding: 12px; }}

    /* Responsive */
    @media (max-width: 700px) {{
      .sidenav {{ display: none; }}
      .main {{ padding: 16px; }}
    }}
  </style>
</head>
<body>

<div class="topbar">
  <div>
    <h1>&#9992; ArduPilot Flight Analysis Report</h1>
    <div style="font-size:0.85em;opacity:0.8;margin-top:4px">{log_filename}</div>
  </div>
  <div class="meta">
    {summary.firmware}<br>
    {summary.hardware}<br>
    Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}
  </div>
</div>

<div class="layout">
  <nav class="sidenav">
    <a href="#summary"><b>&#128200; Summary</b></a>
    <a href="#timeline">&#128337; Timeline</a>
    {nav_links}
    <a href="#anomalies">&#9888; Anomalies</a>
    <a href="#dashboard">&#128444; Dashboard</a>
  </nav>

  <div class="main">

    <!-- SUMMARY -->
    <div class="section" id="summary">
      <h2>&#128200; Flight Summary</h2>
      {"" if not crit_count else f'<div class="anom-banner anom-critical">&#9888; <strong>{crit_count} Critical anomaly/anomalies detected</strong> — scroll to Anomalies section for details.</div>'}
      {"" if not warn_count else f'<div class="anom-banner anom-warning">&#9888; <strong>{warn_count} Warning(s)</strong> — scroll to Anomalies section for details.</div>'}
      {"" if crit_count or warn_count else '<div class="anom-banner anom-ok">&#10003; No critical anomalies detected. Flight appears normal.</div>'}

      <div class="cards">{cards}</div>

      <details>
        <summary>Hardware Details</summary>
        <div class="detail-body">
          <table>
            <tr><th>Field</th><th>Value</th></tr>
            <tr><td>Firmware</td><td>{summary.firmware}</td></tr>
            <tr><td>Hardware</td><td>{summary.hardware}</td></tr>
            <tr><td>Frame</td><td>{summary.frame}</td></tr>
            <tr><td>RC Protocol</td><td>{summary.rc_protocol}</td></tr>
            <tr><td>GPS</td><td>{summary.gps_model}</td></tr>
            <tr><td>Location</td><td>{summary.home_lat:.5f}°N, {summary.home_lng:.5f}°E</td></tr>
            <tr><td>Home Alt MSL</td><td>{summary.home_alt_m:.1f} m</td></tr>
            <tr><td>Max Speed</td><td>{summary.max_speed_ms:.2f} m/s</td></tr>
            <tr><td>Roll Max</td><td>{summary.roll_max_abs:.1f}°</td></tr>
            <tr><td>Pitch Max</td><td>{summary.pitch_max_abs:.1f}°</td></tr>
            <tr><td>EKF SV Max</td><td>{summary.ekf_sv_max:.3f}</td></tr>
            <tr><td>EKF errRP Max</td><td>{summary.ekf_err_rp_max:.4f}</td></tr>
          </table>
        </div>
      </details>
    </div>

    <!-- TIMELINE -->
    <div class="section" id="timeline">
      <h2>&#128337; Flight Timeline</h2>
      <p>Reconstructed from ARM, EV, MODE, MSG, and ERR records.</p>
      <div style="max-height:400px;overflow-y:auto">
        <table>
          <tr><th>Time (s)</th><th>Type</th><th>Description</th></tr>
          {timeline_rows}
        </table>
      </div>
    </div>

    <!-- SENSOR SECTIONS -->
    {plot_section('&#127757; GPS Trajectory', 'gps_track',
        f'GPS maintained {summary.gps_sats_min}–{summary.gps_sats_max} satellites, '
        f'HDop {summary.hdop_min:.2f}–{summary.hdop_max:.2f}. '
        f'Flight track spanned ~{summary.gps_lat_span_m:.1f} m N-S by ~{summary.gps_lng_span_m:.1f} m E-W.',
        'Full log GPS track (left) and in-flight zoomed track (right).')}

    {plot_section('&#9928; Altitude Profile', 'altitude',
        f'Max altitude AGL: <strong>{summary.max_alt_agl_m:.2f} m</strong>. '
        'Desired vs actual altitude tracking indicates autopilot altitude controller performance.',
        'Full log altitude (top) and in-flight profile with event markers (bottom).')}

    {plot_section('&#9992; Attitude', 'attitude',
        f'Max Roll: <strong>{summary.roll_max_abs:.1f}°</strong>, '
        f'Max Pitch: <strong>{summary.pitch_max_abs:.1f}°</strong>.',
        'Roll, Pitch, and Yaw — actual (solid) vs desired (dashed).')}

    {plot_section('&#128267; Battery', 'battery',
        f'Voltage: <strong>{summary.volt_min:.2f} V – {summary.volt_max:.2f} V</strong>. '
        f'Peak current: <strong>{summary.curr_max:.1f} A</strong>. '
        f'Min remaining: <strong>{summary.batt_remaining_min:.0f}%</strong>.',
        'Voltage (top), current draw (middle), and remaining capacity (bottom).')}

    {plot_section('&#128288; Vibration', 'vibration',
        f'Thresholds: &lt;30 m/s² OK | 30–60 WARNING | &gt;60 CRITICAL. '
        f'Peak: VibeX={summary.max_vibe_x:.1f}, VibeY={summary.max_vibe_y:.1f}, '
        f'VibeZ={summary.max_vibe_z:.1f} m/s².',
        'IMU0 (top) and IMU1 (bottom) vibration. Dashed lines = thresholds.')}

    {plot_section('&#127918; RC Inputs & Motors', 'rc_motors',
        'C1=Roll, C2=Pitch, C3=Throttle, C4=Yaw. Motor outputs show differential thrust.',
        'RC input channels (top) and motor PWM outputs (bottom).')}

    {plot_section('&#128202; EKF3 Health', 'ekf',
        f'Innovation variance thresholds: &lt;0.5 OK | 0.5–1.0 WARNING | &gt;1.0 CRITICAL. '
        f'Peak SV={summary.ekf_sv_max:.2f}, errRP={summary.ekf_err_rp_max:.4f}.',
        'EKF3 innovation variances (top) and roll/pitch error (bottom).')}

    {plot_section('&#128268; IMU Data', 'imu',
        'Both IMU accelerometer and gyroscope channels. '
        'Divergence between IMU0 and IMU1 would indicate sensor failure.',
        'IMU0 and IMU1 accelerometer (top) and gyroscope (bottom).')}

    {plot_section('&#128245; Radio Failsafe', 'radio_failsafe',
        'RC channels extended past landing to capture any failsafe events.',
        'Extended RC view (top) and zoomed view at failsafe moment (bottom).')}

    <!-- LLM SECTIONS -->
    {"" if not llm.get("narrative") else f'''
    <div class="section" id="llm_narrative">
      <h2>&#129302; LLM Analysis Narrative</h2>
      <div style="background:#0d1117;color:#c8d3e0;padding:16px;border-radius:8px;font-family:monospace;font-size:0.9em;white-space:pre-wrap;line-height:1.7">''' + llm.get("narrative","") + '''</div>
    </div>'''}
    {"" if not llm.get("patterns") else f'''
    <div class="section" id="llm_patterns">
      <h2>&#128269; LLM Pattern Detection</h2>
      <div style="background:#0d1117;color:#c8d3e0;padding:16px;border-radius:8px;font-family:monospace;font-size:0.9em;white-space:pre-wrap;line-height:1.7">''' + llm.get("patterns","") + '''</div>
    </div>'''}
    {"" if not llm.get("maintenance") else f'''
    <div class="section" id="llm_maintenance">
      <h2>&#128295; LLM Maintenance Plan</h2>
      <div style="background:#0d1117;color:#c8d3e0;padding:16px;border-radius:8px;font-family:monospace;font-size:0.9em;white-space:pre-wrap;line-height:1.7">''' + llm.get("maintenance","") + '''</div>
    </div>'''}

    <!-- ANOMALIES -->
    <div class="section" id="anomalies">
      <h2>&#9888; Anomaly Summary</h2>
      {"<p>No anomalies detected across all sensors.</p>" if not summary.anomalies else ""}
      {'' if not summary.anomalies else f'''
      <table>
        <tr>
          <th>#</th><th>Severity</th><th>Category</th>
          <th>Title & Description</th><th>Hypothesis</th>
        </tr>
        {anom_rows}
      </table>'''}
    </div>

    <!-- DASHBOARD -->
    {plot_section("&#128444; Flight Summary Dashboard", "dashboard",
        "Comprehensive 9-panel overview of all key flight metrics.",
        "Dashboard: GPS track, altitude, battery, roll, pitch, yaw, vibration, GPS quality, and anomaly summary.")}

  </div><!-- /main -->
</div><!-- /layout -->

<script>
  // Smooth scroll for nav links
  document.querySelectorAll('a[href^="#"]').forEach(a => {{
    a.addEventListener('click', e => {{
      e.preventDefault();
      const target = document.querySelector(a.getAttribute('href'));
      if (target) target.scrollIntoView({{behavior:'smooth', block:'start'}});
    }});
  }});
</script>

</body>
</html>'''

    with open(out_path, 'w', encoding='utf-8') as fh:
        fh.write(html)

    return out_path
