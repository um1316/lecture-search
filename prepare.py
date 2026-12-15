"""Get new lectures and homework ready for search, right after they are downloaded (run.bat calls this).

1. What was on screen in each new video (screen_index.py).
   Then the quality of every recording: really bad ones (cut off, garbled, very noisy) are left out
   (lecture_quality.py).
2. Each new problem set split into parts, described by HEBATRON in the course's words (homework.py).
3. Chapter titles for each new lecture, written by HEBATRON (chapters.py).
4. Past exam questions, split and placed under the week from which they can be solved (exams.py).
(context.py, a per-part background and earlier chapters to remember, is not run: considered misleading.)

Everything already done is skipped, so after the first run this takes a few minutes per new lecture.
"""
import sys

import chapters
import exams
import homework
import screen_index


def judge_recordings():
    """Builds the search index once (embeddings for new lectures) and records which recordings to skip.
    Frees the GPU afterwards: HEBATRON needs it next."""
    import torch
    import lecture_search
    library = lecture_search.Library(lecture_search.SEMESTER_DIR, lecture_search.load_model())
    del library
    torch.cuda.empty_cache()


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    for name, step in (("screens", screen_index.update), ("quality", judge_recordings),
                       ("homework", homework.update), ("chapters", chapters.update),
                       ("exams", exams.update)):
        try:
            step()
        except Exception as e:  # one failed step shouldn't stop the others; it is retried next time
            print(f"  ! {name} step failed, will retry next time: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
