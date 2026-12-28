"""JukeQ shared music room. Run with: streamlit run app.py"""
import html
import hmac
import json
import os
import sqlite3
import subprocess
import time
import urllib.parse
import urllib.request
import uuid
from collections import Counter
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from audio_sync import render_shared_audio


ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / "jukeq_room.db"
EXE = next(
    (path for path in (ROOT / "smart_party_queue.exe", ROOT / "smart_party_queue") if path.exists()),
    ROOT / ("smart_party_queue.exe" if os.name == "nt" else "smart_party_queue"),
)
VIBES = {"Warm-Up": 0, "Peak Hype": 1, "Wind-Down": 2}
VIBE_LABELS = {value: label for label, value in VIBES.items()}
TIME_WEIGHT = 0.005
ADMIN_PASSWORD = os.environ.get("JUKEQ_ADMIN_PASSWORD", "")
ROOM_CODE = os.environ.get("JUKEQ_ROOM_CODE", "")
SCORE_COLORS = {
    "Votes": "#c9ff4a",
    "Wait bonus": "#48bfe3",
    "Vibe bonus": "#ff9f43",
}
DEMO_TRACKS = [
    ("Blinding Lights", "The Weeknd", "Ana", 2, 0.80),
    ("Weightless", "Marconi Union", "Ben", 1, 0.05),
    ("Levitating", "Dua Lipa", "Cleo", 2, 0.82),
    ("Fast Car", "Tracy Chapman", "Dev", 1, 0.35),
    ("Titanium", "David Guetta", "Eli", 1, 0.90),
]

st.set_page_config(
    page_title="JukeQ Music Room",
    page_icon="J",
    layout="wide",
    initial_sidebar_state="collapsed",
)


def apply_theme():
    st.markdown(
        """<style>
        #MainMenu, header, footer, [data-testid="stSidebar"] { visibility:hidden; display:none; }
        .stApp { background:#08090c; color:#f5f3ee; }
        .block-container { max-width:1240px; padding:1.4rem 2rem 4rem; }
        .topline { margin:0 0 1.5rem; padding-bottom:1.15rem; border-bottom:1px solid #25272d; }
        .brand { color:#f5f3ee; font-size:1.35rem; font-weight:800; letter-spacing:-.05em; }
        .brand-mark { color:#c9ff4a; margin-right:.42rem; }.online { color:#a5aa9e; font-size:.82rem; margin-top:.18rem; }
        .online i { display:inline-block; width:7px; height:7px; background:#c9ff4a; border-radius:50%; margin-right:6px; }
        .hero { min-height:210px; padding:2rem 2.25rem; border-radius:20px; background:linear-gradient(118deg,#191e2c 0%,#12161f 52%,#29391e 100%); border:1px solid #303742; position:relative; overflow:hidden; margin-bottom:1rem; }
        .hero:after { content:""; position:absolute; width:230px; height:230px; border:24px solid rgba(201,255,74,.18); border-radius:50%; right:5%; top:-58px; box-shadow:0 0 0 22px rgba(201,255,74,.06), 0 0 80px rgba(201,255,74,.12); }
        .eyebrow { color:#c9ff4a; font-size:.7rem; font-weight:800; letter-spacing:.16em; }
        .hero h1 { margin:.5rem 0 .45rem; font-size:3.25rem; line-height:1; letter-spacing:-.075em; max-width:580px; }
        .hero p { color:#b9bdc3; margin:0; font-size:1rem; max-width:520px; }
        .section-label { color:#a5aa9e; font-weight:700; font-size:.76rem; letter-spacing:.12em; text-transform:uppercase; margin:1.25rem 0 .6rem; }
        .track-card { display:flex; align-items:center; gap:.75rem; padding:.78rem .85rem; border:1px solid #292c33; border-radius:14px; background:#111317; margin-bottom:.5rem; }
        .track-cover { width:44px; height:44px; border-radius:8px; object-fit:cover; flex-shrink:0; border:1px solid #2f343d; }
        .track-body { min-width:0; flex:1; }
        .track-title { color:#f5f3ee; font-weight:750; font-size:1rem; margin-bottom:.16rem; }.track-meta { color:#92979e; font-size:.82rem; }
        .track-reason { color:#b7bcc4; font-size:.76rem; margin-top:.22rem; }
        .now-playing { display:flex; align-items:center; gap:.85rem; border:1px solid #506333; background:linear-gradient(100deg,#1a2215,#111a14); border-radius:15px; padding:.8rem 1rem; margin-bottom:.65rem; }
        .now-playing-cover { width:54px; height:54px; border-radius:10px; object-fit:cover; flex-shrink:0; border:1px solid #506333; }
        .why-panel { background:#111317; border:1px solid #292c33; border-radius:14px; padding:.75rem .95rem; margin:.25rem 0 .9rem; }
        .why-headline { color:#f5f3ee; font-size:.88rem; font-weight:650; margin-bottom:.25rem; }
        .why-sub { color:#9aa0a8; font-size:.78rem; margin-bottom:.5rem; }
        .micro-bar { display:flex; height:9px; width:100%; border-radius:999px; overflow:hidden; background:#1d2027; margin:.35rem 0 .45rem; }
        .micro-legend { display:flex; flex-wrap:wrap; gap:.85rem; font-size:.74rem; color:#b9bdc3; }
        .micro-dot { display:inline-block; width:8px; height:8px; border-radius:2px; margin-right:5px; vertical-align:middle; }
        .analytics-card { background:#111317; border:1px solid #292c33; border-radius:16px; padding:.9rem 1rem .6rem; margin-top:.75rem; }
        .match-card { display:flex; align-items:center; gap:.75rem; padding:.6rem .72rem; border:1px solid #2d3139; border-radius:12px; background:#15181e; margin-bottom:.35rem; }
        .match-card.top-match { border-color:#506333; background:linear-gradient(100deg,#182014,#14171d); }
        .match-cover { width:50px; height:50px; border-radius:8px; object-fit:cover; flex-shrink:0; border:1px solid #30343e; }
        .match-badge { display:inline-block; padding:1px 7px; border-radius:999px; font-size:.66rem; font-weight:700; letter-spacing:.04em; text-transform:uppercase; margin-left:6px; vertical-align:middle; }
        .badge-best { background:rgba(201,255,74,.16); color:#c9ff4a; border:1px solid rgba(201,255,74,.35); }
        .badge-warn { background:rgba(255,159,67,.16); color:#ff9f43; border:1px solid rgba(255,159,67,.35); }
        div[data-testid="stMetric"] { background:#111317; border:1px solid #292c33; border-radius:14px; padding:.48rem .8rem; }
        .stMetric label { color:#92979e !important; }.stMetric [data-testid="stMetricValue"] { font-size:1.4rem; }
        .stButton > button { border-radius:9px; border:1px solid #363a42; background:#181b20; color:#f5f3ee; font-weight:700; }
        .stButton > button:hover { border-color:#c9ff4a; color:#c9ff4a; }.stButton > button[kind="primary"] { background:#c9ff4a; color:#0b0c0d; border-color:#c9ff4a; }
        [data-testid="stForm"] { background:#111317; border:1px solid #292c33; border-radius:16px; padding:1rem; }
        .stTextInput input { background:#191b20; border:1px solid #343740; color:#f5f3ee; border-radius:9px; }
        [data-testid="stAlert"] { border-radius:12px; } hr { border-color:#292c33; }
        </style>""",
        unsafe_allow_html=True,
    )


