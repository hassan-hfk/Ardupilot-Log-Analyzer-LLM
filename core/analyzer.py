"""
core/analyzer.py
Derives high-level flight facts and anomalies from parsed records.
"""

import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any


# ─── Data classes ─────────────────────────────────────────────────────────────

@dataclass
class Anomaly:
    severity: str          # 'CRITICAL' | 'WARNING' | 'INFO'
    category: str          # e.g. 'Vibration'
    title: str
    description: str
    timestamp: Optional[float] = None
    hypothesis: str = ''


@dataclass
class FlightSummary:
    # hardware
    firmware: str = 'Unknown'
    hardware: str = 'Unknown'
    frame: str = 'Unknown'
    rc_protocol: str = 'Unknown'
    gps_model: str = 'Unknown'
    # timing
    log_start_s: float = 0.0
    arm_time_s: float = 0.0
    disarm_time_s: float = 0.0
    flight_duration_s: float = 0.0
    # position
    home_lat: float = 0.0
    home_lng: float = 0.0
    home_alt_m: float = 0.0
    max_alt_agl_m: float = 0.0
    max_speed_ms: float = 0.0
    gps_lat_span_m: float = 0.0
    gps_lng_span_m: float = 0.0
    # sensors
    max_vibe_x: float = 0.0
    max_vibe_y: float = 0.0
    max_vibe_z: float = 0.0
    vibe_clip_count: int = 0
    gps_sats_min: int = 0
    gps_sats_max: int = 0
    hdop_min: float = 0.0
    hdop_max: float = 0.0
    gps_status_min: int = 0
    # battery
    volt_min: float = 0.0
    volt_max: float = 0.0
    curr_max: float = 0.0
    batt_remaining_min: float = 100.0
    # attitude
    roll_max_abs: float = 0.0
    pitch_max_abs: float = 0.0
    # ekf
    ekf_sv_max: float = 0.0
    ekf_err_rp_max: float = 0.0
    # flight modes
    flight_modes: List[str] = field(default_factory=list)
    # counts
    error_count: int = 0
    reboot_count: int = 0
    anomalies: List[Anomaly] = field(default_factory=list)


# ─── Mode map ─────────────────────────────────────────────────────────────────

MODE_MAP = {
    0:'STABILIZE', 1:'ACRO', 2:'ALT_HOLD', 3:'AUTO', 4:'GUIDED',
    5:'LOITER', 6:'RTL', 7:'CIRCLE', 9:'LAND', 11:'DRIFT',
    13:'SPORT', 14:'FLIP', 15:'AUTOTUNE', 16:'POSHOLD', 17:'BRAKE',
    18:'THROW', 19:'AVOID_ADSB', 20:'GUIDED_NOGPS', 21:'SMART_RTL',
    22:'FLOWHOLD', 23:'FOLLOW', 24:'ZIGZAG', 25:'SYSTEMID',
    26:'AUTOROTATE', 27:'AUTO_RTL',
}

EV_MAP = {
    10:'Armed', 11:'Disarmed', 15:'Auto Armed', 16:'Takeoff',
    18:'Land Complete Start', 19:'Land Complete', 25:'Set Home',
    27:'Crash Disarmed', 28:'Timer Armed',
}

SUBSYS_MAP = {
    1:'MAIN', 2:'RADIO', 3:'COMPASS', 4:'OPTFLOW',
    5:'FAILSAFE_RADIO', 6:'FAILSAFE_BATT', 7:'FAILSAFE_GPS',
    8:'FAILSAFE_GCS', 9:'FAILSAFE_FENCE', 10:'FLIGHT_MODE',
    11:'GPS', 12:'CRASH_CHECK', 13:'FLIP', 14:'AUTOTUNE',
    15:'PARACHUTE', 16:'EKFCHECK', 17:'FAILSAFE_EKFINAV',
    18:'BAROMETER', 19:'CPU', 20:'FAILSAFE_ADSB', 21:'TERRAIN',
    22:'NAVIGATION', 23:'FAILSAFE_TERRAIN', 24:'EKF_PRIMARY',
    25:'THRUST_LOSS_CHECK', 26:'SENSOR', 27:'LOGGER',
}


def _df(records, key):
    data = records.get(key, [])
    if not data:
        return pd.DataFrame()
    return pd.DataFrame(data)


def _ts(df):
    return df['TimeUS'] / 1e6


