# JukeQ LAN Party Queue

JukeQ runs on one host PC. Phones and other devices on the same LAN can request and vote on tracks; only an authenticated admin session gets the audio player and can start or stop playback. The existing C priority-queue and rules engine remains the queue's DSA core.

This is local hosting, not a public cloud deployment. Do not configure router port forwarding or use a public tunnel.

## Requirements

- Python 3.10 or newer
- GCC and GNU Make (needed to build the C queue engine and run its tests)
- Internet access from the host for iTunes catalog searches and preview URLs

The app uses iTunes preview clips, not full-length music. A manually entered track without a preview can still appear in the queue but cannot play audio.

## Install on Windows

Open PowerShell in this folder:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Install GCC and GNU Make if they are not already available. The app tries to build `smart_party_queue.exe` automatically on its first launch. If that fails, open a MinGW/MSYS2 terminal in this folder and run:

```bash
make all
```

## Start the LAN host

In PowerShell, set a room code for invited guests and a separate admin password for this terminal session, then start Streamlit:

```powershell
$env:JUKEQ_ROOM_CODE = Read-Host "Choose a room code to share with guests"
$env:JUKEQ_ADMIN_PASSWORD = Read-Host "Choose an admin password"
python -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501
```

Keep this terminal and the host PC running. On the host PC, open `http://localhost:8501`, enter the room code, choose **Admin login**, and enter the admin password. Share only the room code with guests; keep the admin password on the host.

To let classmates join, find the host PC's Wi-Fi/Ethernet IPv4 address with `ipconfig`. They open:

```text
http://<host-PC-IPv4-address>:8501
```

Allow Python/port 8501 through Windows Firewall on the **Private** network profile if prompted. Everyone must be on a network that permits device-to-device connections; some college Wi-Fi networks isolate clients. If phones cannot connect, ask the network administrator whether client isolation is enabled.

Guests enter the shared room code to request and vote. The authenticated admin controls the shared mood, starts the next track, removes tracks, loads the sample set, stops playback, and resets the room. Guests do not receive an audio player. To keep sound on the host PC, enter the admin password only in the host PC's browser; admin access is password-protected but not hardware-bound.

The app does not require cloud hosting, but track search and preview lookup contact Apple's iTunes Search API. The room code is a shared access code, not individual accounts. Use a trusted private network and do not expose port 8501 to the public internet.

## Room analytics

Expand **Room analytics** below the queue to see:

- **Room activity:** requests, vote actions, tracks started, and removals per five-minute interval over the last 24 hours.
- **Wait before playback:** a histogram of request-to-start time and the median wait. New play events record the track ID; older events are matched to the played-track output in operation order.
- **Participation:** the ten most active display names, split into requests and vote actions.

These charts are based on room operations, not confirmed listening completion. Resetting the room clears the history used by the charts.

## Test the C DSA code

The automated tests currently cover the C priority queue and rules engine. Run them yourself from a MinGW/MSYS2 terminal in this folder:

```bash
make test
```

## Manually test the LAN features

1. Start the host using the commands above and unlock admin controls in the host browser.
2. From a phone on the same Wi-Fi, open the host IPv4 URL and enter the room code. Confirm the guest page has request/vote controls but no audio player, Play, Remove, Reset, or mood selector.
3. Submit a track request from the phone. Confirm it appears in the host queue within about five seconds.
4. Vote from the phone and confirm the queue score/order updates on both devices.
5. Change the shared mood in the host admin session. Confirm the queue ordering and displayed mood update on the phone.
6. On the host PC, select **Play on host** and enable audio in the host player. Confirm sound comes from the host PC, not the phone.
7. Try an incorrect room code and admin password; confirm room access and admin controls remain locked. Unlock correctly, stop playback, then test the reset confirmation.
8. If a preview is unavailable, confirm the track remains queued and the host player reports that it cannot play a preview.
9. Expand **Room analytics** and confirm requests/votes appear in activity and participation; start a track and confirm the wait-time chart gains a sample.