def db_connection():
    connection = sqlite3.connect(DATABASE, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL")
    return connection


def initialise_room():
    with db_connection() as connection:
        connection.executescript(
            """CREATE TABLE IF NOT EXISTS operations (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at INTEGER NOT NULL,
                kind TEXT NOT NULL,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS room_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS visitors (
                user_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                last_seen INTEGER NOT NULL
            );"""
        )
        connection.execute("INSERT OR IGNORE INTO room_state VALUES ('next_track_id', '1')")
        connection.execute("INSERT OR IGNORE INTO room_state VALUES ('now_playing', 'null')")
        connection.execute("INSERT OR IGNORE INTO room_state VALUES ('room_vibe', '0')")


def current_playback():
    with db_connection() as connection:
        row = connection.execute("SELECT value FROM room_state WHERE key = 'now_playing'").fetchone()
    return json.loads(row[0]) if row else None


def set_playback(track):
    with db_connection() as connection:
        connection.execute(
            "UPDATE room_state SET value = ? WHERE key = 'now_playing'",
            (json.dumps(track),),
        )


def current_room_vibe():
    with db_connection() as connection:
        row = connection.execute("SELECT value FROM room_state WHERE key = 'room_vibe'").fetchone()
    return int(row["value"])


def set_room_vibe(vibe):
    if vibe not in VIBE_LABELS:
        raise ValueError(f"Unknown room vibe: {vibe}")
    with db_connection() as connection:
        connection.execute(
            "UPDATE room_state SET value = ? WHERE key = 'room_vibe'",
            (str(vibe),),
        )


def room_operations():
    with db_connection() as connection:
        rows = connection.execute("SELECT created_at, kind, payload FROM operations ORDER BY sequence").fetchall()
    return [dict(kind=row["kind"], ts=row["created_at"], **json.loads(row["payload"])) for row in rows]


def add_operation(kind, **payload):
    with db_connection() as connection:
        connection.execute(
            "INSERT INTO operations (created_at, kind, payload) VALUES (?, ?, ?)",
            (int(time.time()), kind, json.dumps(payload)),
        )


def allocate_track_id():
    with db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = int(connection.execute("SELECT value FROM room_state WHERE key = 'next_track_id'").fetchone()[0])
        connection.execute("UPDATE room_state SET value = ? WHERE key = 'next_track_id'", (str(current + 1),))
    return current


def reset_room():
    with db_connection() as connection:
        connection.execute("DELETE FROM operations")
        connection.execute("UPDATE room_state SET value = '1' WHERE key = 'next_track_id'")
        connection.execute("UPDATE room_state SET value = 'null' WHERE key = 'now_playing'")
        connection.execute("UPDATE room_state SET value = '0' WHERE key = 'room_vibe'")


def save_room_vibe():
    set_room_vibe(VIBES[st.session_state["admin_room_vibe"]])


def touch_visitor(user_id, display_name):
    with db_connection() as connection:
        connection.execute(
            """INSERT INTO visitors (user_id, display_name, last_seen) VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET display_name = excluded.display_name, last_seen = excluded.last_seen""",
            (user_id, display_name or "Guest", int(time.time())),
        )


def active_listener_count():
    with db_connection() as connection:
        return connection.execute(
            "SELECT COUNT(*) FROM visitors WHERE last_seen >= ?", (int(time.time()) - 45,)
        ).fetchone()[0]


def visitor_display_names():
    with db_connection() as connection:
        rows = connection.execute("SELECT user_id, display_name FROM visitors").fetchall()
    return {row["user_id"]: row["display_name"] for row in rows}


def ensure_built():
    if EXE.exists():
        return None
    target = "smart_party_queue.exe" if os.name == "nt" else "smart_party_queue"
    try:
        result = subprocess.run(["make", target], cwd=ROOT, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"Could not run make: {error}"
    return None if result.returncode == 0 and EXE.exists() else result.stderr or result.stdout or "Build failed."


def clean(value):
    return " ".join(value.replace("\t", " ").split())


def build_script(operations, vibe, now):
    lines = [f"INIT\t16\t{TIME_WEIGHT}", f"VIBE\t{vibe}"]
    for operation in operations:
        lines.append(f"AT\t{operation['ts']}")
        if operation["kind"] == "ADD":
            lines.append("\t".join(["ADD", str(operation["id"]), clean(operation["title"]), clean(operation["artist"]), clean(operation["by"]), str(operation["votes"]), str(operation["energy"])]))
        elif operation["kind"] == "VOTE":
            lines.append(f"VOTE\t{operation['id']}\t{operation['delta']}\t{clean(operation['voter'])}\t{int(operation.get('supervote', False))}")
        elif operation["kind"] == "REMOVE":
            lines.append(f"REMOVE\t{operation['id']}")
        elif operation["kind"] == "POP":
            lines.append("POP")
    return "\n".join(lines + [f"AT\t{now}", "DUMP"]) + "\n"


def run_c(script):
    result = subprocess.run([str(EXE)], input=script, capture_output=True, text=True, timeout=10)
    queue, played, errors = [], [], []
    for line in result.stdout.splitlines():
        fields = line.split("\t")
        if fields[0] == "QUEUE" and len(fields) >= 10:
            queue.append(dict(rank=int(fields[1]), id=int(fields[2]), title=fields[3], artist=fields[4], by=fields[5], votes=int(fields[6]), energy=float(fields[7]), score=float(fields[8]), reason=fields[9]))
        elif fields[0] == "PLAYED" and len(fields) >= 9:
            played.append(dict(id=int(fields[1]), title=fields[2], artist=fields[3], by=fields[4], votes=int(fields[5]), energy=float(fields[6]), score=float(fields[7])))
        elif fields[0] == "ERR":
            errors.append(fields[1] if len(fields) > 1 else "Unknown queue error")
    if result.returncode:
        errors.append(result.stderr.strip() or "The queue engine stopped unexpectedly.")
    return queue, played, errors


@st.cache_data(ttl=3600, show_spinner=False)
def search_tracks(title, artist, limit=5):
    term = " ".join(part.strip() for part in (title, artist) if part and part.strip())
    query = urllib.parse.urlencode({"term": term, "media": "music", "entity": "song", "limit": limit})
    try:
        with urllib.request.urlopen(f"https://itunes.apple.com/search?{query}", timeout=6) as response:
            raw_results = json.load(response).get("results", [])
    except Exception:
        return [], True
    matches = []
    for item in raw_results:
        track_name = (item.get("trackName") or "").strip()
        artist_name = (item.get("artistName") or "").strip()
        if not track_name or not artist_name:
            continue
        release_date = item.get("releaseDate") or ""
        matches.append(
            {
                "title": track_name,
                "artist": artist_name,
                "album": (item.get("collectionName") or "").strip(),
                "genre": (item.get("primaryGenreName") or "").strip(),
                "year": release_date[:4] if len(release_date) >= 4 else "",
                "duration_ms": item.get("trackTimeMillis") or 0,
                "artwork": item.get("artworkUrl100") or "",
                "preview": item.get("previewUrl") or "",
            }
        )
    return matches, False


@st.cache_data(ttl=3600, show_spinner=False)
def find_preview(title, artist):
    matches, _ = search_tracks(title, artist, limit=1)
    if matches and matches[0].get("preview"):
        return {"preview": matches[0]["preview"], "artwork": matches[0].get("artwork", "")}
    return None


def format_duration_ms(duration_ms):
    if not duration_ms:
        return ""
    seconds = max(0, int(round(duration_ms / 1000)))
    return f"{seconds // 60}:{seconds % 60:02d}"


def format_wait_seconds(seconds):
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds}s"
    minutes, rem = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes}m {rem:02d}s"
    hours, rem_min = divmod(minutes, 60)
    return f"{hours}h {rem_min:02d}m"


