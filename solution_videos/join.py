"""Join a problem set's part videos into one video with a chapter per part.

Run from main-script/:
    python -m solution_videos.join <ps_dir> <out.mp4> <module> [<module> ...]
e.g. python -m solution_videos.join solution_videos/out/micro2/PS01 \
         solution_videos/out/micro2/PS01/PS01.mp4 \
         solution_videos.scripts.micro2_ps01.q1a solution_videos.scripts.micro2_ps01.q1b

Each source (module or .json part spec) holds one part; its video is
<ps_dir>/<SceneClass>.mp4 for modules, <ps_dir>/<stem>.mp4 for JSON specs.
Parts are joined in the order given and re-encoded (stream copy left non-monotonic DTS
at part boundaries),
with one chapter per part titled "Question N Part X · title".
"""
from __future__ import annotations

import importlib
import subprocess
import sys
import tempfile
from pathlib import Path

from solution_videos.kit import PartScene
from solution_videos.render import video_seconds


def scene_of(source: str) -> type[PartScene]:
    """PartScene subclass for a module name, or a scene built from a JSON part spec
    (solution_videos.data). JSON scenes are named after the file stem, so their
    video is <ps_dir>/<stem>.mp4 (python -m solution_videos.build <spec>.json <that>)."""
    if source.endswith(".json"):
        from solution_videos.data import load_part
        stem = Path(source).stem
        return type(f"{stem[0].upper() + stem[1:]}Built", (PartScene,),
                    {"part": load_part(source)})
    module = importlib.import_module(source)
    scenes = [obj for obj in vars(module).values()
              if isinstance(obj, type) and issubclass(obj, PartScene) and obj is not PartScene]
    if len(scenes) != 1:
        raise ValueError(f"{source}: expected one PartScene subclass, found {len(scenes)}")
    return scenes[0]


def chapter_title(part) -> str:
    if getattr(part, "header", None):
        return part.header
    where = f"Question {part.question} Part {part.part}" if part.part else f"Question {part.question}"
    return f"{where} · {part.title}"


def _escape(text: str) -> str:
    for ch in "\\=;#\n":
        text = text.replace(ch, "\\" + ch)
    return text


def ffmetadata(chapters: list[tuple[str, float]]) -> str:
    """An ffmetadata file with one [CHAPTER] per (title, seconds), back to back (ms)."""
    lines = [";FFMETADATA1"]
    start = 0
    for title, seconds in chapters:
        end = start + round(seconds * 1000)
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={start}", f"END={end}",
                  f"title={_escape(title)}"]
        start = end
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):  # Hebrew titles on a cp1252 console
        stream.reconfigure(errors="replace")
    if len(argv) < 3:
        print(__doc__)
        return 2
    ps_dir, out = Path(argv[0]).resolve(), Path(argv[1]).resolve()
    videos, chapters = [], []
    for module_name in argv[2:]:
        scene = scene_of(module_name)
        video = ps_dir / f"{scene.__name__}.mp4"
        if not video.exists():
            print(f"missing part video: {video}")
            return 1
        videos.append(video)
        chapters.append((chapter_title(scene.part), video_seconds(video)))

    with tempfile.TemporaryDirectory() as tmp:
        listing = Path(tmp) / "list.txt"
        listing.write_text("".join(f"file '{v.as_posix()}'\n" for v in videos), encoding="utf-8")
        meta = Path(tmp) / "chapters.txt"
        meta.write_text(ffmetadata(chapters), encoding="utf-8")
        out.unlink(missing_ok=True)
        done = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
             "-i", str(meta), "-map", "0:v", "-map", "0:a?", "-map_metadata", "1", "-map_chapters", "1",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "128k",  # narrated parts (mix silent + narrated: narrate all)
             "-r", "30", str(out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0 or not out.exists():
        print(done.stderr)
        return done.returncode or 1
    total = video_seconds(out)
    print(f"joined {len(videos)} parts: {out} ({total:.1f} s)")
    for title, seconds in chapters:
        print(f"  {seconds:6.1f} s  {title}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
