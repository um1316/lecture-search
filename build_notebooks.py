"""Build NotebookLM notebooks from the downloaded course material.

For every course folder in SEMESTER_DIR it keeps:
  * one notebook per week  - that week's lecture + practice transcripts
  * one notebook per course - all transcripts (one merged source per week) + the Moodle files

Only new or changed material is uploaded; what was uploaded is remembered in notebooklm_state.json.
Uses the unofficial notebooklm-py library (free NotebookLM account). Sign in once with:
    notebooklm login --browser chrome

Usage:
    python build_notebooks.py            # sync everything
    python build_notebooks.py --dry-run  # only show what would be created/uploaded
"""
import argparse
import asyncio
import datetime as dt
import hashlib
import json
import os
import re
import sys

import config
from update_cookies_and_run_moodle_dl import SEMESTER_DIR, TXT_SUBDIR

# Sunday of the semester's first week; week numbers count from here
SEMESTER_START = dt.date(2026, 10, 18)
SEMESTER_LABEL = config.SEMESTER_LABEL or ""  # e.g. "Fall 2026" — set in config.json
STATE_FILE = os.path.join(SEMESTER_DIR, "notebooklm_state.json")

MAX_SOURCES = 50  # free NotebookLM limit per notebook
# Moodle file types to upload, most useful first (moodle-dl also saves many small .md forum/description
# pages; those only fill the remaining room under the 50-source limit)
MOODLE_EXTS = {".pdf": 0, ".pptx": 0, ".docx": 0, ".txt": 1, ".md": 2}
MAX_UPLOAD_MB = 200
SKIP_DIRS = {"lectures", "__pycache__"}
# Course folders that never get notebooks
EXCLUDED_COURSES = set(config.EXCLUDED_COURSES)  # course folders that never get notebooks

PANOPTO_ID = re.compile(r"\[[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-([0-9a-f]{4})([0-9a-f]{8})\]", re.I)


# ---------- collecting material ----------

def recording_datetime(path: str) -> dt.datetime:
    """Panopto session IDs end in an SQL-Server-style timestamp (days since 1900 + 1/300 s ticks)."""
    m = PANOPTO_ID.search(os.path.basename(path))
    if m:
        day = dt.date(1900, 1, 1) + dt.timedelta(days=int(m.group(1), 16))
        secs = int(m.group(2), 16) // 300
        return dt.datetime.combine(day, dt.time()) + dt.timedelta(seconds=secs)
    return dt.datetime.fromtimestamp(os.path.getmtime(path))


