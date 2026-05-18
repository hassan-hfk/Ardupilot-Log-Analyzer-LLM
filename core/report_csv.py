"""
core/report_csv.py
Exports parsed log data to CSV files — one per message type.
Also creates a combined summary CSV.
"""

import os
import csv
import pandas as pd
from datetime import datetime


def export_csv(records: dict, out_dir: str, log_filename: str) -> list:
    """
    Export all message types to individual CSV files plus a summary.

    Returns list of created file paths.
    """
    os.makedirs(out_dir, exist_ok=True)
    created = []

    # ── Per-message-type CSVs ─────────────────────────────────────────────────
    priority_types = ['GPS', 'ATT', 'BARO', 'BAT', 'VIBE', 'IMU', 'RCIN', 'RCOU',
                      'XKF4', 'XKF1', 'CTUN', 'MOTB', 'MAG', 'POS', 'MODE', 'EV',
                      'ERR', 'ARM', 'MSG']

    exported_types = []
    # Export priority types first, then everything else
    all_types = priority_types + [k for k in records if k not in priority_types]

    for msg_type in all_types:
        if msg_type not in records or not records[msg_type]:
            continue
        df = pd.DataFrame(records[msg_type])
        if df.empty:
            continue

        # Add human-readable timestamp column
        if 'TimeUS' in df.columns:
            df.insert(1, 'Time_s', df['TimeUS'] / 1e6)

        fname = f'{msg_type}.csv'
        fpath = os.path.join(out_dir, fname)
        df.to_csv(fpath, index=False, float_format='%.6f')
        created.append(fpath)
        exported_types.append((msg_type, len(df)))

    # ── Summary CSV ───────────────────────────────────────────────────────────
    summary_path = os.path.join(out_dir, '_summary.csv')
    with open(summary_path, 'w', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['ArduPilot Log Analysis — CSV Export'])
        writer.writerow(['Log File', log_filename])
        writer.writerow(['Generated', datetime.now().strftime('%Y-%m-%d %H:%M:%S')])
        writer.writerow([])
        writer.writerow(['Message Type', 'Record Count', 'CSV File'])
        for msg_type, count in exported_types:
            writer.writerow([msg_type, count, f'{msg_type}.csv'])

    created.insert(0, summary_path)
    return created


def export_flight_data_csv(records: dict, t0: float, t1: float, out_path: str) -> str:
    """
    Export a merged in-flight dataset aligned by time for easy plotting in Excel.
    Merges GPS, BARO, ATT, BAT, VIBE, CTUN at 1-second intervals.
    """
    import numpy as np

    time_axis = np.arange(t0, t1, 0.5)
    merged = pd.DataFrame({'Time_s': time_axis})

    def _interp(df, col):
        if df.empty or col not in df.columns or 'TimeUS' not in df.columns:
            return np.full(len(time_axis), np.nan)
        t = df['TimeUS'] / 1e6
        v = df[col].astype(float)
        # Remove duplicates
        mask = ~t.duplicated()
        t, v = t[mask], v[mask]
        if len(t) < 2:
            return np.full(len(time_axis), np.nan)
        return np.interp(time_axis, t, v, left=np.nan, right=np.nan)

    def _add(df_key, cols):
        df = pd.DataFrame(records.get(df_key, []))
        for col in cols:
            merged[f'{df_key}_{col}'] = _interp(df, col)

    _add('BARO', ['Alt', 'Temp', 'Press'])
    _add('GPS',  ['Lat', 'Lng', 'Alt', 'Spd', 'NSats', 'HDop'])
    _add('ATT',  ['Roll', 'Pitch', 'Yaw', 'DesRoll', 'DesPitch', 'DesYaw'])
    _add('BAT',  ['Volt', 'Curr', 'RemPct'])
    _add('VIBE', ['VibeX', 'VibeY', 'VibeZ'])
    _add('CTUN', ['DAlt', 'Alt', 'ThO'])

    merged.to_csv(out_path, index=False, float_format='%.4f')
    return out_path
