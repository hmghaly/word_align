import json
import numpy as np
import soundfile as sf
import parselmouth

from pathlib import Path


import json
import numpy as np
import soundfile as sf
import parselmouth

#tools for transcribing audio files, extracting acoustic information, and do prosodic annotation
#pip install numpy soundfile praat-parselmouth

#================= Acoustics and prosody =============
def extract_prosody(audio_path, whisper_json_path, output_path=None):
    # Load transcription and audio
    with open(whisper_json_path, encoding="utf-8") as f:
        data = json.load(f)

    audio, sr = sf.read(audio_path)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)

    sound = parselmouth.Sound(audio, sampling_frequency=sr)

    # Extract pitch and intensity
    pitch = sound.to_pitch_ac(
        time_step=0.01,
        pitch_floor=60,
        pitch_ceiling=500
    )
    intensity = sound.to_intensity(
        time_step=0.01,
        subtract_mean=False
    )

    pitch_times = pitch.xs()
    pitch_values = pitch.selected_array["frequency"]

    intensity_times = intensity.xs()
    intensity_values = intensity.values[0]

    valid_f0 = pitch_values[pitch_values > 0]
    median_f0 = np.median(valid_f0) if len(valid_f0) else None

    valid_intensity = intensity_values[np.isfinite(intensity_values)]
    median_intensity = (
        np.median(valid_intensity) if len(valid_intensity) else None
    )

    # Silence detection settings
    silence_threshold = np.max(np.abs(audio)) * 0.01
    frame_size = max(1, int(0.01 * sr))

    words = data["words"]
    result_words = []

    for idx, word in enumerate(words):
        start = float(word["start"])
        end = float(word["end"])
        duration = max(0, end - start)

        item = {
            "word": word.get("word", word.get("text", "")),
            "start_time": round(start, 2),
            "end_time": round(end, 2),
            "duration": round(duration, 2)
        }

        if duration <= 0:
            item["pitch_contour_semitones"] = None
            item["voiced_ratio"] = 0
            item["relative_intensity_db"] = None

        else:
            # Five pitch samples, in semitones relative
            # to the speaker's median F0
            mask = (
                (pitch_times >= start) &
                (pitch_times <= end)
            )
            local_f0 = pitch_values[mask]

            item["voiced_ratio"] = round(
                np.mean(local_f0 > 0), 2
            ) if len(local_f0) else 0

            contour = []

            for t in np.linspace(start, end, 5):
                nearest = np.argmin(np.abs(pitch_times - t))
                f0 = pitch_values[nearest]

                if (
                    median_f0 is not None
                    and f0 > 0
                    and abs(pitch_times[nearest] - t) <= 0.04
                ):
                    semitones = 12 * np.log2(f0 / median_f0)
                    contour.append(round(float(semitones), 1))
                else:
                    contour.append(None)

            item["pitch_contour_semitones"] = contour

            # Mean intensity relative to recording median
            mask = (
                (intensity_times >= start) &
                (intensity_times <= end)
            )
            values = intensity_values[mask]
            values = values[np.isfinite(values)]

            item["relative_intensity_db"] = (
                round(float(np.mean(values) - median_intensity), 1)
                if len(values) and median_intensity is not None
                else None
            )

        # Detect pause after the word using audio energy
        if idx + 1 < len(words):
            next_start = float(words[idx + 1]["start"])
        else:
            next_start = len(audio) / sr

        gap_start = max(0, int(end * sr))
        gap_end = min(len(audio), int(next_start * sr))

        pause_duration = 0.0

        if gap_end > gap_start:
            gap_audio = audio[gap_start:gap_end]

            # Divide gap into 10 ms frames
            for i in range(0, len(gap_audio), frame_size):
                frame = gap_audio[i:i + frame_size]

                if len(frame) == 0:
                    continue

                rms = np.sqrt(np.mean(frame ** 2))

                if rms < silence_threshold:
                    pause_duration += len(frame) / sr
                else:
                    break

        item["pause_after_seconds"] = round(pause_duration, 2)

        result_words.append(item)

    result = {
        "language": data.get("language", "unknown"),
        "recording_duration": round(len(audio) / sr, 2),
        "words": result_words
    }

    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(
                result,
                f,
                ensure_ascii=False,
                separators=(",", ":")
            )

    return result


