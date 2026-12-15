# Solution videos

Silent, step-by-step animated videos for one homework part each (Manim),
with a chaptered join per problem set.

## Pipeline — no LLM, no agent, at any step

```
part.json (data/example.json)
  -> math check   mathcheck.enforce   SymPy: every step verified, wrong math cannot ship
  -> duration     model.planned_duration  stops above 360s
  -> storyboard   manimgx inspect
  -> render       manimgx render (1920x1080, 30fps)
  -> join         ffmpeg concat + one chapter per part (join.py)
```

Authoring a part is writing a JSON file (same fields as `model.Part`/`Step` — see
`data/example.json` and `data.py` for the schema). Nothing in this pipeline calls
an LLM or any hosted AI:

- The math checker is SymPy, local and deterministic. Timeouts / unsupported
  equations are reported as "unknown", never as "correct".
- Rendering is Manim + ffmpeg, local.
- Narration is optional (`voice.py`, ElevenLabs, key from env, off by default).
  Hand-written `PartScene` classes still work, but are not required.

## Usage

```bash
python -m solution_videos.build solution_videos/data/example.json --check-only   # math + duration, no render
python -m solution_videos.build solution_videos/data/example.json out/PS01/Q1a.mp4
python -m solution_videos.join out/PS01 out/PS01/PS01.mp4 \
    solution_videos/data/Q1a.json solution_videos/data/Q1b.json
```

Steps support `explain`, `tex` (LaTeX), `highlight`, `reminder`, `sym` + `kind`
(`equiv`/`fact` for checking), `say` (narration line), and `diagram`
(a method name on your scene subclass, for hand-drawn figures).

Tests: `pytest solution_videos/tests/ -q` (math checker + data loading need no GPU;
rendering needs `manimgx`).
