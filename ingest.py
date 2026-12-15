"""Check that course material is laid out the way the pipeline expects — for any university, or none.

The search/prep layer is already generic: it scans <courses_dir>/<course>/ for
a ``lectures`` sub-folder (videos + subtitle sidecars) and problem-set PDFs in
week folders. This tool just verifies that layout and reports what it found,
so "bring your own course" is a file-copying task, not a code-reading task.

Expected layout (one folder per course, any name):

    <courses_dir>/
      My Course/
        lectures/            one video per recording + a .srt/.vtt sidecar
          Lecture 01.mp4
          Lecture 01.srt     (any language; missing subtitles are flagged, not fatal —
                              videos without them simply can't be searched by speech)
          Lecture 02.mp4
        week-01/             (or "Week 1" - all recognised, any case)
          PS_01.pdf          problem set (PS + number; *_SOL.pdf is treated as a solution
                             and never shown in the UI)
          slides.pdf         optional; slides are OCR'd for screen search
        week-02/
          PS_02.pdf

Usage:
    python ingest.py                 # scan LECTURE_COURSES_DIR / config.json courses_dir
    python ingest.py --check         # exit 1 if no searchable course is found (for scripts)
    python ingest.py --root PATH     # scan a different folder
"""
from __future__ import annotations

import argparse
import os
import re
import sys

import config
import languages

# Mirrors of the patterns the prep pipeline uses (kept local so this checker stays
# dependency-free: importing homework.py would pull in the downloader's selenium).
PROBLEM_SET = re.compile(r"PS[ _]?\d", re.I)
SOLUTION = languages.compile_pattern("solution", "solution", re.I)
WEEK = languages.WEEK

LAYOUT = """\
Expected layout:
  <courses_dir>/<Course>/lectures/   videos + .srt/.vtt sidecars
  <courses_dir>/<Course>/week-01/    PS_01.pdf problem sets, slides.pdf (optional)
  (week folders may be named "week-01" or "Week 1")
"""


def scan_course(course_dir: str) -> dict:
    """What one course folder contains, in pipeline terms."""
    lectures_dir = os.path.join(course_dir, "lectures")
    videos, with_subs, without_subs = [], [], []
    if os.path.isdir(lectures_dir):
        for name in sorted(os.listdir(lectures_dir)):
            path = os.path.join(lectures_dir, name)
            if os.path.isfile(path) and os.path.splitext(name)[1].lower() in config.VIDEO_EXTS:
                videos.append(name)
                (with_subs if config.find_subtitle(path) else without_subs).append(name)
    sets, weeks = [], set()
    for folder, _, files in os.walk(course_dir):
        m = WEEK.search(os.path.relpath(folder, course_dir).split(os.sep)[0])
        if m:
            weeks.add(int(m.group(1)))
        for name in sorted(files):
            if name.lower().endswith(".pdf") and PROBLEM_SET.search(name) and not SOLUTION.search(name):
                sets.append(os.path.relpath(os.path.join(folder, name), course_dir))
    return {"videos": videos, "with_subs": with_subs, "without_subs": without_subs,
            "problem_sets": sets, "weeks": sorted(weeks)}


def scan(root: str) -> dict:
    """{course_name: scan_course(...)} for every course folder under root."""
    out = {}
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if os.path.isdir(path) and os.path.isdir(os.path.join(path, "lectures")):
            out[name] = scan_course(path)
    return out


def report(root: str) -> int:
    """Print the scan; return the number of searchable courses (videos with subtitles)."""
    print(f"Courses dir: {root}")
    print()
    if not os.path.isdir(root):
        print(f"  ! Not found. Create it and add one folder per course:\n\n{LAYOUT}")
        return 0
    found = scan(root)
    if not found:
        print("  ! No course folders found (a course needs a lectures\\ sub-folder).\n")
        print(LAYOUT)
        return 0
    searchable = 0
    for course, info in found.items():
        print(f"  {course}")
        print(f"    lectures:     {len(info['videos'])} video(s), "
              f"{len(info['with_subs'])} with subtitles"
              + (f", {len(info['without_subs'])} WITHOUT (unsearchable by speech)" if info["without_subs"] else ""))
        for name in info["without_subs"]:
            print(f"      - {name}  <- add a .srt/.vtt sidecar to make it searchable")
        print(f"    problem sets: {len(info['problem_sets'])}"
              + (f"  (weeks: {', '.join(map(str, info['weeks']))})" if info["weeks"] else ""))
        if info["with_subs"]:
            searchable += 1
    print()
    print("  Next: run prepare.py (indexing), then search.bat." if searchable
          else "  ! Nothing searchable yet: every video needs a subtitle sidecar.")
    return searchable


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=config.COURSES_DIR, help="courses dir to scan")
    ap.add_argument("--check", action="store_true", help="exit 1 unless ≥1 searchable course")
    args = ap.parse_args(argv)
    n = report(args.root)
    return 1 if (args.check and n == 0) else 0


if __name__ == "__main__":
    sys.exit(main())
