"""
core/plots.py
Generates all analysis plots and returns them as file paths or base64 strings.
"""

import os
import io
import base64
import warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.gridspec as gridspec
warnings.filterwarnings('ignore')

COLORS = {
    'primary':  '#2c7bb6',
    'success':  '#1a9641',
    'warning':  '#fdae61',
    'danger':   '#d7191c',
    'purple':   '#7b2d8b',
    'grey':     '#888888',
    'desired':  '#e84343',
}

EVENT_MARKERS = []  # filled per plot as needed

def _df(records, key):
    data = records.get(key, [])
    return pd.DataFrame(data) if data else pd.DataFrame()

def _ts(df):
    return df['TimeUS'] / 1e6

def _filt(df, t0, t1):
    if df.empty or 'TimeUS' not in df.columns:
        return df
    t = _ts(df)
    return df[(t >= t0) & (t <= t1)].copy()

def _add_events(ax, t_arm, t_land, t_ekf=None, t_land_mode=None):
    if t_arm:   ax.axvline(t_arm,       color=COLORS['success'],  ls='--', lw=1.2, alpha=0.7, label='Armed')
    if t_land:  ax.axvline(t_land,      color=COLORS['danger'],   ls='--', lw=1.2, alpha=0.7, label='Disarmed')
    if t_ekf:   ax.axvline(t_ekf,       color=COLORS['warning'],  ls='-.', lw=1.2, alpha=0.8, label='EKF Yaw Align')
    if t_land_mode: ax.axvline(t_land_mode, color=COLORS['purple'], ls=':', lw=1.2, alpha=0.8, label='LAND mode')

def _get_event_times(records):
    """Extract key event timestamps."""
    times = {'arm': None, 'disarm': None, 'ekf_yaw': None, 'land_mode': None}
    arm_df = _df(records, 'ARM')
    if not arm_df.empty and 'ArmState' in arm_df.columns:
        armed    = arm_df[arm_df['ArmState'] == 1]
        disarmed = arm_df[arm_df['ArmState'] == 0]
        if not armed.empty:    times['arm']    = float(_ts(armed).iloc[-1])
        if not disarmed.empty: times['disarm'] = float(_ts(disarmed).iloc[-1])
    msg_df = _df(records, 'MSG')
    if not msg_df.empty and 'Message' in msg_df.columns:
        yaw = msg_df[msg_df['Message'].str.contains('in-flight yaw alignment', na=False)]
        if not yaw.empty: times['ekf_yaw'] = float(_ts(yaw).iloc[0])
    mode_df = _df(records, 'MODE')
    if not mode_df.empty:
        col = 'Mode' if 'Mode' in mode_df.columns else 'ModeNum'
        if col in mode_df.columns:
            land = mode_df[mode_df[col] == 9]
            if not land.empty: times['land_mode'] = float(_ts(land).iloc[0])
    return times


