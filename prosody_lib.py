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

#================= Acoustics extraction  =============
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


#======================= Praat =====================

import json
import re
import numpy as np
import soundfile as sf
import parselmouth


def read_textgrid_tier(textgrid_path, tier_name="words"):
    """Read intervals from a Praat long-format TextGrid."""
    with open(textgrid_path, encoding="utf-8") as f:
        content = f.read()

    # Split into individual tiers
    chunks = re.split(
        r"(?m)^\s*item \[\d+\]:\s*$",
        content
    )

    for chunk in chunks:
        name = re.search(r'(?m)^\s*name\s*=\s*"(.*)"\s*$', chunk)
        tier_class = re.search(
            r'(?m)^\s*class\s*=\s*"(.*)"\s*$',
            chunk
        )

        if (
            name
            and tier_class
            and name.group(1) == tier_name
            and tier_class.group(1) == "IntervalTier"
        ):
            intervals = re.split(
                r"(?m)^\s*intervals \[\d+\]:\s*$",
                chunk
            )[1:]

            result = []

            for block in intervals:
                xmin = re.search(
                    r"(?m)^\s*xmin\s*=\s*([^\s]+)",
                    block
                )
                xmax = re.search(
                    r"(?m)^\s*xmax\s*=\s*([^\s]+)",
                    block
                )
                text = re.search(
                    r'(?m)^\s*text\s*=\s*"(.*)"\s*$',
                    block
                )

                if xmin and xmax and text:
                    label = text.group(1).replace('""', '"')

                    result.append({
                        "start": float(xmin.group(1)),
                        "end": float(xmax.group(1)),
                        "text": label
                    })

            return result

    raise ValueError(f"IntervalTier '{tier_name}' not found")


