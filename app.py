"""JukeQ shared music room. Run with: streamlit run app.py"""
import html
import json
import os
import sqlite3
import subprocess
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import pandas as pd
import streamlit as st


ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / "jukeq_room.db"
EXE = next(
    (path for path in (ROOT / "smart_party_queue.exe", ROOT / "smart_party_queue") if path.exists()),
    ROOT / ("smart_party_queue.exe" if os.name == "nt" else "smart_party_queue"),
)
VIBES = {"Warm-Up": 0, "Peak Hype": 1, "Wind-Down": 2}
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
        .block-container { max-width:1160px; padding:1.4rem 2rem 4rem; }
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
        .track-card { padding:.78rem .85rem; border:1px solid #292c33; border-radius:14px; background:#111317; margin-bottom:.5rem; }
        .track-title { color:#f5f3ee; font-weight:750; font-size:1rem; margin-bottom:.16rem; }.track-meta { color:#92979e; font-size:.82rem; }
        .now-playing { border:1px solid #506333; background:linear-gradient(100deg,#1a2215,#111a14); border-radius:15px; padding:.8rem 1rem; margin-bottom:.65rem; }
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
    lines = ["INIT\t16\t0.005", f"VIBE\t{vibe}"]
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
def find_preview(title, artist):
    query = urllib.parse.urlencode({"term": f"{title} {artist}", "media": "music", "entity": "song", "limit": 1})
    try:
        with urllib.request.urlopen(f"https://itunes.apple.com/search?{query}", timeout=6) as response:
            matches = json.load(response).get("results", [])
    except Exception:
        return None
    return {"preview": matches[0]["previewUrl"]} if matches and matches[0].get("previewUrl") else None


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
if "user_id" not in st.query_params:
    st.query_params["user_id"] = uuid.uuid4().hex[:10]
user_id = st.query_params["user_id"]
st.session_state.setdefault("display_name", f"Listener {user_id[-4:]}")

brand, listener, mood, samples, reset = st.columns([2.2, 2, 1.4, 1.2, 0.7], vertical_alignment="bottom")
brand.markdown("<div class='topline'><div class='brand'><span class='brand-mark'>//</span>JukeQ</div><div class='online'><i></i>Shared music room</div></div>", unsafe_allow_html=True)
display_name = listener.text_input("Listener", key="display_name", label_visibility="collapsed", placeholder="Your name")
vibe_label = mood.selectbox("Mood", list(VIBES), key="room_mood", label_visibility="collapsed")
if samples.button("Sample set", width="stretch"):
    for track in DEMO_TRACKS:
        add_operation("ADD", id=allocate_track_id(), title=track[0], artist=track[1], by=track[2], votes=track[3], energy=track[4])
    st.rerun()
if reset.button("Reset", width="stretch"):
    reset_room()
    st.rerun()

build_error = ensure_built()
if build_error:
    st.error("JukeQ could not build its queue engine.")
    st.code(build_error)
    st.stop()

voter_id = f"{display_name.strip() or 'guest'}@{user_id}"
touch_visitor(user_id, display_name.strip())

st.markdown("""<section class="hero"><div class="eyebrow">COLLABORATIVE PLAYLIST</div><h1>Let the room choose.</h1><p>Every request is live. Rally votes and move the song you want to hear to the front.</p></section>""", unsafe_allow_html=True)


@st.fragment(run_every="5s")
def live_room():
    touch_visitor(user_id, display_name.strip())
    operations = room_operations()
    try:
        queue, played, errors = run_c(build_script(operations, VIBES[vibe_label], int(time.time())))
    except (OSError, subprocess.TimeoutExpired) as error:
        st.error(f"Queue engine unavailable: {error}")
        return

    stat_one, stat_two, stat_three = st.columns(3)
    stat_one.metric("Active listeners", active_listener_count())
    stat_two.metric("Queued tracks", len(queue))
    stat_three.metric("Played tonight", len(played))

    queue_column, add_column = st.columns([1.75, 1], gap="large")
    with add_column:
        st.markdown("<div class='section-label'>Make a request</div>", unsafe_allow_html=True)
        with st.form("add_track", clear_on_submit=True):
            title = st.text_input("Track title", placeholder="Song title")
            artist = st.text_input("Artist", placeholder="Artist name")
            votes = st.number_input("Starting votes", min_value=0, max_value=2, value=0)
            energy = st.slider("Energy", 0.0, 1.0, 0.55, 0.05)
            submitted = st.form_submit_button("Add to queue", type="primary", width="stretch")
            if submitted:
                if not title.strip() or not artist.strip():
                    st.session_state["action_feedback"] = "Add both a track title and artist."
                elif attempt_operation({"kind": "ADD", "id": allocate_track_id(), "title": title.strip(), "artist": artist.strip(), "by": display_name.strip() or "guest", "votes": int(votes), "energy": float(energy)}, VIBES[vibe_label]):
                    st.rerun()
        st.caption("Start a request with up to 2 votes. Supervote gives a track +3 and refreshes every 10 minutes.")

    with queue_column:
        if st.session_state.get("action_feedback"):
            st.error(st.session_state["action_feedback"], icon=":material/error:")
        current = current_playback()
        if current:
            st.markdown(f"<div class='now-playing'><div class='eyebrow'>PLAYING NOW</div><div class='track-title'>{html.escape(current['title'])}</div><div class='track-meta'>{html.escape(current['artist'])} by {html.escape(current['by'])}</div></div>", unsafe_allow_html=True)
            if current.get("preview"):
                elapsed = max(0, int(time.time()) - int(current["started_at"]))
                st.audio(current["preview"], start_time=elapsed, autoplay=True)
        st.markdown("<div class='section-label'>The queue</div>", unsafe_allow_html=True)
        if not queue:
            st.info("No tracks yet. Be the first person to set the tone.")
        else:
            next_track = queue[0]
            next_info, next_action = st.columns([4, 1], vertical_alignment="center")
            next_info.markdown(f"<div class='now-playing'><div class='eyebrow'>NEXT UP</div><div class='track-title'>{html.escape(next_track['title'])}</div><div class='track-meta'>{html.escape(next_track['artist'])} by {html.escape(next_track['by'])} | {next_track['votes']} votes</div></div>", unsafe_allow_html=True)
            if next_action.button("Play", type="primary", width="stretch"):
                playback = {
                    **next_track,
                    **(find_preview(next_track["title"], next_track["artist"]) or {}),
                    "started_at": int(time.time()),
                }
                add_operation("POP")
                set_playback(playback)
                st.rerun()
            high_score = max(track["score"] for track in queue) or 1
            for track in queue:
                info, vote_count = st.columns([5, 1], vertical_alignment="center")
                info.markdown(f"<div class='track-card'><div class='track-title'>#{track['rank']} {html.escape(track['title'])}</div><div class='track-meta'>{html.escape(track['artist'])} by {html.escape(track['by'])}</div></div>", unsafe_allow_html=True)
                vote_count.metric("Votes", track["votes"])
                up, supervote, down, remove = st.columns([1, 1.25, 1, 0.55])
                if up.button("Upvote", key=f"up-{track['id']}", help="Add one vote", width="stretch"):
                    if attempt_operation({"kind": "VOTE", "id": track["id"], "delta": 1, "voter": voter_id, "supervote": False}, VIBES[vibe_label]):
                        st.rerun()
                if supervote.button("Supervote +3", key=f"super-{track['id']}", help="Add three votes", width="stretch"):
                    if attempt_operation({"kind": "VOTE", "id": track["id"], "delta": 1, "voter": voter_id, "supervote": True}, VIBES[vibe_label]):
                        st.rerun()
                if down.button("Downvote", key=f"down-{track['id']}", help="Remove one vote", width="stretch"):
                    if attempt_operation({"kind": "VOTE", "id": track["id"], "delta": -1, "voter": voter_id, "supervote": False}, VIBES[vibe_label]):
                        st.rerun()
                if remove.button("Remove", key=f"remove-{track['id']}", help="Remove track", width="stretch"):
                    add_operation("REMOVE", id=track["id"])
                    st.rerun()
                st.progress(min(track["score"] / high_score, 1.0), text=f"Queue score {track['score']:.1f}")

    if played:
        with st.expander(f"Played history ({len(played)})"):
            st.dataframe(pd.DataFrame(played)[["title", "artist", "by", "votes", "score"]].rename(columns=str.title), hide_index=True, width="stretch")

    for error in dict.fromkeys(errors):
        st.warning(feedback_for(error))


live_room()
