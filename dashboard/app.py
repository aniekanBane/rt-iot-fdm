"""Stage 5 Streamlit + Plotly real-time IoT fall-detection monitoring dashboard."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

if __package__ is None or __package__ == "":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dashboard.storage import DEFAULT_DB_PATH, Storage

STATE_COLORS = {
    "NORMAL": ("#10B981", "#ECFDF5", "#065F46"),
    "CANDIDATE": ("#F59E0B", "#FFFBEB", "#92400E"),
    "VERIFY": ("#F97316", "#FFF7ED", "#9A3412"),
    "ALERT": ("#EF4444", "#FEF2F2", "#991B1B"),
}

EVENT_COLORS = {
    "fall_detected": "#EF4444",
    "fall_candidate": "#F59E0B",
    "fall_cleared": "#10B981",
    "boot": "#3B82F6",
    "recalibrate": "#8B5CF6",
}

WINDOW_OPTIONS = {
    "15 s": 15.0,
    "30 s": 30.0,
    "60 s": 60.0,
    "5 min": 300.0,
    "15 min": 900.0,
}

REFRESH_OPTIONS = {
    "0.5 s": 0.5,
    "1.0 s": 1.0,
    "2.0 s": 2.0,
    "Paused": None,
}


@st.cache_resource
def get_storage(db_path: str) -> Storage:
    """Reuse a single WAL-mode SQLite Storage instance across Streamlit reruns."""
    return Storage(db_path)


def format_uptime(ms: int | None) -> str:
    if ms is None:
        return "—"
    total_sec = ms // 1000
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def compute_sample_rate_hz(df: pd.DataFrame, lookback_s: float = 5.0) -> float:
    if df.empty or len(df) < 2:
        return 0.0
    latest = float(df["received_epoch"].iloc[-1])
    recent = df[df["received_epoch"] >= latest - lookback_s]
    if len(recent) < 2:
        return 0.0
    span = float(recent["received_epoch"].iloc[-1] - recent["received_epoch"].iloc[0])
    if span <= 0:
        return 0.0
    return (len(recent) - 1) / span


def render_badge(label: str, fg: str, bg: str, border: str) -> str:
    return (
        f'<span style="display:inline-block;padding:4px 10px;border-radius:999px;'
        f"font-weight:600;font-size:0.82rem;color:{fg};background:{bg};"
        f'border:1px solid {border};">{label}</span>'
    )


def build_imu_chart(
    df: pd.DataFrame,
    events_df: pd.DataFrame,
    *,
    title: str,
    y_label: str,
    mag_col: str,
    axis_cols: tuple[str, str, str],
    show_axes: bool,
    ref_line: float | None = None,
) -> go.Figure:
    fig = go.Figure()
    t = pd.to_datetime(df["received_epoch"], unit="s", utc=True)

    if show_axes:
        palette = ["#94A3B8", "#64748B", "#CBD5E1"]
        for col, color in zip(axis_cols, palette):
            fig.add_trace(
                go.Scatter(
                    x=t,
                    y=df[col],
                    mode="lines",
                    name=col,
                    line={"width": 1.2, "color": color},
                    opacity=0.8,
                )
            )

    fig.add_trace(
        go.Scatter(
            x=t,
            y=df[mag_col],
            mode="lines",
            name=mag_col,
            line={"width": 2.4, "color": "#2563EB"},
        )
    )

    if ref_line is not None:
        fig.add_hline(
            y=ref_line,
            line_dash="dash",
            line_color="#9CA3AF",
            annotation_text=f"{ref_line:.1f} g",
            annotation_position="top left",
        )

    if not events_df.empty and not df.empty:
        t_min = float(df["received_epoch"].min())
        t_max = float(df["received_epoch"].max())
        in_window = events_df[
            (events_df["received_epoch"] >= t_min)
            & (events_df["received_epoch"] <= t_max)
        ]
        if not in_window.empty:
            y_top = float(df[mag_col].max())
            for _, ev in in_window.iterrows():
                ev_time = pd.to_datetime(ev["received_epoch"], unit="s", utc=True)
                color = EVENT_COLORS.get(ev["event_type"], "#6B7280")
                fig.add_vline(
                    x=ev_time,
                    line_width=1.5,
                    line_dash="dot",
                    line_color=color,
                )
            fig.add_trace(
                go.Scatter(
                    x=pd.to_datetime(in_window["received_epoch"], unit="s", utc=True),
                    y=[y_top] * len(in_window),
                    mode="markers",
                    name="events",
                    marker={
                        "size": 9,
                        "symbol": "diamond",
                        "color": [
                            EVENT_COLORS.get(t, "#6B7280")
                            for t in in_window["event_type"]
                        ],
                        "line": {"width": 1, "color": "#FFFFFF"},
                    },
                    text=[
                        f"{row['event_type']} ({row['state']}): {row['detail']}"
                        for _, row in in_window.iterrows()
                    ],
                    hovertemplate="%{text}<extra></extra>",
                )
            )

    fig.update_layout(
        title=title,
        yaxis_title=y_label,
        xaxis_title=None,
        height=320,
        margin={"l": 40, "r": 12, "t": 38, "b": 72},
        legend={
            "orientation": "h",
            "yanchor": "top",
            "y": -0.26,
            "xanchor": "center",
            "x": 0.5,
        },
        dragmode=False,
        hovermode="x unified",
        template="plotly_white",
    )
    return fig


def main() -> None:
    st.set_page_config(
        page_title="Fall Monitor · IoT Telemetry",
        page_icon="🛡️",
        layout="wide",
    )

    st.markdown(
        """
        <style>
        @media (max-width: 768px) {
            .st-key-desktop_events { display: none !important; }
        }
        @media (min-width: 769px) {
            .st-key-mobile_events { display: none !important; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("🛡️ Real-Time IoT Fall Detection Monitor")
    st.caption(
        "Monitoring Station · Decoupled MQTT Ingest Worker → SQLite WAL → Live Telemetry & Event Timeline"
    )

    with st.sidebar:
        st.header("Configuration")
        db_path_str = st.text_input("SQLite DB Path", value=str(DEFAULT_DB_PATH))
        storage = get_storage(db_path_str)

        devices = storage.list_devices()
        device_ids = [d["device_id"] for d in devices]
        selected_device = st.selectbox(
            "Edge Node",
            options=device_ids if device_ids else ["(waiting for device)"],
            disabled=not device_ids,
        )

        window_label = st.selectbox(
            "Telemetry Window", list(WINDOW_OPTIONS.keys()), index=2
        )
        window_seconds = WINDOW_OPTIONS[window_label]

        refresh_label = st.selectbox(
            "Live Refresh", list(REFRESH_OPTIONS.keys()), index=1
        )
        refresh_interval = REFRESH_OPTIONS[refresh_label]

        show_axes = st.checkbox("Show 3-axis breakdown (X/Y/Z)", value=True)

        st.divider()
        st.subheader("Ingest Worker Status")
        hb = storage.get_worker_heartbeat()
        if hb is None:
            st.warning(
                "No ingest worker heartbeat yet.\nRun `python dashboard/ingest_worker.py`"
            )
        else:
            age_s = max(0.0, time.time() - float(hb["updated_epoch"]))
            is_alive = age_s < 10.0 and bool(hb["connected"])
            if is_alive:
                st.success(f"Connected to `{hb['broker_host']}:{hb['broker_port']}`")
            elif age_s < 10.0:
                st.error(f"Disconnected from `{hb['broker_host']}:{hb['broker_port']}`")
            else:
                st.warning(f"Worker stale ({age_s:.0f}s since heartbeat)")

            col_a, col_b = st.columns(2)
            col_a.metric("Msgs Ingested", hb["messages_received"])
            col_b.metric("Deduped Events", hb["events_deduplicated"])
            st.caption(
                f"Validation errors: {hb['validation_errors']} · Updated: {hb['updated_utc']}"
            )

    @st.fragment(run_every=refresh_interval)
    def render_live_dashboard() -> None:
        current_devices = storage.list_devices()
        if not current_devices or selected_device == "(waiting for device)":
            st.info(
                "Waiting for MQTT messages on `fallmon/<device_id>/...`. "
                "Start the Mosquitto broker, run `python dashboard/ingest_worker.py`, "
                "and power on the ESP32-S3 node (or run `python dashboard/simulate_node.py`)."
            )
            return

        dev_info = next(
            (d for d in current_devices if d["device_id"] == selected_device),
            current_devices[0],
        )
        telemetry_rows = storage.get_recent_telemetry(
            selected_device, window_seconds=window_seconds, limit=3000
        )
        event_rows = storage.get_recent_events(selected_device, limit=200)

        df = pd.DataFrame(telemetry_rows)
        events_df = pd.DataFrame(event_rows)

        # Top presence + state banner
        telemetry_fresh = (
            not df.empty
            and (time.time() - float(df["received_epoch"].iloc[-1])) < 15.0
        )
        presence = dev_info.get("status", "unknown").upper()
        if presence == "ONLINE":
            presence_badge = render_badge("● ONLINE", "#065F46", "#ECFDF5", "#10B981")
        elif telemetry_fresh:
            presence_badge = render_badge(
                "● ONLINE (LIVE)", "#065F46", "#ECFDF5", "#10B981"
            )
        elif presence == "OFFLINE":
            presence_badge = render_badge(
                "○ OFFLINE (LWT)", "#991B1B", "#FEF2F2", "#EF4444"
            )
        else:
            presence_badge = render_badge("? UNKNOWN", "#374151", "#F3F4F6", "#D1D5DB")

        current_state = str(df["state"].iloc[-1]) if not df.empty else "NORMAL"
        border_c, bg_c, fg_c = STATE_COLORS.get(
            current_state, ("#6B7280", "#F3F4F6", "#1F2937")
        )
        state_badge = render_badge(f"STATE: {current_state}", fg_c, bg_c, border_c)

        fw = (
            str(df["fw_version"].iloc[-1])
            if telemetry_fresh
            else (
                dev_info.get("fw_version")
                or (df["fw_version"].iloc[-1] if not df.empty else "—")
            )
        )
        ip = dev_info.get("ip") or "—"
        rssi = (
            int(df["rssi_dbm"].iloc[-1])
            if telemetry_fresh
            else (
                dev_info.get("rssi_dbm")
                if dev_info.get("rssi_dbm") is not None
                else (int(df["rssi_dbm"].iloc[-1]) if not df.empty else None)
            )
        )
        uptime_ms = (
            int(df["device_uptime_ms"].iloc[-1])
            if not df.empty
            else dev_info.get("device_uptime_ms")
        )

        st.markdown(
            " &nbsp; ".join(
                [
                    f'<span style="white-space:nowrap;"><b>Node:</b> <code>{selected_device}</code></span>',
                    presence_badge,
                    state_badge,
                    f'<span style="white-space:nowrap;"><b>FW:</b> <code>{fw}</code></span>',
                    f'<span style="white-space:nowrap;"><b>IP:</b> <code>{ip}</code></span>',
                    f'<span style="white-space:nowrap;"><b>RSSI:</b> <code>{rssi if rssi is not None else "—"} dBm</code></span>',
                    f'<span style="white-space:nowrap;"><b>Uptime:</b> <code>{format_uptime(uptime_ms)}</code></span>',
                ]
            ),
            unsafe_allow_html=True,
        )

        # KPI Row (Streamlit auto-stacks columns on narrow screens)
        k1, k2, k3, k4 = st.columns(4)
        if not df.empty:
            latest_amag = float(df["a_mag_g"].iloc[-1])
            latest_gmag = float(df["g_mag_dps"].iloc[-1])
            rate_hz = compute_sample_rate_hz(df)
            k1.metric(
                "Accel Magnitude",
                f"{latest_amag:.3f} g",
                delta=f"{latest_amag - 1.0:+.3f} g vs 1g",
            )
            k2.metric("Gyro Magnitude", f"{latest_gmag:.2f} °/s")
            k3.metric(
                "Ingest Rate (5s)",
                f"{rate_hz:.1f} Hz",
                delta=f"{len(df)} samples in window",
            )
        else:
            k1.metric("Accel Magnitude", "—")
            k2.metric("Gyro Magnitude", "—")
            k3.metric("Ingest Rate (5s)", "0.0 Hz")

        alert_count = (
            int((events_df["event_type"] == "fall_detected").sum())
            if not events_df.empty
            else 0
        )
        k4.metric(
            "Recorded Events",
            len(events_df),
            delta=f"{alert_count} fall alerts",
            delta_color="inverse",
        )

        # Live Charts
        if not df.empty:
            fig_acc = build_imu_chart(
                df,
                events_df,
                title="Accelerometer (g)",
                y_label="Acceleration (g)",
                mag_col="a_mag_g",
                axis_cols=("ax_g", "ay_g", "az_g"),
                show_axes=show_axes,
                ref_line=1.0,
            )
            fig_gyro = build_imu_chart(
                df,
                events_df,
                title="Gyroscope (°/s)",
                y_label="Angular Velocity (°/s)",
                mag_col="g_mag_dps",
                axis_cols=("gx_dps", "gy_dps", "gz_dps"),
                show_axes=show_axes,
            )
            chart_cfg = {"displayModeBar": False}
            c1, c2 = st.columns(2)
            with c1:
                st.plotly_chart(
                    fig_acc, width="stretch", config=chart_cfg, key="acc_chart"
                )
            with c2:
                st.plotly_chart(
                    fig_gyro, width="stretch", config=chart_cfg, key="gyro_chart"
                )
        else:
            st.info(
                f"No telemetry samples in the last {window_label} for `{selected_device}`."
            )

        # Event Timeline & CSV Exports
        st.subheader("Event Timeline (`QoS 1`)")
        if not events_df.empty:
            event_types = sorted(events_df["event_type"].unique().tolist())
            selected_types = st.multiselect(
                "Filter by event type",
                options=event_types,
                default=event_types,
                key="event_type_filter",
            )
            filtered_events = events_df[events_df["event_type"].isin(selected_types)]
            with st.container(key="desktop_events"):
                display_cols = [
                    "received_utc",
                    "event_id",
                    "event_type",
                    "state",
                    "accel_peak_g",
                    "gyro_peak_dps",
                    "post_impact_motion_g",
                    "detail",
                    "algorithm_version",
                ]
                st.dataframe(
                    filtered_events[display_cols], width="stretch", hide_index=True
                )

            with st.container(key="mobile_events"):
                for _, ev in filtered_events.head(25).iterrows():
                    with st.container(border=True):
                        st.markdown(
                            f"**{ev['event_type']}** (`{ev['state']}`) · `{ev['event_id']}`  \n"
                            f"Peak: `{ev['accel_peak_g']:.2f} g` / `{ev['gyro_peak_dps']:.1f} °/s`  \n"
                            f"Detail: `{ev['detail']}`  \n"
                            f"{ev['received_utc']}"
                        )
        else:
            st.caption("No events recorded yet for this device.")

        exp1, exp2 = st.columns(2)
        with exp1:
            if not df.empty:
                st.download_button(
                    "Download Telemetry Window (CSV)",
                    data=df.to_csv(index=False).encode("utf-8"),
                    file_name=f"{selected_device}_telemetry.csv",
                    mime="text/csv",
                    key="dl_telemetry",
                )
        with exp2:
            if not events_df.empty:
                st.download_button(
                    "Download Events (CSV)",
                    data=events_df.to_csv(index=False).encode("utf-8"),
                    file_name=f"{selected_device}_events.csv",
                    mime="text/csv",
                    key="dl_events",
                )

    render_live_dashboard()


if __name__ == "__main__":
    main()
