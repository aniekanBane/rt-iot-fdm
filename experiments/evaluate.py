#!/usr/bin/env python3

"""Held-out evaluation, confusion matrix, and per-scenario metrics."""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

try:
    from .config import DATA_DIR, DEFAULT_DB
except ImportError:
    from config import DATA_DIR, DEFAULT_DB

DEFAULT_OUT_DIR = DATA_DIR / "eval"
DEFAULT_MANIFEST = DEFAULT_OUT_DIR / "eval_manifest.csv"

TEMPLATE_SCENARIOS: list[tuple[int, str, int, str]] = [
    (1, "fall_forward", 7, "padded mat drop + >=3s stillness"),
    (1, "fall_backward", 7, "padded mat drop + >=3s stillness"),
    (1, "fall_lateral", 6, "padded mat drop + >=3s stillness"),
    (0, "adl_brisk_motion", 5, "brisk shake/walk 4-5s"),
    (0, "adl_sit_down", 5, "rapid sit-down"),
    (0, "adl_pickup", 4, "bend/pick-up motion"),
    (0, "adl_slow_tilt", 3, "slow 90-deg orientation change"),
    (0, "adl_desk_tap", 3, "sharp tap + small motion"),
]


def init_manifest_template(manifest_path: Path) -> Path:
    """Create a 40-trial eval_manifest.csv template (20 falls + 20 ADLs)."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            ["trial_id", "label", "scenario", "start_epoch", "end_epoch", "notes"]
        )
        idx = 1
        for label, scenario, count, note in TEMPLATE_SCENARIOS:
            for _ in range(count):
                writer.writerow([f"T{idx:02d}", label, scenario, "", "", note])
                idx += 1
    return manifest_path


def load_manifest(manifest_path: Path) -> list[dict[str, Any]]:
    """Load and validate eval_manifest.csv rows."""
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    trials: list[dict[str, Any]] = []
    with manifest_path.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        required = {"trial_id", "label", "scenario", "start_epoch", "end_epoch"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            raise ValueError(f"Manifest must contain columns: {sorted(required)}")

        for row_num, row in enumerate(reader, start=2):
            trial_id = (row.get("trial_id") or "").strip()
            if not trial_id:
                continue
            start_raw = (row.get("start_epoch") or "").strip()
            end_raw = (row.get("end_epoch") or "").strip()
            if not start_raw or not end_raw:
                raise ValueError(
                    f"Row {row_num} ({trial_id}) is missing start_epoch or end_epoch"
                )
            start_epoch = float(start_raw)
            end_epoch = float(end_raw)
            if end_epoch <= start_epoch:
                raise ValueError(
                    f"Row {row_num} ({trial_id}) has end_epoch <= start_epoch"
                )
            label = int((row.get("label") or "").strip())
            if label not in (0, 1):
                raise ValueError(f"Row {row_num} ({trial_id}) label must be 0 or 1")

            trials.append(
                {
                    "trial_id": trial_id,
                    "label": label,
                    "scenario": (row.get("scenario") or "unknown").strip(),
                    "start_epoch": start_epoch,
                    "end_epoch": end_epoch,
                    "notes": (row.get("notes") or "").strip(),
                }
            )

    if not trials:
        raise ValueError(f"No trials found in {manifest_path}")
    return trials


def safe_div(num: float, den: float) -> float:
    return num / den if den > 0 else 0.0


def evaluate_trials(
    trials: list[dict[str, Any]],
    db_path: Path,
    device_id: str | None = None,
) -> dict[str, Any]:
    """Score manifest trials against SQLite events table."""
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found: {db_path}")

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        tp = fp = fn = tn = 0
        per_scenario: dict[str, dict[str, int]] = {}
        trial_results: list[dict[str, Any]] = []

        for trial in trials:
            query = (
                "SELECT event_id, received_epoch, event_type, state, accel_peak_g, "
                "post_impact_motion_g, gyro_peak_dps, detail "
                "FROM events WHERE received_epoch >= ? AND received_epoch <= ?"
            )
            params: list[Any] = [trial["start_epoch"], trial["end_epoch"]]
            if device_id:
                query += " AND device_id = ?"
                params.append(device_id)
            query += " ORDER BY received_epoch ASC"

            rows = [dict(r) for r in conn.execute(query, params).fetchall()]
            detected_events = [r for r in rows if r["event_type"] == "fall_detected"]
            candidate_events = [r for r in rows if r["event_type"] == "fall_candidate"]
            cleared_events = [r for r in rows if r["event_type"] == "fall_cleared"]

            predicted = 1 if detected_events else 0
            actual = trial["label"]

            if actual == 1 and predicted == 1:
                outcome = "TP"
                tp += 1
            elif actual == 0 and predicted == 1:
                outcome = "FP"
                fp += 1
            elif actual == 1 and predicted == 0:
                outcome = "FN"
                fn += 1
            else:
                outcome = "TN"
                tn += 1

            scen = trial["scenario"]
            if scen not in per_scenario:
                per_scenario[scen] = {
                    "total": 0,
                    "TP": 0,
                    "FP": 0,
                    "FN": 0,
                    "TN": 0,
                    "candidates": 0,
                }
            per_scenario[scen]["total"] += 1
            per_scenario[scen][outcome] += 1
            if candidate_events:
                per_scenario[scen]["candidates"] += 1

            trial_results.append(
                {
                    **trial,
                    "predicted": predicted,
                    "outcome": outcome,
                    "candidate_count": len(candidate_events),
                    "detected_count": len(detected_events),
                    "cleared_count": len(cleared_events),
                    "events": rows,
                }
            )
    finally:
        conn.close()

    total = len(trials)
    precision = safe_div(tp, tp + fp)
    recall = safe_div(tp, tp + fn)
    specificity = safe_div(tn, tn + fp)
    accuracy = safe_div(tp + tn, total)
    f1 = safe_div(2 * precision * recall, precision + recall)

    return {
        "total_trials": total,
        "positives": tp + fn,
        "negatives": tn + fp,
        "confusion_matrix": {"TP": tp, "FP": fp, "FN": fn, "TN": tn},
        "metrics": {
            "accuracy": round(accuracy, 4),
            "precision": round(precision, 4),
            "recall_sensitivity": round(recall, 4),
            "specificity": round(specificity, 4),
            "f1_score": round(f1, 4),
        },
        "per_scenario": per_scenario,
        "trials": trial_results,
    }


def save_outputs(report: dict[str, Any], out_dir: Path) -> tuple[Path, Path, Path]:
    """Write eval_summary.json, eval_summary.txt, and confusion_matrix.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "eval_summary.json"
    txt_path = out_dir / "eval_summary.txt"
    png_path = out_dir / "confusion_matrix.png"

    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    cm = report["confusion_matrix"]
    m = report["metrics"]
    lines = [
        "=" * 54,
        "Stage 6 Held-Out Evaluation Summary",
        "=" * 54,
        f"Total trials : {report['total_trials']} (Pos={report['positives']}, Neg={report['negatives']})",
        f"TP={cm['TP']}  FP={cm['FP']}  FN={cm['FN']}  TN={cm['TN']}",
        "-" * 54,
        f"Accuracy     : {m['accuracy'] * 100:.2f}%",
        f"Precision    : {m['precision'] * 100:.2f}%",
        f"Recall       : {m['recall_sensitivity'] * 100:.2f}%",
        f"Specificity  : {m['specificity'] * 100:.2f}%",
        f"F1-Score     : {m['f1_score'] * 100:.2f}%",
        "-" * 54,
        "Per-Scenario Breakdown:",
    ]
    for scen, stats in sorted(report["per_scenario"].items()):
        lines.append(
            f"  {scen:<18} total={stats['total']:2d}  "
            f"TP={stats['TP']:2d} FP={stats['FP']:2d} FN={stats['FN']:2d} TN={stats['TN']:2d}  "
            f"(candidates={stats['candidates']})"
        )
    lines.append("=" * 54)
    summary_text = "\n".join(lines) + "\n"
    txt_path.write_text(summary_text, encoding="utf-8")
    print(summary_text)

    # Plot 2x2 Confusion Matrix
    matrix = np.array([[cm["TN"], cm["FP"]], [cm["FN"], cm["TP"]]])
    fig, ax = plt.subplots(figsize=(5.2, 4.4), dpi=150)
    im = ax.imshow(matrix, cmap="Blues")
    ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.04)

    ax.set(
        xticks=[0, 1],
        yticks=[0, 1],
        xticklabels=["Pred: Non-Fall (0)", "Pred: Fall (1)"],
        yticklabels=["Actual: Non-Fall (0)", "Actual: Fall (1)"],
        title=f"Stage 6 Confusion Matrix (F1={m['f1_score'] * 100:.1f}%, N={report['total_trials']})",
    )
    thresh = matrix.max() / 2.0 if matrix.max() > 0 else 0.5
    labels = [["TN", "FP"], ["FN", "TP"]]
    for i in range(2):
        for j in range(2):
            color = "white" if matrix[i, j] > thresh else "black"
            ax.text(
                j,
                i,
                f"{labels[i][j]}\n{matrix[i, j]}",
                ha="center",
                va="center",
                color=color,
                fontsize=12,
                fontweight="bold",
            )
    fig.tight_layout()
    fig.savefig(png_path)
    plt.close(fig)

    return json_path, txt_path, png_path