def short_label(text, max_len=24):
    return text if len(text) <= max_len else text[: max_len - 1].rstrip() + "…"


def enrich_queue_scores(queue, operations, vibe, now):
    meta_by_id = {}
    for operation in operations:
        if operation["kind"] == "ADD":
            meta_by_id[operation["id"]] = operation

    vibe_label = VIBE_LABELS.get(vibe, "Warm-Up")
    enriched = []
    for track in queue:
        meta = meta_by_id.get(track["id"], {})
        energy = float(meta.get("energy", track["energy"]))
        if vibe == 1:
            vibe_bonus = energy * 3.0
        elif vibe == 2:
            vibe_bonus = (1.0 - energy) * 3.0
        else:
            vibe_bonus = 1.0

        wait_seconds = max(0, now - int(meta["ts"])) if "ts" in meta else 0
        # Keep stacked components aligned to the C engine's reported score (%.2f)
        vibe_pts = round(vibe_bonus, 2)
        vote_pts = float(track["votes"])
        wait_pts = round(max(0.0, round(track["score"] - vote_pts - vibe_pts, 2)), 2)

        enriched.append(
            {
                **track,
                "energy": energy,
                "vote_pts": vote_pts,
                "wait_pts": wait_pts,
                "vibe_pts": vibe_pts,
                "wait_seconds": wait_seconds,
                "wait_label": format_wait_seconds(wait_seconds) if "ts" in meta else "—",
                "vibe_label": vibe_label,
                "artwork": meta.get("artwork", ""),
                "preview": meta.get("preview", ""),
                "album": meta.get("album", ""),
            }
        )
    return enriched


