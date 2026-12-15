"""Record what was on screen, and when, for every lecture video.

Every few seconds one frame is taken. If it shows a page of the course's slide PDFs, the page's own text
is used (exact). Otherwise the screen is read with Tesseract (Hebrew + English). Each video is processed
once; results are cached outside the courses dir.

Usage:
    python screen_index.py            # process new videos
    python screen_index.py --redo     # process everything again
"""
import argparse
import csv
import glob
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

import av
import numpy as np
import pypdfium2 as pdfium
from PIL import Image
from scipy import ndimage

from update_cookies_and_run_moodle_dl import SEMESTER_DIR, VIDEO_EXTS

CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "lecture-search")
SCREEN_DIR = os.path.join(CACHE_DIR, "screen")
TESSDATA = os.path.join(CACHE_DIR, "tessdata")
VERSION = 1            # bump to rebuild the cache after changing how frames are read
EVERY_SECONDS = 10
THUMB = (256, 192)
SURE_MATCH = 0.80      # correlation that is a slide match on its own
LIKELY_MATCH = 0.62    # accepted only when clearly ahead of every other slide
LIKELY_MARGIN = 0.12
CHANGED_PIXELS = 0.006  # share of the screen that must change before it is read again
MIN_WORDS = 5
WORD = re.compile(r"[\u0590-\u05ffA-Za-z]{2,}")


def find_tesseract():
    return shutil.which("tesseract") or next(
        (p for p in (r"C:\Program Files\Tesseract-OCR\tesseract.exe",) if os.path.exists(p)), None)


def small(image: Image.Image) -> np.ndarray:
    """Zero-mean, unit-length thumbnail: the dot product of two is their correlation."""
    a = np.asarray(image.resize(THUMB, Image.BOX), dtype=np.float32)
    a = ndimage.uniform_filter(a, 3)
    a -= a.mean()
    return (a / (np.linalg.norm(a) + 1e-6)).ravel()


class Slides:
    """Landscape pages of every PDF in a course folder (portrait pages are handouts, not slides)."""

    def __init__(self, course_dir: str):
        self.pages, thumbs = [], []
        pattern = os.path.join(glob.escape(course_dir), "**", "*.pdf")
        for path in sorted(glob.glob(pattern, recursive=True)):
            try:
                doc = pdfium.PdfDocument(path)
                for number in range(len(doc)):
                    page = doc[number]
                    width, height = page.get_size()
                    if width <= height:
                        continue
                    thumbs.append(small(page.render(scale=640 / width).to_pil().convert("L")))
                    text = " ".join(page.get_textpage().get_text_bounded().split())
                    name = os.path.splitext(os.path.basename(path))[0]
                    self.pages.append({"source": f"{name} p. {number + 1}", "text": text})
            except pdfium.PdfiumError as e:
                print(f"  could not read {os.path.basename(path)}: {e}")
        self.thumbs = np.stack(thumbs) if thumbs else np.zeros((0, THUMB[0] * THUMB[1]), np.float32)

    def match(self, screen: Image.Image):
        if not self.pages:
            return None
        scores = self.thumbs @ small(screen)
        best = int(scores.argmax())
        if scores[best] >= SURE_MATCH:
            return self.pages[best]
        if scores[best] >= LIKELY_MATCH:
            # the same slide in two build steps scores alike, so compare with pages that say something else
            others = [s for s, p in zip(scores, self.pages) if p["text"][:80] != self.pages[best]["text"][:80]]
            if not others or scores[best] - max(others) >= LIKELY_MARGIN:
                return self.pages[best]
        return None


def screen_box(gray: Image.Image):
    """The largest bright area: the slide or the shared notes, without black bars and the camera picture."""
    width = 480
    height = max(1, round(gray.height * width / gray.width))
    mask = np.asarray(gray.resize((width, height), Image.BOX)) > 200
    mask = ndimage.binary_closing(mask, structure=np.ones((7, 7)))
    labels, count = ndimage.label(mask)
    if not count:
        return None
    areas = [(b[0].stop - b[0].start) * (b[1].stop - b[1].start) for b in ndimage.find_objects(labels)]
    ys, xs = ndimage.find_objects(labels)[int(np.argmax(areas))]
    if max(areas) < 0.12 * width * height:
        return None
    scale = gray.width / width
    return tuple(int(v * scale) for v in (xs.start, ys.start, xs.stop, ys.stop))


