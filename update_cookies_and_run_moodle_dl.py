import glob
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import time
from typing import Dict, List

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select
from selenium.webdriver.chrome.options import Options

def load_env_file(path: str = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")):
    """Load KEY=value lines from the .env next to this script; real environment variables win."""
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            value = value.strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            os.environ.setdefault(key.strip(), value)

load_env_file()

# Configuration — see config.py / config.example.json.
# COURSES_DIR is where course folders live (one sub-folder per course, each with a
# lectures\ sub-folder). In "manual" downloader mode you place files there yourself
# (check the layout with ingest.py); this module's downloader only runs in
# "reichman" mode, an example Moodle+Panopto setup, kept as one adapter example
# adapter — see README "Bring your own course".
import config as _config

SEMESTER_DIR = _config.COURSES_DIR  # the pipeline imports this name
DOWNLOADER = _config.DOWNLOADER
# Panopto login cookies for yt-dlp. Kept separate from moodle-dl's own Cookies.txt,
# which moodle-dl rewrites on every run.
COOKIE_FILE_PATH = os.path.join(SEMESTER_DIR, "panopto_cookies.txt")
# University login, kept out of the code: see .env.example
USERNAME = os.environ.get("RUNI_USERNAME", "")
PASSWORD = os.environ.get("RUNI_PASSWORD", "")

# Courses + Panopto URLs come from config.json ("courses"). An example
# Reichman adapter list ships as config.example-reichman.json; manual mode needs none.
COURSES = _config.COURSES
URLS = [c["panopto_url"] for c in COURSES]
DOWNLOAD_DIRS = {c["panopto_url"]: os.path.join(SEMESTER_DIR, c["name"], "lectures") for c in COURSES}

# Subtitles
# Transcription model: any faster-whisper / CTranslate2 checkpoint (config.json
# "whisper_model", or WHISPER_MODEL env). Default is a Hebrew fine-tune;
# swap freely, e.g. "Systran/faster-whisper-large-v3" (see README "Transcription").
WHISPER_MODEL = _config.WHISPER_MODEL
WHISPER_LANGUAGE = _config.WHISPER_LANGUAGE
WHISPER_DEVICE = _config.WHISPER_DEVICE
WHISPER_COMPUTE_TYPE = _config.WHISPER_COMPUTE_TYPE
TXT_SUBDIR = "subtitles_txt"  # plain-text transcripts are saved in <download_dir>\subtitles_txt
VIDEO_EXTS = _config.VIDEO_EXTS
SUB_EXTS = _config.SUB_EXTS
find_subtitle = _config.find_subtitle  # shared with ingest.py; defined in config.py

_whisper_model = None

def tool(name: str) -> str:
    """Prefer the yt-dlp / moodle-dl installed next to this Python (the script's own venv)."""
    return (shutil.which(name, path=os.path.dirname(sys.executable))
            or shutil.which(name, path=os.path.join(os.path.dirname(sys.executable), "Scripts"))
            or name)
_gpu_error = None  # set once if the GPU can't be used, so we warn once instead of per lecture

def login_and_get_cookies(username: str, password: str):
    chrome_options = Options()
    chrome_options.add_argument("--headless")  # Enable headless mode
    chrome_options.add_argument("--disable-gpu")  # Required for headless on Windows
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    
    driver = webdriver.Chrome(options=chrome_options)
    try:
        # Login to my.runi.ac.il
        driver.get("https://my.runi.ac.il/")
        username_field = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "input_1"))
        )
        username_field.send_keys(username)
        password_field = driver.find_element(By.ID, "input_2")
        password_field.send_keys(password)
        submit_button = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.CSS_SELECTOR, "button.btn.confirmationBtn.submit.scholarships-submit"))
        )
        submit_button.click()
        time.sleep(3)

        # Navigate to Panopto
        driver.get("https://runi.cloud.panopto.eu/")
        provider_dropdown = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "providerDropdown"))
        )
        select = Select(provider_dropdown)
        select.select_by_value("IDCPROD")
        WebDriverWait(driver, 10).until(EC.staleness_of(provider_dropdown))
        
        sign_in_button = WebDriverWait(driver, 10).until(
            EC.element_to_be_clickable((By.ID, "PageContentPlaceholder_loginControl_externalLoginButton"))
        )
        sign_in_button.click()
        time.sleep(4)
        
        return driver.get_cookies()
    finally:
        driver.quit()