def explain_winner(top, runner_up=None):
    parts = [
        ("crowd votes", top["vote_pts"]),
        ("wait time", top["wait_pts"]),
        (f"{top['vibe_label']} vibe match", top["vibe_pts"]),
    ]
    dominant_label, dominant_val = max(parts, key=lambda item: item[1])
    if top["vote_pts"] == 0 and top["wait_pts"] == 0:
        headline = f"Next up via {top['vibe_label']} boost (+{top['vibe_pts']:.2f})"
    else:
        headline = f"Next up mainly due to {dominant_label} ({dominant_val:+.2f} pts)"

    if runner_up is None:
        return headline, f"Only track in the queue · total score {top['score']:.2f}"

    margin = top["score"] - runner_up["score"]
    if margin <= 0.005:
        return headline, f"Tied with #{runner_up['rank']} {runner_up['title']} at {top['score']:.2f} pts"

    deltas = [
        ("votes", top["vote_pts"] - runner_up["vote_pts"]),
        ("wait time", top["wait_pts"] - runner_up["wait_pts"]),
        (top["vibe_label"], top["vibe_pts"] - runner_up["vibe_pts"]),
    ]
    edge_label, edge_val = max(deltas, key=lambda item: item[1])
    if edge_val > 0.005:
        return headline, f"+{margin:.2f} ahead of #{runner_up['rank']} {runner_up['title']} (biggest edge: {edge_label} {edge_val:+.2f})"
    return headline, f"+{margin:.2f} ahead of #{runner_up['rank']} {runner_up['title']}"


def render_micro_score_bar(track):
    segments = [
        ("Votes", max(0.0, track["vote_pts"]), SCORE_COLORS["Votes"]),
        ("Wait bonus", max(0.0, track["wait_pts"]), SCORE_COLORS["Wait bonus"]),
        ("Vibe bonus", max(0.0, track["vibe_pts"]), SCORE_COLORS["Vibe bonus"]),
    ]
    total = sum(val for _, val, _ in segments) or 1.0
    bars_html = "".join(
        f"<div style='width:{(val / total) * 100:.2f}%;background:{color};' title='{label}: {val:.2f}'></div>"
        for label, val, color in segments
        if val > 0
    )
    legend_html = (
        f"<span><i class='micro-dot' style='background:{SCORE_COLORS['Votes']}'></i>Votes {track['vote_pts']:.0f}</span>"
        f"<span><i class='micro-dot' style='background:{SCORE_COLORS['Wait bonus']}'></i>Wait +{track['wait_pts']:.2f} ({html.escape(track['wait_label'])})</span>"
        f"<span><i class='micro-dot' style='background:{SCORE_COLORS['Vibe bonus']}'></i>{html.escape(track['vibe_label'])} +{track['vibe_pts']:.2f}</span>"
    )
    return f"<div class='micro-bar'>{bars_html}</div><div class='micro-legend'>{legend_html}</div>"


def render_score_breakdown_chart(queue):
    y_order = [f"#{t['rank']} {short_label(t['title'])}" for t in queue]
    rows = []
    for t, label in zip(queue, y_order):
        total = t["score"] if t["score"] > 0 else 1.0
        for order_idx, (component, pts) in enumerate(
            [
                ("Votes", max(0.0, t["vote_pts"])),
                ("Wait bonus", max(0.0, t["wait_pts"])),
                ("Vibe bonus", max(0.0, t["vibe_pts"])),
            ]
        ):
            rows.append(
                {
                    "TrackLabel": label,
                    "FullTitle": f"#{t['rank']} {t['title']} — {t['artist']}",
                    "Rank": t["rank"],
                    "Component": component,
                    "Order": order_idx,
                    "Points": round(pts, 2),
                    "Total": round(t["score"], 2),
                    "Share": round((pts / total) * 100, 1),
                    "Wait": t["wait_label"],
                    "Energy": round(t["energy"], 2),
                }
            )
    df = pd.DataFrame(rows)
    height = max(175, len(queue) * 42 + 64)
    chart = (
        alt.Chart(df)
        .mark_bar(cornerRadiusEnd=3, size=24)
        .encode(
            x=alt.X(
                "sum(Points):Q",
                title="Queue score points",
                axis=alt.Axis(gridColor="#25272d", labelColor="#9aa0a8", titleColor="#a5aa9e", tickMinStep=1),
            ),
            y=alt.Y(
                "TrackLabel:N",
                sort=y_order,
                title=None,
                axis=alt.Axis(labelColor="#f5f3ee", labelFontSize=12, labelLimit=180, domain=False, ticks=False),
            ),
            color=alt.Color(
                "Component:N",
                scale=alt.Scale(
                    domain=list(SCORE_COLORS.keys()),
                    range=list(SCORE_COLORS.values()),
                ),
                legend=alt.Legend(
                    orient="top",
                    title=None,
                    labelColor="#d5d8de",
                    symbolType="square",
                    symbolSize=110,
                ),
            ),
            order=alt.Order("Order:Q", sort="ascending"),
            tooltip=[
                alt.Tooltip("FullTitle:N", title="Track"),
                alt.Tooltip("Component:N", title="Factor"),
                alt.Tooltip("Points:Q", title="Points", format=".2f"),
                alt.Tooltip("Share:Q", title="Share of score (%)", format=".1f"),
                alt.Tooltip("Total:Q", title="Total score", format=".2f"),
                alt.Tooltip("Wait:N", title="Wait time"),
                alt.Tooltip("Energy:Q", title="Energy", format=".2f"),
            ],
        )
        .properties(height=height)
        .configure(background="#111317")
        .configure_view(strokeWidth=0, fill="#111317")
        .configure_axis(domainColor="#2a2e36", tickColor="#2a2e36")
    )
    st.altair_chart(chart, width="stretch", theme=None)


def render_analytics_chart(chart):
    styled_chart = (
        chart.configure(background="#111317")
        .configure_view(strokeWidth=0, fill="#111317")
        .configure_axis(
            domainColor="#2a2e36",
            tickColor="#2a2e36",
            labelColor="#9aa0a8",
            titleColor="#a5aa9e",
            gridColor="#25272d",
        )
        .configure_legend(labelColor="#d5d8de", titleColor="#a5aa9e")
    )
    st.altair_chart(styled_chart, width="stretch", theme=None)