def read_screen(screen: Image.Image, tesseract: str) -> str:
    """OCR, keeping only words Tesseract is reasonably sure of (drops graphs and icons read as noise)."""
    if screen.width < 1200:
        screen = screen.resize((screen.width * 2, screen.height * 2), Image.BICUBIC)
    buffer = io.BytesIO()
    screen.save(buffer, "PNG")
    result = subprocess.run(
        # -c rather than the "tsv" config name: that config file isn't in our own tessdata folder
        [tesseract, "stdin", "stdout", "--tessdata-dir", TESSDATA, "-l", "heb+eng", "-c", "tessedit_create_tsv=1"],
        input=buffer.getvalue(), capture_output=True, timeout=120,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"})  # we already run several videos at once
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", "replace")[-300:])
    rows = csv.DictReader(io.StringIO(result.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE)
    words = [r["text"].strip("\u200e\u200f ") for r in rows if r.get("text") and float(r["conf"]) >= 55]
    return " ".join(w for w in words if w)


def same_text(a: str, b: str) -> bool:
    x, y = set(WORD.findall(a)), set(WORD.findall(b))
    return bool(x | y) and len(x & y) / len(x | y) > 0.7


def process(video: str, slides: Slides, tesseract):
    """Return [{start, end, kind, source, text}] for one video."""
    segments, current, last_read = [], None, None

    def show(time, kind, source, text):
        nonlocal current
        if current and (current["source"] == source if kind == "slide" else
                        current["kind"] == "ocr" and same_text(current["text"], text)):
            current["end"] = time + EVERY_SECONDS
            if kind == "ocr" and len(text) > len(current["text"]):
                current["text"] = text  # notes grow while they are being typed
            return
        current = {"start": time, "end": time + EVERY_SECONDS, "kind": kind, "source": source, "text": text}
        segments.append(current)

    with av.open(video) as container:
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        duration = container.duration / av.time_base
        for target in np.arange(5, duration, EVERY_SECONDS):
            container.seek(int(target * av.time_base))
            frame = next(container.decode(stream), None)
            if frame is None:
                break
            gray = Image.fromarray(frame.to_ndarray(format="gray"))
            box = screen_box(gray)
            if not box:
                current = last_read = None
                continue
            screen = gray.crop(box)
            time = float(target)
            page = slides.match(screen)
            if page:
                last_read = None
                if page["text"]:
                    show(time, "slide", page["source"], page["text"])
                continue
            if not tesseract:
                current = None
                continue
            look = np.asarray(screen.resize((480, 360), Image.BOX), dtype=np.int16)
            if last_read is not None and (np.abs(look - last_read) > 40).mean() < CHANGED_PIXELS:
                if current:
                    current["end"] = time + EVERY_SECONDS
                continue
            last_read = look
            text = read_screen(screen, tesseract)
            if len(WORD.findall(text)) >= MIN_WORDS:
                show(time, "ocr", "text read from screen", text)
            else:
                current = None
    return segments


def cache_path(video: str) -> str:
    key = f"{VERSION}|{os.path.basename(video)}|{os.path.getsize(video)}"
    return os.path.join(SCREEN_DIR, hashlib.sha1(key.encode("utf-8")).hexdigest() + ".json")


def load(video: str):
    try:
        with open(cache_path(video), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def update(root: str = SEMESTER_DIR, redo: bool = False, workers: int = 6):
    """Process every video that has no cached screen record yet."""
    os.makedirs(SCREEN_DIR, exist_ok=True)
    tesseract = find_tesseract()
    if not tesseract or not os.path.exists(os.path.join(TESSDATA, "heb.traineddata")):
        print("  ! Tesseract or its Hebrew data is missing: only slides found in the PDFs will be indexed.")
        tesseract = None
    todo = []
    for course in sorted(os.listdir(root)):
        folder = os.path.join(root, course, "lectures")
        if not os.path.isdir(folder):
            continue
        videos = [os.path.join(folder, n) for n in sorted(os.listdir(folder))
                  if os.path.splitext(n)[1].lower() in VIDEO_EXTS - {".mp3", ".wav", ".m4a"}]
        videos = [v for v in videos if redo or not os.path.exists(cache_path(v))]
        if videos:
            slides = Slides(os.path.join(root, course))
            todo += [(v, slides) for v in videos]
    if not todo:
        return
    print(f"Reading the screens of {len(todo)} video(s). This happens once per video.")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(process, v, s, tesseract): v for v, s in todo}
        for done, job in enumerate(as_completed(jobs), 1):
            video = jobs[job]
            name = os.path.basename(video)
            try:
                segments = job.result()
            except Exception as e:  # one broken video shouldn't stop the rest
                print(f"  [{done}/{len(todo)}] failed, will retry next time: {name}: {e}")
                continue
            tmp = cache_path(video) + ".part"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(segments, f, ensure_ascii=False)
            os.replace(tmp, cache_path(video))
            slides_found = sum(s["kind"] == "slide" for s in segments)
            print(f"  [{done}/{len(todo)}] {slides_found} slides, {len(segments) - slides_found} read screens: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--redo", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    update(redo=args.redo)


if __name__ == "__main__":
    main()
