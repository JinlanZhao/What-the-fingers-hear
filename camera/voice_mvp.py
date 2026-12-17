#!/usr/bin/env python3
"""
voice_mvp.py — Voice MVP for multistem playback.

Push-to-talk recording via keyboard SPACE or Teensy RECORD button.
Physical buttons connect via --serial; keyboard is always active as fallback.

Usage
-----
    python3 camera/voice_mvp.py [--anchor N] [--model tiny|base|small]
                                 [--device INDEX] [--serial PORT] [--baud RATE]

Keys (keyboard, always active)
----
    SPACE (hold)     record (push-to-talk)
    1 – 9            set anchor_measure manually
    Q / Esc          quit

Buttons (Teensy, when --serial is given)
-----------------------------------------
    RECORD (hold)    push-to-talk: RECORD_START on press, RECORD_END on release
    PLAY             /play_all anchor–16  (Full Mix via sfplay~ 2)
    STOP             /stop + cancel any active recording or pending request

OSC output  (127.0.0.1:7400)
----------
    /play_stems <start> <num_bars> <track1> [track2 ...]
    /play_all   <start> <num_bars>
    /stop
"""

import argparse
import re
import subprocess
import sys
import threading
from pathlib import Path

import numpy as np
import sounddevice as sd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(Path(__file__).parent))

from osc_cmd import (
    OSC_HOST, OSC_PORT,
    ValidationError,
    send_play_stems, send_play_all, send_stop,
)
from llm_parser import parse_command as _llm_parse
from voice_parser import (inspect_playback_parts, numbered_part_choices,
                          numbered_part_reply, split_numbered_part_request)
from voice_queries import playback_feedback, query_response, rest_feedback
from pythonosc.udp_client import SimpleUDPClient

SAMPLE_RATE = 16_000          # Hz — Whisper's expected input rate
MIN_DURATION = 0.4            # seconds — shorter recordings are discarded

# Whisper initial_prompt — biases the model toward performance vocabulary,
# which reduces transcription errors like "Trump at 1" for "trumpet one".
_WHISPER_PROMPT = (
    "Commands: play violin one, play violin two, play trumpet one, "
    "play trumpet two, play flute one, play flute two, play clarinet one, "
    "play oboe one, play horn one, play french horn two, play cello, "
    "play viola, play trombone one, play tuba, play bassoon one, "
    "play glockenspiel, play bass drum, play snare, play double bass, "
    "play full mix, play measures five through eight, then play it, "
    "play the last command again, stop. "
    "Questions: which measure am I pointing to, what instruments are available, "
    "is timpani playing in this measure, does snare drum play here."
)

_SERIAL_BAUD_DEFAULT = 115200


# ── TTS ───────────────────────────────────────────────────────────────────────

def _speak(text: str) -> None:
    """Speak text via macOS say (blocking)."""
    subprocess.run(["say", text])


# ── audio recording ───────────────────────────────────────────────────────────

def _record_until(stop_event: threading.Event,
                  device: int | None = None) -> np.ndarray:
    """Record mono float32 audio until stop_event is set."""
    chunks: list[np.ndarray] = []

    def _cb(indata, frames, time_info, status):
        chunks.append(indata.copy())

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1,
                        dtype="float32", device=device, callback=_cb):
        stop_event.wait()

    if not chunks:
        return np.array([], dtype=np.float32)
    return np.concatenate(chunks, axis=0).flatten()


# ── ASR ───────────────────────────────────────────────────────────────────────

def _transcribe(audio: np.ndarray, model) -> str:
    """Run Whisper on a mono float32 array. Returns empty string if too short."""
    if len(audio) < SAMPLE_RATE * MIN_DURATION:
        return ""
    result = model.transcribe(audio, language="en", fp16=False,
                              initial_prompt=_WHISPER_PROMPT)
    return result["text"].strip().rstrip(" .,")  # strip trailing punctuation artifacts


# ── OSC dispatch ──────────────────────────────────────────────────────────────

def _dispatch(cmd: dict, client: SimpleUDPClient) -> bool:
    try:
        if cmd["cmd"] == "stop":
            send_stop(client)
        elif cmd["cmd"] == "play_stems":
            send_play_stems(cmd["start"], cmd["end"], cmd["tracks"], client)
        elif cmd["cmd"] == "play_all":
            send_play_all(cmd["start"], cmd["end"], client)
        else:
            return False
    except (ValidationError, OSError) as e:
        print(f"  OSC command failed: {e}")
        return False
    return True