def update_cookies(cookie_file_path: str, username: str, password: str) -> bool:
    if not username or not password:
        print("RUNI_USERNAME / RUNI_PASSWORD are not set - copy .env.example to .env and fill them in.")
        return False
    try:
        new_cookies = login_and_get_cookies(username, password)
        cookie_jar = http.cookiejar.MozillaCookieJar(cookie_file_path)
        
        if os.path.exists(cookie_file_path):
            try:
                cookie_jar.load(ignore_discard=True, ignore_expires=True)
            except (http.cookiejar.LoadError, OSError) as e:
                # Empty/corrupt file (e.g. truncated while copying): rebuild it from the fresh login
                print(f"Existing cookie file unreadable ({e}) - recreating it.")
                cookie_jar.clear()
        
        for new_cookie in new_cookies:
            domain = new_cookie['domain'] if new_cookie['domain'].startswith('.') else '.' + new_cookie['domain']
            cookie = http.cookiejar.Cookie(
                version=0,
                name=new_cookie['name'],
                value=new_cookie['value'],
                port=None,
                port_specified=False,
                domain=domain,
                domain_specified=True,
                domain_initial_dot=domain.startswith('.'),
                path=new_cookie['path'],
                path_specified=True,
                secure=new_cookie['secure'],
                expires=new_cookie['expiry'] if 'expiry' in new_cookie else None,
                discard=False,
                comment=None,
                comment_url=None,
                rest={}
            )
            cookie_jar.set_cookie(cookie)

        cookie_jar.save(ignore_discard=True, ignore_expires=True)
        print("Cookies updated successfully.")
        return True
    except Exception as e:
        print(f"Failed to update cookies: {e}")
        return False

def load_url_config() -> Dict[str, str]:
    config_file = "youtube_dirs.json"
    if os.path.exists(config_file):
        with open(config_file, 'r') as f:
            return json.load(f)
    return {}

def get_download_dir(url: str, url_config: Dict[str, str]) -> str:
    if url in DOWNLOAD_DIRS:
        return DOWNLOAD_DIRS[url]
    if url not in url_config:
        print(f"\nFirst time downloading from: {url}")
        dir_path = input("Enter download directory path: ").strip()
        url_config[url] = dir_path
        with open("youtube_dirs.json", 'w') as f:
            json.dump(url_config, f, indent=4)
    return url_config[url]

SUBTITLE_ARGS = [
    "--write-subs",
    "--write-auto-subs",
    "--sub-langs", "all",
    "--convert-subs", "srt",
]

def list_videos(download_dir: str) -> List[str]:
    return sorted(
        os.path.join(download_dir, f)
        for f in os.listdir(download_dir)
        if os.path.splitext(f)[1].lower() in VIDEO_EXTS
    )

# find_subtitle is imported from config.py (above) — one definition, shared with ingest.py.

class GPUUnavailable(Exception):
    pass

def _register_cuda_dlls():
    """Make the CUDA DLLs from the pip packages nvidia-cublas-cu12 / nvidia-cudnn-cu12 loadable on Windows."""
    try:
        import nvidia
    except ImportError:
        return
    for root in nvidia.__path__:
        for bin_dir in glob.glob(os.path.join(root, "*", "bin")):
            os.add_dll_directory(bin_dir)
            os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")

def get_whisper_model():
    """Load the configured model on the GPU (config whisper_device; CPU allowed if set there)."""
    global _whisper_model, _gpu_error
    if _gpu_error:
        raise GPUUnavailable(_gpu_error)
    if _whisper_model is None:
        _register_cuda_dlls()
        try:
            import ctranslate2
            from faster_whisper import WhisperModel
        except ImportError as e:
            _gpu_error = f"faster-whisper is not installed ({e}). Run: pip install faster-whisper"
            raise GPUUnavailable(_gpu_error)

        gpu_count = ctranslate2.get_cuda_device_count()
        if WHISPER_DEVICE == "cuda" and gpu_count == 0:
            _gpu_error = ("No CUDA GPU detected. Local transcription needs an NVIDIA GPU with up-to-date "
                          "drivers (check with 'nvidia-smi'), or set whisper_device to \"cpu\" in config.json "
                          "(much slower).")
            raise GPUUnavailable(_gpu_error)
        try:
            _whisper_model = WhisperModel(WHISPER_MODEL, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE_TYPE)
        except Exception as e:
            _gpu_error = (f"Found {gpu_count} CUDA GPU(s) but could not load the model on it: {e}\n"
                          "    If cuBLAS/cuDNN DLLs are missing, run: pip install nvidia-cublas-cu12 nvidia-cudnn-cu12")
            raise GPUUnavailable(_gpu_error)
        print(f"Loaded {WHISPER_MODEL} on {WHISPER_DEVICE} ({gpu_count} CUDA device(s) found).")
    return _whisper_model

