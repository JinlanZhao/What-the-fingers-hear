# What the Fingers Hear

Blind musicians reading a Braille orchestral score can point to a measure and hear the full orchestra or individual parts. The prototype uses a 16-measure excerpt from *ReScore – Journey*.

[Watch the demo on YouTube](https://youtu.be/FfAvOh8pla8)

## How it works

An overhead camera reads an ArUco page marker and uses four corner markers to align the page. MediaPipe tracks the index fingertip. Python translates its position into page coordinates and looks up the measure in [the page map](data/page_map.json).

Press **PLAY** to hear the full mix from that measure through measure 16. Press **STOP** to stop playback. For a specific part, hold **RECORD**, say “Play violin one from this measure,” then release. The system remembers where you were pointing when recording began. Whisper transcribes the request, and Python sends the selected parts and measure range over OSC to Max/MSP on port 7400. Max plays the stereo mix or synchronized instrument tracks.

## Run the prototype

Use a Mac with a camera, microphone, audio output, marked Braille pages, Python 3, and Max/MSP. For physical controls, flash the [button firmware](Hardware/Buttons/Buttons.ino) to a Teensy 4.0.

1. In a project virtual environment, install NumPy, OpenCV with ArUco, MediaPipe, python-osc, sounddevice, pynput, pyserial, openai-whisper, and ollama. The voice controller uses macOS `say`, Whisper `base`, and Ollama with `qwen2.5:7b`.
2. Supply the files missing from Git. Place the MediaPipe model at `data/gesture_recognizer.task` and the score for note and rest queries at `Score-prep/Score_Bars16_4-4_144bpm.musicxml`. Add the full mix and 29 WAV stems to Max’s search path.
3. Open [main.maxpat](main.maxpat), click `open Mx_FullMix_L18_144bpm.wav`, and enable audio. [stem_player.maxpat](stem_player.maxpat) handles individual tracks. The reverb uses ValhallaVintageVerb.
4. From the project root, run these [Python programs](camera/) in separate terminals with the environment active. Replace `PORT` with the Teensy serial port, or omit `--serial PORT` and hold Space to record.

```sh
python camera/finger_measure_test.py
python camera/voice_mvp.py --serial PORT
```

Choose the camera and keep the markers visible until alignment locks.

## Status and limitations

The camera program still contains the earlier fist and open-palm gesture controls. The buttons are the intended controls.

[On-device tests](Documentation/Process-Report/2026-11-03-Voice-Interaction-Progress.md) covered buttons, measure selection, and OSC commands. Speech recognition accuracy remains unmeasured. RECORD may be ignored during processing.

Some voice-query tests need the MusicXML score, which is not included in this repository. See the [process reports](Documentation/Process-Report/).

## Credits

- Jinlan Zhao — design and implementation
- Akito van Troyer — research instructor