_REFERENCED_PLAYBACK = re.compile(
    r"(?P<lead>.*?)\b(?:play|hear|listen to) (?:it|that(?: one| part)?|this part|the same part)"
    r"(?: for me)?(?: now)?(?: please)?"
)
_CLEAR_PLAYBACK_LEAD = re.compile(
    r"(?:(?:then|and then|okay|alright|all right|yes|sure)[ ,]+)?"
    r"(?:(?:please|(?:can|could|would|will) (?:you|i)(?: please)?|"
    r"i want to|i['’]d like to|let me) )?"
)
_PLAYBACK_CONSENT = re.compile(
    r"(?:yes|yeah|yep|sure|okay|ok)(?:[ ,]+(?:please|go ahead|do it|play it))*"
    r"|go ahead|sounds good|that['’]s right"
)
_RELATIVE_RANGE = re.compile(
    r"(?:(?:please )?play (?:(?:the )?full mix )?)?"
    r"from (?:the )?(previous|current|next) (?:measure|bar) "
    r"(?:to|through) (?:the )?(previous|current|next) (?:measure|bar)"
)
_RELATIVE_OFFSET = {"previous": -1, "current": 0, "next": 1}


def _interpret_request(text, anchor, last_start, pending, query_anchor, last_playback,
                       queried_part):
    """Resolve local confirmations and replay before asking the playback parser."""
    reply = " ".join(text.lower().strip(" .,!?").split())
    reply = re.sub(r"^(?:oh|uh|um)[ ,]+", "", reply)
    if re.search(r"\b(?:not|never|don['’]t|didn['’]t|doesn['’]t)\s+(?:\w+\s+){0,2}play\b", reply):
        return None, "No playback started. Please say what you'd like to play.", pending

    if re.fullmatch(r"(?:go back to|repeat|replay|play) (?:my |the )?last (?:command|playback)(?: again)?", reply):
        if last_playback is None:
            return None, "There's no previous playback to repeat yet.", None
        return last_playback, None, None

    yes = _PLAYBACK_CONSENT.fullmatch(reply)
    if yes and pending and "playback_to_confirm" in pending:
        return pending["playback_to_confirm"], None, None

    reference = _REFERENCED_PLAYBACK.fullmatch(reply)
    if reference and re.search(r"\b(?:no|not|never|\w+n['’]t)\b", reference["lead"]):
        return None, "No playback started. Please say what you'd like to play.", pending

    # A short unclear lead-in can suggest a confirmation, but cannot start playback.
    clear_reference = reference and _CLEAR_PLAYBACK_LEAD.fullmatch(reference["lead"])
    if reference and (clear_reference or len(reference["lead"].split()) <= 3):
        if queried_part is None:
            return None, "Please name the instrument you'd like to play.", pending
        track_id, measure = queried_part
        command = {"cmd": "play_stems", "start": measure, "end": 16, "tracks": [track_id]}
        if not clear_reference:
            question = playback_feedback(command, confirm=True)
            return None, question, {"anchor": measure, "question": question,
                                    "playback_to_confirm": command}
        return command, None, None

    if re.fullmatch(r"(?:please )?play (?:(?:the )?(?:full mix|four mix|full score)|everything)", reply):
        start = query_anchor if query_anchor is not None else 1
        return {"cmd": "play_all", "start": start, "end": 16}, None, None

    # Recover a short, unclear Full Mix request without guessing that playback was intended.
    if re.fullmatch(r"(?:\w+ ){0,2}plays? (?:\w+ ){0,2}(?:full|four) mix", reply):
        start = query_anchor if query_anchor is not None else 1
        command = {"cmd": "play_all", "start": start, "end": 16}
        question = playback_feedback(command, confirm=True)
        return None, question, {"anchor": start, "question": question, "playback_to_confirm": command}

    new_command = bool(re.match(
        r"(?:(?:please|can you|could you|just) )?(?:play|solo|only|stop)\b"
        r"|(?:i want to|i['’]d like to|let me) (?:hear|listen to)\b", reply,
    ))
    if pending and ("remaining_request" in pending or "playback_to_confirm" in pending):
        if "remaining_request" in pending and (yes or reply in {"play the rest", "play the remaining parts"}):
            text = pending["remaining_request"]
            new_command = True
        elif reply in {"no", "no thanks", "no thank you", "cancel"}:
            return None, "Playback request cancelled.", None
        elif new_command:
            anchor = query_anchor
        else:
            return None, pending["question"], pending
        pending = None

    if pending and "numbered_part_request" in pending:
        before, part, after = pending["numbered_part_request"]
        choice = numbered_part_reply(text, part)
        if choice:
            text = before + choice + after
            new_command = True
        elif new_command:
            anchor = query_anchor
        else:
            return None, pending["question"], pending
        pending = None

    if not new_command:
        # A free-form sentence mentioning an instrument isn't permission to play it.
        if pending:
            missing, remaining, _, location = inspect_playback_parts("play " + reply)
            short_choice = re.fullmatch(r"(?:both|all|one|two|three|four|[1-4])", reply)
            if not short_choice and (missing or remaining is None or location):
                return None, "Please repeat your instrument choice.", pending
        else:
            return None, "I didn't catch a playback command. Please try again.", None

    missing, remaining, exact_tracks, location = inspect_playback_parts(text)
    if missing:
        message = "I couldn't find " + ", ".join(missing) + " in the score."
        if remaining is None:
            return None, message, None
        question = message + " Play the remaining parts?"
        return None, question, {"anchor": anchor, "question": question,
                                "remaining_request": remaining}

    request = split_numbered_part_request(text) if new_command else None
    if request:
        part = request[1]
        choices = numbered_part_choices(part)
        question = (f"{part.capitalize()} one, two, or both?" if len(choices) == 2
                    else f"Which {part} part, one through {choices[-1]}? You can also say all.")
        return None, question, {"anchor": anchor, "question": question,
                                "numbered_part_request": request}

    relative_range = _RELATIVE_RANGE.fullmatch(location if exact_tracks else reply)
    if relative_range and new_command:
        if anchor is None:
            return None, "Please select a measure first.", None
        start, end = (anchor + _RELATIVE_OFFSET[word] for word in relative_range.groups())
        if not 1 <= start <= end <= 16:
            return None, "That measure range is outside the score or runs backwards.", None
        if exact_tracks:
            return {"cmd": "play_stems", "start": start, "end": end, "tracks": exact_tracks}, None, None
        return {"cmd": "play_all", "start": start, "end": end}, None, None

    if exact_tracks and (not location or re.fullmatch(
        r"from (?:here|(?:the )?(?:current|curve|this) (?:measure|bar))(?: to the end)?", location,
    )):
        if anchor is None:
            return None, "Please select a measure first.", None
        return {"cmd": "play_stems", "start": anchor, "end": 16, "tracks": exact_tracks}, None, None

    cmd, feedback = _llm_parse(text, anchor, last_start=last_start,
                               pending_question=pending["question"] if pending else None)
    if exact_tracks and cmd and cmd["cmd"] in ("play_stems", "play_all"):
        # The model still resolves location, but explicitly named parts come from the score catalog.
        cmd = {**cmd, "cmd": "play_stems", "tracks": exact_tracks}
    return cmd, feedback, None