# def extract_prosody(audio_path, whisper_json_path, output_path=None):
#     # Load transcription and audio
#     with open(whisper_json_path, encoding="utf-8") as f:
#         data = json.load(f)

#     audio, sr = sf.read(audio_path)
#     if audio.ndim > 1:
#         audio = audio.mean(axis=1)

#     sound = parselmouth.Sound(audio, sampling_frequency=sr)

#     # Extract pitch and intensity
#     pitch = sound.to_pitch_ac(
#         time_step=0.01,
#         pitch_floor=60,
#         pitch_ceiling=500
#     )
#     intensity = sound.to_intensity(
#         time_step=0.01,
#         subtract_mean=False
#     )

#     pitch_times = pitch.xs()
#     pitch_values = pitch.selected_array["frequency"]

#     intensity_times = intensity.xs()
#     intensity_values = intensity.values[0]

#     valid_f0 = pitch_values[pitch_values > 0]
#     if len(valid_f0) == 0:
#         raise ValueError("No voiced pitch frames detected.")

#     median_f0 = np.median(valid_f0)
#     median_intensity = np.median(
#         intensity_values[np.isfinite(intensity_values)]
#     )

#     words = data["words"]
#     result_words = []

#     for idx, word in enumerate(words):
#         start = float(word["start"])
#         end = float(word["end"])
#         duration = max(0, end - start)

#         item = {
#             "word": word.get("word", word.get("text", "")),
#             "start_time": round(start, 2),
#             "end_time": round(end, 2),
#             "duration": round(duration, 2)
#         }

#         if duration <= 0:
#             item["pitch_contour_semitones"] = None
#             item["voiced_ratio"] = 0
#             item["relative_intensity_db"] = None

#         else:
#             # Five pitch samples, in semitones relative
#             # to the speaker's median F0
#             mask = (
#                 (pitch_times >= start) &
#                 (pitch_times <= end)
#             )
#             local_f0 = pitch_values[mask]

#             item["voiced_ratio"] = round(
#                 np.mean(local_f0 > 0), 2
#             ) if len(local_f0) else 0

#             contour = []
#             for t in np.linspace(start, end, 5):
#                 nearest = np.argmin(np.abs(pitch_times - t))
#                 f0 = pitch_values[nearest]

#                 if f0 > 0 and abs(pitch_times[nearest] - t) <= 0.04:
#                     semitones = 12 * np.log2(f0 / median_f0)
#                     contour.append(round(float(semitones), 1))
#                 else:
#                     contour.append(None)

#             item["pitch_contour_semitones"] = contour

#             # Mean intensity relative to recording median
#             mask = (
#                 (intensity_times >= start) &
#                 (intensity_times <= end)
#             )
#             values = intensity_values[mask]
#             values = values[np.isfinite(values)]

#             item["relative_intensity_db"] = (
#                 round(float(np.mean(values) - median_intensity), 1)
#                 if len(values) else None
#             )

#         # Gap between consecutive Whisper word timestamps
#         if idx + 1 < len(words):
#             next_start = float(words[idx + 1]["start"])
#             gap = max(0, next_start - end)

#             if gap >= 0.08:
#                 item["timestamp_gap_after"] = round(gap, 2)

#         result_words.append(item)

#     result = {
#         "language": data.get("language", "unknown"),
#         "recording_duration": round(len(audio) / sr, 2),
#         "words": result_words
#     }

#     if output_path:
#         with open(output_path, "w", encoding="utf-8") as f:
#             json.dump(
#                 result,
#                 f,
#                 ensure_ascii=False,
#                 separators=(",", ":")
#             )

#     return result