def render_room_activity_chart(operations):
    event_labels = {
        "ADD": "Requests",
        "VOTE": "Vote actions",
        "POP": "Tracks started",
        "REMOVE": "Tracks removed",
    }
    cutoff = int(time.time()) - 24 * 60 * 60
    rows = [
        {"Timestamp": int(operation["ts"]), "Event": event_labels[operation["kind"]]}
        for operation in operations
        if operation["kind"] in event_labels and int(operation["ts"]) >= cutoff
    ]
    if not rows:
        st.info("No room activity recorded in the last 24 hours.")
        return

    activity = pd.DataFrame(rows)
    activity["Interval"] = pd.to_datetime(activity["Timestamp"], unit="s").dt.floor("5min")
    activity = (
        activity.groupby(["Interval", "Event"])
        .size()
        .rename("Actions")
        .reset_index()
    )
    chart = (
        alt.Chart(activity)
        .mark_line(point=True)
        .encode(
            x=alt.X("Interval:T", title="Time (5-minute intervals)"),
            y=alt.Y("Actions:Q", title="Actions"),
            color=alt.Color("Event:N", title=None),
            tooltip=[
                alt.Tooltip("Interval:T", title="Interval", format="%b %d %H:%M"),
                alt.Tooltip("Event:N", title="Activity"),
                alt.Tooltip("Actions:Q", title="Actions"),
            ],
        )
        .properties(height=230)
    )
    render_analytics_chart(chart)


def render_wait_time_chart(operations, played):
    added_at = {
        int(operation["id"]): int(operation["ts"])
        for operation in operations
        if operation["kind"] == "ADD" and operation.get("id") is not None
    }
    pop_events = [operation for operation in operations if operation["kind"] == "POP"]
    waits = []
    for event, track in zip(pop_events, played):
        track_id = int(track["id"])
        if event.get("id") is not None and int(event["id"]) != track_id:
            continue
        requested_at = added_at.get(track_id)
        if requested_at is not None:
            wait_seconds = max(0, int(event["ts"]) - requested_at)
            waits.append(
                {
                    "Track": track["title"],
                    "WaitMinutes": wait_seconds / 60,
                    "WaitSeconds": wait_seconds,
                }
            )

    if not waits:
        st.info("Start a queued track to begin collecting wait-time data.")
        return

    wait_data = pd.DataFrame(waits)
    median_wait = format_wait_seconds(round(wait_data["WaitSeconds"].median()))
    st.caption(f"{len(waits)} tracks started · median wait: {median_wait}.")
    chart = (
        alt.Chart(wait_data)
        .mark_bar(cornerRadiusEnd=3)
        .encode(
            x=alt.X(
                "WaitMinutes:Q",
                bin=alt.Bin(maxbins=12),
                title="Minutes from request to start",
            ),
            y=alt.Y("count():Q", title="Tracks"),
            tooltip=[alt.Tooltip("count():Q", title="Tracks in this range")],
        )
        .properties(height=230)
    )
    render_analytics_chart(chart)


def render_participation_chart(operations):
    names = visitor_display_names()
    counts = Counter()
    for operation in operations:
        if operation["kind"] == "ADD":
            requester_id = str(operation.get("requester_id") or "")
            display_name = names.get(requester_id)
            participant = (
                f"{display_name} · {requester_id[-4:]}"
                if display_name and requester_id
                else str(operation.get("by") or "Guest")
            )
            counts[(participant, "Requests")] += 1
        elif operation["kind"] == "VOTE":
            voter_id = str(operation.get("voter") or "")
            display_name = names.get(voter_id)
            participant = (
                f"{display_name} · {voter_id[-4:]}"
                if display_name and voter_id
                else f"Guest · {voter_id[-4:]}" if voter_id else "Guest"
            )
            counts[(participant, "Vote actions")] += 1

    if not counts:
        st.info("No requests or votes recorded yet.")
        return

    totals = Counter()
    for (participant, _), count in counts.items():
        totals[participant] += count
    top_participants = {name for name, _ in totals.most_common(10)}
    rows = [
        {"Participant": name, "Activity": activity, "Actions": count, "Total": totals[name]}
        for (name, activity), count in counts.items()
        if name in top_participants
    ]
    participation = pd.DataFrame(rows)
    chart = (
        alt.Chart(participation)
        .mark_bar()
        .encode(
            x=alt.X("Actions:Q", title="Requests or vote actions"),
            y=alt.Y(
                "Participant:N",
                sort=alt.SortField(field="Total", order="descending"),
                title=None,
            ),
            color=alt.Color("Activity:N", title=None),
            tooltip=[
                alt.Tooltip("Participant:N", title="Participant"),
                alt.Tooltip("Activity:N", title="Activity"),
                alt.Tooltip("Actions:Q", title="Count"),
            ],
        )
        .properties(height=max(180, len(top_participants) * 34))
    )
    st.caption("Top 10 by requests plus vote actions; participant names are self-selected.")
    render_analytics_chart(chart)


def is_already_queued(queue, title, artist):
    t_key = title.strip().lower()
    a_key = artist.strip().lower()
    return any(
        item["title"].strip().lower() == t_key and item["artist"].strip().lower() == a_key
        for item in queue
    )


def track_cover_html(url, css_class="track-cover"):
    if not url:
        return ""
    return f"<img class='{css_class}' src='{html.escape(url, quote=True)}' alt='' />"


def feedback_for(error):
    messages = {
        "already upvoted this track": "Upvote already used on this track.",
        "active upvote budget reached": "Upvote limit reached. Let one of your voted tracks play first.",
        "guest vote limit (max 3 votes in 10m) reached": "Vote limit reached. Try again in 10 minutes.",
        "supervote available once every 10m": "Supervote is recharging. It is available every 10 minutes.",
        "anti-flip cooldown active on track": "Wait a few seconds before reversing that vote.",
        "track not in queue": "That track has already left the queue.",
    }
    return messages.get(error, error.capitalize() + ".")