def warn_gpu_unavailable(reason: str):
    print("\n" + "!" * 70)
    print("  LOCAL TRANSCRIPTION SKIPPED - GPU NOT AVAILABLE")
    print(f"  {reason}")
    print("  Lectures without subtitles were left untranscribed; they will be retried next run.")
    print("!" * 70 + "\n")

def _srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def transcribe_locally(video_path: str):
    """Transcribe with the configured local Whisper model. Returns the new .srt path, or None on failure."""
    global _gpu_error
    if _gpu_error:
        return None
    srt_path = os.path.splitext(video_path)[0] + (f".{WHISPER_LANGUAGE}.srt" if WHISPER_LANGUAGE else ".srt")
    tmp_path = srt_path + ".part"
    try:
        model = get_whisper_model()
    except GPUUnavailable as e:
        warn_gpu_unavailable(str(e))
        return None
    print(f"  No subtitles found - transcribing on GPU: {os.path.basename(video_path)}")
    try:
        segments, _ = model.transcribe(video_path, language=WHISPER_LANGUAGE, vad_filter=True)
        with open(tmp_path, "w", encoding="utf-8") as f:
            n = 0
            for seg in segments:
                text = seg.text.strip()
                if not text:
                    continue
                n += 1
                f.write(f"{n}\n{_srt_time(seg.start)} --> {_srt_time(seg.end)}\n{text}\n\n")
        os.replace(tmp_path, srt_path)
        print(f"  Saved {os.path.basename(srt_path)}")
        return srt_path
    except Exception as e:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        msg = str(e).lower()
        if any(k in msg for k in ("cuda", "cublas", "cudnn", ".dll", "out of memory")):
            _gpu_error = f"GPU error while transcribing: {e}"
            warn_gpu_unavailable(_gpu_error)
        else:
            print(f"  Local transcription failed for {os.path.basename(video_path)}: {e}")
        return None

def subtitle_to_text(sub_path: str) -> str:
    """Strip numbering, timestamps and tags from an SRT/VTT file, keeping only the spoken text."""
    with open(sub_path, "r", encoding="utf-8-sig", errors="replace") as f:
        lines = f.read().splitlines()
    out = []
    for line in lines:
        line = line.strip()
        if (not line or line.isdigit() or "-->" in line
                or line.startswith(("WEBVTT", "NOTE", "Kind:", "Language:", "STYLE"))):
            continue
        line = re.sub(r"<[^>]+>|\{[^}]+\}", "", line).strip()
        if line and (not out or out[-1] != line):
            out.append(line)
    return "\n".join(out) + "\n"

def save_txt(sub_path: str, video_path: str, download_dir: str):
    txt_dir = os.path.join(download_dir, TXT_SUBDIR)
    os.makedirs(txt_dir, exist_ok=True)
    txt_path = os.path.join(txt_dir, os.path.splitext(os.path.basename(video_path))[0] + ".txt")
    if os.path.exists(txt_path) and os.path.getmtime(txt_path) >= os.path.getmtime(sub_path):
        return
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(subtitle_to_text(sub_path))
    print(f"  Saved text: {TXT_SUBDIR}\\{os.path.basename(txt_path)}")

PANOPTO_ID_RE = re.compile(r"\[([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\]", re.I)

def index_existing_subtitles(root: str) -> Dict[str, str]:
    """Map Panopto session ID -> a subtitle file anywhere under root (e.g. a folder the lectures were moved from)."""
    index = {}
    for dirpath, _, names in os.walk(root):
        for n in names:
            if not n.lower().endswith(SUB_EXTS):
                continue
            m = PANOPTO_ID_RE.search(n)
            if m:
                key = m.group(1).lower()
                path = os.path.join(dirpath, n)
                # prefer Hebrew / our own .he.srt over other languages
                if key not in index or ".he." in n.lower():
                    index[key] = path
    return index

