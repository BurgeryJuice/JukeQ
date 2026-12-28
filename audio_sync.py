import streamlit as st


_audio_player = st.components.v2.component(
    name="jukeq_shared_audio",
    html="""
    <div class="sync-player">
        <button id="audio-toggle" type="button">Enable audio on this device</button>
        <span id="audio-status" role="status">Waiting for the room</span>
        <progress id="audio-progress" max="1" value="0"></progress>
    </div>
    """,
    css="""
    .sync-player {
        display: grid;
        grid-template-columns: auto 1fr;
        align-items: center;
        gap: 0.5rem 0.8rem;
        color: var(--st-text-color);
        font-family: var(--st-font);
    }

    #audio-toggle {
        border: 1px solid var(--st-border-color);
        border-radius: 0.5rem;
        padding: 0.45rem 0.75rem;
        color: var(--st-text-color);
        background: var(--st-secondary-background-color);
        cursor: pointer;
    }

    #audio-status {
        color: var(--st-secondary-text-color);
        font-size: 0.85rem;
    }

    #audio-progress {
        grid-column: 1 / -1;
        width: 100%;
        height: 0.3rem;
        accent-color: var(--st-primary-color);
    }
    """,
    js="""
    export default function ({ parentElement, data }) {
      const stateKey = "__jukeqSharedAudio";
      let state = window[stateKey];
      if (!state) {
        const audio = new Audio();
        audio.preload = "auto";
        state = {
          audio,
          enabled: false,
          identity: null,
          source: null,
          latest: null,
          root: null,
          receivedAt: 0,
          playRequested: false,
          lastCorrectionAt: 0,
          timer: null,
          sync: null,
        };
        window[stateKey] = state;
        audio.addEventListener("playing", () => {
          state.playRequested = false;
        });
        audio.addEventListener("error", () => {
          state.playRequested = false;
        });
      }

      state.root = parentElement;
      state.latest = data || {};
      state.receivedAt = performance.now();

      function updateStatus(message) {
        const root = state.root;
        if (!root) return;
        const button = root.querySelector("#audio-toggle");
        const status = root.querySelector("#audio-status");
        if (button) {
          button.textContent = state.enabled
            ? "Mute on this device"
            : "Enable audio on this device";
        }
        if (status) status.textContent = message;
      }

      function sync() {
        const current = state.latest || {};
        const playback = current.playback;
        const audio = state.audio;
        const source = playback && playback.preview ? playback.preview : null;
        const identity = playback
          ? `${playback.id}:${playback.started_at}`
          : null;

        if (identity !== state.identity || source !== state.source) {
          audio.pause();
          audio.playbackRate = 1;
          state.playRequested = false;
          state.lastCorrectionAt = 0;
          state.identity = identity;
          state.source = source;
          if (source) {
            audio.src = source;
            audio.load();
          } else {
            audio.removeAttribute("src");
            audio.load();
          }
        }

        if (!playback) {
          updateStatus("Waiting for someone to play a track");
          return;
        }
        if (!source) {
          updateStatus("No playable preview is available for this track");
          return;
        }
        if (!state.enabled) {
          updateStatus("Enable audio here to join the shared playback");
          return;
        }

        const elapsed =
          Number(current.server_time) +
          (performance.now() - state.receivedAt) / 1000 -
          Number(playback.started_at);
        const progress = state.root.querySelector("#audio-progress");

        if (elapsed < 0) {
          audio.muted = true;
          if (audio.paused && !state.playRequested) requestPlay();
          updateStatus(`Starting in ${Math.ceil(-elapsed)}s`);
          return;
        }

        audio.muted = false;
        const target = Math.max(0, elapsed);
        if (Number.isFinite(audio.duration) && target >= audio.duration) {
          audio.pause();
          if (progress) {
            progress.max = audio.duration || 1;
            progress.value = audio.duration || 0;
          }
          updateStatus("This preview has ended");
          return;
        }

        if (audio.readyState >= HTMLMediaElement.HAVE_METADATA) {
          const drift = target - audio.currentTime;
          const now = performance.now();
          if (Math.abs(drift) > 1.25) {
            audio.currentTime = target;
            audio.playbackRate = 1;
            state.lastCorrectionAt = now;
          } else if (now - state.lastCorrectionAt >= 1000) {
            audio.playbackRate = Math.abs(drift) > 0.2
              ? Math.max(0.99, Math.min(1.01, 1 + drift * 0.01))
              : 1;
            state.lastCorrectionAt = now;
          }
        }
        if (progress) {
          progress.max = Number.isFinite(audio.duration) && audio.duration > 0
            ? audio.duration
            : Math.max(target, 1);
          progress.value = target;
        }

        updateStatus(
          audio.readyState < HTMLMediaElement.HAVE_FUTURE_DATA
            ? "Buffering at the live position"
            : `Synchronized · ${Math.floor(target / 60)}:${String(Math.floor(target % 60)).padStart(2, "0")}`,
        );
        if (audio.paused && !state.playRequested) requestPlay();
      }

      function requestPlay() {
        state.playRequested = true;
        const result = state.audio.play();
        if (result && typeof result.catch === "function") {
          result.catch(() => {
            state.playRequested = false;
            state.enabled = false;
            state.audio.pause();
            updateStatus("Audio was blocked; enable it on this device to join");
          });
        }
      }

      state.sync = sync;
      const button = parentElement.querySelector("#audio-toggle");
      if (button) {
        button.onclick = () => {
          state.enabled = !state.enabled;
          if (!state.enabled) {
            state.audio.pause();
            state.playRequested = false;
          }
          sync();
        };
      }

      if (!state.timer) {
        state.timer = window.setInterval(() => {
          if (state.sync) state.sync();
        }, 100);
      }
      sync();
    }
    """,
)


def render_shared_audio(playback, server_time):
    track = None
    if playback:
        track = {
            "id": playback.get("id"),
            "title": playback.get("title", ""),
            "preview": playback.get("preview", ""),
            "started_at": playback.get("started_at"),
        }
    _audio_player(
        data={"playback": track, "server_time": server_time},
        key="jukeq-shared-audio-player",
        height=76,
    )
