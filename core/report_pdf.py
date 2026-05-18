"""
core/report_pdf.py
Generates a detailed multi-section PDF analysis report using reportlab.
"""

import os
from datetime import datetime
from reportlab.lib.pagesizes import A4
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Image,
                                PageBreak, Table, TableStyle, HRFlowable, KeepTogether)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_JUSTIFY

# ─── Style helpers ────────────────────────────────────────────────────────────

BLUE_DARK  = colors.HexColor('#1a3a5c')
BLUE_MED   = colors.HexColor('#2c5f8a')
BLUE_LIGHT = colors.HexColor('#dce8f8')
BLUE_BG    = colors.HexColor('#f0f7ff')
RED_BG     = colors.HexColor('#ffd0d0')
YELLOW_BG  = colors.HexColor('#fff3cd')
GREEN_BG   = colors.HexColor('#f0fff0')
WHITE      = colors.white
GREY       = colors.HexColor('#888888')


def _make_styles():
    base = getSampleStyleSheet()
    return {
        'title':   ParagraphStyle('Title2', parent=base['Title'],
                                  fontSize=22, textColor=BLUE_DARK, spaceAfter=6, alignment=TA_CENTER),
        'subtitle':ParagraphStyle('Sub', parent=base['Normal'],
                                  fontSize=13, textColor=BLUE_MED, alignment=TA_CENTER, spaceAfter=4),
        'h1':      ParagraphStyle('H1', parent=base['Heading1'],
                                  fontSize=14, textColor=BLUE_DARK, spaceBefore=14, spaceAfter=6,
                                  backColor=BLUE_BG, borderPad=4),
        'h2':      ParagraphStyle('H2', parent=base['Heading2'],
                                  fontSize=11, textColor=BLUE_MED, spaceBefore=10, spaceAfter=4),
        'body':    ParagraphStyle('Body', parent=base['Normal'],
                                  fontSize=10, leading=15, alignment=TA_JUSTIFY, spaceAfter=6),
        'bullet':  ParagraphStyle('Bullet', parent=base['Normal'],
                                  fontSize=10, leading=14, leftIndent=18, spaceAfter=3),
        'caption': ParagraphStyle('Cap', parent=base['Normal'],
                                  fontSize=8.5, textColor=GREY, alignment=TA_CENTER, spaceAfter=10),
        'warn':    ParagraphStyle('Warn', parent=base['Normal'],
                                  fontSize=10, leading=14, leftIndent=14,
                                  textColor=colors.HexColor('#7a3000'), backColor=YELLOW_BG, spaceAfter=5),
        'crit':    ParagraphStyle('Crit', parent=base['Normal'],
                                  fontSize=10, leading=14, leftIndent=14,
                                  textColor=colors.HexColor('#8b0000'), backColor=RED_BG, spaceAfter=5),
        'ok':      ParagraphStyle('OK', parent=base['Normal'],
                                  fontSize=10, leading=14, leftIndent=14,
                                  textColor=colors.HexColor('#006400'), backColor=GREEN_BG, spaceAfter=5),
        'code':    ParagraphStyle('Code', parent=base['Code'],
                                  fontSize=8, leading=11, leftIndent=12,
                                  backColor=colors.HexColor('#f5f5f5'), spaceBefore=4, spaceAfter=4),
        'footer':  ParagraphStyle('Footer', parent=base['Normal'],
                                  fontSize=8, textColor=GREY, alignment=TA_CENTER),
    }


def _hr(): return HRFlowable(width='100%', thickness=0.5, color=colors.HexColor('#cccccc'),
                              spaceAfter=6, spaceBefore=6)

def _img(path, w=6.3*inch, caption=None):
    items = []
    if path and os.path.exists(path):
        h = w * 0.55
        items.append(Image(path, width=w, height=h))
    if caption:
        from reportlab.platypus import Paragraph as P
        st = _make_styles()
        items.append(P(caption, st['caption']))
    return items