def reuse_subtitle(video_path: str, index: Dict[str, str]):
    """If this lecture was already transcribed elsewhere in the semester folder, move that file next to the video."""
    m = PANOPTO_ID_RE.search(os.path.basename(video_path))
    src = index.get(m.group(1).lower()) if m else None
    if not src:
        return None
    lang = re.search(r"(\.[A-Za-z-]+)?\.(srt|vtt)$", os.path.basename(src), re.I)
    dst = os.path.splitext(video_path)[0] + lang.group(0)
    # Copy if the same lecture video still sits next to the source (it's in two course folders);
    # otherwise the source is a leftover of moved lectures, so move it.
    src_has_video = any(os.path.splitext(f)[1].lower() in VIDEO_EXTS and m.group(1).lower() in f.lower()
                        for f in os.listdir(os.path.dirname(src)))
    (shutil.copy2 if src_has_video else shutil.move)(src, dst)
    print(f"  {'Copied' if src_has_video else 'Moved'} existing subtitles for "
          f"{os.path.basename(video_path)} (from {os.path.dirname(src)})")
    return dst

def process_subtitles(url: str, download_dir: str):
    """Make sure every lecture has subtitles: use existing ones, else fetch from Panopto, else transcribe locally."""
    videos = list_videos(download_dir)
    missing = [v for v in videos if not find_subtitle(v)]

    if missing:
        index = index_existing_subtitles(SEMESTER_DIR)
        missing = [v for v in missing if not reuse_subtitle(v, index)]

    # Videos downloaded in earlier runs are skipped by the archive, so fetch only their subtitles here.
    if missing:
        print(f"{len(missing)} lecture(s) without subtitles - checking Panopto for existing captions...")
        cmd = [tool("yt-dlp"), "--cookies", COOKIE_FILE_PATH, "-P", download_dir,
               "--skip-download", "--no-overwrites", "--ignore-errors", *SUBTITLE_ARGS, url]
        try:
            subprocess.run(cmd, check=False)
        except Exception as e:
            print(f"Could not fetch subtitles from {url}: {e}")

    for video in videos:
        sub = find_subtitle(video) or transcribe_locally(video)
        if sub:
            save_txt(sub, video, download_dir)
        else:
            print(f"  Skipping {os.path.basename(video)}: no subtitles available.")

def download_content(urls: List[str]):
    url_config = load_url_config()

    for url in urls:
        download_dir = get_download_dir(url, url_config)
        print(download_dir)
        archive_file = os.path.join(download_dir, "archive.txt")

        os.makedirs(download_dir, exist_ok=True)

        cmd = [
            tool("yt-dlp"),
            "--cookies", COOKIE_FILE_PATH,
            "-P", download_dir,  # Set output path using -P/--paths option
            *SUBTITLE_ARGS,  # grab Panopto's own captions when the lecture has them
            url,
            "--download-archive", archive_file
        ]
        try:
            subprocess.run(cmd, check=True)
            print(f"Successfully downloaded content from {url} to {download_dir}")
        except subprocess.CalledProcessError as e:
            print(f"Error downloading from {url}: {e}")
        except Exception as e:
            print(f"Unexpected error for {url}: {e}")

        try:
            process_subtitles(url, download_dir)
        except Exception as e:
            print(f"Subtitle processing failed for {download_dir}: {e}")

def run_moodle_dl():
    if not os.path.exists(os.path.join(SEMESTER_DIR, "config.json")):
        print(f"No moodle-dl config.json in {SEMESTER_DIR} - skipping moodle-dl.\n"
              f"  To set it up once, run 'moodle-dl --init' inside that folder.")
        return
    try:
        # -p: always use the config, state and course folders in SEMESTER_DIR, wherever the script is started from
        subprocess.run([tool("moodle-dl"), "-p", SEMESTER_DIR], check=True, cwd=SEMESTER_DIR)
        print("moodle-dl executed successfully.")
    except subprocess.CalledProcessError as e:
        print(f"Error running moodle-dl: {e}")
    except FileNotFoundError:
        print("moodle-dl command not found. Make sure it's installed and in your PATH.")

def main():
    os.makedirs(SEMESTER_DIR, exist_ok=True)
    if DOWNLOADER != "reichman":
        print(f"Manual mode: place your course files in {SEMESTER_DIR} "
              f"(one folder per course, each with a lectures\\ sub-folder of videos + subtitles).\n"
              f"Check the layout with:  python ingest.py")
        return
    if not update_cookies(COOKIE_FILE_PATH, USERNAME, PASSWORD):
        print("Continuing with the previous Panopto cookies (new downloads may fail; "
              "subtitles for already-downloaded lectures are still processed).")
    run_moodle_dl()  # uses its own saved token, independent of the Panopto login
    # Panopto lectures are downloaded even if moodle-dl fails
    download_content(URLS)

if __name__ == "__main__":
    main()