def attempt_operation(operation, vibe):
    candidate = {"ts": int(time.time()), **operation}
    _, _, errors = run_c(build_script(room_operations() + [candidate], vibe, int(time.time())))
    if errors:
        st.session_state["action_feedback"] = feedback_for(errors[-1])
        return False
    add_operation(operation["kind"], **{key: value for key, value in operation.items() if key != "kind"})
    st.session_state["action_feedback"] = None
    return True


apply_theme()
initialise_room()
st.session_state.setdefault("user_id", uuid.uuid4().hex[:10])
user_id = st.session_state["user_id"]
st.session_state.setdefault("display_name", f"Listener {user_id[-4:]}")

if not ROOM_CODE:
    st.error("LAN access is locked until the host sets JUKEQ_ROOM_CODE.")
    st.stop()
if not st.session_state.get("room_joined"):
    st.markdown("## Join the party room")
    room_code_attempt = st.text_input("Room access code", type="password")
    if st.button("Join room", type="primary"):
        if hmac.compare_digest(room_code_attempt, ROOM_CODE):
            st.session_state["room_joined"] = True
            st.rerun()
        else:
            st.error("Incorrect room access code.")
    st.stop()

is_admin = bool(ADMIN_PASSWORD and st.session_state.get("is_admin"))
brand, listener, mood, access = st.columns([2.2, 2, 1.4, 1.2], vertical_alignment="bottom")
brand.markdown("<div class='topline'><div class='brand'><span class='brand-mark'>//</span>JukeQ</div><div class='online'><i></i>Shared music room</div></div>", unsafe_allow_html=True)
display_name = listener.text_input("Listener", key="display_name", label_visibility="collapsed", placeholder="Your name")
if is_admin:
    st.session_state["admin_room_vibe"] = VIBE_LABELS[current_room_vibe()]
    mood.selectbox(
        "Shared room mood",
        list(VIBES),
        key="admin_room_vibe",
        label_visibility="collapsed",
        on_change=save_room_vibe,
    )
else:
    mood.markdown(
        f"<div class='section-label'>ROOM MOOD</div><div>{html.escape(VIBE_LABELS[current_room_vibe()])} · host controlled</div>",
        unsafe_allow_html=True,
    )

if not ADMIN_PASSWORD:
    access.caption("Admin disabled: set JUKEQ_ADMIN_PASSWORD on the host.")
else:
    with access.popover("Admin controls" if is_admin else "Admin login"):
        if is_admin:
            st.success("Host controls unlocked for this session.")
        else:
            password_attempt = st.text_input("Admin password", type="password", key="admin_password_attempt")
            if st.button("Unlock controls", type="primary", width="stretch"):
                if hmac.compare_digest(password_attempt, ADMIN_PASSWORD):
                    st.session_state["is_admin"] = True
                    st.rerun()
                else:
                    st.error("Incorrect admin password.")

if is_admin:
    sample_col, reset_col = st.columns([1, 1])
    if sample_col.button("Load sample set", width="stretch"):
        for track in DEMO_TRACKS:
            add_operation("ADD", id=allocate_track_id(), title=track[0], artist=track[1], by=track[2], votes=track[3], energy=track[4])
        st.rerun()
    if reset_col.button("Reset room", width="stretch"):
        st.session_state["show_room_reset_dialog"] = True
        st.rerun()

build_error = ensure_built()
if build_error:
    st.error("JukeQ could not build its queue engine.")
    st.code(build_error)
    st.stop()

voter_id = user_id
touch_visitor(user_id, display_name.strip())

def clear_confirm_dialog():
    st.session_state["show_confirm_dialog"] = False
    st.session_state["pending_request"] = None
    st.session_state["dialog_error"] = None


@st.dialog("Reset the shared room?")
def confirm_room_reset_dialog():
    st.warning("This clears the queue, playback, and played history for everyone.")
    confirm, cancel = st.columns(2)
    if confirm.button("Reset room", type="primary", width="stretch"):
        reset_room()
        st.session_state["show_room_reset_dialog"] = False
        st.rerun()
    if cancel.button("Cancel", width="stretch"):
        st.session_state["show_room_reset_dialog"] = False
        st.rerun()


def commit_track_add(title, artist, by, votes, energy, vibe_value, artwork="", preview="", album=""):
    operation = {
        "kind": "ADD",
        "id": allocate_track_id(),
        "title": title.strip(),
        "artist": artist.strip(),
        "by": by.strip() or "guest",
        "requester_id": user_id,
        "votes": int(votes),
        "energy": float(energy),
    }
    if artwork:
        operation["artwork"] = artwork
    if preview:
        operation["preview"] = preview
    if album:
        operation["album"] = album
    if attempt_operation(operation, vibe_value):
        clear_confirm_dialog()
        st.session_state["request_nonce"] = st.session_state.get("request_nonce", 0) + 1
        st.session_state["toast_message"] = f"Added {title.strip()} by {artist.strip()} to the queue."
        st.rerun()
    st.session_state["dialog_error"] = st.session_state.get("action_feedback") or "Could not add this track."


