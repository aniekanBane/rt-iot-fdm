#!/usr/bin/env python3

"""IMU capture, summary, and plotting script for NeuroBoard S3."""

from __future__ import annotations

import argparse
import glob
import sys
import time
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import serial

CSV_HEADER = (
    "uptime_ms,device_id,fw_version,ax_g,ay_g,az_g,a_mag_g,"
    "gx_dps,gy_dps,gz_dps,g_mag_dps"
)
EXPECTED_COLS = 11


def detect_serial_port() -> str:
    """Auto-detect the first ESP32-S3 USB serial port on macOS or Linux."""
    patterns = ["/dev/cu.usbmodem*", "/dev/ttyACM*", "/dev/ttyUSB*"]
    for pattern in patterns:
        matches = sorted(glob.glob(pattern))
        if matches:
            return matches[0]
    raise RuntimeError(
        "No USB serial port found (/dev/cu.usbmodem*, /dev/ttyACM*, /dev/ttyUSB*). "
        "Connect the NeuroBoard S3 or pass --port explicitly."
    )


def parse_valid_csv_row(line: str) -> list[str] | None:
    """Return split fields if line is a valid 11-column IMU CSV row, else None."""
    parts = [p.strip() for p in line.split(",")]
    if len(parts) != EXPECTED_COLS:
        return None
    try:
        int(parts[0])
        for val in parts[3:]:
            float(val)
    except ValueError:
        return None
    if not parts[1] or not parts[2]:
        return None
    return parts


def capture_serial_csv(
    port: str,
    baud: int,
    duration_s: float,
    recalibrate: bool,
    out_csv: Path,
) -> Path:
    """Capture IMU CSV rows (and optional calibration header) over serial."""
    metadata_lines: list[str] = []
    valid_rows: list[str] = []

    print(f"Opening serial port {port} at {baud} baud...")
    ser = serial.Serial()
    ser.port = port
    ser.baudrate = baud
    ser.timeout = 0.5
    ser.dtr = True
    ser.rts = False
    ser.open()
    with ser:
        time.sleep(0.3)
        ser.reset_input_buffer()

        if recalibrate:
            print(
                "Sending 'c' to trigger resting IMU recalibration (keep board flat & still)..."
            )
            ser.write(b"c")
            ser.flush()

            header_deadline = time.monotonic() + 8.0
            saw_csv_header = False
            while time.monotonic() < header_deadline:
                raw = ser.readline()
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                if line.startswith("#"):
                    metadata_lines.append(line)
                    print(f"  {line}")
                elif line == CSV_HEADER:
                    saw_csv_header = True
                    break

            if not saw_csv_header:
                raise RuntimeError(
                    "Timed out (8 s) waiting for calibration report & CSV header after sending 'c'."
                )

        print(f"Recording IMU stream for {duration_s:.1f} s...")
        capture_deadline = time.monotonic() + duration_s
        first_line_dropped = False

        while time.monotonic() < capture_deadline:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            if line.startswith("#"):
                metadata_lines.append(line)
                continue
            if line == CSV_HEADER:
                continue

            # When attaching mid-stream without --recalibrate, drop the first line
            # in case the serial buffer started mid-row cleanly or partially.
            if not recalibrate and not first_line_dropped:
                first_line_dropped = True
                if parse_valid_csv_row(line) is None:
                    continue

            if parse_valid_csv_row(line) is not None:
                valid_rows.append(line)

    if len(valid_rows) < 2:
        raise RuntimeError(
            f"Captured only {len(valid_rows)} valid CSV row(s) from {port}. "
            "Verify fall_monitor.ino is running and Serial Monitor is closed."
        )

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8") as f:
        for meta in metadata_lines:
            f.write(f"{meta}\n")
        f.write(f"{CSV_HEADER}\n")
        for row in valid_rows:
            f.write(f"{row}\n")

    print(f"Saved {len(valid_rows)} valid rows to {out_csv}")
    return out_csv


