"""ingest.py: the generic layout checker (no university, no downloader needed)."""
import os

import ingest


def _course(tmp_path, name="My Course", videos=("L1.mp4",), subs=("L1.srt",), sets=("PS_01.pdf",)):
    root = tmp_path / name
    (root / "lectures").mkdir(parents=True)
    (root / "week-01").mkdir()
    for v in videos:
        (root / "lectures" / v).write_bytes(b"x")
    for s in subs:
        (root / "lectures" / s).write_text("1\n00:00:00,000 --> 00:00:01,000\nhi\n", encoding="utf-8")
    for p in sets:
        (root / "week-01" / p).write_bytes(b"%PDF")
    return root


def test_scan_finds_a_generic_course(tmp_path):
    _course(tmp_path)
    found = ingest.scan(str(tmp_path))
    assert list(found) == ["My Course"]
    info = found["My Course"]
    assert info["videos"] == ["L1.mp4"] and info["with_subs"] == ["L1.mp4"]
    assert info["without_subs"] == [] and info["weeks"] == [1]
    assert any(p.endswith("PS_01.pdf") for p in info["problem_sets"])


def test_video_without_subtitle_is_flagged_not_fatal(tmp_path):
    _course(tmp_path, videos=("L1.mp4", "L2.mp4"), subs=("L1.srt",))
    info = ingest.scan(str(tmp_path))["My Course"]
    assert info["without_subs"] == ["L2.mp4"]
    assert ingest.report(str(tmp_path)) == 1  # still searchable via L1


def test_no_subtitles_anywhere_means_nothing_searchable(tmp_path):
    _course(tmp_path, subs=())
    assert ingest.report(str(tmp_path)) == 0


def test_missing_root_reports_layout(tmp_path):
    assert ingest.report(str(tmp_path / "nope")) == 0


def test_main_check_exit_codes(tmp_path):
    _course(tmp_path)
    assert ingest.main(["--root", str(tmp_path), "--check"]) == 0
    empty = tmp_path / "empty"
    empty.mkdir()
    assert ingest.main(["--root", str(empty), "--check"]) == 1


def test_week_folder_names_still_work(tmp_path):
    root = tmp_path / "My Course 2"
    (root / "lectures").mkdir(parents=True)
    (root / "Week 2").mkdir()
    (root / "lectures" / "L.mp4").write_bytes(b"x")
    (root / "lectures" / "L.srt").write_text("x", encoding="utf-8")
    (root / "Week 2" / "PS_02.pdf").write_bytes(b"%PDF")
    info = ingest.scan(str(tmp_path))["My Course 2"]
    assert info["weeks"] == [2]