@st.dialog("Confirm your song", width="medium", on_dismiss=clear_confirm_dialog)
def confirm_song_dialog(vibe_value):
    pending = st.session_state.get("pending_request")
    if not pending:
        st.info("No song selected yet.")
        if st.button("Close", width="stretch"):
            clear_confirm_dialog()
            st.rerun()
        return

    req_title = pending["title"]
    req_artist = pending["artist"]
    req_by = pending["by"]
    req_votes = pending["votes"]
    req_energy = pending["energy"]

    st.caption(
        f"Searching for **{req_title}** by **{req_artist}** · Starting votes: **{req_votes}** · Energy: **{req_energy:.2f}**"
    )

    if st.session_state.get("dialog_error"):
        st.error(st.session_state["dialog_error"], icon=":material/error:")

    with st.spinner("Finding matching songs…"):
        matches, lookup_failed = search_tracks(req_title, req_artist, limit=5)

    try:
        live_queue, _, _ = run_c(build_script(room_operations(), vibe_value, int(time.time())))
    except (OSError, subprocess.TimeoutExpired):
        live_queue = []

    if lookup_failed:
        st.warning("Song lookup is temporarily unavailable. You can still add your song as typed below.")
    elif not matches:
        st.info("No close matches found. Double-check the spelling or add your song as typed below.")
    else:
        for idx, match in enumerate(matches):
            already = is_already_queued(live_queue, match["title"], match["artist"])
            card_cls = "match-card top-match" if idx == 0 else "match-card"
            badges = ""
            if idx == 0:
                badges += "<span class='match-badge badge-best'>Best match</span>"
            if already:
                badges += "<span class='match-badge badge-warn'>In queue</span>"

            details = [part for part in (match["album"], match["year"], format_duration_ms(match["duration_ms"])) if part]
            details_text = " · ".join(details)
            meta_line = html.escape(match["artist"])
            if details_text:
                meta_line += f" · {html.escape(details_text)}"

            info_col, btn_col = st.columns([3.8, 1.3], vertical_alignment="center")
            info_col.markdown(
                f"<div class='{card_cls}'>{track_cover_html(match['artwork'], 'match-cover')}"
                f"<div class='track-body'><div class='track-title'>{html.escape(match['title'])}{badges}</div>"
                f"<div class='track-meta'>{meta_line}</div></div></div>",
                unsafe_allow_html=True,
            )
            if btn_col.button(
                "Confirm & Add" if idx == 0 else "Select & Add",
                key=f"confirm-match-{idx}",
                type="primary" if idx == 0 else "secondary",
                width="stretch",
            ):
                commit_track_add(
                    match["title"],
                    match["artist"],
                    req_by,
                    req_votes,
                    req_energy,
                    vibe_value,
                    artwork=match["artwork"],
                    preview=match["preview"],
                    album=match["album"],
                )
            if match["preview"]:
                with st.expander(f"Preview {match['title']}", expanded=False):
                    st.audio(match["preview"])

    st.divider()
    fallback_col, cancel_col = st.columns([2, 1])
    if fallback_col.button(
        f'Add as typed: "{short_label(req_title, 22)}"',
        key="confirm-manual-add",
        width="stretch",
    ):
        commit_track_add(req_title, req_artist, req_by, req_votes, req_energy, vibe_value)
    if cancel_col.button("Cancel", key="confirm-cancel", width="stretch"):
        clear_confirm_dialog()
        st.rerun()


st.markdown("""<section class="hero"><div class="eyebrow">COLLABORATIVE PLAYLIST</div><h1>Let the room choose.</h1><p>Guests shape the queue. The host PC controls what plays.</p></section>""", unsafe_allow_html=True)

if st.session_state.get("toast_message"):
    st.toast(st.session_state.pop("toast_message"))

queue_column, add_column = st.columns([1.75, 1], gap="large")