def _meta_table(data_rows):
    t = Table(data_rows, colWidths=[1.7*inch, 2.5*inch, 1.5*inch, 2.2*inch])
    t.setStyle(TableStyle([
        ('FONTSIZE',    (0,0),(-1,-1), 9),
        ('FONTNAME',    (0,0),(0,-1),  'Helvetica-Bold'),
        ('FONTNAME',    (2,0),(2,-1),  'Helvetica-Bold'),
        ('BACKGROUND',  (0,0),(0,-1),  BLUE_LIGHT),
        ('BACKGROUND',  (2,0),(2,-1),  BLUE_LIGHT),
        ('ROWBACKGROUNDS',(0,0),(-1,-1), [BLUE_BG, WHITE]),
        ('GRID',        (0,0),(-1,-1), 0.4, colors.HexColor('#aaccee')),
        ('TOPPADDING',  (0,0),(-1,-1), 4),
        ('BOTTOMPADDING',(0,0),(-1,-1), 4),
    ]))
    return t


def generate_pdf(summary, timeline, plot_paths: dict, out_path: str, log_filename: str,
                 llm_content: dict = None):
    """
    Build the full PDF report.

    Parameters
    ----------
    summary     : FlightSummary from analyzer.py
    timeline    : list of (t, type, desc) from analyzer.build_timeline()
    plot_paths  : dict {plot_name: png_filepath}
    out_path    : output PDF path
    log_filename: original log file name (for title)
    """
    st = _make_styles()
    story = []

    def body(txt):  return Paragraph(txt, st['body'])
    def h1(txt):    return Paragraph(txt, st['h1'])
    def h2(txt):    return Paragraph(txt, st['h2'])
    def bullet(txt):return Paragraph(f'&#8226; {txt}', st['bullet'])
    def warn(txt):  return Paragraph(f'&#9888;  {txt}', st['warn'])
    def crit(txt):  return Paragraph(f'&#9888;  {txt}', st['crit'])
    def ok(txt):    return Paragraph(f'&#10003; {txt}', st['ok'])

    # ── COVER PAGE ────────────────────────────────────────────────────────────
    story += [Spacer(1, 0.7*inch),
              Paragraph('DRONE FLIGHT LOG ANALYSIS REPORT', st['title']),
              Paragraph('ArduPilot Post-Operation Analysis', st['subtitle']),
              _hr(), Spacer(1, 0.1*inch)]

    dur = summary.flight_duration_s
    meta_rows = [
        ['Log File',    log_filename,          'Generated',    datetime.now().strftime('%Y-%m-%d %H:%M')],
        ['Firmware',    summary.firmware[:35], 'Hardware',     summary.hardware[:30]],
        ['Frame',       summary.frame,         'RC Protocol',  summary.rc_protocol],
        ['GPS',         summary.gps_model[:35],'Location',     f'{summary.home_lat:.5f}, {summary.home_lng:.5f}'],
        ['Armed at',    f't = {summary.arm_time_s:.1f} s',
         'Disarmed at', f't = {summary.disarm_time_s:.1f} s'],
        ['Flight Duration', f'{dur:.1f} s ({dur/60:.1f} min)',
         'Max Altitude AGL', f'{summary.max_alt_agl_m:.2f} m'],
        ['Total Records', 'See analysis', 'Boot cycles', str(summary.reboot_count)],
        ['Critical Anomalies',
         str(sum(1 for a in summary.anomalies if a.severity=='CRITICAL')),
         'Warnings',
         str(sum(1 for a in summary.anomalies if a.severity=='WARNING'))],
    ]
    story += [_meta_table(meta_rows), Spacer(1, 0.2*inch)]

    # Anomaly quick-summary on cover
    if summary.anomalies:
        crit_count = sum(1 for a in summary.anomalies if a.severity=='CRITICAL')
        warn_count = sum(1 for a in summary.anomalies if a.severity=='WARNING')
        if crit_count:
            story.append(crit(f'{crit_count} CRITICAL anomaly/anomalies detected — see Section 12 for details.'))
        if warn_count:
            story.append(warn(f'{warn_count} WARNING(s) detected — see Section 12 for details.'))
    else:
        story.append(ok('No anomalies detected. Flight appears normal.'))

    story.append(PageBreak())

    # ── 1. OVERVIEW ───────────────────────────────────────────────────────────
    story += [h1('1. Overview & Methodology'),
              body('This report presents a comprehensive end-to-end analysis of an ArduPilot DataFlash '
                   'binary (.bin) flight log. The log was parsed at the binary level by decoding FMT '
                   '(format definition) records followed by all typed data records. Analysis covers the '
                   'complete flight lifecycle from power-on to power-off, including sensor health, '
                   'trajectory reconstruction, anomaly detection, and hypotheses for any glitches.'),
              body(f'Firmware: {summary.firmware} | Hardware: {summary.hardware} | Frame: {summary.frame}.'),
              Spacer(1, 0.1*inch)]

    # ── 2. FLIGHT TIMELINE ────────────────────────────────────────────────────
    story += [h1('2. Flight Timeline Reconstruction')]

    tbl_data = [['Time (s)', 'Type', 'Description']]
    for t, etype, desc in timeline[:60]:   # cap at 60 rows
        tbl_data.append([f'{t:.2f}', etype, desc[:80]])

    tbl = Table(tbl_data, colWidths=[0.9*inch, 0.9*inch, 5.6*inch])
    tbl.setStyle(TableStyle([
        ('BACKGROUND',    (0,0),(-1,0), BLUE_DARK),
        ('TEXTCOLOR',     (0,0),(-1,0), WHITE),
        ('FONTNAME',      (0,0),(-1,0), 'Helvetica-Bold'),
        ('FONTSIZE',      (0,0),(-1,-1), 8),
        ('ROWBACKGROUNDS',(0,1),(-1,-1), [BLUE_BG, WHITE]),
        ('GRID',          (0,0),(-1,-1), 0.3, colors.HexColor('#aaaaaa')),
        ('TOPPADDING',    (0,0),(-1,-1), 3),
        ('BOTTOMPADDING', (0,0),(-1,-1), 3),
        ('FONTNAME',      (0,1),(0,-1), 'Helvetica-Bold'),
    ]))
    story += [tbl, Spacer(1, 0.1*inch), PageBreak()]

    # ── LLM SECTIONS (if available) ───────────────────────────────────────────
    llm = llm_content or {}

    if llm.get('narrative'):
        story += [PageBreak(), h1('2b. LLM Analysis Narrative')]
        story.append(body('The following analysis was generated by a local LLM (Ollama). '
                          'It reasons over the full flight context to produce a written investigation.'))
        for para in llm['narrative'].split('\n\n'):
            para = para.strip()
            if not para: continue
            if para.startswith('#') or (para[0].isdigit() and len(para) < 60):
                story.append(h2(para.lstrip('#0123456789. ').strip()))
            else:
                story.append(body(para))
        story.append(PageBreak())

    if llm.get('patterns'):
        story += [h1('2c. LLM Pattern Detection')]
        story.append(body('Beyond rule-based checks, the LLM identified subtle patterns:'))
        for para in llm['patterns'].split('\n\n'):
            para = para.strip()
            if para: story.append(body(para))
        story.append(PageBreak())

    # ── 3–10. SENSOR SECTIONS ─────────────────────────────────────────────────
    sections = [
        ('3. GPS Trajectory & Location', 'gps_track',
         f'The GPS maintained status {summary.gps_status_min} (3=3D fix) throughout. '
         f'Satellite count ranged from {summary.gps_sats_min} to {summary.gps_sats_max} '
         f'with HDOP between {summary.hdop_min:.2f} and {summary.hdop_max:.2f}. '
         f'The in-flight ground track spanned approximately {summary.gps_lat_span_m:.1f} m '
         f'(N-S) by {summary.gps_lng_span_m:.1f} m (E-W).',
         'Figure 3 — GPS ground track (full log left, in-flight zoom right). '
         'Green triangle = takeoff, red inverted triangle = landing.'),

        ('4. Altitude Profile', 'altitude',
         f'Maximum barometric altitude above ground level was {summary.max_alt_agl_m:.2f} m. '
         f'The desired vs actual altitude tracking was used to assess altitude controller performance.',
         'Figure 4 — Full log barometric and GPS altitude (top). In-flight altitude with event markers (bottom).'),

        ('5. Attitude Analysis', 'attitude',
         f'During the flight, maximum roll deviation was {summary.roll_max_abs:.1f}° and '
         f'maximum pitch deviation was {summary.pitch_max_abs:.1f}°. '
         f'Desired vs actual tracking indicates autopilot controller health.',
         'Figure 5 — Roll (top), Pitch (middle), Yaw (bottom) — actual vs desired. '
         'Vertical markers show key flight events.'),

        ('6. Battery Health', 'battery',
         f'Voltage range during flight: {summary.volt_min:.2f} V – {summary.volt_max:.2f} V. '
         f'Peak current: {summary.curr_max:.2f} A. '
         f'Battery remaining stayed at {summary.batt_remaining_min:.0f}% minimum.',
         'Figure 6 — Battery voltage (top), current draw (middle), remaining capacity (bottom).'),

        ('7. Vibration Analysis', 'vibration',
         f'ArduPilot thresholds: < 30 m/s² (acceptable), 30–60 m/s² (warning), > 60 m/s² (critical). '
         f'Peak vibrations: X={summary.max_vibe_x:.1f}, Y={summary.max_vibe_y:.1f}, '
         f'Z={summary.max_vibe_z:.1f} m/s².',
         'Figure 7 — Vibration for IMU0 and IMU1. Dashed lines show warning (30) and critical (60) thresholds.'),

        ('8. RC Inputs & Motor Outputs', 'rc_motors',
         'RC channel inputs (C1=Roll, C2=Pitch, C3=Throttle, C4=Yaw) and motor PWM outputs '
         '(C1–C4 = Motor 1–4) are shown. Balanced motor outputs indicate healthy thrust distribution.',
         'Figure 8 — RC input channels (top) and motor output PWM (bottom).'),

        ('9. EKF3 Health & Innovations', 'ekf',
         'Innovation variances (SV=velocity, SP=position, SH=height, SM=magnetometer) indicate '
         'how well sensor measurements agree with EKF predictions. Values above 0.5 are warning; '
         f'above 1.0 is critical. Peak SV={summary.ekf_sv_max:.2f}, errRP={summary.ekf_err_rp_max:.3f}.',
         'Figure 9 — EKF3 innovation variances (top) and roll/pitch error (bottom).'),

        ('10. IMU Sensor Data', 'imu',
         'Both IMU accelerometer and gyroscope channels are shown. Divergence between IMU0 and IMU1 '
         'would indicate sensor failure. Consistent readings validate sensor integrity.',
         'Figure 10 — IMU0 and IMU1 accelerometer (top row) and gyroscope (bottom row).'),

        ('11. Radio Failsafe Analysis', 'radio_failsafe',
         'This section shows RC channel data extended past landing to capture any post-flight events '
         'such as transmitter power-off, range loss, or RC interference.',
         'Figure 11 — Extended RC channel view (top) and zoomed view at failsafe moment (bottom).'),
    ]

    for title, plot_key, description, caption in sections:
        story.append(h1(title))
        story.append(body(description))
        # Add any matching anomalies for this section
        category_map = {
            '3.': 'GPS', '4.': 'Altitude', '5.': 'Attitude',
            '6.': 'Battery', '7.': 'Vibration', '9.': 'EKF', '11.': 'Radio',
        }
        for prefix, cat in category_map.items():
            if title.startswith(prefix):
                for a in summary.anomalies:
                    if a.category == cat:
                        p = crit if a.severity == 'CRITICAL' else warn if a.severity == 'WARNING' else body
                        story.append(p(f'{a.title}: {a.description}'))
                        if a.hypothesis:
                            story.append(body(f'Hypothesis: {a.hypothesis}'))

        if plot_key in plot_paths:
            story += _img(plot_paths[plot_key], caption=caption)
        story.append(PageBreak())

    # ── 12. ANOMALY SUMMARY ───────────────────────────────────────────────────
    story += [h1('12. Anomaly Summary & Recommendations')]

    if not summary.anomalies:
        story.append(ok('No anomalies detected. Flight data appears normal across all sensors.'))
    else:
        anom_data = [['#', 'Severity', 'Category', 'Title', 'Hypothesis']]
        sev_colors = {'CRITICAL': RED_BG, 'WARNING': YELLOW_BG, 'INFO': WHITE}
        for i, a in enumerate(summary.anomalies, 1):
            anom_data.append([str(i), a.severity, a.category,
                               a.title[:40], a.hypothesis[:60]])

        atbl = Table(anom_data, colWidths=[0.3*inch, 0.8*inch, 0.8*inch, 2.5*inch, 3.5*inch])
        atbl.setStyle(TableStyle([
            ('BACKGROUND',   (0,0),(-1,0), BLUE_DARK),
            ('TEXTCOLOR',    (0,0),(-1,0), WHITE),
            ('FONTNAME',     (0,0),(-1,0), 'Helvetica-Bold'),
            ('FONTSIZE',     (0,0),(-1,-1), 8),
            ('GRID',         (0,0),(-1,-1), 0.3, colors.HexColor('#aaaaaa')),
            ('TOPPADDING',   (0,0),(-1,-1), 4),
            ('BOTTOMPADDING',(0,0),(-1,-1), 4),
            ('VALIGN',       (0,0),(-1,-1), 'TOP'),
        ]))
        # Row colors by severity
        for i, a in enumerate(summary.anomalies, 1):
            atbl.setStyle(TableStyle([
                ('BACKGROUND', (0,i),(-1,i), sev_colors.get(a.severity, WHITE))
            ]))

        story += [atbl, Spacer(1, 0.2*inch)]

    # Recommendations
    story += [h2('Recommendations')]
    recs = _build_recommendations(summary)
    for title, desc in recs:
        story.append(bullet(f'<b>{title}:</b> {desc}'))

    # Dashboard plot
    story += [PageBreak(), h1('13. Flight Summary Dashboard')]
    if 'dashboard' in plot_paths:
        story += _img(plot_paths['dashboard'], w=7.0*inch,
                      caption='Figure 13 — 9-panel summary dashboard.')

    # Methodology
    story += [PageBreak(), h1('14. Methodology & Tools'),
              body('Analysis pipeline: (1) Binary FMT record parsing → structure definitions; '
                   '(2) Typed record decoding with scaling; (3) Pandas DataFrames per message type; '
                   '(4) Anomaly detection against documented ArduPilot thresholds; '
                   '(5) Matplotlib visualizations; (6) reportlab PDF generation.'),
              body('Tools: Python 3.x, pandas, numpy, matplotlib, reportlab. '
                   'Equivalent MAVProxy tools: mavlogdump (raw extraction), '
                   'mavgraph (time-series plots), mavflightmodes (timeline).'),
              Spacer(1, 0.3*inch),
              Paragraph('— End of Report —', st['footer'])]

    # ── BUILD ─────────────────────────────────────────────────────────────────
    doc = SimpleDocTemplate(
        out_path, pagesize=A4,
        rightMargin=0.75*inch, leftMargin=0.75*inch,
        topMargin=0.75*inch, bottomMargin=0.75*inch,
        title=f'Flight Analysis — {log_filename}',
        author='ArduPilot Analyzer',
    )
    doc.build(story)
    return out_path


