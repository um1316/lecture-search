"""Optional narration: ElevenLabs text-to-speech for solution videos.

Silent by default — nothing here runs unless you opt in. The key comes from
ELEVENLABS_API_KEY (never stored); voice and language are ELEVENLABS_VOICE_ID
and ELEVENLABS_LANG (default "he"). manimgx caches every spoken line in
`voice/` beside the scene file, keyed by its text, so a re-render spends no
credits; only new or changed lines are spoken.

    python -m solution_videos.voice check    # credits left, available models and voices
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

import manimgx as m

API = "https://api.elevenlabs.io/v1"
MODEL = os.environ.get("ELEVENLABS_MODEL", "eleven_v3")
VOICE_ID = os.environ.get("ELEVENLABS_VOICE_ID", "")
LANG = os.environ.get("ELEVENLABS_LANG", "he")


LINES = Path(__file__).parent / "voice_lines"  # one mp3 per spoken line, named by its text


def line_file(text: str) -> Path:
    return LINES / f"{hashlib.sha1(text.encode()).hexdigest()[:16]}.mp3"


def spoken(module_names: list[str]) -> list[str]:
    """Every line the given scene modules will say, in order (question, steps, answer)."""
    from solution_videos.join import scene_of
    out = []
    for name in module_names:
        scene = scene_of(name)
        out.append(getattr(scene, "QUESTION_SAY", ""))
        out += [s.say or s.explain for s in scene.part.steps]
        out.append(getattr(scene, "ANSWER_SAY", ""))
    return [t for t in out if t]


def _request(path: str, body: dict | None = None) -> bytes:
    key = os.environ.get("ELEVENLABS_API_KEY")
    if not key:
        raise RuntimeError("set ELEVENLABS_API_KEY first")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(API + path, data=data, method="POST" if body else "GET",
                                 headers={"xi-api-key": key, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def elevenlabs(text: str) -> m.Speech:
    """A manimgx voice: Hebrew text → mp3 (word timings estimated by manimgx)."""
    if not VOICE_ID:
        raise RuntimeError("set ELEVENLABS_VOICE_ID (see: python -m solution_videos.voice check)")
    audio = _request(f"/text-to-speech/{VOICE_ID}?output_format=mp3_44100_128",
                     {"text": text, "model_id": MODEL, "language_code": LANG})
    return m.Speech(audio, text=text)


def check() -> None:
    sub = json.loads(_request("/user/subscription"))
    print(f"plan {sub.get('tier')}: {sub.get('character_count')} / "
          f"{sub.get('character_limit')} credits used")
    for model in json.loads(_request("/models")):
        langs = {lang.get("language_id") for lang in model.get("languages", [])}
        if LANG in langs:
            print(f"model {model['model_id']} speaks Hebrew (cost x{model.get('token_cost_factor')})")
    for v in json.loads(_request("/voices")).get("voices", [])[:40]:
        labels = v.get("labels") or {}
        print(f"voice {v['voice_id']}  {v['name']}  {labels.get('gender', '')} "
              f"{labels.get('accent', '')} {labels.get('language', '')}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["check"]:
        check()
    elif sys.argv[1:2] == ["missing"]:  # lines still to generate (e.g. with the ElevenLabs plugin)
        todo = [{"file": line_file(t).name, "text": t} for t in spoken(sys.argv[2:])
                if not line_file(t).exists()]
        print(json.dumps(todo, ensure_ascii=False, indent=1))
        print(f"{len(todo)} lines, {sum(len(x['text']) for x in todo)} characters", file=sys.stderr)
    else:
        print(__doc__)
