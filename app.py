"""JukeQ - Streamlit front-end for the C priority-queue executable.

Run with:  streamlit run app.py

The C program (`smart_party_queue`) is stateless, so this app keeps an
operation log in `st.session_state` and replays it through the executable on
every rerun. All ranking logic lives in C; Python only builds the input and
parses the output.
"""
import json
import subprocess
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
EXE = ROOT / "smart_party_queue"

VIBES = {
    "🌅 Warm-Up": 0,
    "🔥 Peak Hype": 1,
    "🌙 Wind-Down": 2,
}

DEMO_TRACKS = [
    ("Blinding Lights", "The Weeknd", "Ana", 4, 0.80),
    ("Weightless", "Marconi Union", "Ben", 2, 0.05),
    ("Levitating", "Dua Lipa", "Cleo", 6, 0.82),
    ("Fast Car", "Tracy Chapman", "Dev", 3, 0.35),
    ("Titanium", "David Guetta", "Eli", 1, 0.90),
]

st.set_page_config(page_title="JukeQ", page_icon="🎧", layout="wide")


# ---------------------------------------------------------------- C bridge --
def ensure_built() -> str | None:
    """Compile the executable with `make` if missing. Returns an error or None."""
    if EXE.exists():
        return None
    try:
        res = subprocess.run(["make", "smart_party_queue"], cwd=ROOT,
                             capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"Could not run make: {e}"
    if res.returncode != 0 or not EXE.exists():
        return res.stderr or res.stdout or "Build failed."
    return None


def clean(text: str) -> str:
    """Strip characters that would break the tab-separated protocol."""
    return " ".join(text.replace("\t", " ").split())


def build_script(ops: list[dict], vibe: int, time_weight: float, now: int) -> str:
    lines = [f"INIT\t16\t{time_weight}", f"VIBE\t{vibe}"]
    for op in ops:
        lines.append(f"AT\t{op['ts']}")
        k = op["kind"]
        if k == "ADD":
            lines.append("\t".join(["ADD", str(op["id"]), clean(op["title"]),
                                    clean(op["artist"]), clean(op["by"]),
                                    str(op["votes"]), str(op["energy"])]))
        elif k == "VOTE":
            lines.append(f"VOTE\t{op['id']}\t{op['delta']}")
        elif k == "REMOVE":
            lines.append(f"REMOVE\t{op['id']}")
        elif k == "POP":
            lines.append("POP")
    lines += [f"AT\t{now}", "DUMP"]
    return "\n".join(lines) + "\n"


def run_c(script: str) -> tuple[list[dict], list[dict], list[str], str]:
    """Run the executable. Returns (queue, played, errors, raw_output)."""
    res = subprocess.run([str(EXE)], input=script, capture_output=True,
                         text=True, timeout=10)
    queue, played, errors = [], [], []
    for line in res.stdout.splitlines():
        p = line.split("\t")
        if p[0] == "QUEUE" and len(p) >= 10:
            queue.append(dict(rank=int(p[1]), id=int(p[2]), title=p[3], artist=p[4],
                              by=p[5], votes=int(p[6]), energy=float(p[7]),
                              score=float(p[8]), reason=p[9]))
        elif p[0] == "PLAYED" and len(p) >= 9:
            played.append(dict(id=int(p[1]), title=p[2], artist=p[3], by=p[4],
                               votes=int(p[5]), energy=float(p[6]), score=float(p[7])))
        elif p[0] == "ERR":
            errors.append(p[1] if len(p) > 1 else "unknown error")
    if res.returncode != 0:
        errors.append(f"Executable exited with code {res.returncode}. {res.stderr.strip()}")
    return queue, played, errors, res.stdout


# ------------------------------------------------------------ audio preview --
@st.cache_data(ttl=3600, show_spinner=False)
def find_preview(title: str, artist: str) -> dict | None:
    """Look up a 30-second preview via the free iTunes Search API (no key)."""
    q = urllib.parse.urlencode({"term": f"{title} {artist}", "media": "music",
                                "entity": "song", "limit": 1})
    try:
        with urllib.request.urlopen(f"https://itunes.apple.com/search?{q}", timeout=6) as r:
            results = json.load(r).get("results", [])
    except Exception:
        return None
    if not results or not results[0].get("previewUrl"):
        return None
    hit = results[0]
    return {"preview": hit["previewUrl"],
            "art": hit.get("artworkUrl100", "").replace("100x100", "300x300"),
            "match": f"{hit.get('trackName', '')} - {hit.get('artistName', '')}"}


# ------------------------------------------------------------------- state --
ss = st.session_state
ss.setdefault("ops", [])
ss.setdefault("next_id", 1)
ss.setdefault("offset", 0)   # simulated seconds skipped ahead
ss.setdefault("now_playing", None)


def now_ts() -> int:
    return int(time.time()) + ss.offset


def add_track(title, artist, by, votes, energy):
    ss.ops.append(dict(kind="ADD", ts=now_ts(), id=ss.next_id, title=title,
                       artist=artist, by=by or "guest", votes=votes, energy=energy))
    ss.next_id += 1


def push(kind, **kw):
    ss.ops.append(dict(kind=kind, ts=now_ts(), **kw))


# ----------------------------------------------------------------- sidebar --
with st.sidebar:
    st.title("🎧 JukeQ")
    st.caption("Smart party queue · powered by C")

    vibe_label = st.radio("Party vibe", list(VIBES), help="Re-ranks the queue by track energy.")
    time_weight = st.slider("Wait bonus (points / sec)", 0.0, 0.5, 0.01, 0.005,
                            help="How fast waiting tracks climb the queue.")

    st.divider()
    c1, c2 = st.columns(2)
    if c1.button("⏩ +5 min", width="stretch",
                 help="Simulate time passing to see wait-time aging."):
        ss.offset += 300
    if c2.button("↺ Reset", width="stretch"):
        ss.ops, ss.next_id, ss.offset, ss.now_playing = [], 1, 0, None
        st.rerun()
    if ss.offset:
        st.caption(f"Clock skipped ahead {ss.offset // 60} min")

    if st.button("✨ Load demo tracks", width="stretch"):
        for t in DEMO_TRACKS:
            add_track(*t)
        st.rerun()

# -------------------------------------------------------------------- main --
build_err = ensure_built()
if build_err:
    st.error("Couldn't build the C executable. Is `gcc` / `make` installed?")
    st.code(build_err)
    st.stop()

# Add-track form
with st.form("add", clear_on_submit=True):
    st.subheader("Add a track")
    a, b, c = st.columns([2, 2, 1.2])
    title = a.text_input("Title", placeholder="Song title")
    artist = b.text_input("Artist", placeholder="Artist")
    by = c.text_input("Requested by", placeholder="Your name")
    d, e = st.columns([1, 1])
    votes = d.number_input("Starting votes", 0, 100, 1)
    energy = e.slider("Energy (chill → hype)", 0.0, 1.0, 0.5, 0.05)
    if st.form_submit_button("➕ Add to queue", type="primary"):
        if not title.strip() or not artist.strip():
            st.warning("Title and artist are required.")
        else:
            add_track(title, artist, by, int(votes), float(energy))
            st.rerun()

# Replay the log through the C executable
script = build_script(ss.ops, VIBES[vibe_label], time_weight, now_ts())
try:
    queue, played, errors, raw = run_c(script)
except (OSError, subprocess.TimeoutExpired) as e:
    st.error(f"Failed to run the C executable: {e}")
    st.stop()

# Metrics
m1, m2, m3 = st.columns(3)
m1.metric("In queue", len(queue))
m2.metric("Played", len(played))
m3.metric("Top score", f"{queue[0]['score']:.1f}" if queue else "–")

st.divider()

np_ = ss.now_playing
if np_:
    with st.container(border=True):
        art, info = st.columns([1, 4], vertical_alignment="center")
        if np_.get("art"):
            art.image(np_["art"], width="stretch")
        info.caption("NOW PLAYING")
        info.markdown(f"### {np_['title']}  \n{np_['artist']} · requested by {np_['by']}")
        if np_.get("preview"):
            info.audio(np_["preview"], autoplay=True)
            info.caption(f"30s preview · matched “{np_['match']}” via iTunes")
        else:
            info.warning("No audio preview found (or no internet access).")

if not queue:
    st.info("The queue is empty. Add a track above, or load the demo tracks from the sidebar.")
else:
    top = queue[0]
    with st.container(border=True):
        left, right = st.columns([4, 1], vertical_alignment="center")
        left.caption("UP NEXT")
        left.markdown(f"### {top['title']}  \n{top['artist']} · requested by {top['by']}")
        left.caption(f"💡 {top['reason']}")
        if right.button("▶ Play next", type="primary", width="stretch"):
            ss.now_playing = {**top, **(find_preview(top["title"], top["artist"]) or {})}
            push("POP")
            st.rerun()

    st.subheader("Queue")
    for t in queue:
        with st.container(border=True):
            r = st.columns([0.5, 3.5, 1, 1.2, 0.6, 0.6, 0.6], vertical_alignment="center")
            r[0].markdown(f"**#{t['rank']}**")
            r[1].markdown(f"**{t['title']}**  \n{t['artist']} · _{t['by']}_")
            r[2].metric("Votes", t["votes"], label_visibility="visible")
            r[3].progress(t["score"] / max(q["score"] for q in queue),
                          text=f"Score {t['score']:.1f}")
            if r[4].button("▲", key=f"up{t['id']}", help="Upvote"):
                push("VOTE", id=t["id"], delta=1); st.rerun()
            if r[5].button("▼", key=f"dn{t['id']}", help="Downvote"):
                push("VOTE", id=t["id"], delta=-1); st.rerun()
            if r[6].button("✕", key=f"rm{t['id']}", help="Remove"):
                push("REMOVE", id=t["id"]); st.rerun()
            st.caption(t["reason"])

if played:
    with st.expander(f"Played history ({len(played)})"):
        st.dataframe(
            pd.DataFrame(played)[["title", "artist", "by", "votes", "score"]]
            .rename(columns=str.title),
            hide_index=True, width="stretch")

for err in errors:
    st.warning(err)

with st.expander("Raw executable I/O"):
    st.caption("Sent to `smart_party_queue` on stdin:")
    st.code(script, language="text")
    st.caption("Received on stdout:")
    st.code(raw or "(empty)", language="text")