prosody_prompt="""
You are an expert in phonetics and prosody. Analyze the supplied acoustic information and produce an annotated version of the original utterance using compact inline XML-style prosodic markup.

Infer the language and relevant characteristics from the JSON. Focus on universal prosodic phenomena rather than language-specific annotation systems.

Annotate the following aspects where supported by the acoustic evidence:

1. **Prosodic phrasing:** identify prosodic words, phrases, and larger intonational units using `<unit type="pw|phi|ip">...</unit>`.
2. **Pitch movement:** identify meaningful rising, falling, level, rise-fall, or fall-rise contours using `<pitch contour="...">...</pitch>`.
3. **Stress and prominence:** mark perceptually prominent words or syllables using `<stress level="primary|secondary">...</stress>` or `<prominence level="strong">...</prominence>`.
4. **Pitch accents:** mark salient pitch events using `<accent type="..."/>` immediately before the associated word or syllable, where appropriate.
5. **Tonal patterns:** where relevant, represent identifiable syllable-level tonal patterns using `<syllable tone="...">...</syllable>`, distinguishing lexical tone from larger-scale intonation whenever possible.
6. **Boundaries:** mark prosodic boundaries using `<break index="1|2|3|4"/>` and boundary pitch events using `<boundary type="..."/>`.
7. **Pauses:** represent acoustically observed pauses using `<pause duration="..."/>`, with duration in seconds.

Use opening and closing tags for events spanning text, and self-closing tags for events anchored at a particular position. Place accent tags immediately before their associated words; place break and boundary tags immediately after the relevant word or unit.

**Important constraints:**
- Preserve the original transcription, wording, word order, and punctuation exactly. Only insert markup.
- Distinguish acoustic observations from phonological interpretations. A rising F0 contour does not automatically constitute a pitch accent or boundary tone.
- Do not infer stress, prominence, or boundaries from syntax or meaning alone.
- Do not equate pauses with prosodic boundaries; they are distinct phenomena.
- Do not conflate lexical tone with intonational pitch movement.
- Use the available F0, intensity, duration, voicing, and pause measurements as evidence. Account for missing or unreliable measurements.
- Avoid redundant or speculative annotations. When evidence is insufficient, omit the event rather than guessing.
- Use nested spans where possible and maintain consistent event anchoring.

Return only well-formed XML in the following general structure:

`<prosody version="1.0" language="INFERRED_LANGUAGE"><text>ANNOTATED SENTENCE</text></prosody>`

Use the supplied acoustic JSON as the primary evidence for your analysis.
"""

#====================== Transcription ============== 
#Transcribe using Whisper
def whisper_transcribe(ai_client,audio_path,params={}):
  with open(audio_path, "rb") as audio_file:
      response = ai_client.audio.transcriptions.create(
          model="whisper-1",
          file=audio_file,
          response_format="verbose_json",  # Mandatory for granular timestamps
          timestamp_granularities=["word"] # Enables word-level data
      )
  response_json=response.model_dump_json()
  response_dict=json.loads(response_json)
  return response_dict



#simplify Whisper output
def simplify_transcription(transcription_dict,n_decimals=4):
  new_transcription_dict={}
  new_transcription_dict["text"]=transcription_dict["text"]
  new_word_obj_list=[]
  for wd0 in transcription_dict["words"]:
    obj0={"word":wd0["word"],"start":round(wd0["start"],n_decimals),"end":round(wd0["end"],n_decimals)}
    new_word_obj_list.append(obj0)
  new_transcription_dict["words"]=new_word_obj_list
  return new_transcription_dict



#Full process
# def extract_acoustic_info(
#     audio_path,
#     whisper_json_path,
#     output_json_path=None,
#     config=None
# ):
#     """
#     Extract compact acoustic features from an audio file and
#     Whisper word-level transcription.

#     Parameters
#     ----------
#     audio_path : str
#         Path to WAV, FLAC, MP3 (if supported by SoundFile), etc.
#     whisper_json_path : str
#         Path to Whisper JSON containing a 'words' array.
#     output_json_path : str, optional
#         Where to save the expanded JSON. If omitted, no file is saved.
#     config : dict, optional
#         Acoustic extraction settings.

#     Returns
#     -------
#     dict
#         Expanded JSON-compatible acoustic representation.
#     """

#     # ---------------------------------------------------------
#     # 1. Configuration
#     # ---------------------------------------------------------

#     defaults = {
#         "frame_step": 0.01,          # 10 ms
#         "frame_length": 0.025,       # 25 ms for RMS
#         "pitch_floor": 60,
#         "pitch_ceiling": 500,
#         "pitch_time_step": 0.01,
#         "intensity_time_step": 0.01,
#         "contour_points": 7,
#         "min_voiced_frames": 3,
#         "silence_margin_db": 8,
#         "max_pause_search": 1.5,
#         "min_pause_duration": 0.03
#     }

#     cfg = {**defaults, **(config or {})}

#     # ---------------------------------------------------------
#     # 2. Load Whisper JSON
#     # ---------------------------------------------------------

#     with open(whisper_json_path, "r", encoding="utf-8") as f:
#         whisper = json.load(f)

#     if "words" not in whisper:
#         raise ValueError(
#             "Expected a word-level Whisper JSON with a 'words' array."
#         )