def _build_recommendations(summary):
    recs = []
    max_vibe = max(summary.max_vibe_x, summary.max_vibe_y, summary.max_vibe_z)
    if max_vibe > 30:
        recs.append(('Propeller inspection',
                      'Balance or replace all propellers. Use a prop balancer before flight.'))
        recs.append(('Motor shaft check',
                      'Spin each motor by hand and check for wobble. A bent shaft must be replaced.'))
        recs.append(('Vibration dampening',
                      'Ensure FC is mounted on dampening foam/gel. Check for compression fatigue.'))
    for a in summary.anomalies:
        if a.category == 'EKF':
            recs.append(('Compass placement',
                          'Increase separation from ESCs/cables. Use a GPS+compass mast if possible.'))
            break
    for a in summary.anomalies:
        if a.category == 'Radio':
            recs.append(('RC link procedure',
                          'Do not power off the transmitter until the drone is fully stowed.'))
            break
    if summary.reboot_count > 2:
        recs.append(('Pre-flight checklist',
                      'Standardize boot procedure to eliminate troubleshooting reboots.'))
    if summary.hdop_max > 2.0:
        recs.append(('GPS placement',
                      'Fly in open areas with unobstructed sky view. Avoid flying near buildings.'))
    if not recs:
        recs.append(('Continue monitoring', 'No immediate hardware concerns. Maintain regular maintenance schedule.'))
    return recs