def _fig_to_base64(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format='png', dpi=130, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    buf.seek(0)
    b64 = base64.b64encode(buf.read()).decode('utf-8')
    plt.close(fig)
    return b64


def _fig_to_file(fig, path):
    fig.savefig(path, dpi=130, bbox_inches='tight',
                facecolor='white', edgecolor='none')
    plt.close(fig)


def generate_all_plots(records: dict, out_dir: str = None):
    """
    Generate all plots.
    Returns dict {plot_name: base64_png_string} if out_dir is None,
    else saves PNGs to out_dir and returns {plot_name: filepath}.
    """
    ev = _get_event_times(records)
    t0 = ev['arm']   or 0
    t1 = ev['disarm'] or 1e9

    results = {}

    generators = [
        ('gps_track',       _plot_gps_track),
        ('altitude',        _plot_altitude),
        ('attitude',        _plot_attitude),
        ('battery',         _plot_battery),
        ('vibration',       _plot_vibration),
        ('rc_motors',       _plot_rc_motors),
        ('ekf',             _plot_ekf),
        ('imu',             _plot_imu),
        ('radio_failsafe',  _plot_radio_failsafe),
        ('dashboard',       _plot_dashboard),
    ]

    for name, fn in generators:
        try:
            fig = fn(records, t0, t1, ev)
            if fig is None:
                continue
            if out_dir:
                path = os.path.join(out_dir, f'{name}.png')
                _fig_to_file(fig, path)
                results[name] = path
            else:
                results[name] = _fig_to_base64(fig)
        except Exception as e:
            print(f'[plots] {name} failed: {e}')

    return results


# ─── Individual plot functions ────────────────────────────────────────────────

def _plot_gps_track(records, t0, t1, ev):
    gps_df = _df(records, 'GPS')
    if gps_df.empty or 'Lat' not in gps_df.columns:
        return None

    gf = _filt(gps_df, t0, t1)
    if gf.empty:
        gf = gps_df

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    fig.suptitle('GPS Trajectory & Ground Track', fontsize=13, fontweight='bold')

    # Full log
    ax = axes[0]
    sc = ax.scatter(gps_df['Lng'], gps_df['Lat'], c=_ts(gps_df),
                    cmap='viridis', s=6, label='Full log')
    ax.scatter(gf['Lng'].iloc[0],  gf['Lat'].iloc[0],  c='green', s=120, marker='^', zorder=10, label='Takeoff')
    ax.scatter(gf['Lng'].iloc[-1], gf['Lat'].iloc[-1], c='red',   s=120, marker='v', zorder=10, label='Landing')
    plt.colorbar(sc, ax=ax, label='Time (s)')
    ax.set_xlabel('Longitude'); ax.set_ylabel('Latitude')
    ax.set_title('Full Log GPS Track')
    ax.legend(fontsize=8); ax.ticklabel_format(useOffset=False); ax.grid(True, alpha=0.3)

    # Flight only
    ax = axes[1]
    ax.plot(gf['Lng'], gf['Lat'], color=COLORS['primary'], lw=1.5, alpha=0.8)
    ax.scatter(gf['Lng'], gf['Lat'], c=_ts(gf), cmap='plasma', s=12, zorder=4)
    ax.scatter(gf['Lng'].iloc[0],  gf['Lat'].iloc[0],  c='green', s=150, marker='^', zorder=10,
               label=f'Takeoff\n{gf["Lat"].iloc[0]:.5f}, {gf["Lng"].iloc[0]:.5f}')
    ax.scatter(gf['Lng'].iloc[-1], gf['Lat'].iloc[-1], c='red',   s=150, marker='v', zorder=10,
               label=f'Landing\n{gf["Lat"].iloc[-1]:.5f}, {gf["Lng"].iloc[-1]:.5f}')
    lat_m = (gf['Lat'].max()-gf['Lat'].min())*111320
    lng_m = (gf['Lng'].max()-gf['Lng'].min())*111320*np.cos(np.radians(gf['Lat'].mean()))
    ax.set_xlabel(f'Longitude  (~{lng_m:.1f} m span)')
    ax.set_ylabel(f'Latitude  (~{lat_m:.1f} m span)')
    ax.set_title('In-Flight Track (Zoomed)')
    ax.legend(fontsize=7); ax.ticklabel_format(useOffset=False); ax.grid(True, alpha=0.3)

    plt.tight_layout()
    return fig


def _plot_altitude(records, t0, t1, ev):
    baro_df = _df(records, 'BARO')
    ctun_df = _df(records, 'CTUN')
    gps_df  = _df(records, 'GPS')
    if baro_df.empty:
        return None

    fig, axes = plt.subplots(2, 1, figsize=(13, 8))
    fig.suptitle('Altitude Profile', fontsize=13, fontweight='bold')

    # Full log
    ax = axes[0]
    ax.plot(_ts(baro_df), baro_df['Alt'], color=COLORS['primary'], lw=1, label='Baro Alt (AGL)')
    if not gps_df.empty and 'Alt' in gps_df.columns:
        ax2 = ax.twinx()
        ax2.plot(_ts(gps_df), gps_df['Alt'], color=COLORS['success'], lw=1, ls='--', alpha=0.6, label='GPS Alt (MSL)')
        ax2.set_ylabel('GPS Alt MSL (m)', color=COLORS['success'])
    _add_events(ax, ev['arm'], ev['disarm'])
    ax.set_ylabel('Baro Alt AGL (m)', color=COLORS['primary'])
    ax.set_title('Full Log Altitude'); ax.legend(loc='upper left'); ax.grid(True, alpha=0.3)

    # Flight window
    ax = axes[1]
    baro_f = _filt(baro_df, t0, t1)
    if not baro_f.empty:
        ax.plot(_ts(baro_f), baro_f['Alt'], color=COLORS['primary'], lw=2, label='Baro Alt AGL')
        ax.fill_between(_ts(baro_f), baro_f['Alt'], alpha=0.15, color=COLORS['primary'])
    if not ctun_df.empty and 'DAlt' in ctun_df.columns:
        ctun_f = _filt(ctun_df, t0, t1)
        if not ctun_f.empty:
            ax.plot(_ts(ctun_f), ctun_f['DAlt'], color=COLORS['desired'], lw=1.2,
                    ls='--', alpha=0.8, label='Desired Alt')
    _add_events(ax, ev['arm'], ev['disarm'], ev['ekf_yaw'], ev['land_mode'])
    ax.set_xlabel('Time (s)'); ax.set_ylabel('Altitude AGL (m)')
    ax.set_title('In-Flight Altitude with Event Markers')
    ax.legend(fontsize=8, ncol=2); ax.grid(True, alpha=0.3)
    ax.set_xlim(t0, t1)

    plt.tight_layout()
    return fig


def _plot_attitude(records, t0, t1, ev):
    att_df = _df(records, 'ATT')
    if att_df.empty:
        return None

    af = _filt(att_df, t0, t1)
    if af.empty:
        af = att_df

    fig, axes = plt.subplots(3, 1, figsize=(13, 10))
    fig.suptitle('Attitude: Roll / Pitch / Yaw', fontsize=13, fontweight='bold')

    for ax, (actual, desired, label, color) in zip(axes, [
        ('Roll',  'DesRoll',  'Roll (°)',  COLORS['primary']),
        ('Pitch', 'DesPitch', 'Pitch (°)', COLORS['success']),
        ('Yaw',   'DesYaw',   'Yaw (°)',   COLORS['purple']),
    ]):
        if actual not in af.columns:
            continue
        ax.plot(_ts(af), af[actual],  color=color,              lw=1.5, label=f'Actual {label}')
        if desired in af.columns:
            ax.plot(_ts(af), af[desired], color=COLORS['desired'], lw=1,   ls='--', alpha=0.7, label=f'Desired {label}')
        ax.axhline(0, color='black', lw=0.5, ls=':')
        _add_events(ax, ev['arm'], ev['disarm'], ev['ekf_yaw'], ev['land_mode'])
        ax.set_ylabel(label); ax.legend(fontsize=7, ncol=4); ax.grid(True, alpha=0.3)
        ax.set_xlim(t0, t1)

    axes[-1].set_xlabel('Time (s)')
    plt.tight_layout()
    return fig


def _plot_battery(records, t0, t1, ev):
    bat_df = _df(records, 'BAT')
    if bat_df.empty or 'Volt' not in bat_df.columns:
        return None

    bf = _filt(bat_df, t0, t1)
    if bf.empty:
        bf = bat_df

    fig, axes = plt.subplots(3, 1, figsize=(13, 9))
    fig.suptitle('Battery Analysis', fontsize=13, fontweight='bold')

    # Voltage
    ax = axes[0]
    ax.plot(_ts(bat_df), bat_df['Volt'], color=COLORS['success'], lw=1.5, label='Voltage (V)')
    if 'VoltR' in bat_df.columns:
        ax.plot(_ts(bat_df), bat_df['VoltR'], color=COLORS['primary'], lw=1, ls='--', alpha=0.6, label='Resting V')
    cell_count = round(bat_df['Volt'].max() / 4.2)
    nominal_v  = cell_count * 3.7
    ax.axhline(nominal_v, color=COLORS['warning'], ls=':', lw=1, label=f'{cell_count}S Nominal ({nominal_v:.1f}V)')
    _add_events(ax, ev['arm'], ev['disarm'])
    ax.set_ylabel('Voltage (V)'); ax.legend(fontsize=8); ax.grid(True, alpha=0.3)
    ax.set_title(f'Voltage ({cell_count}S pack detected)')

    # Current
    ax = axes[1]
    if 'Curr' in bf.columns:
        ax.plot(_ts(bf), bf['Curr'], color=COLORS['danger'], lw=1.5, label='Current (A)')
        ax.axhline(bf['Curr'].mean(), color='black', ls=':', lw=1,
                   label=f'Mean: {bf["Curr"].mean():.1f} A')
        _add_events(ax, ev['arm'], ev['disarm'], t_land_mode=ev['land_mode'])
        ax.set_ylabel('Current (A)'); ax.legend(fontsize=8); ax.grid(True, alpha=0.3)
        ax.set_title('Current Draw (In-Flight)'); ax.set_xlim(t0, t1)

    # Remaining
    ax = axes[2]
    if 'RemPct' in bf.columns:
        ax.plot(_ts(bf), bf['RemPct'], color=COLORS['success'], lw=1.5, label='Remaining (%)')
        ax.fill_between(_ts(bf), bf['RemPct'], alpha=0.15, color=COLORS['success'])
        ax.axhline(20, color=COLORS['danger'], ls='--', lw=1, label='Low battery warning (20%)')
        ax.set_ylabel('Remaining (%)'); ax.set_xlabel('Time (s)')
        ax.legend(fontsize=8); ax.grid(True, alpha=0.3)
        ax.set_title('Battery Remaining (In-Flight)'); ax.set_xlim(t0, t1)

    plt.tight_layout()
    return fig


def _plot_vibration(records, t0, t1, ev):
    vibe_df = _df(records, 'VIBE')
    if vibe_df.empty:
        return None

    fig, axes = plt.subplots(2, 1, figsize=(13, 9))
    fig.suptitle('Vibration Analysis (VIBE)', fontsize=13, fontweight='bold')

    for ax, imu_id, label in zip(axes, [0, 1], ['IMU0', 'IMU1']):
        vf = _filt(vibe_df[vibe_df['IMU'] == imu_id] if 'IMU' in vibe_df.columns else vibe_df, t0, t1)
        if vf.empty:
            ax.text(0.5, 0.5, f'{label} not available', transform=ax.transAxes,
                    ha='center', va='center', color='grey')
            continue
        for col, color, lbl in [('VibeX', 'red', 'X'), ('VibeY', 'green', 'Y'), ('VibeZ', COLORS['primary'], 'Z')]:
            if col in vf.columns:
                ax.plot(_ts(vf), vf[col], color=color, lw=1.2, label=f'Vibe{lbl}', alpha=0.85)
        ax.axhline(30, color=COLORS['warning'], ls='--', lw=1.5, label='Warning (30 m/s²)')
        ax.axhline(60, color=COLORS['danger'],  ls='--', lw=1.5, label='Critical (60 m/s²)')
        _add_events(ax, ev['arm'], ev['disarm'])
        ax.set_title(f'{label} Vibration')
        ax.set_ylabel('Vibration (m/s²)'); ax.legend(fontsize=8, ncol=3)
        ax.grid(True, alpha=0.3); ax.set_xlim(t0, t1)

    axes[-1].set_xlabel('Time (s)')
    plt.tight_layout()
    return fig


def _plot_rc_motors(records, t0, t1, ev):
    rcin_df = _df(records, 'RCIN')
    rcou_df = _df(records, 'RCOU')
    if rcin_df.empty and rcou_df.empty:
        return None

    fig, axes = plt.subplots(2, 1, figsize=(13, 9))
    fig.suptitle('RC Inputs & Motor Outputs', fontsize=13, fontweight='bold')

    ax = axes[0]
    if not rcin_df.empty:
        rf = _filt(rcin_df, t0, t1)
        for ch, color, lbl in [('C1','blue','C1 Roll'),('C2','green','C2 Pitch'),
                                ('C3','red','C3 Throttle'),('C4','purple','C4 Yaw')]:
            if ch in rf.columns:
                ax.plot(_ts(rf), rf[ch], lw=1.3, label=lbl, alpha=0.85)
        ax.axhline(1500, color='black', ls=':', lw=0.8, label='Mid (1500µs)')
        _add_events(ax, ev['arm'], ev['disarm'], t_land_mode=ev['land_mode'])
    ax.set_ylabel('PWM (µs)'); ax.legend(fontsize=8, ncol=3)
    ax.set_title('RC Input Channels (Pilot Commands)'); ax.grid(True, alpha=0.3)
    ax.set_xlim(t0, t1)

    ax = axes[1]
    if not rcou_df.empty:
        ro = _filt(rcou_df, t0, t1)
        labels = ['M1 (FR)', 'M2 (BL)', 'M3 (FL)', 'M4 (BR)']
        colors = ['red', 'blue', 'green', 'orange']
        for i, (lbl, col) in enumerate(zip(labels, colors)):
            ch = f'C{i+1}'
            if ch in ro.columns:
                ax.plot(_ts(ro), ro[ch], color=col, lw=1.2, label=lbl, alpha=0.85)
        ax.axhline(1000, color='black', ls=':', lw=0.8, label='Min (1000µs)')
        ax.axhline(2000, color='black', ls=':', lw=0.8, label='Max (2000µs)')
        _add_events(ax, ev['arm'], ev['disarm'], t_land_mode=ev['land_mode'])
    ax.set_ylabel('PWM (µs)'); ax.set_xlabel('Time (s)')
    ax.legend(fontsize=8, ncol=4); ax.set_title('Motor Outputs (C1–C4)')
    ax.grid(True, alpha=0.3); ax.set_xlim(t0, t1)

    plt.tight_layout()
    return fig


def _plot_ekf(records, t0, t1, ev):
    xkf4_df = _df(records, 'XKF4')
    if xkf4_df.empty:
        return None

    xf = _filt(xkf4_df, t0, t1)
    if xf.empty:
        xf = xkf4_df

    fig, axes = plt.subplots(2, 1, figsize=(13, 8))
    fig.suptitle('EKF3 Health & Innovations', fontsize=13, fontweight='bold')

    ax = axes[0]
    for col, lbl in [('SV','Velocity'),('SP','Position'),('SH','Height'),('SM','Magnetometer')]:
        if col in xf.columns:
            ax.plot(_ts(xf), xf[col], lw=1.3, label=lbl, alpha=0.85)
    ax.axhline(0.5, color=COLORS['warning'], ls='--', lw=1.5, label='Warning (0.5)')
    ax.axhline(1.0, color=COLORS['danger'],  ls='--', lw=1.5, label='Critical (1.0)')
    _add_events(ax, ev['arm'], ev['disarm'], ev['ekf_yaw'])
    ax.set_ylabel('Innovation Variance'); ax.legend(fontsize=8, ncol=3)
    ax.set_title('EKF3 Innovation Variances'); ax.grid(True, alpha=0.3); ax.set_xlim(t0, t1)

    ax = axes[1]
    if 'errRP' in xf.columns:
        ax.plot(_ts(xf), xf['errRP'], color=COLORS['danger'], lw=1.5, label='errRP (Roll/Pitch)')
        ax.axhline(0.1, color=COLORS['warning'], ls='--', lw=1.5, label='Warning (0.1)')
    if 'SS' in xf.columns:
        ax2 = ax.twinx()
        ax2.plot(_ts(xf), xf['SS'], color=COLORS['grey'], lw=1, ls=':', alpha=0.6, label='SS (Solution Status)')
        ax2.set_ylabel('Solution Status', color=COLORS['grey'])
    _add_events(ax, ev['arm'], ev['disarm'], ev['ekf_yaw'])
    ax.set_ylabel('errRP'); ax.set_xlabel('Time (s)')
    ax.legend(fontsize=8); ax.set_title('EKF3 Roll/Pitch Error'); ax.grid(True, alpha=0.3)
    ax.set_xlim(t0, t1)

    plt.tight_layout()
    return fig


def _plot_imu(records, t0, t1, ev):
    imu_df = _df(records, 'IMU')
    if imu_df.empty:
        return None

    fig, axes = plt.subplots(2, 2, figsize=(15, 10))
    fig.suptitle('IMU: Accelerometer & Gyroscope', fontsize=13, fontweight='bold')

    for row_idx, sensor_type, cols, ylabel in [
        (0, 'Acc', ['AccX','AccY','AccZ'], 'm/s²'),
        (1, 'Gyr', ['GyrX','GyrY','GyrZ'], 'rad/s'),
    ]:
        for col_idx, imu_id in enumerate([0, 1]):
            ax = axes[row_idx][col_idx]
            imu_sub = imu_df[imu_df['I'] == imu_id] if 'I' in imu_df.columns else imu_df
            idf = _filt(imu_sub, t0, t1)
            if idf.empty:
                ax.text(0.5, 0.5, f'IMU{imu_id} not available', transform=ax.transAxes,
                        ha='center', va='center', color='grey')
                ax.set_title(f'IMU{imu_id} {sensor_type}'); continue
            colors = ['red', 'green', 'blue']
            for c, color in zip(cols, colors):
                if c in idf.columns:
                    ax.plot(_ts(idf), idf[c], color=color, lw=0.7, label=c, alpha=0.8)
            ax.set_title(f'IMU{imu_id} {sensor_type}'); ax.set_ylabel(ylabel)
            ax.legend(fontsize=7); ax.grid(True, alpha=0.3); ax.set_xlim(t0, t1)

    axes[1][0].set_xlabel('Time (s)'); axes[1][1].set_xlabel('Time (s)')
    plt.tight_layout()
    return fig


def _plot_radio_failsafe(records, t0, t1, ev):
    rcin_df = _df(records, 'RCIN')
    err_df  = _df(records, 'ERR')
    if rcin_df.empty:
        return None

    # Extend window to show post-landing
    te = t1 + 30
    rf = _filt(rcin_df, t0, te)
    if rf.empty:
        return None

    fig, axes = plt.subplots(2, 1, figsize=(13, 8))
    fig.suptitle('Radio Failsafe Analysis', fontsize=13, fontweight='bold')

    ax = axes[0]
    for ch, color, lbl in [('C1','blue','C1 Roll'),('C2','green','C2 Pitch'),
                            ('C3','red','C3 Throttle'),('C4','purple','C4 Yaw')]:
        if ch in rf.columns:
            ax.plot(_ts(rf), rf[ch], lw=1.2, color=color, label=lbl, alpha=0.85)
    _add_events(ax, ev['arm'], ev['disarm'])

    # Failsafe markers
    if not err_df.empty and 'Subsys' in err_df.columns:
        fs_times = _ts(err_df[err_df['Subsys'] == 5])
        for t_fs in fs_times:
            ax.axvline(t_fs, color=COLORS['danger'], ls='-', lw=2, label=f'Radio Failsafe ({t_fs:.1f}s)')

    ax.set_ylabel('PWM (µs)'); ax.legend(fontsize=8, ncol=3)
    ax.set_title('RC Channels — Extended View (includes post-landing)'); ax.grid(True, alpha=0.3)

    # Zoomed at failsafe
    ax = axes[1]
    if not err_df.empty and 'Subsys' in err_df.columns:
        fs_times_list = list(_ts(err_df[err_df['Subsys'] == 5]))
        if fs_times_list:
            tfs = fs_times_list[0]
            zoom_start, zoom_end = tfs - 8, tfs + 8
            rf_zoom = _filt(rcin_df, zoom_start, zoom_end)
            if not rf_zoom.empty:
                for ch in [c for c in rf_zoom.columns if c.startswith('C') and c[1:].isdigit()][:8]:
                    ax.plot(_ts(rf_zoom), rf_zoom[ch], lw=1.2, label=ch, alpha=0.85)
                ax.axvline(tfs, color=COLORS['danger'], ls='-', lw=2.5, label=f'Failsafe @ {tfs:.1f}s')
                ax.set_xlim(zoom_start, zoom_end)
    ax.set_ylabel('PWM (µs)'); ax.set_xlabel('Time (s)')
    ax.legend(fontsize=7, ncol=4); ax.grid(True, alpha=0.3)
    ax.set_title('RC Channels — Zoomed at Failsafe Moment')

    plt.tight_layout()
    return fig


def _plot_dashboard(records, t0, t1, ev):
    """9-panel summary dashboard."""
    baro_df = _df(records, 'BARO')
    att_df  = _df(records, 'ATT')
    bat_df  = _df(records, 'BAT')
    vibe_df = _df(records, 'VIBE')
    gps_df  = _df(records, 'GPS')

    fig = plt.figure(figsize=(18, 13))
    fig.suptitle('Flight Summary Dashboard', fontsize=15, fontweight='bold', y=0.99)
    gs = gridspec.GridSpec(3, 3, hspace=0.45, wspace=0.35, figure=fig)

    # 1 GPS Track
    ax = fig.add_subplot(gs[0, 0])
    if not gps_df.empty and 'Lat' in gps_df.columns:
        gf = _filt(gps_df, t0, t1)
        if not gf.empty:
            ax.plot(gf['Lng'], gf['Lat'], color=COLORS['primary'], lw=1.5, alpha=0.8)
            ax.scatter(gf['Lng'].iloc[0],  gf['Lat'].iloc[0],  c='green', s=80, marker='^', zorder=5)
            ax.scatter(gf['Lng'].iloc[-1], gf['Lat'].iloc[-1], c='red',   s=80, marker='v', zorder=5)
    ax.set_title('GPS Track'); ax.ticklabel_format(useOffset=False); ax.grid(True, alpha=0.3)
    ax.set_xlabel('Lng'); ax.set_ylabel('Lat')

    # 2 Altitude
    ax = fig.add_subplot(gs[0, 1])
    if not baro_df.empty:
        bf = _filt(baro_df, t0, t1)
        if not bf.empty:
            ax.plot(_ts(bf), bf['Alt'], color=COLORS['primary'], lw=2)
            ax.fill_between(_ts(bf), bf['Alt'], alpha=0.15, color=COLORS['primary'])
            ax.set_title(f'Altitude AGL\nMax: {bf["Alt"].max():.1f} m')
    if ev['land_mode']: ax.axvline(ev['land_mode'], color=COLORS['purple'], ls='--', alpha=0.7)
    ax.set_ylabel('m'); ax.grid(True, alpha=0.3); ax.set_xlim(t0, t1)

    # 3 Battery
    ax = fig.add_subplot(gs[0, 2])
    if not bat_df.empty and 'Volt' in bat_df.columns:
        bf = _filt(bat_df, t0, t1)
        if not bf.empty:
            ax.plot(_ts(bf), bf['Volt'], color=COLORS['success'], lw=2, label='V')
            if 'Curr' in bf.columns:
                ax2 = ax.twinx()
                ax2.plot(_ts(bf), bf['Curr'], color=COLORS['danger'], lw=1, alpha=0.6, label='A')
                ax2.set_ylabel('A', color=COLORS['danger'])
            ax.set_title(f'Battery\n{bf["Volt"].min():.2f}V min')
            ax.set_ylabel('V', color=COLORS['success']); ax.grid(True, alpha=0.3)
            ax.set_xlim(t0, t1)

    # 4 Roll  5 Pitch  6 Yaw
    for col_idx, (actual, desired, title, color) in enumerate([
        ('Roll','DesRoll','Roll (°)',COLORS['primary']),
        ('Pitch','DesPitch','Pitch (°)',COLORS['success']),
        ('Yaw','DesYaw','Yaw (°)',COLORS['purple']),
    ]):
        ax = fig.add_subplot(gs[1, col_idx])
        if not att_df.empty and actual in att_df.columns:
            af = _filt(att_df, t0, t1)
            ax.plot(_ts(af), af[actual],  color=color,              lw=1.5, label='Actual')
            if desired in af.columns:
                ax.plot(_ts(af), af[desired], color=COLORS['desired'], lw=1, ls='--', alpha=0.7, label='Desired')
            ax.axhline(0, color='black', lw=0.5)
            ax.set_title(f'{title}\nMax: {af[actual].abs().max():.1f}°')
        ax.legend(fontsize=6); ax.grid(True, alpha=0.3); ax.set_xlim(t0, t1)

    # 7 Vibration
    ax = fig.add_subplot(gs[2, 0])
    if not vibe_df.empty:
        vf = _filt(vibe_df[vibe_df['IMU'] == 0] if 'IMU' in vibe_df.columns else vibe_df, t0, t1)
        if not vf.empty:
            for col, color in [('VibeX','red'),('VibeY','green'),('VibeZ',COLORS['primary'])]:
                if col in vf.columns:
                    ax.plot(_ts(vf), vf[col], color=color, lw=1, label=col[-1], alpha=0.85)
            max_v = max(vf.get('VibeX', pd.Series([0])).max(),
                       vf.get('VibeY', pd.Series([0])).max(),
                       vf.get('VibeZ', pd.Series([0])).max())
            ax.axhline(30, color=COLORS['warning'], ls='--', lw=1)
            ax.axhline(60, color=COLORS['danger'],  ls='--', lw=1)
            ax.set_title(f'Vibration (IMU0)\nMax: {max_v:.1f} m/s²')
    ax.legend(fontsize=7); ax.grid(True, alpha=0.3); ax.set_xlim(t0, t1)
    ax.set_ylabel('m/s²')

    # 8 GPS Quality
    ax = fig.add_subplot(gs[2, 1])
    if not gps_df.empty:
        gf = _filt(gps_df, t0, t1)
        if not gf.empty and 'NSats' in gf.columns:
            ax.plot(_ts(gf), gf['NSats'], color=COLORS['primary'], lw=1.5, label='NSats')
            ax.set_ylabel('NSats', color=COLORS['primary'])
            if 'HDop' in gf.columns:
                ax2 = ax.twinx()
                ax2.plot(_ts(gf), gf['HDop'], color=COLORS['danger'], lw=1.5, ls='--', label='HDop')
                ax2.set_ylabel('HDop', color=COLORS['danger'])
            ax.set_title(f'GPS Quality\n{int(gf["NSats"].mean())} avg sats')
    ax.grid(True, alpha=0.3); ax.set_xlim(t0, t1)

    # 9 Timeline text
    ax = fig.add_subplot(gs[2, 2])
    ax.axis('off')
    lines = ['ANOMALY SUMMARY\n' + '─'*28]
    if records.get('_anomalies'):
        for a in records['_anomalies'][:6]:
            icon = '🔴' if a.severity=='CRITICAL' else '🟡' if a.severity=='WARNING' else 'ℹ'
            lines.append(f'{icon} {a.title[:30]}')
    else:
        lines.append('Run analyzer to see anomalies')
    ax.text(0.05, 0.95, '\n'.join(lines), transform=ax.transAxes, fontsize=7.5,
            verticalalignment='top', fontfamily='monospace',
            bbox=dict(boxstyle='round', facecolor='lightyellow', alpha=0.8))

    return fig