def run_self_test() -> int:
    """Verify confusion-matrix math against a temporary SQLite database."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db_path = tmp_dir / "test.db"
        conn = sqlite3.connect(db_path)
        conn.execute(
            """
            CREATE TABLE events (
                event_id TEXT PRIMARY KEY,
                received_utc TEXT,
                received_epoch REAL,
                device_id TEXT,
                seq INTEGER,
                device_uptime_ms INTEGER,
                event_type TEXT,
                state TEXT,
                accel_peak_g REAL,
                post_impact_motion_g REAL,
                gyro_peak_dps REAL,
                algorithm_version TEXT,
                detail TEXT
            )
            """
        )
        # T1: TP (actual=1, fall_detected)
        conn.execute(
            "INSERT INTO events VALUES ('n-1','2026-12-09T00:00:02Z',102.0,'node01',1,2000,'fall_detected','ALERT',3.1,0.01,200.0,'stage4-fsm-v1','ok')"
        )
        # T2: FN (actual=1, only candidate)
        conn.execute(
            "INSERT INTO events VALUES ('n-2','2026-12-09T00:00:12Z',112.0,'node01',2,12000,'fall_candidate','CANDIDATE',2.6,0.0,150.0,'stage4-fsm-v1','ok')"
        )
        # T3: FP (actual=0, fall_detected)
        conn.execute(
            "INSERT INTO events VALUES ('n-3','2026-12-09T00:00:22Z',122.0,'node01',3,22000,'fall_detected','ALERT',2.7,0.02,100.0,'stage4-fsm-v1','ok')"
        )
        # T4: TN (actual=0, candidate rejected)
        conn.execute(
            "INSERT INTO events VALUES ('n-4','2026-12-09T00:00:32Z',132.0,'node01',4,32000,'fall_cleared','NORMAL',2.9,0.25,180.0,'stage4-fsm-v1','rejected')"
        )
        conn.commit()
        conn.close()

        trials = [
            {
                "trial_id": "T1",
                "label": 1,
                "scenario": "fall_forward",
                "start_epoch": 100.0,
                "end_epoch": 108.0,
                "notes": "",
            },
            {
                "trial_id": "T2",
                "label": 1,
                "scenario": "fall_lateral",
                "start_epoch": 110.0,
                "end_epoch": 118.0,
                "notes": "",
            },
            {
                "trial_id": "T3",
                "label": 0,
                "scenario": "adl_sit_down",
                "start_epoch": 120.0,
                "end_epoch": 128.0,
                "notes": "",
            },
            {
                "trial_id": "T4",
                "label": 0,
                "scenario": "adl_brisk_motion",
                "start_epoch": 130.0,
                "end_epoch": 138.0,
                "notes": "",
            },
        ]
        report = evaluate_trials(trials, db_path)
        assert report["confusion_matrix"] == {"TP": 1, "FP": 1, "FN": 1, "TN": 1}, (
            report
        )
        assert report["metrics"]["f1_score"] == 0.5, report
        save_outputs(report, tmp_dir / "out")
        assert (tmp_dir / "out" / "confusion_matrix.png").is_file()
    print("Self-test passed (TP=1, FP=1, FN=1, TN=1, F1=0.50).")
    return 0


def record_manifest_timestamps(manifest_path: Path) -> int:
    """Interactively stamp start_epoch and end_epoch for blank rows in eval_manifest.csv."""
    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Manifest not found: {manifest_path} (run --init-template first)"
        )

    with manifest_path.open("r", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
        fieldnames = [
            "trial_id",
            "label",
            "scenario",
            "start_epoch",
            "end_epoch",
            "notes",
        ]

    pending = [
        r
        for r in rows
        if not (r.get("start_epoch") or "").strip()
        or not (r.get("end_epoch") or "").strip()
    ]
    if not pending:
        print(f"All {len(rows)} trials in {manifest_path} already have timestamps.")
        return 0

    print(
        f"Loaded {len(rows)} trials ({len(pending)} remaining). Press Ctrl+C anytime to pause; progress is saved after each trial."
    )
    for row in rows:
        if (row.get("start_epoch") or "").strip() and (
            row.get("end_epoch") or ""
        ).strip():
            continue

        tid = row["trial_id"]
        lbl = "FALL (1)" if str(row["label"]).strip() == "1" else "ADL (0)"
        print(f"\n--- {tid} | {lbl} | {row['scenario']} ({row.get('notes', '')}) ---")
        try:
            input("Press ENTER to START trial window...")
            start_ts = time.time()
            print(
                f"  Started at {start_ts:.3f}. Perform trial, then wait >=3s if fall..."
            )
            input("Press ENTER to END trial window...")
            end_ts = time.time()
        except KeyboardInterrupt:
            print("\nPaused. Progress saved.")
            return 0

        row["start_epoch"] = f"{start_ts:.3f}"
        row["end_epoch"] = f"{end_ts:.3f}"
        with manifest_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
        print(
            f"  Saved {tid}: {end_ts - start_ts:.2f}s window. (Wait ~5s quiet before next trial.)"
        )

    print(f"\nAll trials recorded in {manifest_path}!")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Stage 6 Confusion Matrix & Metrics Evaluator"
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="Path to eval_manifest.csv",
    )
    parser.add_argument(
        "--db", type=Path, default=DEFAULT_DB, help="Path to fall_monitor.db"
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Output directory for report & PNG",
    )
    parser.add_argument(
        "--device-id", default=None, help="Optional device_id filter (e.g., node01)"
    )
    parser.add_argument(
        "--init-template",
        action="store_true",
        help="Write a blank 40-trial eval_manifest.csv template",
    )
    parser.add_argument(
        "--record",
        action="store_true",
        help="Interactively stamp start_epoch/end_epoch for pending trials",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in synthetic evaluation check",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.self_test:
        return run_self_test()
    if args.init_template:
        path = init_manifest_template(args.manifest)
        print(f"Created 40-trial template manifest at {path}")
        return 0
    if args.record:
        return record_manifest_timestamps(args.manifest)

    trials = load_manifest(args.manifest)
    report = evaluate_trials(trials, args.db, device_id=args.device_id)
    json_path, txt_path, png_path = save_outputs(report, args.out_dir)
    print(f"Saved: {json_path}, {txt_path}, {png_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