# ── Recording + playback state machine ───────────────────────────────────────

class Controller:
    """
    Thread-safe state machine for recording, ASR, and playback.

    States
    ------
    IDLE       → can start recording or play Full Mix
    RECORDING  → microphone is open; recording ends on on_record_end()
    PROCESSING → ASR + parse running in background thread

    on_stop() is always accepted regardless of current state.

    Request IDs
    -----------
    Each recording session gets a unique _request_id.  on_stop() increments
    it, so the background thread can detect cancellation by comparing its
    captured rid against self._request_id at each checkpoint.
    """

    IDLE = "idle"
    RECORDING = "recording"
    PROCESSING = "processing"

    def __init__(self, anchor: int | None, model,
                 client: SimpleUDPClient, device: int | None = None):
        self._lock = threading.Lock()
        self._anchor = anchor
        self._model = model
        self._client = client
        self._device = device
        self._state = self.IDLE
        self._stop_evt: threading.Event | None = None
        self._request_id = 0
        self._last_start: int | None = None   # start of last successfully dispatched command
        self._last_playback: dict | None = None
        self._queried_part: tuple[str, int] | None = None
        self._pending: dict | None = None     # Original anchor, question and any saved request.

    # ── anchor ───────────────────────────────────────────────────────────

    @property
    def anchor(self) -> int | None:
        with self._lock:
            return self._anchor

    def set_anchor(self, n: int) -> None:
        with self._lock:
            self._anchor = n
        print(f"\n  anchor_measure → {n}")

    def _get_anchor(self) -> int | None:
        """
        Return the current measure to anchor on.

        Priority:
          1. Live value from camera (shared_state.read_measure) — updated by
             finger_measure_test.py whenever the fingertip moves to a new measure
             or leaves the frame (→ None).
          2. Manual fallback: self._anchor set via --anchor or digit keys.

        Returns None if neither source has a value — caller should warn the user.
        """
        try:
            from shared_state import read_measure
            live = read_measure()
            if live is not None:
                return live
        except Exception:
            pass
        return self._anchor

    def print_status(self) -> None:
        a = self.anchor
        print(f"\n  anchor_measure = {a if a is not None else '(none)'}"
              f"  |  SPACE=record  1–9=anchor  Q=quit")

    # ── event handlers ───────────────────────────────────────────────────

    def on_record_start(self) -> None:
        """RECORD pressed (or SPACE held) — start push-to-talk recording."""
        with self._lock:
            if self._state == self.RECORDING:
                # Key-repeat or duplicate hardware event — ignore silently.
                return
            if self._state == self.PROCESSING:
                print("  (busy — processing, ignoring RECORD_START)")
                return
            # IDLE → RECORDING
            self._request_id += 1
            rid = self._request_id
            evt = threading.Event()
            self._stop_evt = evt
            self._state = self.RECORDING
            pending = self._pending   # capture under lock

        # If awaiting clarification, preserve original anchor; otherwise read live.
        if pending is not None:
            anchor = pending["anchor"]
        else:
            anchor = self._get_anchor()
        last_start = self._last_start
        # Queries use the current selection even during a pending clarification.
        query_anchor = self._get_anchor() if pending is not None else anchor

        # Stop any active playback before opening the microphone.
        try:
            send_stop(self._client)
        except ValidationError:
            pass

        label = "(clarification) " if pending is not None else ""
        print(f"\n  [REC ▶]  {label}anchor frozen = {anchor}")
        threading.Thread(
            target=self._run_recording,
            args=(evt, anchor, rid, last_start, query_anchor),
            daemon=True,
            name=f"recording-{rid}",
        ).start()

    def on_record_end(self) -> None:
        """RECORD released (or SPACE released) — end recording, hand off to ASR."""
        with self._lock:
            if self._state != self.RECORDING:
                # Spurious release after Stop already cancelled the session.
                return
            evt = self._stop_evt
            self._stop_evt = None
            self._state = self.PROCESSING

        if evt:
            evt.set()
        print("  [REC ■]  processing …")

    def on_stop(self) -> None:
        """STOP pressed — send /stop, cancel recording or pending ASR request."""
        with self._lock:
            old_state = self._state
            self._request_id += 1          # invalidate any in-flight request
            if self._stop_evt:
                self._stop_evt.set()
                self._stop_evt = None
            self._state = self.IDLE
            self._pending = None           # cancel any pending clarification
            self._queried_part = None

        try:
            send_stop(self._client)
        except ValidationError:
            pass

        if old_state == self.RECORDING:
            print("\n  [STOP]  recording cancelled — /stop sent")
        elif old_state == self.PROCESSING:
            print("\n  [STOP]  pending command invalidated — /stop sent")
        else:
            print("\n  [STOP]  /stop sent")

    def on_play(self) -> None:
        """PLAY pressed — play Full Mix from current measure to measure 16."""
        with self._lock:
            if self._state != self.IDLE:
                print(f"  (busy — {self._state}, ignoring PLAY)")
                return

        # Read anchor outside the lock (file I/O).
        anchor = self._get_anchor()

        if anchor is None:
            print("  (no measure — point at a measure or use --anchor N)")
            return

        command = {"cmd": "play_all", "start": anchor, "end": 16}
        with self._lock:
            if self._state == self.IDLE and _dispatch(command, self._client):
                self._last_playback = command
                self._queried_part = None

    # ── background recording + ASR thread ────────────────────────────────

    def _run_recording(self, stop_evt: threading.Event,
                       anchor: int | None, rid: int,
                       last_start: int | None = None,
                       query_anchor: int | None = None) -> None:
        """
        Record until stop_evt, then run ASR → parse → OSC dispatch.
        Checks request_id at every checkpoint; returns without dispatching
        if on_stop() has been called since this session started.
        """
        audio = _record_until(stop_evt, device=self._device)
        duration = len(audio) / SAMPLE_RATE

        with self._lock:
            if self._request_id != rid:
                print("  (recording cancelled — audio discarded)")
                return

        if duration < MIN_DURATION:
            print(f"  (recording too short: {duration:.2f}s — ignored)")
            with self._lock:
                if self._request_id == rid:
                    self._state = self.IDLE
            return

        rms = float(np.sqrt(np.mean(audio ** 2)))
        print(f"  Transcribing {duration:.1f}s  RMS={rms:.5f} …")
        text = _transcribe(audio, self._model)

        # Stop may have been pressed during ASR inference.
        with self._lock:
            if self._request_id != rid:
                print("  (request cancelled — transcript discarded)")
                return

        if not text:
            print("  (empty transcript)")
            with self._lock:
                if self._request_id == rid:
                    self._state = self.IDLE
            return

        # Get pending clarification context (thread-safe read).
        with self._lock:
            pending = self._pending
            last_playback = self._last_playback
            queried_part = self._queried_part

        print(f"  Transcript: {text!r}")
        answer, track_id = query_response(text, query_anchor)
        if answer is not None:
            with self._lock:
                if self._request_id != rid:
                    return
            print(f"  [Voice] {answer}")
            _speak(answer)
            with self._lock:
                if self._request_id == rid:
                    self._queried_part = ((track_id, query_anchor)
                                          if track_id is not None and query_anchor is not None else None)
                    self._state = self.IDLE
            return

        cmd, feedback, next_pending = _interpret_request(
            text, anchor, last_start, pending, query_anchor, last_playback, queried_part,
        )
        is_playback = cmd is not None and cmd["cmd"] in ("play_stems", "play_all")

        with self._lock:
            if self._request_id != rid:
                return

        if feedback and not is_playback:
            print(f"  [Voice] {feedback}")
            if cmd is None:
                # Clarification question or error — user needs to hear this.
                _speak(feedback)

        # Update pending clarification state.
        is_clarify = cmd is None and feedback is not None and "?" in feedback
        with self._lock:
            if self._request_id == rid:
                self._pending = (
                    next_pending or ({"anchor": anchor, "question": feedback} if is_clarify else None)
                )

        if cmd is None:
            with self._lock:
                if self._request_id == rid:
                    self._state = self.IDLE
            return

        notice = rest_feedback(cmd)
        if notice:
            with self._lock:
                if self._request_id != rid:
                    return
            print(f"  [Voice] {notice}")
            _speak(notice)

        # Final check before dispatch.
        with self._lock:
            if self._request_id != rid:
                print("  (request cancelled — not sending OSC)")
                return
            if _dispatch(cmd, self._client) and is_playback:
                self._last_start = cmd["start"]
                self._last_playback = cmd
                self._queried_part = None
                print(f"  [Voice] {playback_feedback(cmd)}")
            self._state = self.IDLE