def extract_metadata_lines(csv_path: Path) -> list[str]:
    """Read leading/embedded '#' comment lines from a captured CSV file."""
    meta: list[str] = []
    with csv_path.open("r", encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if stripped.startswith("#"):
                meta.append(stripped)
    return meta


def build_summary_and_plot(csv_path: Path, label: str) -> tuple[Path, Path]:
    """Compute statistics, save summary text, and render a 3-panel PNG plot."""
    df = pd.read_csv(csv_path, comment="#")
    if len(df) < 2:
        raise ValueError(
            f"CSV file {csv_path} needs at least 2 data rows; found {len(df)}."
        )

    meta_lines = extract_metadata_lines(csv_path)

    uptime_ms = df["uptime_ms"].to_numpy(dtype=np.float64)
    time_s = (uptime_ms - uptime_ms[0]) / 1000.0
    dt_ms = np.diff(uptime_ms)
    total_span_s = time_s[-1]
    measured_hz = (len(df) - 1) / total_span_s if total_span_s > 0 else 0.0

    a_mag = df["a_mag_g"].to_numpy(dtype=np.float64)
    g_mag = df["g_mag_dps"].to_numpy(dtype=np.float64)

    a_mean = float(np.mean(a_mag))
    a_std = float(np.std(a_mag))
    a_min = float(np.min(a_mag))
    a_max = float(np.max(a_mag))
    a_err_1g = abs(a_mean - 1.0)

    g_mean = float(np.mean(g_mag))
    g_std = float(np.std(g_mag))
    g_max = float(np.max(g_mag))

    dt_mean = float(np.mean(dt_ms))
    dt_med = float(np.median(dt_ms))
    dt_min = float(np.min(dt_ms))
    dt_max = float(np.max(dt_ms))
    dt_p95 = float(np.percentile(dt_ms, 95))

    device_id = str(df["device_id"].iloc[0])
    fw_version = str(df["fw_version"].iloc[0])

    summary_lines = [
        "==================================================",
        f"IMU Sensor Summary ({label})",
        "==================================================",
        f"CSV file        : {csv_path}",
        f"Device / FW     : {device_id} / {fw_version}",
        f"Samples         : {len(df)} rows over {total_span_s:.3f} s",
        f"Measured Rate   : {measured_hz:.2f} Hz",
        (
            f"dt_ms           : mean={dt_mean:.2f}, median={dt_med:.2f}, "
            f"min={dt_min:.1f}, max={dt_max:.1f}, p95={dt_p95:.2f}"
        ),
        (
            f"a_mag_g         : mean={a_mean:.4f} g, std={a_std:.4f} g, "
            f"min={a_min:.4f} g, max={a_max:.4f} g"
        ),
        f"|a_mag - 1.0 g| : {a_err_1g:.4f} g",
        f"g_mag_dps       : mean={g_mean:.2f} dps, std={g_std:.2f} dps, max={g_max:.2f} dps",
    ]
    if meta_lines:
        summary_lines.append("--------------------------------------------------")
        summary_lines.append("Firmware Metadata / Calibration Header:")
        summary_lines.extend(meta_lines)
    summary_lines.append("==================================================")

    summary_text = "\n".join(summary_lines)
    summary_path = csv_path.with_name(f"{csv_path.stem}_summary.txt")
    summary_path.write_text(summary_text + "\n", encoding="utf-8")
    print(summary_text)
    print(f"Saved summary to {summary_path}")

    # 3-panel 150-DPI figure
    fig, axes = plt.subplots(3, 1, figsize=(11, 8.5), sharex=True)
    fig.suptitle(
        f"IMU Recording — {device_id} ({fw_version}) | Trial: {label}",
        fontsize=12,
        fontweight="bold",
    )

    # Top panel: 3-axis accelerometer
    ax0 = axes[0]
    ax0.plot(time_s, df["ax_g"], label="ax_g", linewidth=1.1)
    ax0.plot(time_s, df["ay_g"], label="ay_g", linewidth=1.1)
    ax0.plot(time_s, df["az_g"], label="az_g", linewidth=1.1)
    ax0.set_ylabel("Accel (g)")
    ax0.set_title("Calibrated 3-Axis Accelerometer")
    ax0.grid(True, linestyle=":", alpha=0.6)
    ax0.legend(loc="upper right", ncol=3, fontsize=8)

    # Middle panel: acceleration magnitude
    ax1 = axes[1]
    ax1.plot(time_s, a_mag, color="#1f77b4", label="a_mag_g", linewidth=1.3)
    ax1.axhline(
        1.0, color="#2ca02c", linestyle="--", linewidth=1.1, label="1.0 g reference"
    )
    if a_max >= 2.0:
        ax1.axhline(
            2.5, color="#d62728", linestyle=":", linewidth=1.1, label="2.5 g impact ref"
        )

    y_low = min(0.85, a_min - 0.05)
    y_high = max(1.15, a_max + 0.05)
    if a_max >= 2.0:
        y_high = max(y_high, 2.65)
    ax1.set_ylim(y_low, y_high)
    ax1.set_ylabel("|a| (g)")
    ax1.set_title("Acceleration Magnitude")
    ax1.grid(True, linestyle=":", alpha=0.6)
    ax1.legend(loc="upper right", fontsize=8)

    stats_box = (
        f"mean: {a_mean:.4f} ± {a_std:.4f} g\n"
        f"min/max: {a_min:.3f} / {a_max:.3f} g\n"
        f"rate: {measured_hz:.2f} Hz (N={len(df)})"
    )
    ax1.text(
        0.015,
        0.95,
        stats_box,
        transform=ax1.transAxes,
        va="top",
        ha="left",
        fontsize=8,
        bbox={
            "boxstyle": "round,pad=0.35",
            "facecolor": "white",
            "alpha": 0.85,
            "edgecolor": "#bbbbbb",
        },
    )

    # Bottom panel: 3-axis gyroscope + magnitude
    ax2 = axes[2]
    ax2.plot(time_s, df["gx_dps"], label="gx_dps", linewidth=1.0, alpha=0.85)
    ax2.plot(time_s, df["gy_dps"], label="gy_dps", linewidth=1.0, alpha=0.85)
    ax2.plot(time_s, df["gz_dps"], label="gz_dps", linewidth=1.0, alpha=0.85)
    ax2.plot(
        time_s, g_mag, label="g_mag_dps", color="#111111", linewidth=1.2, linestyle="--"
    )
    ax2.set_ylabel("Gyro (°/s)")
    ax2.set_xlabel("Time (s)")
    ax2.set_title("Calibrated 3-Axis Gyroscope & Angular Rate Magnitude")
    ax2.grid(True, linestyle=":", alpha=0.6)
    ax2.legend(loc="upper right", ncol=4, fontsize=8)

    fig.tight_layout()
    plot_path = csv_path.with_name(f"{csv_path.stem}_plot.png")
    fig.savefig(plot_path, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Saved plot to {plot_path}")

    return summary_path, plot_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Capture ESP32 IMU CSV over serial and generate summary + plots."
    )
    parser.add_argument(
        "--label",
        default="rest",
        help="Trial label for filenames and plot title (e.g. rest, tilt, motion). Default: rest",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=10.0,
        help="Capture duration in seconds. Default: 10.0",
    )
    parser.add_argument(
        "--port",
        default=None,
        help="Serial port path (auto-detects /dev/cu.usbmodem*, /dev/ttyACM*, /dev/ttyUSB* if omitted).",
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=115200,
        help="Serial baud rate. Default: 115200",
    )
    parser.add_argument(
        "--recalibrate",
        action="store_true",
        help="Send 'c' to trigger resting recalibration before recording (use only when flat & still).",
    )
    parser.add_argument(
        "--out-dir",
        help="Output directory for CSV, summary, and PNG plot.",
    )
    parser.add_argument(
        "--input",
        default=None,
        help="Existing CSV file path to plot/summarize without serial capture.",
    )

    args = parser.parse_args()
    if not args.input and not args.out_dir:
        parser.error("--out-dir is required unless --input is provided")
    return args


def main() -> int:
    args = parse_args()

    if args.input:
        csv_path = Path(args.input)
        if not csv_path.is_file():
            print(f"ERROR: Input CSV not found: {csv_path}", file=sys.stderr)
            return 1
    else:
        port = args.port or detect_serial_port()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_label = "".join(c if c.isalnum() or c in "-_" else "_" for c in args.label)
        out_csv = Path(args.out_dir) / f"{timestamp}_{safe_label}.csv"
        csv_path = capture_serial_csv(
            port=port,
            baud=args.baud,
            duration_s=args.duration,
            recalibrate=args.recalibrate,
            out_csv=out_csv,
        )

    build_summary_and_plot(csv_path=csv_path, label=args.label)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
