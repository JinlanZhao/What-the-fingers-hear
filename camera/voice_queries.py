"""Read-only voice answers and rest feedback from the score's real metadata."""

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from voice_parser import _INSTRUMENTS, _to_int

ROOT = Path(__file__).parent.parent
TRACKS_PATH = ROOT / "data" / "tracks.json"
SCORE_PATH = ROOT / "Score-prep" / "Score_Bars16_4-4_144bpm.musicxml"
_ACTIVITY_QUESTION = re.compile(
    r"(?:(?:is|are|does|do|it['’]s) |(?=a |the ))(?:a |the )?(.+?) (?:playing|play|have notes) "
    r"(?:here|(?:in |at )?this(?: (?:measure|bar))?|"
    r"(?:in |at )?the (?:current|selected) (?:measure|bar)|is (?:measure|bar))"
)
_ADJACENT_MEASURE = re.compile(
    r"(?:what|which)(?:'s| is)? (?:the )?(?:(previous|next) (?:measure|bar)"
    r"|(?:measure|bar) (before|after) (?:this|the current|the selected) (?:measure|bar))"
)
_NO_MEASURE = "No measure is selected. Please point at a measure first."
_UNKNOWN_ACTIVITY = "I can't determine the instrument activity right now."


def _score_tracks() -> list[dict]:
    return [t for t in json.loads(TRACKS_PATH.read_text())["tracks"]
            if t["role"] == "score"]


def _name(track: dict) -> str:
    name = re.sub(r"\s*\([^)]*\)", "", track["musicxml_part_name"])
    return " ".join(name.split()).replace("Violoncello", "Cello")


def playback_feedback(command: dict, *, confirm: bool = False) -> str:
    """Describe the validated playback command rather than the original transcript."""
    selection = "the full mix"
    if command["cmd"] == "play_stems":
        try:
            names = {t["slug"].rsplit("_", 1)[-1]: _name(t) for t in _score_tracks()}
        except (OSError, ValueError, KeyError):
            names = {}
        selection = ", ".join(names.get(tid, tid) for tid in command["tracks"])
    start, end = command["start"], command["end"]
    where = f"measure {start}" if start == end else f"measures {start} through {end}"
    if confirm:
        return f"Play {selection}, {where}?"
    return f"Playing {selection}, {where}."


def _score_parts() -> dict[str, ET.Element]:
    return {part.get("id"): part for part in ET.parse(SCORE_PATH).getroot().findall("part")}


def _measure_has_notes(part: ET.Element | None, measure: int) -> bool | None:
    if part is not None:
        notes = part.findall(f"measure[@number='{measure}']/note")
        if notes:
            return any(note.find("rest") is None for note in notes)
    return None


def _answer_activity(instrument: str, measure: int | None) -> tuple[str, str | None]:
    if instrument == "timpani":
        return "There is no timpani part in this score.", None
    if measure is None:
        return _NO_MEASURE, None
    try:
        tracks = {t["slug"].rsplit("_", 1)[-1]: t for t in _score_tracks()}
        parts = _score_parts()
    except (OSError, ValueError, KeyError, ET.ParseError):
        return _UNKNOWN_ACTIVITY, None

    selected = []
    known_name = False
    for alias, prefix, numbered in _INSTRUMENTS:
        if instrument == alias:
            known_name = True
            selected = [t for tid, t in tracks.items() if
                        tid == prefix or (numbered and re.fullmatch(prefix + r"\d+", tid))]
            break
        if numbered and instrument.startswith(alias + " "):
            number = _to_int(instrument[len(alias) + 1:])
            if number is not None:
                known_name = True
                track = tracks.get(f"{prefix}{number}")
                selected = [track] if track else []
                break
    if not selected:
        if known_name:
            return f"I couldn't find {instrument} in the score.", None
        return "I didn't recognize the instrument name. Please ask again.", None

    answers = []
    track_id = None
    for track in selected:
        active = _measure_has_notes(parts.get(track["musicxml_part_id"]), measure)
        if active is None:
            answers.append(f"I can't determine whether {_name(track)} plays in measure {measure}.")
        else:
            action = "plays" if active else "rests"
            answers.append(f"{_name(track)} {action} in measure {measure}.")
            if len(selected) == 1:
                track_id = track["slug"].rsplit("_", 1)[-1]
    return " ".join(answers), track_id


def query_response(text: str, measure: int | None) -> tuple[str | None, str | None]:
    """Answer a score question and identify its part when it names just one."""
    text = " ".join(text.lower().strip(" .,!?").split())
    if text == "timpani":
        return "There is no timpani part in this score.", None
    activity = _ACTIVITY_QUESTION.fullmatch(text)
    if activity:
        return _answer_activity(activity[1], measure)
    # These refer to transport position, which Python does not receive from Max.
    if re.search(r"\b(playing|playback)\b", text):
        return None, None
    adjacent = _ADJACENT_MEASURE.fullmatch(text)
    if adjacent:
        if measure is None:
            return _NO_MEASURE, None
        before = adjacent[1] == "previous" or adjacent[2] == "before"
        target = measure - 1 if before else measure + 1
        if target < 1 or target > 16:
            edge = "before" if before else "after"
            return f"There is no measure {edge} measure {measure} in this score.", None
        side = "previous" if before else "next"
        return f"The {side} measure is {target}.", None
    is_measure = (
        re.match(r"(?:what|which)(?:'s| is)?\s+(?:(?:the|my|current|selected)\s+)*"
                 r"(?:measure|bar|position)\b", text)
        or re.match(r"where am i\b", text)
        or re.fullmatch(r"\w+ (?:measure|bar) am i (?:aiming|pointing)(?: (?:at|to))?", text)
        or (re.match(r"(?:tell me|(?:can|could) you tell me)\b", text)
            and re.search(r"\b(measure|bar|position)\b", text))
    )
    if is_measure:
        if measure is None:
            return _NO_MEASURE, None
        return f"Your selected measure is {measure}.", None

    is_inventory = (
        re.match(r"(?:what|which)\b", text)
        or re.match(r"(?:list|show me|tell me|(?:can|could) you (?:list|tell me))\b", text)
    ) and re.search(r"\b(instruments|parts)\b", text)
    if is_inventory:
        try:
            names = [_name(t) for t in _score_tracks()]
        except (OSError, ValueError, KeyError):
            return "I can't read the instrument list right now.", None
        return "You can choose: " + ", ".join(names) + ".", None
    return None, None


def answer_query(text: str, measure: int | None) -> str | None:
    return query_response(text, measure)[0]


def rest_feedback(command: dict) -> str | None:
    """Report selected parts with no notes in the starting measure.

    This is advisory only: it never edits or suppresses the playback command.
    Missing score metadata is not evidence that an instrument is resting.
    """
    if command["cmd"] != "play_stems":
        return None
    start = command["start"]
    try:
        parts = _score_parts()
        tracks = {t["slug"].rsplit("_", 1)[-1]: t for t in _score_tracks()}
    except (OSError, ValueError, KeyError, ET.ParseError):
        return _UNKNOWN_ACTIVITY

    resting = []
    for track_id in command["tracks"]:
        track = tracks.get(track_id)
        if track is None:  # Effects have no corresponding score part.
            continue
        if _measure_has_notes(parts.get(track["musicxml_part_id"]), start) is False:
            resting.append(_name(track))
    if not resting:
        return None
    return ", ".join(resting) + f": no notes in measure {start}."
