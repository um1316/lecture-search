"""Most lectures are given twice a week (two groups). Find the recordings that are the same lecture and pick
the one with the clearest audio and transcript, so search plays that one.

Twins are found by content, not by title: two recordings are twins when most of what is said in one is also
said in the other (differently-scheduled tutorial groups can be separate sessions; untitled tutorials can form pairs).

Quality of each recording:
- noise: share of its words that appear in no other lecture of the course. Its twin says the same things, so
  words nobody else says are mostly speech-recognition mistakes. The main signal.
- repeats: share of captions that repeat the one before (the recogniser getting stuck on bad audio).
- coverage: share of the video with captions (a recording that cut out loses here).
- snr: loudness of speech over the background noise floor, in dB, from the audio itself.

Usage:
    python lecture_quality.py        # print the twins and which copy is used
"""
import collections
import languages
import json
import math
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import av
import numpy as np

import screen_index

QUALITY_DIR = os.path.join(screen_index.CACHE_DIR, "quality")
VERSION = 3
TWIN_MATCH = 0.75     # a passage "is said in the other recording" above this meaning similarity
TWIN_SHARE = 0.35     # twins share at least this much of their passages, both ways,
TWIN_MARGIN = 2.0     # ... at least twice as much as either shares with any other recording, and are each
                      # other's best match. Measured: twins share 0.47-0.86, other pairs at most 0.31.
SAMPLES = 20          # stretches of audio measured per video (spread over its length)
SAMPLE_SECONDS = 20
VERDICTS = os.path.join(QUALITY_DIR, "verdicts.json")
HEBREW_WORD = languages.compile_pattern("hebrew_word", r"[\u05d0-\u05ea]{3,}")  # 3+ letter words in the pack script


def measure_audio(video: str):
    """(snr, duration): speech level (loud frames) over the noise floor (quiet frames), in dB, from 8 kHz mono
    audio of SAMPLES stretches spread over the video (the whole file takes minutes to decode)."""
    energies = []
    with av.open(video) as container:
        duration = container.duration / av.time_base if container.duration else 0.0
        if not container.streams.audio or not duration:
            return 0.0, duration
        stream = container.streams.audio[0]
        for at in np.linspace(duration * .03, duration * .97 - SAMPLE_SECONDS, SAMPLES):
            container.seek(int(at * av.time_base), stream=None)
            resampler = av.AudioResampler(format="s16", layout="mono", rate=8000)
            pieces, got = [], 0
            for frame in container.decode(stream):
                for out in resampler.resample(frame):
                    pieces.append(out.to_ndarray().ravel().astype(np.float32))
                    got += pieces[-1].size
                if got >= 8000 * SAMPLE_SECONDS:
                    break
            samples = np.concatenate(pieces) if pieces else np.zeros(0, np.float32)
            whole = samples.size // 400 * 400  # 50 ms frames
            if whole:
                energies.append((samples[:whole].reshape(-1, 400) ** 2).mean(axis=1))
    if not energies:
        return 0.0, duration
    e = np.concatenate(energies) + 1e-3
    return float(10 * math.log10(np.percentile(e, 90) / np.percentile(e, 15))), duration