#     words = []

#     for i, w in enumerate(whisper["words"]):
#         start = float(w["start"])
#         end = float(w["end"])

#         if end <= start:
#             # Preserve zero-duration tokens in the source data,
#             # but do not calculate acoustic features for them.
#             words.append({
#                 "id": i,
#                 "text": w.get("word", w.get("text", "")),
#                 "start": start,
#                 "end": end,
#                 "duration": 0.0,
#                 "valid_interval": False
#             })
#             continue

#         words.append({
#             "id": i,
#             "text": w.get("word", w.get("text", "")),
#             "start": start,
#             "end": end,
#             "duration": end - start,
#             "valid_interval": True
#         })

#     # ---------------------------------------------------------
#     # 3. Load audio
#     # ---------------------------------------------------------

#     audio, sample_rate = sf.read(audio_path)

#     if audio.ndim == 2:
#         audio = np.mean(audio, axis=1)

#     audio = audio.astype(np.float64)

#     duration = len(audio) / sample_rate

#     if len(audio) == 0:
#         raise ValueError("The audio file is empty.")

#     # ---------------------------------------------------------
#     # 4. Create Praat Sound object
#     # ---------------------------------------------------------

#     sound = parselmouth.Sound(audio, sampling_frequency=sample_rate)

#     # ---------------------------------------------------------
#     # 5. Extract F0 using Praat autocorrelation
#     # ---------------------------------------------------------

#     pitch = sound.to_pitch_ac(
#         time_step=cfg["pitch_time_step"],
#         pitch_floor=cfg["pitch_floor"],
#         pitch_ceiling=cfg["pitch_ceiling"]
#     )

#     pitch_times = np.asarray(pitch.xs())
#     pitch_values = np.asarray(
#         pitch.selected_array["frequency"]
#     )

#     # Unvoiced frames are represented as zero by Praat.
#     pitch_values = np.where(
#         pitch_values > 0,
#         pitch_values,
#         np.nan
#     )

#     valid_pitch = np.isfinite(pitch_values)

#     if np.any(valid_pitch):
#         speaker_f0_median = float(
#             np.nanmedian(pitch_values)
#         )
#     else:
#         speaker_f0_median = None

#     # ---------------------------------------------------------
#     # 6. Extract intensity
#     # ---------------------------------------------------------

#     intensity = sound.to_intensity(
#         time_step=cfg["intensity_time_step"],
#         subtract_mean=True
#     )

#     intensity_times = np.asarray(intensity.xs())
#     intensity_values = np.asarray(
#         intensity.values[0]
#     )

#     intensity_values = np.where(
#         np.isfinite(intensity_values),
#         intensity_values,
#         np.nan
#     )

#     # ---------------------------------------------------------
#     # 7. Calculate short-time RMS energy
#     # ---------------------------------------------------------

#     step = cfg["frame_step"]
#     frame_length = cfg["frame_length"]

#     frame_size = max(1, int(round(frame_length * sample_rate)))
#     hop_size = max(1, int(round(step * sample_rate)))

#     rms_values = []
#     rms_times = []

#     for start_sample in range(
#         0,
#         len(audio) - frame_size + 1,
#         hop_size
#     ):
#         frame = audio[
#             start_sample:start_sample + frame_size
#         ]

#         rms = np.sqrt(np.mean(frame ** 2))

#         rms_values.append(rms)
#         rms_times.append(
#             (start_sample + frame_size / 2) / sample_rate
#         )

#     rms_values = np.asarray(rms_values)
#     rms_times = np.asarray(rms_times)

#     eps = 1e-10

#     rms_db = 20 * np.log10(rms_values + eps)

#     # Estimate a recording-level low-energy threshold.
#     noise_floor_db = float(np.percentile(rms_db, 10))
#     max_rms_db = float(np.max(rms_db))

#     silence_threshold_db = max(
#         noise_floor_db + cfg["silence_margin_db"],
#         max_rms_db - 45
#     )

#     silence_frames = rms_db < silence_threshold_db

#     # ---------------------------------------------------------
#     # 8. Helper functions
#     # ---------------------------------------------------------

#     def rounded(value, digits=2):
#         if value is None:
#             return None

#         if isinstance(value, (float, np.floating)):
#             if not np.isfinite(value):
#                 return None
#             return round(float(value), digits)

#         return value

