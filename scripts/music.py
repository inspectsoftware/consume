# /// script
# requires-python = "==3.13.*"
# dependencies = ["librosa==1.1.0", "music21==10.5.2", "numpy==2.5.5"]
# ///
import argparse
import subprocess
from pathlib import Path

import numpy as np

from common import emit, fail, user_path, work_dir

SR = 22050
NOTES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


def mmss(t: float) -> str:
    return f"{int(t // 60):02d}:{t % 60:04.1f}"


def estimate_key(chroma_mean: np.ndarray) -> tuple[str, float]:
    best = ("", -2.0)
    for tonic in range(12):
        for profile, mode in ((MAJOR, "major"), (MINOR, "minor")):
            r = float(np.corrcoef(chroma_mean, np.roll(profile, tonic))[0, 1])
            if r > best[1]:
                best = (f"{NOTES[tonic]} {mode}", r)
    return best[0], round(best[1], 3)


def chord_templates() -> tuple[list[str], np.ndarray]:
    names, rows = [], []
    for root in range(12):
        for suffix, intervals in (("", (0, 4, 7)), ("m", (0, 3, 7))):
            v = np.zeros(12)
            v[[(root + i) % 12 for i in intervals]] = 1
            names.append(NOTES[root] + suffix)
            rows.append(v / np.linalg.norm(v))
    return names, np.array(rows)


def audio(path: Path, out: Path) -> dict:
    import librosa

    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True)
    if raw.returncode:
        fail("could not decode audio")
    y = np.frombuffer(raw.stdout, np.float32).copy()
    if not y.size or float(np.abs(y).max()) < 1e-4:
        return {"empty": True}
    seconds = len(y) / SR
    tempo, beats = librosa.beat.beat_track(y=y, sr=SR)
    beat_times = librosa.frames_to_time(beats, sr=SR)
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR)
    key, key_r = estimate_key(chroma.mean(axis=1))
    rms = librosa.feature.rms(y=y)[0]
    db = librosa.amplitude_to_db(rms, ref=1.0)
    names, templates = chord_templates()
    sync = librosa.util.sync(chroma, beats, aggregate=np.median) if len(beats) > 1 else chroma
    energy = np.linalg.norm(sync, axis=0)
    scores = templates @ (sync / np.maximum(energy, 1e-9))
    labels = [names[i] if e > 0.1 else "N" for i, e in zip(scores.argmax(axis=0), energy)]
    times = np.concatenate([[0.0], beat_times]) if len(beats) > 1 else librosa.frames_to_time(np.arange(sync.shape[1]), sr=SR)
    chords = []
    for t, label in zip(times, labels):
        if not chords or chords[-1].split()[1] != label:
            chords.append(f"{mmss(float(t))} {label}")
    features = np.vstack([librosa.util.normalize(chroma, axis=0), librosa.util.normalize(librosa.feature.mfcc(y=y, sr=SR, n_mfcc=13), axis=1)])
    k = int(np.clip(seconds // 30, 2, 10))
    bounds = librosa.segment.agglomerative(features, k) if features.shape[1] > k else np.array([0])
    bound_times = librosa.frames_to_time(bounds, sr=SR)
    sections = []
    for i, start in enumerate(bound_times):
        end = bound_times[i + 1] if i + 1 < len(bound_times) else seconds
        lo, hi = librosa.time_to_frames([start, end], sr=SR)
        seg_key, _ = estimate_key(chroma[:, lo:max(hi, lo + 1)].mean(axis=1))
        sections.append({"start": mmss(float(start)), "end": mmss(float(end)), "loudness_db": round(float(db[lo:max(hi, lo + 1)].mean()), 1), "key": seg_key})
    centroid = librosa.feature.spectral_centroid(y=y, sr=SR)[0]
    onsets = librosa.onset.onset_detect(y=y, sr=SR)
    pics = {}
    for name, filt in (("spectrogram", "showspectrumpic=s=1400x600:legend=1:scale=log"), ("waveform", "showwavespic=s=1400x300:split_channels=0")):
        target = out / f"{name}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-lavfi", filt, "-frames:v", "1", str(target)])
        if target.exists():
            pics[name] = str(target)
    return {
        "seconds": round(seconds, 1), "tempo_bpm": round(60 * (len(beat_times) - 1) / float(beat_times[-1] - beat_times[0]), 1) if len(beat_times) > 2 else round(float(np.atleast_1d(tempo)[0]), 1), "beats": int(len(beats)),
        "key": key, "key_confidence": key_r, "chords_approximate": chords[:400], "sections": sections,
        "loudness_db": {"mean": round(float(db.mean()), 1), "max": round(float(db.max()), 1), "dynamic_range": round(float(np.percentile(db, 95) - np.percentile(db, 5)), 1)},
        "brightness_hz": round(float(centroid.mean())), "onsets_per_second": round(len(onsets) / seconds, 2), "images": pics,
    }


def score(path: Path) -> dict:
    from music21 import converter, tempo as m21tempo

    s = converter.parse(str(path))
    k = s.analyze("key")
    parts = []
    for p in s.parts:
        inst = p.getInstrument(returnDefault=True)
        notes = list(p.recurse().notes)
        pitches = [n.pitch.midi for n in p.recurse().getElementsByClass("Note")]
        parts.append({"name": p.partName or inst.instrumentName, "instrument": inst.instrumentName, "notes": len(notes), "range": [min(pitches), max(pitches)] if pitches else None})
    marks = [{"offset": float(m.offset), "bpm": m.number} for m in s.recurse().getElementsByClass(m21tempo.MetronomeMark)][:20]
    ts = s.recurse().getElementsByClass("TimeSignature")
    chords = s.chordify()
    by_measure = []
    for m in list(chords.recurse().getElementsByClass("Measure"))[:128]:
        names = [c.pitchedCommonName for c in m.recurse().getElementsByClass("Chord") if len(c.pitches) > 1]
        by_measure.append(f"{m.number}: {', '.join(list(dict.fromkeys(names))[:4]) or '-'}")
    melody = []
    if s.parts:
        for n in list(s.parts[0].recurse().notesAndRests)[:200]:
            melody.append(f"{n.measureNumber}:{n.nameWithOctave if n.isNote else ('rest' if n.isRest else '+'.join(p.nameWithOctave for p in n.pitches))}/{n.quarterLength}")
    return {
        "key": f"{k.tonic.name} {k.mode}", "key_confidence": round(k.correlationCoefficient, 3), "time_signatures": list(dict.fromkeys(t.ratioString for t in ts))[:5],
        "tempos": marks, "measures": len(chords.recurse().getElementsByClass("Measure")), "parts": parts, "chords_by_measure": by_measure,
        "first_part_notes": " ".join(melody), "quarter_length": float(s.duration.quarterLength),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--id", required=True)
    a = ap.parse_args()
    path = user_path(a.path)
    out = work_dir(a.id)
    is_score = path.suffix.lower() in (".mid", ".midi", ".musicxml", ".mxl", ".xml", ".abc", ".krn")
    emit({"ok": True, "kind": "score" if is_score else "audio", **(score(path) if is_score else audio(path, out))})


if __name__ == "__main__":
    main()
