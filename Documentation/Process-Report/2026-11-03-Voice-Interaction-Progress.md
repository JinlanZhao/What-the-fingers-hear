# 2026-11-03 Voice Interaction Progress

Today we connected the physical buttons, camera-selected measures, voice Q&A, and Max playback for multiple rounds of on-device testing. Terminal logs confirmed that the voice program received RECORD, PLAY, and STOP events from the Teensy, read the camera-selected measure, and sent the corresponding OSC to Max. The iteration focus was letting users express themselves naturally while reducing cases where transcription ambiguity or model misinterpretation causes the wrong part to play.

## New Interactions

- **Ask about position and available parts.** The system can read back the currently selected measure, the previous measure, or the next measure, and can also read the available score parts from the project's part list. Position is taken from the selection at the time recording starts.
- **Ask whether a part is playing in a given measure.** The system answers using MusicXML note and rest information, e.g. "Does flute one have notes in this measure?". After explicitly asking about a single part, you can follow up with "Can I hear it?" or "Could you play that one for me?" to play that part from the measure just queried.
- **Announce resting parts in the starting measure before playback.** When playing multiple parts, only the parts that are resting in the starting measure are announced, then playback proceeds with the requested range. For example, Horn 3 rests in measure 13 but enters in measure 15, so a playback request for measures 13–16 still includes Horn 3.
- **Replay the last playback.** "Go back to my last command" and "Play the last command again" use the last successfully sent playback command from this session, including parts and measure range. Even if the finger has moved to another measure, replay uses the original range.

## Corrections Driven by On-Device Logs

| Situation in Logs | Current Handling |
| --- | --- |
| "Play violin from the curve measure" was parsed as Violin 1 | When a bare name matches a part with multiple numbered variants, ask first. After Violin 2 is selected, playback uses the measure frozen at recording time. Multi-part requests preserve other explicitly named parts and the original range. |
| "Play flute four and horn four" incorrectly reported both parts as nonexistent | Only report Flute 4 as unavailable. After user confirmation, Horn 4 can be played. |
| Timpani and Violin 3 were substituted with Bass Drum and Violin 2 | Verify explicitly named parts. When an unavailable part is encountered, announce it and wait for confirmation; after confirmation, send only the remaining parts. The playback confirmation log is generated based on the actually sent OSC. |
| "Then play it" was transcribed as "They play it" or "Sam play it" | When there is a clear previous query part, an ambiguous transcription opening triggers voice confirmation of part and range. Confirmation phrases like "Oh yes" and "Yeah, go ahead" allow execution to proceed. Tests cover negative sentences and casual transcriptions that previously triggered playback incorrectly. |
| "Is timpunny playing in this measure?" and saying "Timpani" alone got inaccurate or irrelevant answers | When the name cannot be recognized, state that it was not understood. When Timpani is clearly recognized, explain that this score does not have a timpani part. Partially garbled queries for snare drum and flute can still look up the score directly. |
| Pointing at measure 14, asking about the previous measure returned 14 | Now returns 13. When requesting playback from the previous measure to the next measure without naming a part, the system plays measures 13–15 as Full Mix. |
| "Play the full mix" kept using measure 12 from the last request | Normal Full Mix voice requests start from the currently selected measure; when pointing at 14, measures 14–16 are sent. Ambiguous transcriptions like "On plays of full mix" first read back the range, then play after confirmation. |

## Verification and Next Round of On-Device Testing

143 automated tests pass, of which 44 cover voice Q&A and interactions, 61 cover rule parsing, 22 cover the controller, and 16 cover OSC commands. For the original phrases from the logs, tests check reply content, whether confirmation is awaited, and the final OSC parts and range sent. Tests drive the controller with transcription text; actual user speech recognition accuracy remains to be measured.

On-device logs also recorded two different runtime phenomena. The macOS Input Monitoring prompt involves keyboard monitoring; Teensy button events in the logs were still received. In another case, a RECORD was ignored while the system was processing the previous round; this should be noted during on-device testing going forward, especially when a user tries to start the next round during a voice response.

The next round will have different users complete the same tasks on the actual microphone and buttons, phrasing things in their own words. Record whether the task was completed on the first try, whether confirmation or rephrasing was needed, whether the final parts and range were correct, and the time from releasing RECORD to feedback. Comparing transcription text against the final OSC can distinguish recognition errors, intent parsing errors, and playback errors.

### Local Startup

The camera program runs in a separate terminal. Start the voice program from the project directory. The serial port and microphone numbers below are from this test setup.

```bash
.venv/bin/python -B camera/voice_mvp.py --serial /dev/cu.usbmodem154611801 --device 5
```

Implementation and verification entry points are at [voice_mvp.py](../../camera/voice_mvp.py), [voice_parser.py](../../camera/voice_parser.py), [voice_queries.py](../../camera/voice_queries.py), and [test_voice_queries.py](../../camera/test_voice_queries.py). Basic Q&A and rest prompts are described in [Voice Queries and Rest Feedback](Voice-Queries-and-Rest-Feedback.md).