#     def summarize(values):
#         values = np.asarray(values, dtype=float)
#         values = values[np.isfinite(values)]

#         if len(values) == 0:
#             return {
#                 "mean": None,
#                 "median": None,
#                 "min": None,
#                 "max": None,
#                 "std": None,
#                 "p10": None,
#                 "p90": None
#             }

#         return {
#             "mean": rounded(np.mean(values)),
#             "median": rounded(np.median(values)),
#             "min": rounded(np.min(values)),
#             "max": rounded(np.max(values)),
#             "std": rounded(np.std(values)),
#             "p10": rounded(np.percentile(values, 10)),
#             "p90": rounded(np.percentile(values, 90))
#         }

#     def get_contour(times, values, start, end, reference):
#         """
#         Return normalized semitone samples across an interval.
#         A sample is None when there is no nearby voiced frame.
#         """

#         mask = (
#             (times >= start) &
#             (times <= end) &
#             np.isfinite(values)
#         )

#         t = times[mask]
#         v = values[mask]

#         if len(v) < cfg["min_voiced_frames"]:
#             return [None] * cfg["contour_points"]

#         # Convert to semitones relative to speaker median F0.
#         st = 12 * np.log2(v / reference)

#         targets = np.linspace(
#             start,
#             end,
#             cfg["contour_points"]
#         )

#         contour = []

#         for target in targets:
#             nearest = np.argmin(np.abs(t - target))

#             if abs(t[nearest] - target) <= 0.04:
#                 contour.append(rounded(st[nearest]))
#             else:
#                 contour.append(None)

#         return contour

#     def calculate_slope(times, values, start, end, reference):
#         mask = (
#             (times >= start) &
#             (times <= end) &
#             np.isfinite(values)
#         )

#         t = times[mask]
#         v = values[mask]

#         if len(v) < cfg["min_voiced_frames"]:
#             return None

#         st = 12 * np.log2(v / reference)

#         slope = np.polyfit(t, st, 1)[0]

#         return rounded(slope)

#     def pause_after(word_end, next_start):
#         """
#         Measure the gap following a word and estimate how much
#         of that gap is low-energy silence.

#         This cannot detect pauses hidden inside continuous
#         Whisper word intervals.
#         """

#         limit = min(
#             next_start if next_start is not None else duration,
#             word_end + cfg["max_pause_search"],
#             duration
#         )

#         gap_duration = max(0.0, limit - word_end)

#         if gap_duration <= 0:
#             return {
#                 "gap_duration": 0.0,
#                 "silence_duration": 0.0
#             }

#         mask = (
#             (rms_times >= word_end) &
#             (rms_times < limit)
#         )

#         times = rms_times[mask]
#         silent = silence_frames[mask]

#         if len(times) == 0:
#             return {
#                 "gap_duration": rounded(gap_duration),
#                 "silence_duration": 0.0
#             }

#         # Count consecutive low-energy frames from the
#         # beginning of the gap.
#         count = 0

#         for is_silent in silent:
#             if is_silent:
#                 count += 1
#             else:
#                 break

#         silence_duration = count * step

#         if silence_duration < cfg["min_pause_duration"]:
#             silence_duration = 0.0

#         return {
#             "gap_duration": rounded(gap_duration),
#             "silence_duration": rounded(silence_duration)
#         }

#     # ---------------------------------------------------------
#     # 9. Recording-level intensity reference
#     # ---------------------------------------------------------

#     active_intensity = intensity_values[
#         np.isfinite(intensity_values)
#     ]

#     recording_intensity_median = (
#         float(np.median(active_intensity))
#         if len(active_intensity) else None
#     )

#     # ---------------------------------------------------------
#     # 10. Calculate features for each word
#     # ---------------------------------------------------------

#     acoustic_words = []

#     for i, word in enumerate(words):

#         start = word["start"]
#         end = word["end"]

#         if not word["valid_interval"]:
#             acoustic_words.append({
#                 **word,
#                 "acoustic": None,
#                 "quality": {
#                     "status": "invalid_or_zero_duration_interval"
#                 }
#             })
#             continue

#         # Restrict analysis to the word interval.
#         f0_mask = (
#             (pitch_times >= start) &
#             (pitch_times <= end)
#         )

#         f0_t = pitch_times[f0_mask]
#         f0 = pitch_values[f0_mask]

#         voiced = f0[np.isfinite(f0)]

#         voiced_ratio = (
#             len(voiced) / len(f0)
#             if len(f0) else 0.0
#         )