# ── Serial listener ───────────────────────────────────────────────────────────

def _run_serial_listener(port: str, baud: int,
                         controller: Controller) -> None:
    """
    Daemon thread: read Teensy Serial events and dispatch to controller.

    Handles CRLF line endings and partial-line buffering across read() calls.
    On disconnect, calls on_stop() to cancel any active session.
    Exits the process if the port cannot be opened.
    """
    try:
        import serial as pyserial
    except ImportError:
        print("  Serial: pyserial not installed — run: pip install pyserial",
              file=sys.stderr)
        return

    try:
        ser = pyserial.Serial(port, baud, timeout=0.1)
    except Exception as e:
        print(f"  Serial: cannot open {port}: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"  Serial: {port} @ {baud} baud")
    buf = ""
    try:
        while True:
            try:
                raw = ser.read(64)
            except Exception as e:
                print(f"\n  Serial: read error — {e}", file=sys.stderr)
                break
            if not raw:
                continue
            buf += raw.decode("ascii", errors="replace")
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                line = line.strip()          # removes CR and trailing whitespace
                if not line:
                    continue
                print(f"  [BTN]  {line}")
                if line == "RECORD_START":
                    controller.on_record_start()
                elif line == "RECORD_END":
                    controller.on_record_end()
                elif line == "PLAY":
                    controller.on_play()
                elif line == "STOP":
                    controller.on_stop()
                else:
                    print(f"  [BTN]  unknown event: {line!r} — ignored")
    finally:
        ser.close()
        print("\n  Serial: port closed — cancelling any active session")
        controller.on_stop()


# ── main loop ─────────────────────────────────────────────────────────────────

def run(initial_anchor: int | None, model_name: str,
        device: int | None = None,
        serial_port: str | None = None,
        serial_baud: int = _SERIAL_BAUD_DEFAULT) -> None:
    from pynput import keyboard as kb

    print(f"Loading Whisper '{model_name}' model …")
    import whisper
    model = whisper.load_model(model_name, download_root=str(ROOT / "ml" / "models" / "whisper"))
    client = SimpleUDPClient(OSC_HOST, OSC_PORT)

    ctrl = Controller(initial_anchor, model, client, device=device)

    if serial_port:
        threading.Thread(
            target=_run_serial_listener,
            args=(serial_port, serial_baud, ctrl),
            daemon=True,
            name="serial-listener",
        ).start()

    ctrl.print_status()
    print(f"  OSC → {OSC_HOST}:{OSC_PORT}\n")

    def on_press(key):
        # SPACE: push-to-talk record
        if key == kb.Key.space:
            ctrl.on_record_start()
            return

        # Digit keys: update anchor
        if hasattr(key, "char") and key.char and key.char.isdigit():
            n = int(key.char)
            if 1 <= n <= 9:
                ctrl.set_anchor(n)

        # Q / Esc: quit
        if key == kb.Key.esc:
            return False
        if hasattr(key, "char") and key.char in ("q", "Q"):
            return False

    def on_release(key):
        if key == kb.Key.space:
            ctrl.on_record_end()

    with kb.Listener(on_press=on_press, on_release=on_release) as listener:
        listener.join()

    print("\nQuitting.")


# ── entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    p = argparse.ArgumentParser(
        description="Voice MVP — hold SPACE or RECORD button to record a playback command"
    )
    p.add_argument("--anchor", type=int, metavar="N", default=None,
                   help="Initial anchor measure (1–16)")
    p.add_argument("--model", default="base",
                   choices=["tiny", "base", "small"],
                   help="Whisper model size (default: base)")
    p.add_argument("--device", type=int, metavar="INDEX", default=None,
                   help="Input device index (see --list-devices)")
    p.add_argument("--list-devices", action="store_true",
                   help="Print available input devices and exit")
    p.add_argument("--serial", metavar="PORT", default=None,
                   help="Teensy Serial port (e.g. /dev/cu.usbmodem154611801)")
    p.add_argument("--baud", type=int, default=_SERIAL_BAUD_DEFAULT,
                   help=f"Serial baud rate (default: {_SERIAL_BAUD_DEFAULT})")
    args = p.parse_args()

    if args.list_devices:
        print("Available input devices:")
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0:
                default = " ← default" if i == sd.default.device[0] else ""
                print(f"  [{i}] {d['name']}{default}")
        sys.exit(0)

    if args.anchor is not None and not (1 <= args.anchor <= 16):
        print("Error: --anchor must be 1–16", file=sys.stderr)
        sys.exit(1)

    if args.device is not None:
        dev_name = sd.query_devices(args.device)["name"]
        print(f"Input device: [{args.device}] {dev_name}")
    else:
        input_devices = [
            (i, d) for i, d in enumerate(sd.query_devices())
            if d["max_input_channels"] > 0
        ]
        print("Input devices:")
        for i, d in input_devices:
            default = " ← default" if i == sd.default.device[0] else ""
            print(f"  [{i}] {d['name']}{default}")
        valid_indices = {i for i, _ in input_devices}
        while True:
            raw = input("Select device index: ").strip()
            try:
                idx = int(raw)
                if idx in valid_indices:
                    args.device = idx
                    break
            except ValueError:
                pass
            print(f"  Enter a number from the list above.")

    run(args.anchor, args.model,
        device=args.device,
        serial_port=args.serial,
        serial_baud=args.baud)


if __name__ == "__main__":
    main()