def _flight_window(records):
    """
    Return (t_arm, t_disarm) for the LAST arm/disarm cycle.
    Tries ARM records first, then falls back to EV events, then full log span.
    """
    # ── Method 1: ARM records ─────────────────────────────────────────────────
    arm_df = _df(records, 'ARM')
    if not arm_df.empty:
        # Try every plausible column name
        for col in ('ArmState', 'armstate', 'State', 'state'):
            if col in arm_df.columns:
                try:
                    arm_vals = arm_df[col].astype(int)
                    armed    = arm_df[arm_vals == 1]
                    disarmed = arm_df[arm_vals == 0]
                    if not armed.empty:
                        t_arm    = float(_ts(armed).iloc[-1])
                        t_disarm = float(_ts(disarmed).iloc[-1]) if not disarmed.empty \
                                   else float(_ts(arm_df).iloc[-1]) + 60
                        if t_disarm > t_arm:
                            return t_arm, t_disarm
                except Exception:
                    continue

    # ── Method 2: EV (event) records — Armed=10, Disarmed=11 ─────────────────
    ev_df = _df(records, 'EV')
    if not ev_df.empty:
        id_col = next((c for c in ('Id', 'id', 'ID') if c in ev_df.columns), None)
        if id_col:
            try:
                ev_vals  = ev_df[id_col].astype(int)
                armed_ev    = ev_df[ev_vals == 10]
                disarmed_ev = ev_df[ev_vals == 11]
                if not armed_ev.empty:
                    t_arm    = float(_ts(armed_ev).iloc[-1])
                    t_disarm = float(_ts(disarmed_ev).iloc[-1]) if not disarmed_ev.empty \
                               else t_arm + 60
                    if t_disarm > t_arm:
                        return t_arm, t_disarm
            except Exception:
                pass

    # ── Method 3: CTUN/ATT — use full active log span as flight window ────────
    for key in ('CTUN', 'ATT', 'IMU', 'BAT'):
        df = _df(records, key)
        if not df.empty and 'TimeUS' in df.columns:
            t_vals = _ts(df)
            return float(t_vals.iloc[0]), float(t_vals.iloc[-1])

    return None, None


def _filt(df, t0, t1):
    if df.empty or 'TimeUS' not in df.columns:
        return df
    t = _ts(df)
    return df[(t >= t0) & (t <= t1)].copy()


# ─── Main analysis function ────────────────────────────────────────────────────

