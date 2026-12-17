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
    r"(?:(?:is|are|does|do|isn['’]t|aren['’]t|doesn['’]t|don['’]t|it['’]s) |(?=a |the ))"
    r"(?:a |the )?(.+?) (?:not )?(?:playing|play|have (?:no )?notes|resting|silent) "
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


def _answer_measure_instruments(measure: int | None, *, resting: bool = False) -> str:
    if measure is None:
        return _NO_MEASURE
    if not 1 <= measure <= 16:
        return "This score has measures 1 through 16."
    try:
        tracks = _score_tracks()
        parts = _score_parts()
        matching, unknown = [], []
        for track in tracks:
            has_notes = _measure_has_notes(parts.get(track["musicxml_part_id"]), measure)
            if has_notes is None:
                unknown.append(_name(track))
            elif has_notes == (not resting):
                matching.append(_name(track))
    except (OSError, ValueError, KeyError, ET.ParseError):
        return _UNKNOWN_ACTIVITY
    if not tracks or len(unknown) == len(tracks):
        return _UNKNOWN_ACTIVITY
    action = "rest" if resting else "have notes"
    if matching:
        answer = f"In measure {measure}, these parts {action}: " + ", ".join(matching) + "."
    elif unknown:
        known_action = "have notes" if resting else "rest"
        answer = f"The parts I could check {known_action} in measure {measure}."
    else:
        answer = f"No instruments {action} in measure {measure}."
    if unknown:
        answer += " Activity is unavailable for: " + ", ".join(unknown) + "."
    return answer


def _select_instrument_tracks(instrument: str, tracks: dict) -> tuple[list[dict], str | None]:
    selected = []
    known_name = False
    for alias, prefix, numbered in _INSTRUMENTS:
        if instrument == alias or (numbered and instrument == alias + "s"):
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
            return [], f"I couldn't find {instrument} in the score."
        return [], "I didn't recognize the instrument name. Please ask again."
    return selected, None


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
    selected, error = _select_instrument_tracks(instrument, tracks)
    if error:
        return error, None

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


def _answer_instrument_measures(instrument: str) -> str:
    if instrument == "timpani":
        return "There is no timpani part in this score."
    try:
        tracks = {t["slug"].rsplit("_", 1)[-1]: t for t in _score_tracks()}
        parts = _score_parts()
    except (OSError, ValueError, KeyError, ET.ParseError):
        return _UNKNOWN_ACTIVITY
    selected, error = _select_instrument_tracks(instrument, tracks)
    if error:
        return error
    answers = []
    for track in selected:
        name = _name(track)
        part = parts.get(track["musicxml_part_id"])
        sounding, unknown = [], []
        for measure in range(1, 17):
            active = _measure_has_notes(part, measure)
            if active is True:
                sounding.append(measure)
            elif active is None:
                unknown.append(measure)
        if len(unknown) == 16:
            answers.append(f"I can't determine which measures {name} plays in.")
            continue
        if sounding:
            answers.append(f"{name} plays in measures " + ", ".join(map(str, sounding)) + ".")
        elif unknown:
            answers.append(f"{name} has no notes in the measures I could check.")
        else:
            answers.append(f"{name} has no notes in measures 1 through 16.")
        if unknown:
            answers.append(f"Activity is unavailable for {name} in measures "
                           + ", ".join(map(str, unknown)) + ".")
    return " ".join(answers)


def query_response(text: str, measure: int | None) -> tuple[str | None, str | None]:
    """Answer a score question and identify its part when it names just one."""
    text = " ".join(text.lower().strip(" .,!?").split())
    question = re.sub(r"^(?:tell me |(?:can|could) you (?:tell me )?)", "", text)
    for pattern in (
        r"when (?:does|do|will|is|are) (?:the )?(.+?) (?:play|playing|have notes)",
        r"when (?:the )?(.+?) (?:plays|play|has notes|have notes)",
        r"(?:in )?(?:which|what) (?:measures|bars) (?:(?:does|do|is|are|will) )?"
        r"(?:the )?(.+?) (?:play|plays|playing|have notes|has notes)(?: in)?",
    ):
        schedule = re.fullmatch(pattern, question)
        if schedule:
            # A whole-score list does not select one measure for "play it".
            return _answer_instrument_measures(schedule[1]), None
    is_inventory = (
        re.match(r"(?:what|which)\b", text)
        or re.match(r"(?:list|show me|tell me|(?:can|could) you (?:list|tell me))\b", text)
    ) and re.search(r"\b(instruments|parts)\b", text)
    # Resolve measure-scoped lists before generic position/transport questions.
    if is_inventory:
        resting = bool(re.search(
            r"\b(?:(?:not|aren['’]t|isn['’]t) playing|"
            r"(?:do not|does not|don['’]t|doesn['’]t) (?:play|have (?:any )?notes)|"
            r"(?:have|has) no notes|without (?:any )?notes|rests?|resting|silent)\b", text))
        if re.search(r"\b(?:not|aren['’]t|isn['’]t|don['’]t|doesn['’]t) (?:rest|resting|silent)\b", text):
            resting = False
        numbered = re.search(r"\b(?:measure|bar) (\d+|[a-z]+)\b", text)
        number = _to_int(numbered[1]) if numbered else None
        if number is not None:
            return _answer_measure_instruments(number, resting=resting), None
        if re.search(r"\b(?:this|current|selected) (?:measure|bar)\b|\bhere\b", text):
            return _answer_measure_instruments(measure, resting=resting), None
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