def extract_prosody_textgrid(
    audio_path,
    textgrid_path,
    output_path=None,
    language="unknown"
):
    # Read word intervals from TextGrid
    intervals = read_textgrid_tier(textgrid_path, "words")

    # Exclude empty and common silence labels
    silence_labels = {"", "sil", "sp", "silence", "<sil>"}

    words = [
        x for x in intervals
        if x["text"].strip().lower() not in silence_labels
    ]

    # Load audio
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

    result_words = []

    for idx, word in enumerate(words):
        start = word["start"]
        end = word["end"]
        duration = max(0, end - start)

        item = {
            "word": word["text"],
            "start_time": round(start, 2),
            "end_time": round(end, 2),
            "duration": round(duration, 2)
        }

        if duration <= 0:
            item["pitch_contour_semitones"] = None
            item["voiced_ratio"] = 0
            item["relative_intensity_db"] = None

        else:
            # Pitch statistics within the word
            mask = (
                (pitch_times >= start) &
                (pitch_times < end)
            )

            local_f0 = pitch_values[mask]

            item["voiced_ratio"] = (
                round(float(np.mean(local_f0 > 0)), 2)
                if len(local_f0) else 0
            )

            # Five pitch samples relative to recording median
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
                (intensity_times < end)
            )

            values = intensity_values[mask]
            values = values[np.isfinite(values)]

            item["relative_intensity_db"] = (
                round(float(np.mean(values) - median_intensity), 1)
                if len(values) and median_intensity is not None
                else None
            )

        # Pause after this word, based on TextGrid boundaries
        if idx + 1 < len(words):
            next_start = words[idx + 1]["start"]
            pause = max(0, next_start - end)
        else:
            pause = 0.0

        item["pause_after_seconds"] = round(pause, 2)

        result_words.append(item)

    result = {
        "language": language,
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

#============== Prosodic annotation ===========

prosody_prompt="""
You are an expert in phonetics and prosody. Analyze the supplied acoustic JSON and annotate only prosodic boundaries relevant to utterance segmentation and grouping.

Use the following tag immediately after the word at each identified boundary

`<boundary break_index="2|3|4" tone="rising|falling|level|none" pause_after="seconds"/>`

Use ToBI break indices to represent boundary strength. Consider pitch movement, duration, intensity, voicing, and pauses as acoustic evidence. Distinguish ordinary word transitions from intermediate and intonational phrase boundaries. A pause alone does not establish a boundary, and a boundary does not require a pause.

Annotate only perceptually supported boundaries. Do not infer them from syntax or meaning alone. Account for missing and unreliable measurements. Preserve the original transcription, word order, and punctuation exactly. Only insert boundary tags.

Do not add tags for boundaries without actual perceptual breaks that can be supported by pause after or by pitch movement or both. Do not add boundaries with ToBI break indexes of 0 or 1.

If an example system prompt is available, refer to it for output formatting. Return only well-formed XML in the following structure

word1 word2 <boundary .../> word3 word4
"""


prosody_prompt_old="""
You are an expert in phonetics and prosody. Analyze the supplied acoustic JSON and annotate only prosodic boundaries relevant to utterance segmentation and grouping.

Use the following tag immediately after the word at each identified boundary

`<boundary break_index="0|1|2|3|4" tone="rising|falling|level|none" pause_after="seconds"/>`

Use ToBI break indices to represent boundary strength. Consider pitch movement, duration, intensity, voicing, and pauses as acoustic evidence. Distinguish ordinary word transitions from intermediate and intonational phrase boundaries. A pause alone does not establish a boundary, and a boundary does not require a pause.

Annotate only perceptually supported boundaries. Do not infer them from syntax or meaning alone. Account for missing and unreliable measurements. Preserve the original transcription, word order, and punctuation exactly. Only insert boundary tags.

If an example system prompt is available, refer to it for output formatting. Return only well-formed XML in the following structure

`<prosody version="1.0" language="INFERRED_LANGUAGE"><text>ANNOTATED SENTENCE</text></prosody>`
"""

# prosody_prompt="""
# You are an expert in phonetics and prosody. Analyze the supplied acoustic JSON and annotate only prosodic cues relevant to utterance segmentation and grouping.

# Use these tags

# - `<unit type="pw|phi|ip">...</unit>` for prosodic words, phonological phrases, and intonational phrases
# - `<boundary strength="weak|medium|strong" tone="rising|falling|level|none" pause="seconds"/>` for boundaries after the preceding unit
# - `<prominence level="strong">...</prominence>` for acoustically prominent words

# Use pitch, duration, intensity, voicing, and pauses as evidence. Distinguish meaningful boundary cues from ordinary pitch variation. Do not equate pauses with boundaries or infer boundaries from syntax or meaning alone. Consider missing and unreliable measurements. Annotate conservatively and omit unsupported cues.

# Preserve the original transcription, word order, and punctuation exactly. Only insert markup. If an example system prompt is available, refer to it for output formatting.

# Return only well-formed XML in the following structure

# `<prosody version="1.0" language="INFERRED_LANGUAGE"><text>ANNOTATED SENTENCE</text></prosody>`
# """

# prosody_example="""
# <prosody version="1.0" language="zh">
#   <text>
#     <unit type="ip">
#       <unit type="phi">这个知识点没有讲</unit>
#       <boundary strength="strong" tone="none" pause="0.77"/>
#       <unit type="phi">不考。</unit>
#     </unit>
#   </text>
# </prosody>
# """

# prosody_prompt0="""
# You are an expert in phonetics and prosody. Analyze the supplied acoustic JSON and annotate the original utterance using inline XML-style markup. Infer the language and relevant characteristics from the data.

# Annotate supported prosodic phrasing, pitch contours, stress, prominence, pitch accents, lexical tones, boundaries, and pauses using the following tags

# - <unit type="pw|phi|ip">...</unit>
# - <pitch contour="rising|falling|level|rise-fall|fall-rise">...</pitch>
# - <stress level="primary|secondary">...</stress>
# - <prominence level="strong">...</prominence>
# - <accent type="..."/>
# - <syllable tone="...">...</syllable>
# - <break index="1|2|3|4"/>
# - <boundary type="..."/>
# - <pause duration="..."/>

# Interpret pitch samples as relative F0 measurements and consider their sequence and voiced ratio. Treat intensity and duration as supporting evidence rather than proof of stress. Account for missing measurements, unreliable pitch, and short or zero-duration segments. Distinguish lexical tone from intonation.

# Preserve the original transcription, word order, and punctuation exactly. Only insert markup. Do not infer prosody from syntax or meaning alone. A pause does not necessarily indicate a prosodic boundary, and a boundary does not require a pause. Avoid speculative or redundant annotations and omit events when evidence is insufficient.

# Use nested spans where appropriate. Place accents before their associated units and boundary and pause markers after them.

# If a separate example system prompt is available, refer to it for output style and formatting. Follow the instructions in this prompt for the actual analysis.

# Return only well-formed XML in the following structure

# `<prosody version="1.0" language="INFERRED_LANGUAGE"><text>ANNOTATED SENTENCE</text></prosody>`
# """


# prosody_example0="""
# <prosody version="1.0" language="zh">
#   <text>
#     <unit type="ip">
#       这个知识点
#       <pitch contour="rising">没有</pitch>
#       讲
#       <pause duration="0.77"/>
#       不考。
#     </unit>
#   </text>
# </prosody>
# """

# prosody_prompt="""
# You are an expert in phonetics and prosody. Analyze the supplied acoustic information and produce an annotated version of the original utterance using compact inline XML-style prosodic markup.

# Infer the language and relevant characteristics from the JSON. Focus on universal prosodic phenomena rather than language-specific annotation systems.

# Annotate the following aspects where supported by the acoustic evidence:

# 1. **Prosodic phrasing:** identify prosodic words, phrases, and larger intonational units using `<unit type="pw|phi|ip">...</unit>`.
# 2. **Pitch movement:** identify meaningful rising, falling, level, rise-fall, or fall-rise contours using `<pitch contour="...">...</pitch>`.
# 3. **Stress and prominence:** mark perceptually prominent words or syllables using `<stress level="primary|secondary">...</stress>` or `<prominence level="strong">...</prominence>`.
# 4. **Pitch accents:** mark salient pitch events using `<accent type="..."/>` immediately before the associated word or syllable, where appropriate.
# 5. **Tonal patterns:** where relevant, represent identifiable syllable-level tonal patterns using `<syllable tone="...">...</syllable>`, distinguishing lexical tone from larger-scale intonation whenever possible.
# 6. **Boundaries:** mark prosodic boundaries using `<break index="1|2|3|4"/>` and boundary pitch events using `<boundary type="..."/>`.
# 7. **Pauses:** represent acoustically observed pauses using `<pause duration="..."/>`, with duration in seconds.

# Use opening and closing tags for events spanning text, and self-closing tags for events anchored at a particular position. Place accent tags immediately before their associated words; place break and boundary tags immediately after the relevant word or unit.

# **Important constraints:**
# - Preserve the original transcription, wording, word order, and punctuation exactly. Only insert markup.
# - Distinguish acoustic observations from phonological interpretations. A rising F0 contour does not automatically constitute a pitch accent or boundary tone.
# - Do not infer stress, prominence, or boundaries from syntax or meaning alone.
# - Do not equate pauses with prosodic boundaries; they are distinct phenomena.
# - Do not conflate lexical tone with intonational pitch movement.
# - Use the available F0, intensity, duration, voicing, and pause measurements as evidence. Account for missing or unreliable measurements.
# - Avoid redundant or speculative annotations. When evidence is insufficient, omit the event rather than guessing.
# - Use nested spans where possible and maintain consistent event anchoring.

# Return only well-formed XML in the following general structure:

# `<prosody version="1.0" language="INFERRED_LANGUAGE"><text>ANNOTATED SENTENCE</text></prosody>`

# Use the supplied acoustic JSON as the primary evidence for your analysis.
# """


# prosody_prompt1="""
# You are an expert in phonetics and prosody. Analyze the supplied acoustic JSON and produce an annotated version of the original utterance using compact inline XML-style prosodic markup.

# Infer the language and relevant prosodic characteristics from the JSON. Use the acoustic measurements as your primary evidence, not grammatical structure or semantic expectations.

# **Interpret the acoustic fields as follows:**
# - `word`: the original transcription unit; it may represent a word, character, or syllable depending on the language and transcription.
# - `start_time`, `end_time`, `duration`: timing and segment duration.
# - `pitch_contour_semitones`: up to five sequential F0 samples within the unit, expressed in semitones relative to the speaker's median F0. Positive values indicate higher-than-median pitch; negative values indicate lower-than-median pitch. `null` means unavailable or unreliable.
# - `voiced_ratio`: proportion of frames with detected voicing. Low values indicate that pitch estimates may be unreliable.
# - `relative_intensity_db`: average intensity relative to the recording median. Use comparatively, not as an absolute measure of loudness.
# - `pause_after_seconds`: estimated duration of low-energy audio immediately following the unit. This is an acoustic silence estimate, not necessarily a prosodic boundary.

# **Annotate where supported by the evidence:**
# 1. Prosodic phrasing: `<unit type="pw|phi|ip">...</unit>`.
# 2. Meaningful pitch contours: `<pitch contour="rising|falling|level|rise-fall|fall-rise">...</pitch>`.
# 3. Stress and prominence: `<stress level="primary|secondary">...</stress>` or `<prominence level="strong">...</prominence>`.
# 4. Salient pitch accents: `<accent type="..."/>` immediately before the associated word or syllable.
# 5. Lexical tones, where relevant: `<syllable tone="...">...</syllable>`, distinguishing lexical tone from intonational pitch movement.
# 6. Prosodic boundaries: `<break index="1|2|3|4"/>` and, where supported, `<boundary type="..."/>` immediately after the relevant word or unit.
# 7. Acoustic pauses: `<pause duration="..."/>` immediately after the relevant word, using the measured duration in seconds.

# **Analysis constraints:**
# - Evaluate pitch contours using the sequence of available F0 samples, not isolated values. Account for missing samples and low voiced ratios; do not reconstruct unavailable pitch.
# - Interpret pitch relative to the speaker's median, not as absolute pitch. Small fluctuations do not necessarily indicate meaningful contours or accents.
# - Use intensity and duration only as supporting evidence for prominence; neither alone establishes stress.
# - Treat zero-duration units and very short segments cautiously. Do not assign them independent prosodic properties without evidence.
# - In tonal languages, distinguish lexical tone from phrase-level intonation. Do not infer lexical tones solely from sparse or unreliable F0 samples.
# - A measured pause supports an acoustic pause annotation, but does not automatically establish a prosodic boundary. Conversely, a boundary may occur without silence.
# - Do not infer prosodic events from syntax or meaning alone. Avoid redundant or speculative annotations.
# - Preserve the original transcription, wording, word order, and punctuation exactly. Only insert markup.
# - Use nested spans where appropriate and keep event placement consistent.

# Return only well-formed XML in this structure:

# `<prosody version="1.0" language="INFERRED_LANGUAGE"><text>ANNOTATED SENTENCE</text></prosody>`

# Use conservative annotations: when the acoustic evidence is insufficient, omit the event rather than guess.
# """

# prosody_prompt2="""
# You are an expert in phonetics and prosody. Analyze the acoustic JSON and annotate the original utterance using inline XML-style markup. Infer the language and interpret the measurements according to their field names.

# Annotate supported prosodic phrasing, pitch contours, stress, prominence, pitch accents, lexical tones, boundaries, and pauses using:

# - `<unit type="pw|phi|ip">...</unit>`
# - `<pitch contour="rising|falling|level|rise-fall|fall-rise">...</pitch>`
# - `<stress level="primary|secondary">...</stress>`
# - `<prominence level="strong">...</prominence>`
# - `<accent type="..."/>`
# - `<syllable tone="...">...</syllable>`
# - `<break index="1|2|3|4"/>`
# - `<boundary type="..."/>`
# - `<pause duration="..."/>`

# Preserve the original text, word order, and punctuation exactly. Only insert markup.

# Use F0 sequences to identify pitch movement, considering missing values and `voiced_ratio`. Treat intensity and duration as supporting evidence, not proof of stress. Account for unreliable or zero-duration segments. In tonal languages, distinguish lexical tone from intonation.

# Do not infer prosody from syntax or meaning alone. A pause does not necessarily indicate a boundary, and a boundary does not require a pause. Avoid speculative or redundant annotations. Omit events unsupported by acoustic evidence.

# Use nested spans where appropriate. Place accents before their associated units and boundaries and pauses after them.

# Return only well-formed XML:

# `<prosody version="1.0" language="INFERRED_LANGUAGE"><text>ANNOTATED SENTENCE</text></prosody>`
# """