#         # F0 statistics.
#         f0_stats = summarize(voiced)

#         # Normalize pitch to speaker median.
#         if (
#             speaker_f0_median is not None
#             and len(voiced) > 0
#         ):
#             f0_st = 12 * np.log2(
#                 voiced / speaker_f0_median
#             )

#             f0_range_st = (
#                 12 * np.log2(np.max(voiced) / np.min(voiced))
#                 if np.min(voiced) > 0 else None
#             )

#             contour = get_contour(
#                 pitch_times,
#                 pitch_values,
#                 start,
#                 end,
#                 speaker_f0_median
#             )

#             slope = calculate_slope(
#                 pitch_times,
#                 pitch_values,
#                 start,
#                 end,
#                 speaker_f0_median
#             )

#         else:
#             f0_st = np.array([])
#             f0_range_st = None
#             contour = [None] * cfg["contour_points"]
#             slope = None

#         # Intensity statistics.
#         intensity_mask = (
#             (intensity_times >= start) &
#             (intensity_times <= end)
#         )

#         word_intensity = intensity_values[intensity_mask]

#         intensity_stats = summarize(word_intensity)

#         relative_intensity = None

#         if (
#             recording_intensity_median is not None
#             and intensity_stats["mean"] is not None
#         ):
#             relative_intensity = rounded(
#                 intensity_stats["mean"] -
#                 recording_intensity_median
#             )

#         # RMS statistics.
#         rms_mask = (
#             (rms_times >= start) &
#             (rms_times <= end)
#         )

#         word_rms = rms_values[rms_mask]

#         rms_stats = summarize(word_rms)

#         # Pause following this word.
#         next_start = (
#             words[i + 1]["start"]
#             if i + 1 < len(words)
#             else duration
#         )

#         pause = pause_after(end, next_start)

#         acoustic_words.append({
#             **word,

#             "pause_after": pause,

#             "acoustic": {
#                 "f0": {
#                     **f0_stats,
#                     "voiced_ratio": rounded(voiced_ratio, 3),
#                     "range_semitones": rounded(f0_range_st),
#                     "mean_semitones_from_speaker_median": (
#                         rounded(np.mean(f0_st))
#                         if len(f0_st) else None
#                     ),
#                     "slope_semitones_per_second": slope,
#                     "contour_semitones": contour
#                 },

#                 "intensity_db": {
#                     **intensity_stats,
#                     "relative_to_recording_median": relative_intensity
#                 },

#                 "rms": {
#                     "mean": rms_stats["mean"],
#                     "max": rms_stats["max"],
#                     "min": rms_stats["min"]
#                 }
#             },

#             "quality": {
#                 "status": "ok",
#                 "f0_reliable": (
#                     len(voiced) >= cfg["min_voiced_frames"]
#                     and voiced_ratio >= 0.3
#                 ),
#                 "voiced_frames": int(len(voiced)),
#                 "total_f0_frames": int(len(f0))
#             }
#         })

#     # ---------------------------------------------------------
#     # 11. Build expanded JSON
#     # ---------------------------------------------------------

#     result = {
#         "metadata": {
#             "audio_file": str(audio_path),
#             "transcription_file": str(whisper_json_path),
#             "duration": rounded(duration, 3),
#             "sample_rate": int(sample_rate),
#             "language": whisper.get("language"),
#             "text": whisper.get("text"),
#             "speaker_f0_median_hz": rounded(speaker_f0_median),
#             "recording_intensity_median_db": rounded(
#                 recording_intensity_median
#             ),
#             "analysis_frame_step_ms": round(step * 1000),
#             "pitch_method": "Praat autocorrelation",
#             "intensity_method": "Praat intensity",
#             "rms_method": "short-time RMS",
#             "silence_threshold_db": rounded(
#                 silence_threshold_db
#             )
#         },

#         "words": acoustic_words,

#         "config": cfg
#     }

#     # ---------------------------------------------------------
#     # 12. Save JSON
#     # ---------------------------------------------------------

#     if output_json_path is not None:
#         output_path = Path(output_json_path)
#         output_path.parent.mkdir(
#             parents=True,
#             exist_ok=True
#         )

#         with open(output_path, "w", encoding="utf-8") as f:
#             json.dump(
#                 result,
#                 f,
#                 ensure_ascii=False,
#                 indent=2
#             )

#     return result


