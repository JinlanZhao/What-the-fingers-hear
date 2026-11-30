# PASS WITH WARNINGS — Audio Stem Validation

Inspection target: 29 WAV files in `Audio/STEMs`; all WAVs and MusicXML files were inspected in read-only mode, with SHA-256 unchanged before and after inspection.

## Conclusion

- **File count passed**: 29 WAVs, comprising 25 score stems and 4 `OTH` effects.
- **Numbering passed**: Uses the updated convention where score stems are `01–25` and `OTH` effects are `26–29`; actual numbering is complete and contiguous with no gaps or duplicates.
- **Tuba filename passed**: The current file is `17_BRS_tb.wav`. The filename was specifically verified; no renaming or any WAV modification was performed. The old `BRS_tb__18.wav` name is no longer a requirement for this deliverable.
- **Format, length, and sync passed**: 29/29 are fully decodable WAVs, not Git LFS pointers; all are 48 kHz, 24-bit PCM, Stereo, 1,280,000 samples, 26.666666667 seconds.
- **Musical time base passed**: At 144 BPM, 4/4 time, each beat is 20,000 samples, each measure is 80,000 samples, and 16 measures total 1,280,000 samples.
- **Signal integrity passed**: No empty files, no corrupted files, no single-channel clipping, no dual mono, no DC offset exceeding 0.001.
- **25 score stems summation passed**: Excluding the 4 `OTH` tracks, the floating-point summation peak is **-1.8651 dBFS**, with 0 samples reaching or exceeding 0 dBFS. Attenuation needed to prevent clipping is **0 dB**; at a -1 dBFS ceiling, the recommended max global attenuation is still **0 dB**.
- **MusicXML mapping passed**: 25/25 score stems can be matched to the 25 MusicXML parts by stem slug; all 4 `OTH` tracks are excluded. See `tracks.json` for the complete draft.

## Warnings

No file structure, format, length, sync, or signal integrity errors were automatically detected. The status remains `PASS WITH WARNINGS` because musical content and expected panning still require human listening verification and cannot be fully proven by technical statistics alone.

## Level, Stereo, and Silence Analysis

- All 29 audio tracks have measurable differences between left and right channels; dual mono count is **0**. This proves that stereo/pan information has been written to the files, but it cannot automatically prove that pan positions match the expected orchestral seating.
- Stereo correlation ranges from approximately **-0.1894 to 0.9020**; no files have nearly identical dual channels.
- The largest L/R RMS deviation is `25_STR_cb.wav`: the right channel is **25.56 dB** higher than the left. Other notable deviations include Tuba +14.35 dB, Violin 1 -12.14 dB, Violoncello +10.36 dB, and Trombone 1 +10.70 dB. These indicate significant panning; positional correctness still requires listening verification.
- The highest single-channel peak is approximately **-2.15 dBFS** from `19_PRC_bd.wav`, still not clipping.
- Score stems with high silence ratios (below -90 dBFS across the full file) include Horn 4 (84.97%) and Glockenspiel (65.60%); among effects, Crash is 84.19% and Riser is 79.35%. These may result from normal rests or sparse effects and cannot be judged as errors based on percentage alone — they should be auditioned against the score.
- The maximum measured DC offset is approximately `0.0001364` (Bass Drum), below the script's `0.001` warning threshold.

## Score Stems and MusicXML Parts

The mapping is based on stem slug, not the current erroneous numbering. Note that the percussion file order differs from MusicXML part IDs:

- `PRC_glk` → P18 Glockenspiel
- `PRC_sn` → P19 Snare Drum
- `PRC_bd` → P20 Bass Drum
- `BRS_tb` → P17 Tuba
- The remaining woodwind, brass, and string instruments correspond one-to-one by name; see `tracks.json` for details.
- `OTH_crash`, `OTH_riser`, `OTH_room`, `OTH_stem` do not correspond to MusicXML parts and are not included in the 25-stem sum.

## Items Still Requiring Manual Verification

Automated checks can verify file structure, length, sync, technical format, signal statistics, and name mapping, but cannot verify the following musical content accuracy:

- Whether each stem actually plays the correct notes, rests, rhythms, and articulations for the corresponding instrument and MusicXML part;
- Whether note onsets fall precisely at the expected measure/beat positions, and whether note releases match the arrangement intent;
- Whether the left/right channel deviation equals the final expected orchestral panning;
- Whether the extended silences in Horn 4, Glockenspiel, and sparse effects are consistent with the musical content;
- Whether the current `01–29` numbering and `17_BRS_tb.wav` naming remain consistent with the downstream Max patch, asset manifest, and release documentation.

## Reproduction

```bash
python3 scripts/check_audio_stems.py
```

The script currently returns exit code `0` with status `PASS WITH WARNINGS`. The script depends on `numpy` and `soundfile`.
