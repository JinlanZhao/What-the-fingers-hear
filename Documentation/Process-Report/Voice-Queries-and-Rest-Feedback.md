# Voice queries and rest feedback

The new behavior plugs into the existing `camera/voice_mvp.py`; the startup method, hold-to-record, and button operations remain unchanged.
Logic resides in `camera/voice_queries.py`, adds no third-party dependencies, and does not modify the Max patch.

## Voice Queries

Continue holding SPACE or RECORD to speak; processing begins on release.

| Example Phrasing | Voice Response |
|---|---|
| "Which measure am I pointing to?" | "Your selected measure is 7." |
| "Where am I?" | Same as above; if no measure is selected, asks the user to point at a measure first. |
| "What instruments are available?" | Reads and speaks the 25 score parts from `data/tracks.json`, excluding the 4 effects tracks. |
| "Which instruments can I play?" | Same as above. |

Queries use a snapshot of the measure at the time recording starts, following the camera's rule of retaining the last valid selected measure.
After answering, the system waits for the next action without sending a playback command or updating playback history.
When a query occurs during a clarification flow, the original clarification question and original playback anchor are preserved; the position answer uses the newly selected measure.
The existing behavior of stopping music when recording starts is preserved.

## No-Notes Prompt

For `play_stems` commands parsed from voice input, the system queries
`Score-prep/Score_Bars16_4-4_144bpm.musicxml` using the MusicXML part IDs from `tracks.json`.

- Only the playback starting measure is checked; by default this is the finger-selected measure. When the spoken command specifies a starting point, that measure is used instead.
- For example, after pointing at measure 1 and saying "play flute one", you will hear "Flute 1: no notes in measure 1.", even if the flute enters in measure 3.
- For multi-part requests, only the parts resting in that measure are listed.
- After the prompt finishes, the original command's parts, start/end measures, OSC parameters, and history update rules remain unchanged.
- If STOP is pressed during the prompt, the unsent playback request is still cancelled via the original request ID mechanism.
- When the file is missing, the system reports that it cannot determine the status rather than treating missing data as a rest. Effects tracks without corresponding score data are not evaluated for rests.

This prompt describes notes/rests in the score and does not represent real-time playback state read from Max, nor does it evaluate reverb tails.
Full Mix, physical PLAY, and gesture playback follow their original paths.

## Verification

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover -s camera -p test_voice_queries.py -v
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python camera/test_voice_parser.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python camera/osc_cmd.py --test
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python camera/test_controller.py
```