def cache_path(video: str) -> str:
    import hashlib
    key = f"{VERSION}|{os.path.basename(video)}|{os.path.getsize(video)}"
    return os.path.join(QUALITY_DIR, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


def audio_quality(video: str):
    try:
        with open(cache_path(video), encoding="utf-8") as f:
            saved = json.load(f)
            return saved["snr"], saved["duration"]
    except (OSError, ValueError, KeyError):
        pass
    snr, duration = measure_audio(video)
    os.makedirs(QUALITY_DIR, exist_ok=True)
    with open(cache_path(video), "w", encoding="utf-8") as f:
        json.dump({"snr": snr, "duration": duration}, f)
    return snr, duration


def transcript_quality(lectures):
    """noise, repeats and coverage for each lecture ({cues, course}), measured against its own course."""
    vocab = collections.defaultdict(collections.Counter)  # course -> word -> number of lectures using it
    words_of = []
    for lecture in lectures:
        words = HEBREW_WORD.findall(" ".join(c[2] for c in lecture["cues"]))
        words_of.append(words)
        vocab[lecture["course"]].update(set(words))
    out = []
    for lecture, words in zip(lectures, words_of):
        cues = lecture["cues"]
        lonely = sum(vocab[lecture["course"]][w] == 1 for w in words)
        repeats = sum(a[2] == b[2] for a, b in zip(cues, cues[1:]))
        spoken = sum(c[1] - c[0] for c in cues)
        out.append({"noise": lonely / max(len(words), 1), "repeats": repeats / max(len(cues), 1),
                    "coverage": min(1.0, spoken / max(cues[-1][1], 1))})
    return out


def twins(lectures, passages, vectors):
    """Groups of lecture numbers that are recordings of the same lecture."""
    by_lecture = collections.defaultdict(list)
    for i, p in enumerate(passages):
        by_lecture[p[0]].append(i)
    share = {}
    numbers = sorted(by_lecture)
    for a in numbers:
        for b in numbers:
            if a < b and lectures[a]["course"] == lectures[b]["course"]:
                sims = vectors[by_lecture[a]] @ vectors[by_lecture[b]].T
                ab = (sims.max(axis=1) >= TWIN_MATCH).mean()
                ba = (sims.max(axis=0) >= TWIN_MATCH).mean()
                share[a, b] = min(ab, ba)
    def ranked(n):
        return sorted(((s, b if a == n else a) for (a, b), s in share.items() if n in (a, b)), reverse=True)
    pairs = []
    for a in numbers:
        mine = ranked(a)
        if not mine or mine[0][0] < TWIN_SHARE:
            continue
        b = mine[0][1]
        theirs = ranked(b)
        second = max(mine[1][0] if len(mine) > 1 else 0, theirs[1][0] if len(theirs) > 1 else 0)
        if a < b and theirs[0][1] == a and mine[0][0] >= TWIN_MARGIN * second:
            pairs.append([a, b])
    return pairs, share


TWIN_GAP = 4.0        # skip one day's recording only when it scores this far below the other day's


def score(q) -> float:
    """Higher is better: 1 point is 1% fewer unknown words, 10% more of the video captioned, or ~3 dB."""
    return -100 * q["noise"] + 10 * q["coverage"] + 0.3 * q["snr"] - 50 * q["repeats"]


def problems(q, course, has_twin: bool):
    """Why a recording is really bad on its own, compared with the other recordings of its course.
    The only recording of a lecture is dropped only when its transcript is unusable: noisy audio with a
    readable transcript is still worth searching."""
    found = []
    if q["coverage"] < (0.35 if has_twin else 0.3):
        found.append(f"captions cover only {q['coverage']:.0%} of the video (silent or cut off)")
    if q["repeats"] > (0.15 if has_twin else 0.2):
        found.append(f"{q['repeats']:.0%} of the captions repeat (the recogniser got stuck)")
    if q["noise"] > (2.5 if has_twin else 3) * course["noise"]:
        found.append(f"transcript garbled: {q['noise']:.1%} unknown words, course median {course['noise']:.1%}")
    if has_twin and q["snr"] < course["snr"] - 15:
        found.append(f"very noisy audio: {q['snr']:.0f} dB, course median {course['snr']:.0f} dB")
    return found


def judge(lectures, passages, vectors, workers: int = 6):
    """{lecture number: reasons} for recordings too bad to use; everything else is kept, both days included.
    Also returns every recording's measurements and the twin pairs, for the report."""
    pairs, _ = twins(lectures, passages, vectors)
    twin_of = {a: b for a, b in pairs} | {b: a for a, b in pairs}
    quality = transcript_quality(lectures)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for n, (snr, duration) in enumerate(pool.map(lambda l: audio_quality(l["path"]), lectures)):
            spoken = sum(c[1] - c[0] for c in lectures[n]["cues"])
            quality[n].update(snr=snr, coverage=min(1.0, spoken / duration) if duration else quality[n]["coverage"])
    medians = {}
    for course in {l["course"] for l in lectures}:
        mine = [q for q, l in zip(quality, lectures) if l["course"] == course]
        medians[course] = {k: float(np.median([q[k] for q in mine])) for k in ("noise", "snr")}
    skip = {}
    for n, lecture in enumerate(lectures):
        found = problems(quality[n], medians[lecture["course"]], n in twin_of)
        if found:
            skip[n] = found
    for a, b in pairs:
        worse, better = sorted((a, b), key=lambda n: score(quality[n]))
        gap = score(quality[better]) - score(quality[worse])
        if gap >= TWIN_GAP:
            skip.setdefault(worse, []).append(
                f"much worse than the other day's recording (score {score(quality[worse]):.1f} vs "
                f"{score(quality[better]):.1f}: unknown words {quality[worse]['noise']:.1%} vs "
                f"{quality[better]['noise']:.1%}, audio {quality[worse]['snr']:.0f} vs {quality[better]['snr']:.0f} dB)")
        if a in skip and b in skip:  # never drop both recordings of a lecture
            skip.pop(better)
    save_verdicts({lectures[n]["path"]: reasons for n, reasons in skip.items()})
    return skip, quality, pairs


def save_verdicts(verdicts):
    os.makedirs(QUALITY_DIR, exist_ok=True)
    with open(VERDICTS + ".part", "w", encoding="utf-8") as f:
        json.dump(verdicts, f, ensure_ascii=False, indent=1)
    os.replace(VERDICTS + ".part", VERDICTS)


def skipped_paths():
    """Recordings judged too bad by the last run (chapters.py doesn't spend time on them)."""
    try:
        with open(VERDICTS, encoding="utf-8") as f:
            return set(json.load(f))
    except (OSError, ValueError):
        return set()


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    import lecture_search
    lecture_search.chapter_index.load = lambda path: []  # not needed here
    library = lecture_search.Library(lecture_search.SEMESTER_DIR, lecture_search.load_model(), judge_quality=False)
    skip, quality, pairs = judge(library.lectures, library.passages, library.vectors)
    twin_of = {a: b for a, b in pairs} | {b: a for a, b in pairs}
    for n, lecture in enumerate(library.lectures):
        q = quality[n]
        mark = "SKIP" if n in skip else "use "
        twin = f"  (twin: {library.lectures[twin_of[n]]['title'][:40]})" if n in twin_of else ""
        print(f"{mark} noise {q['noise']:.3f} repeats {q['repeats']:.3f} coverage {q['coverage']:.2f} "
              f"snr {q['snr']:4.1f}  {lecture['title'][:55]}{twin}")
        for reason in skip.get(n, []):
            print(f"       - {reason}")


if __name__ == "__main__":
    main()