def week_of(day: dt.date) -> int:
    return max(1, (day - SEMESTER_START).days // 7 + 1)


def week_range(week: int) -> str:
    start = SEMESTER_START + dt.timedelta(weeks=week - 1)
    end = start + dt.timedelta(days=6)
    return f"{start:%d.%m}–{end:%d.%m}"


def clean_title(path: str) -> str:
    name = os.path.splitext(os.path.basename(path))[0]
    return PANOPTO_ID.sub("", name).strip()


def collect_transcripts(course_dir: str):
    """Return {week: [transcript dict, ...]} sorted by recording time."""
    weeks = {}
    txt_dir = os.path.join(course_dir, "lectures", TXT_SUBDIR)
    if not os.path.isdir(txt_dir):
        return weeks
    for f in sorted(os.listdir(txt_dir)):
        if not f.lower().endswith(".txt"):
            continue
        path = os.path.join(txt_dir, f)
        when = recording_datetime(path)
        with open(path, encoding="utf-8") as fh:
            text = fh.read().strip()
        if not text:
            continue
        weeks.setdefault(week_of(when.date()), []).append({
            "file": f, "path": path, "when": when, "title": clean_title(path), "text": text,
        })
    for items in weeks.values():
        items.sort(key=lambda t: t["when"])
    return weeks


def collect_moodle_files(course_dir: str):
    files = []
    for root, dirs, names in os.walk(course_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for n in names:
            p = os.path.join(root, n)
            if (os.path.splitext(n)[1].lower() in MOODLE_EXTS
                    and 0 < os.path.getsize(p) <= MAX_UPLOAD_MB * 1024 * 1024):
                files.append(p)
    return sorted(files, key=lambda p: (MOODLE_EXTS[os.path.splitext(p)[1].lower()], p))


def transcript_source(course: str, t) -> tuple:
    title = f"{t['when']:%d.%m.%Y} - {t['title']}"
    content = f"Course: {course}\nRecorded: {t['when']:%d.%m.%Y %H:%M}\nTitle: {t['title']}\n\n{t['text']}\n"
    return title, content


def merged_week_source(course: str, week: int, items) -> tuple:
    title = f"Week {week:02} transcripts ({week_range(week)})"
    parts = [f"Course: {course}\nWeek {week} ({week_range(week)}) - all recordings\n"]
    for t in items:
        parts.append(f"\n===== {t['when']:%d.%m.%Y %H:%M} - {t['title']} =====\n\n{t['text']}\n")
    return title, "".join(parts)


def fingerprint(content: str) -> str:
    return hashlib.sha1(content.encode("utf-8")).hexdigest()


def file_fingerprint(path: str) -> str:
    st = os.stat(path)
    return f"{st.st_size}-{int(st.st_mtime)}"


# ---------- planning: what each notebook should contain ----------

def plan_course(course: str, course_dir: str):
    """Return [(notebook_key, notebook_title, {source_key: source_spec})]."""
    plans = []
    weeks = collect_transcripts(course_dir)

    for week, items in sorted(weeks.items()):
        sources = {}
        for t in items:
            title, content = transcript_source(course, t)
            sources[f"txt:{t['file']}"] = {"kind": "text", "title": title, "content": content,
                                          "fp": fingerprint(content)}
        plans.append((f"week:{week:02}", f"{course} - Week {week:02} ({week_range(week)})", sources))

    all_sources = {}
    for week, items in sorted(weeks.items()):
        title, content = merged_week_source(course, week, items)
        all_sources[f"week:{week:02}"] = {"kind": "text", "title": title, "content": content,
                                          "fp": fingerprint(content)}
    room = MAX_SOURCES - len(all_sources)
    moodle = collect_moodle_files(course_dir)
    if len(moodle) > room:
        print(f"  ! {course}: {len(moodle)} Moodle files but only room for {room} "
              f"(NotebookLM limit {MAX_SOURCES}); the rest are skipped.")
    for p in moodle[:max(room, 0)]:
        rel = os.path.relpath(p, course_dir)
        all_sources[f"file:{rel}"] = {"kind": "file", "path": p, "title": rel, "fp": file_fingerprint(p)}
    if all_sources:
        plans.append(("all", f"{course} - Full course {SEMESTER_LABEL}".strip(), all_sources))
    return plans


def list_courses():
    return sorted(
        d for d in os.listdir(SEMESTER_DIR)
        if os.path.isdir(os.path.join(SEMESTER_DIR, d)) and not d.startswith((".", "_"))
        and d not in EXCLUDED_COURSES
    )


# ---------- state ----------

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_FILE)


# ---------- syncing ----------

async def sync_notebook(client, state, course, nb_key, nb_title, sources, dry_run):
    course_state = state.setdefault(course, {})
    nb_state = course_state.get(nb_key)

    if nb_state and not dry_run and await client.notebooks.get_or_none(nb_state["id"]) is None:
        print(f"  Notebook '{nb_title}' was deleted in NotebookLM - recreating it.")
        nb_state = None

    todo = {k: s for k, s in sources.items()
            if not nb_state or nb_state["sources"].get(k, {}).get("fp") != s["fp"]}
    if not todo:
        return
    print(f"  {nb_title}: {len(todo)} source(s) to upload")
    if dry_run:
        for s in todo.values():
            print(f"      + {s['title']}")
        return

    if not nb_state:
        nb = await client.notebooks.create(nb_title)
        nb_state = course_state[nb_key] = {"id": nb.id, "title": nb_title, "sources": {}}
        save_state(state)
        print(f"    Created notebook '{nb_title}'")

    for key, s in todo.items():
        old = nb_state["sources"].get(key)
        try:
            if old:  # content changed (e.g. a new lecture joined this week's merged transcript)
                try:
                    await client.sources.delete(nb_state["id"], old["id"])
                except Exception as e:
                    print(f"    (could not remove old version of {s['title']}: {e})")
            if s["kind"] == "text":
                src = await client.sources.add_text(nb_state["id"], s["title"], s["content"])
            else:
                src = await client.sources.add_file(nb_state["id"], s["path"], title=s["title"])
            nb_state["sources"][key] = {"id": src.id, "fp": s["fp"], "title": s["title"]}
            save_state(state)
            print(f"    + {s['title']}")
        except Exception as e:
            nb_state["sources"].pop(key, None)
            save_state(state)
            print(f"    ! Failed to add {s['title']}: {e}")


async def main_async(dry_run: bool):
    state = load_state()
    all_plans = []
    for course in list_courses():
        plans = plan_course(course, os.path.join(SEMESTER_DIR, course))
        if plans:
            all_plans.append((course, plans))
    if not all_plans:
        print(f"No course material found in {SEMESTER_DIR}.")
        return

    if dry_run:
        for course, plans in all_plans:
            print(f"\n{course}")
            for nb_key, nb_title, sources in plans:
                await sync_notebook(None, state, course, nb_key, nb_title, sources, dry_run=True)
        return

    from notebooklm import NotebookLMClient
    from notebooklm.exceptions import AuthError
    failed = 0
    try:
        async with NotebookLMClient.from_storage() as client:
            for course, plans in all_plans:
                print(f"\n{course}")
                for nb_key, nb_title, sources in plans:
                    try:
                        await sync_notebook(client, state, course, nb_key, nb_title, sources, dry_run=False)
                    except AuthError:
                        raise
                    except Exception as e:  # one broken notebook shouldn't stop the others
                        failed += 1
                        print(f"  ! Could not update '{nb_title}': {e} (will retry next run)")
    except (AuthError, FileNotFoundError) as e:
        print(f"\nNotebookLM sign-in missing or expired ({e}).\n"
              f"Sign in once with:  notebooklm login --browser chrome")
        sys.exit(1)
    print(f"\nNotebookLM sync finished{f' ({failed} notebook(s) had errors)' if failed else ''}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="show what would be uploaded, without signing in")
    args = parser.parse_args()
    asyncio.run(main_async(args.dry_run))


if __name__ == "__main__":
    main()