@st.fragment(run_every="5s")
def live_room():
    touch_visitor(user_id, display_name.strip())
    operations = room_operations()
    now = int(time.time())
    vibe_value = current_room_vibe()
    vibe_label = VIBE_LABELS[vibe_value]
    try:
        raw_queue, played, errors = run_c(build_script(operations, vibe_value, now))
    except (OSError, subprocess.TimeoutExpired) as error:
        st.error(f"Queue engine unavailable: {error}")
        return

    queue = enrich_queue_scores(raw_queue, operations, vibe_value, now)

    stat_one, stat_two, stat_three = st.columns(3)
    stat_one.metric("Active room users", active_listener_count())
    stat_two.metric("Queued tracks", len(queue))
    stat_three.metric("Played tracks", len(played))
    stat_four, stat_five, stat_six = st.columns(3)
    stat_four.metric("Votes in queue", sum(track["votes"] for track in queue))
    stat_five.metric(
        "Average score",
        f"{sum(track['score'] for track in queue) / len(queue):.2f}" if queue else "—",
    )
    stat_six.metric(
        "Average wait",
        format_wait_seconds(round(sum(track["wait_seconds"] for track in queue) / len(queue)))
        if queue
        else "—",
    )

    if st.session_state.get("action_feedback"):
        st.error(st.session_state["action_feedback"], icon=":material/error:")
    current = current_playback()
    if current:
        st.markdown(
            f"<div class='now-playing'>{track_cover_html(current.get('artwork', ''), 'now-playing-cover')}"
            f"<div class='track-body'><div class='eyebrow'>PLAYING NOW</div>"
            f"<div class='track-title'>{html.escape(current['title'])}</div>"
            f"<div class='track-meta'>{html.escape(current['artist'])} by {html.escape(current['by'])}</div></div></div>",
            unsafe_allow_html=True,
        )
    st.caption(f"Shared mood: {vibe_label} · Audio plays on the host PC.")

    st.markdown("<div class='section-label'>The queue</div>", unsafe_allow_html=True)
    if not queue:
        st.info("No tracks yet. Be the first person to set the tone.")
    else:
        next_track = queue[0]
        runner_up = queue[1] if len(queue) > 1 else None
        next_info, next_action = st.columns([4, 1], vertical_alignment="center")
        next_info.markdown(
            f"<div class='now-playing'>{track_cover_html(next_track.get('artwork', ''), 'now-playing-cover')}"
            f"<div class='track-body'><div class='eyebrow'>NEXT UP</div>"
            f"<div class='track-title'>{html.escape(next_track['title'])}</div>"
            f"<div class='track-meta'>{html.escape(next_track['artist'])} by {html.escape(next_track['by'])} | {next_track['votes']} votes · Score {next_track['score']:.2f}</div></div></div>",
            unsafe_allow_html=True,
        )
        if is_admin and next_action.button("Play on host", type="primary", width="stretch"):
            media = {}
            if next_track.get("preview"):
                media = {"preview": next_track["preview"], "artwork": next_track.get("artwork", "")}
            else:
                media = find_preview(next_track["title"], next_track["artist"]) or {}
            playback = {
                **next_track,
                **media,
                "started_at": time.time(),
            }
            add_operation("POP", id=next_track["id"])
            set_playback(playback)
            st.rerun()
        elif not is_admin:
            next_action.caption("Host admin controls playback")

        why_headline, why_sub = explain_winner(next_track, runner_up)
        st.markdown(
            f"<div class='why-panel'>"
            f"<div class='eyebrow'>WHY IS THIS NEXT?</div>"
            f"<div class='why-headline'>{html.escape(why_headline)}</div>"
            f"<div class='why-sub'>{html.escape(why_sub)}</div>"
            f"{render_micro_score_bar(next_track)}"
            f"</div>",
            unsafe_allow_html=True,
        )

        high_score = max(track["score"] for track in queue) or 1
        for track in queue:
            info, vote_count = st.columns([5, 1], vertical_alignment="center")
            reason_line = (
                f"Votes {track['vote_pts']:.0f} + Wait {track['wait_pts']:.2f} ({track['wait_label']}) + "
                f"{track['vibe_label']} {track['vibe_pts']:.2f} = {track['score']:.2f}"
            )
            info.markdown(
                f"<div class='track-card'>{track_cover_html(track.get('artwork', ''))}"
                f"<div class='track-body'><div class='track-title'>#{track['rank']} {html.escape(track['title'])}</div>"
                f"<div class='track-meta'>{html.escape(track['artist'])} by {html.escape(track['by'])}</div>"
                f"<div class='track-reason'>{html.escape(reason_line)}</div></div></div>",
                unsafe_allow_html=True,
            )
            vote_count.metric("Votes", track["votes"])
            if is_admin:
                up, supervote, down, remove = st.columns([1, 1.25, 1, 0.55])
            else:
                up, supervote, down = st.columns([1, 1.25, 1])
            if up.button("Upvote", key=f"up-{track['id']}", help="Add one vote", width="stretch"):
                if attempt_operation({"kind": "VOTE", "id": track["id"], "delta": 1, "voter": voter_id, "supervote": False}, vibe_value):
                    st.rerun()
            if supervote.button("Supervote +3", key=f"super-{track['id']}", help="Add three votes", width="stretch"):
                if attempt_operation({"kind": "VOTE", "id": track["id"], "delta": 1, "voter": voter_id, "supervote": True}, vibe_value):
                    st.rerun()
            if down.button("Downvote", key=f"down-{track['id']}", help="Remove one vote", width="stretch"):
                if attempt_operation({"kind": "VOTE", "id": track["id"], "delta": -1, "voter": voter_id, "supervote": False}, vibe_value):
                    st.rerun()
            if is_admin and remove.button("Remove", key=f"remove-{track['id']}", help="Remove track", width="stretch"):
                add_operation("REMOVE", id=track["id"])
                st.rerun()
            st.progress(min(track["score"] / high_score, 1.0), text=f"Queue score {track['score']:.2f}")

        st.markdown("<div class='section-label'>Queue score breakdown</div>", unsafe_allow_html=True)
        with st.container(border=True):
            st.caption(f"Stacked contribution of Votes, Wait bonus ({TIME_WEIGHT}/s), and {vibe_label} vibe bonus. Hover any bar for details.")
            render_score_breakdown_chart(queue)

    if played:
        with st.expander(f"Played history ({len(played)})"):
            st.dataframe(pd.DataFrame(played)[["title", "artist", "by", "votes", "score"]].rename(columns=str.title), hide_index=True, width="stretch")

    with st.expander("Room analytics", expanded=False):
        st.subheader("Room activity · last 24 hours")
        render_room_activity_chart(operations)
        st.subheader("Wait before playback")
        render_wait_time_chart(operations, played)
        st.subheader("Participation")
        render_participation_chart(operations)

    for error in dict.fromkeys(errors):
        st.warning(feedback_for(error))


with queue_column:
    live_room()
    if is_admin:
        st.markdown("<div class='section-label'>Host PC player</div>", unsafe_allow_html=True)
        host_playback = current_playback()
        if host_playback:
            st.caption(
                f"Playing here only: {host_playback['title']} · guests can control the queue, not audio."
            )
            if st.button("Stop playback", key="stop-host-playback", width="stretch"):
                set_playback(None)
                st.rerun()
        render_shared_audio(host_playback, time.time())

with add_column:
    st.markdown("<div class='section-label'>Make a request</div>", unsafe_allow_html=True)
    nonce = st.session_state.get("request_nonce", 0)
    with st.form("add_track", clear_on_submit=False):
        title = st.text_input("Track title", placeholder="Song title", key=f"req_title_{nonce}")
        artist = st.text_input("Artist", placeholder="Artist name", key=f"req_artist_{nonce}")
        votes = st.number_input("Starting votes", min_value=0, max_value=2, value=0, key=f"req_votes_{nonce}")
        energy = st.slider("Energy", 0.0, 1.0, 0.55, 0.05, key=f"req_energy_{nonce}")
        submitted = st.form_submit_button("Find & add to queue", type="primary", width="stretch")
        if submitted:
            if not title.strip() or not artist.strip():
                st.warning("Add both a track title and artist.")
            else:
                st.session_state["pending_request"] = {
                    "title": title.strip(),
                    "artist": artist.strip(),
                    "by": display_name.strip() or "guest",
                    "votes": int(votes),
                    "energy": float(energy),
                }
                st.session_state["dialog_error"] = None
                st.session_state["show_confirm_dialog"] = True
    st.caption("We'll search for matching songs so you can confirm before adding. Start with up to 2 votes; Supervote adds +3 every 10 minutes.")

if st.session_state.get("show_confirm_dialog"):
    confirm_song_dialog(current_room_vibe())

if st.session_state.get("show_room_reset_dialog") and is_admin:
    confirm_room_reset_dialog()