def analyze(records: dict) -> FlightSummary:
    s = FlightSummary()

    # ── Hardware / firmware ──────────────────────────────────────────────────
    msg_df = _df(records, 'MSG')
    if not msg_df.empty and 'Message' in msg_df.columns:
        msgs = msg_df['Message'].tolist()
        for m in msgs:
            if 'ArduCopter' in m or 'ArduPlane' in m or 'ArduRover' in m:
                s.firmware = m.strip()
            if 'Pixhawk' in m or 'CubeBlack' in m or 'Matek' in m or 'Kakute' in m:
                s.hardware = m.strip()
            if 'Frame:' in m:
                s.frame = m.replace('Frame:', '').strip()
            if 'RC Protocol:' in m:
                s.rc_protocol = m.replace('RC Protocol:', '').strip()
            if 'u-blox' in m or 'GPS' in m:
                if 'detected' in m:
                    s.gps_model = m.strip()

        # Count reboots = number of firmware version messages
        s.reboot_count = sum(1 for m in msgs if ('ArduCopter' in m or 'ArduPlane' in m or 'ArduRover' in m))

    # ── Timing ───────────────────────────────────────────────────────────────
    t_arm, t_disarm = _flight_window(records)
    if t_arm is not None:
        s.arm_time_s      = t_arm
        s.disarm_time_s   = t_disarm
        s.flight_duration_s = max(0.0, t_disarm - t_arm)
    else:
        # fallback: use full log span
        for key in ['IMU', 'BAT', 'ATT']:
            df = _df(records, key)
            if not df.empty:
                s.arm_time_s    = _ts(df).iloc[0]
                s.disarm_time_s = _ts(df).iloc[-1]
                s.flight_duration_s = s.disarm_time_s - s.arm_time_s
                break

    t0, t1 = s.arm_time_s, s.disarm_time_s

    # ── Flight modes ─────────────────────────────────────────────────────────
    mode_df = _df(records, 'MODE')
    if not mode_df.empty:
        col = 'Mode' if 'Mode' in mode_df.columns else 'ModeNum'
        if col in mode_df.columns:
            s.flight_modes = [MODE_MAP.get(int(m), f'UNKNOWN({m})') for m in mode_df[col].tolist()]

    # ── GPS ──────────────────────────────────────────────────────────────────
    gps_df = _df(records, 'GPS')
    if not gps_df.empty and 'Lat' in gps_df.columns:
        gf = _filt(gps_df, t0, t1)
        if not gf.empty:
            s.home_lat   = float(gf['Lat'].iloc[0])
            s.home_lng   = float(gf['Lng'].iloc[0])
            s.home_alt_m = float(gf['Alt'].mean()) if 'Alt' in gf.columns else 0.0
            if 'NSats' in gf.columns:
                s.gps_sats_min = int(gf['NSats'].min())
                s.gps_sats_max = int(gf['NSats'].max())
            if 'HDop' in gf.columns:
                s.hdop_min = float(gf['HDop'].min())
                s.hdop_max = float(gf['HDop'].max())
            if 'Status' in gf.columns:
                s.gps_status_min = int(gf['Status'].min())
            if 'Spd' in gf.columns:
                s.max_speed_ms = float(gf['Spd'].max())

            lat_span = (gf['Lat'].max() - gf['Lat'].min()) * 111320
            lng_span = (gf['Lng'].max() - gf['Lng'].min()) * 111320 * np.cos(np.radians(s.home_lat))
            s.gps_lat_span_m = round(lat_span, 1)
            s.gps_lng_span_m = round(lng_span, 1)

    # ── Altitude ─────────────────────────────────────────────────────────────
    baro_df = _df(records, 'BARO')
    if not baro_df.empty and 'Alt' in baro_df.columns:
        bf = _filt(baro_df, t0, t1)
        if not bf.empty:
            s.max_alt_agl_m = float(bf['Alt'].max())

    # ── Attitude ─────────────────────────────────────────────────────────────
    att_df = _df(records, 'ATT')
    if not att_df.empty:
        af = _filt(att_df, t0, t1)
        if not af.empty:
            if 'Roll' in af.columns:
                s.roll_max_abs  = float(af['Roll'].abs().max())
            if 'Pitch' in af.columns:
                s.pitch_max_abs = float(af['Pitch'].abs().max())

    # ── Battery ──────────────────────────────────────────────────────────────
    bat_df = _df(records, 'BAT')
    if not bat_df.empty:
        bf = _filt(bat_df, t0, t1)
        if not bf.empty:
            if 'Volt' in bf.columns:
                s.volt_min = float(bf['Volt'].min())
                s.volt_max = float(bf['Volt'].max())
            if 'Curr' in bf.columns:
                s.curr_max = float(bf['Curr'].max())
            if 'RemPct' in bf.columns:
                s.batt_remaining_min = float(bf['RemPct'].min())

    # ── Vibration ────────────────────────────────────────────────────────────
    vibe_df = _df(records, 'VIBE')
    if not vibe_df.empty:
        vf = _filt(vibe_df, t0, t1)
        if not vf.empty:
            if 'VibeX' in vf.columns: s.max_vibe_x = float(vf['VibeX'].max())
            if 'VibeY' in vf.columns: s.max_vibe_y = float(vf['VibeY'].max())
            if 'VibeZ' in vf.columns: s.max_vibe_z = float(vf['VibeZ'].max())
            if 'Clip'  in vf.columns: s.vibe_clip_count = int(vf['Clip'].max())

    # ── EKF ──────────────────────────────────────────────────────────────────
    xkf4_df = _df(records, 'XKF4')
    if not xkf4_df.empty:
        xf = _filt(xkf4_df, t0, t1)
        if not xf.empty:
            if 'SV' in xf.columns:    s.ekf_sv_max     = float(xf['SV'].max())
            if 'errRP' in xf.columns: s.ekf_err_rp_max = float(xf['errRP'].max())

    # ── Errors ───────────────────────────────────────────────────────────────
    err_df = _df(records, 'ERR')
    s.error_count = len(err_df)

    # ── ANOMALY DETECTION ────────────────────────────────────────────────────
    anoms = []

    # Vibration
    max_vibe = max(s.max_vibe_x, s.max_vibe_y, s.max_vibe_z)
    if max_vibe > 60:
        anoms.append(Anomaly(
            severity='CRITICAL', category='Vibration',
            title=f'Critical vibration level ({max_vibe:.1f} m/s²)',
            description=f'Maximum vibration exceeded the critical 60 m/s² threshold (VibeX={s.max_vibe_x:.1f}, VibeY={s.max_vibe_y:.1f}, VibeZ={s.max_vibe_z:.1f}).',
            timestamp=t0,
            hypothesis='Likely caused by: imbalanced/damaged propellers, bent motor shaft, loose motor mount, or insufficient FC vibration dampening.'
        ))
    elif max_vibe > 30:
        anoms.append(Anomaly(
            severity='WARNING', category='Vibration',
            title=f'Elevated vibration level ({max_vibe:.1f} m/s²)',
            description=f'Maximum vibration exceeded the warning 30 m/s² threshold.',
            timestamp=t0,
            hypothesis='Check propeller balance and motor mount tightness.'
        ))

    # Radio failsafe
    if not err_df.empty and 'Subsys' in err_df.columns:
        radio_fs = err_df[err_df['Subsys'] == 5]
        if not radio_fs.empty:
            ts_val = float(_ts(radio_fs).iloc[0])
            anoms.append(Anomaly(
                severity='WARNING', category='Radio',
                title='Radio Failsafe triggered',
                description='FAILSAFE_RADIO (Subsys=5) error recorded. RC link was lost.',
                timestamp=ts_val,
                hypothesis='Operator turned off transmitter, RC range exceeded, or interference. If mid-flight, drone would have triggered RTL/LAND automatically.'
            ))
        batt_fs = err_df[err_df['Subsys'] == 6]
        if not batt_fs.empty:
            anoms.append(Anomaly(
                severity='CRITICAL', category='Battery',
                title='Battery Failsafe triggered',
                description='FAILSAFE_BATT (Subsys=6) error recorded.',
                timestamp=float(_ts(batt_fs).iloc[0]),
                hypothesis='Battery voltage dropped below failsafe threshold. Check battery health and capacity for mission duration.'
            ))
        gps_fs = err_df[err_df['Subsys'] == 7]
        if not gps_fs.empty:
            anoms.append(Anomaly(
                severity='CRITICAL', category='GPS',
                title='GPS Failsafe triggered',
                description='FAILSAFE_GPS (Subsys=7) error recorded.',
                timestamp=float(_ts(gps_fs).iloc[0]),
                hypothesis='GPS fix was lost during flight. Check antenna placement and ensure clear sky view.'
            ))
        ekf_fs = err_df[err_df['Subsys'] == 17]
        if not ekf_fs.empty:
            anoms.append(Anomaly(
                severity='CRITICAL', category='EKF',
                title='EKF Navigation Failsafe triggered',
                description='FAILSAFE_EKFINAV (Subsys=17) error recorded.',
                timestamp=float(_ts(ekf_fs).iloc[0]),
                hypothesis='EKF position estimate diverged. Often caused by GPS glitch, high vibration, or compass interference.'
            ))

    # EKF in-flight yaw alignment
    if not msg_df.empty and 'Message' in msg_df.columns:
        yaw_align = msg_df[msg_df['Message'].str.contains('in-flight yaw alignment', na=False)]
        if not yaw_align.empty:
            ts_val = float(_ts(yaw_align).iloc[0])
            if ts_val > t0:
                anoms.append(Anomaly(
                    severity='WARNING', category='EKF',
                    title='EKF yaw alignment completed in-flight',
                    description=f'EKF yaw alignment occurred {ts_val - t0:.1f}s after arming while airborne.',
                    timestamp=ts_val,
                    hypothesis='Compass could not lock heading on the ground (magnetic interference). Drone should be positioned away from metal objects and power cables during arming.'
                ))

    # GPS quality
    if s.hdop_max > 2.0:
        anoms.append(Anomaly(
            severity='WARNING', category='GPS',
            title=f'Poor GPS accuracy (HDop max={s.hdop_max:.2f})',
            description=f'HDop exceeded 2.0 (max={s.hdop_max:.2f}). Values above 2.0 indicate poor satellite geometry.',
            hypothesis='Fly in open areas with clear sky view. HDop < 1.0 is ideal.'
        ))

    # Battery
    if s.volt_min > 0 and s.batt_remaining_min < 20:
        anoms.append(Anomaly(
            severity='WARNING', category='Battery',
            title=f'Low battery remaining ({s.batt_remaining_min:.0f}%)',
            description=f'Battery capacity dropped to {s.batt_remaining_min:.0f}% during the flight.',
            hypothesis='Mission duration may be approaching battery limits. Consider landing earlier or using larger capacity battery.'
        ))

    # Large attitude deviations
    if s.roll_max_abs > 45 or s.pitch_max_abs > 45:
        anoms.append(Anomaly(
            severity='WARNING', category='Attitude',
            title=f'Extreme attitude (Roll={s.roll_max_abs:.1f}°, Pitch={s.pitch_max_abs:.1f}°)',
            description='Drone exceeded 45° tilt. This is near the stability limit for most multirotors.',
            hypothesis='High wind, aggressive maneuvers, or motor/prop failure causing asymmetric thrust.'
        ))
    elif s.roll_max_abs > 20 or s.pitch_max_abs > 20:
        anoms.append(Anomaly(
            severity='INFO', category='Attitude',
            title=f'Elevated attitude deviations (Roll={s.roll_max_abs:.1f}°, Pitch={s.pitch_max_abs:.1f}°)',
            description='Attitude exceeded 20° tilt — higher than typical hover values.',
            hypothesis='Active horizontal navigation, wind compensation, or aggressive pilot inputs.'
        ))

    # EKF innovations
    if s.ekf_sv_max > 1.0:
        anoms.append(Anomaly(
            severity='WARNING', category='EKF',
            title=f'High EKF velocity innovation (SV={s.ekf_sv_max:.2f})',
            description=f'EKF velocity innovation variance peaked at {s.ekf_sv_max:.2f} (critical threshold: 1.0).',
            hypothesis='GPS glitch, high vibration interfering with IMU, or sudden wind gust. Cross-check with GPS and VIBE data.'
        ))

    # Multiple reboots
    if s.reboot_count > 1:
        anoms.append(Anomaly(
            severity='INFO', category='System',
            title=f'{s.reboot_count} system boot cycles detected',
            description=f'The flight controller rebooted {s.reboot_count} times before/during this log.',
            hypothesis='Operator was troubleshooting before flight, or power supply instability caused unexpected reboots.'
        ))

    # Sort: CRITICAL > WARNING > INFO
    order = {'CRITICAL': 0, 'WARNING': 1, 'INFO': 2}
    s.anomalies = sorted(anoms, key=lambda a: order.get(a.severity, 3))

    return s


def build_timeline(records: dict) -> list:
    """Return a list of (timestamp_s, event_type, description) tuples sorted by time."""
    events = []

    # ARM records
    arm_df = _df(records, 'ARM')
    if not arm_df.empty and 'ArmState' in arm_df.columns:
        for _, row in arm_df.iterrows():
            t = row['TimeUS'] / 1e6
            state = int(row.get('ArmState', 0))
            label = 'ARMED' if state == 1 else 'DISARMED'
            events.append((t, 'ARM', label))

    # EV records
    ev_df = _df(records, 'EV')
    if not ev_df.empty:
        id_col = 'Id' if 'Id' in ev_df.columns else 'id'
        if id_col in ev_df.columns:
            for _, row in ev_df.iterrows():
                t   = row['TimeUS'] / 1e6
                eid = int(row[id_col])
                desc = EV_MAP.get(eid, f'Event {eid}')
                events.append((t, 'EVENT', desc))

    # MODE records
    mode_df = _df(records, 'MODE')
    if not mode_df.empty:
        col = 'Mode' if 'Mode' in mode_df.columns else 'ModeNum'
        if col in mode_df.columns:
            for _, row in mode_df.iterrows():
                t    = row['TimeUS'] / 1e6
                mode = MODE_MAP.get(int(row[col]), f'MODE({row[col]})')
                events.append((t, 'MODE', f'→ {mode}'))

    # MSG records
    msg_df = _df(records, 'MSG')
    if not msg_df.empty and 'Message' in msg_df.columns:
        for _, row in msg_df.iterrows():
            t   = row['TimeUS'] / 1e6
            msg = str(row['Message']).strip()
            events.append((t, 'MSG', msg))

    # ERR records
    err_df = _df(records, 'ERR')
    if not err_df.empty and 'Subsys' in err_df.columns:
        for _, row in err_df.iterrows():
            t    = row['TimeUS'] / 1e6
            sub  = SUBSYS_MAP.get(int(row['Subsys']), f'SUBSYS({row["Subsys"]})')
            code = int(row.get('ECode', 0))
            events.append((t, 'ERROR', f'ERR [{sub}] code={code}'))

    events.sort(key=lambda x: x[0])
    return events
