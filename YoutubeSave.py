# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk


APP_NAME = "YoutubeSave"
APP_VERSION = "2.0.1"
YTDLP_DOWNLOAD_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
VIDEO_QUALITIES = ("最高品質", "2160p", "1440p", "1080p", "720p", "480p", "360p")
AUDIO_QUALITIES = ("最高品質", "320kbps", "256kbps", "192kbps", "128kbps", "96kbps")


class UserCancelled(Exception):
    pass


def app_base_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent


def executable_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def app_data_dir() -> Path:
    base = os.environ.get("APPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / f".{APP_NAME.lower()}"


def tools_dir() -> Path:
    return app_data_dir() / "tools"


def external_ytdlp_path() -> Path:
    return tools_dir() / "yt-dlp.exe"


def default_download_dir() -> Path:
    downloads = Path.home() / "Downloads"
    return downloads if downloads.exists() else Path.home()


def config_file() -> Path:
    return app_data_dir() / "settings.json"


def load_settings() -> dict[str, Any]:
    path = config_file()
    try:
        if path.exists():
            with path.open("r", encoding="utf-8") as file:
                data = json.load(file)
                return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}
    return {}


def save_settings(data: dict[str, Any]) -> None:
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)


def is_youtube_url(value: str) -> bool:
    try:
        parsed = urlparse(value.strip())
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    host = parsed.netloc.lower().split(":")[0]
    return (
        host == "youtu.be"
        or host == "youtube.com"
        or host.endswith(".youtube.com")
        or host == "youtube-nocookie.com"
        or host.endswith(".youtube-nocookie.com")
    )


def find_ffmpeg_dir() -> Path | None:
    candidates = [
        app_base_dir() / "ffmpeg" / "bin",
        executable_dir() / "ffmpeg" / "bin",
        Path.cwd() / "ffmpeg" / "bin",
    ]
    for candidate in candidates:
        if (candidate / "ffmpeg.exe").exists() and (candidate / "ffprobe.exe").exists():
            return candidate

    ffmpeg_path = shutil.which("ffmpeg")
    ffprobe_path = shutil.which("ffprobe")
    if ffmpeg_path and ffprobe_path:
        return Path(ffmpeg_path).resolve().parent
    return None


def bundled_ytdlp_path() -> Path | None:
    candidates = [
        app_base_dir() / "tools" / "yt-dlp.exe",
        app_base_dir() / "yt-dlp.exe",
        executable_dir() / "tools" / "yt-dlp.exe",
        executable_dir() / "yt-dlp.exe",
        Path.cwd() / "tools" / "yt-dlp.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def find_ytdlp_executable() -> Path | None:
    external = external_ytdlp_path()
    if external.exists():
        return external
    bundled = bundled_ytdlp_path()
    if bundled:
        return bundled
    path = shutil.which("yt-dlp.exe") or shutil.which("yt-dlp")
    return Path(path).resolve() if path else None


def find_js_runtime() -> str | None:
    candidates = (
        ("deno", "deno"),
        ("node", "node"),
        ("quickjs", "qjs"),
        ("quickjs", "quickjs"),
        ("bun", "bun"),
    )
    for runtime, executable in candidates:
        path = shutil.which(executable)
        if path:
            return f"{runtime}:{path}"
    return None


def subprocess_startupinfo() -> dict[str, Any]:
    if os.name != "nt":
        return {}
    return {"creationflags": subprocess.CREATE_NO_WINDOW}


def run_command(command: list[str], timeout: int = 60) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
        check=False,
        **subprocess_startupinfo(),
    )


def get_ytdlp_version(path: Path | None = None) -> str:
    exe = path or find_ytdlp_executable()
    if not exe:
        return "未取得"
    try:
        result = run_command([str(exe), "--version"], timeout=20)
    except (OSError, subprocess.SubprocessError):
        return "取得失敗"
    version = result.stdout.strip().splitlines()
    return version[-1] if result.returncode == 0 and version else "取得失敗"


def download_latest_ytdlp(target: Path, log: Callable[[str], None] | None = None) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="yt-dlp-", suffix=".exe", dir=str(target.parent))
    os.close(fd)
    temp_path = Path(temp_name)

    try:
        request = urllib.request.Request(
            YTDLP_DOWNLOAD_URL,
            headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"},
        )
        if log:
            log("公式リリースから yt-dlp.exe を取得中...")
        with urllib.request.urlopen(request, timeout=90) as response:
            total = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            last_log_at = 0.0
            with temp_path.open("wb") as file:
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    file.write(chunk)
                    downloaded += len(chunk)
                    if log and total:
                        now = time.monotonic()
                        if now - last_log_at > 1:
                            last_log_at = now
                            log(f"yt-dlp取得中: {downloaded / total * 100:.1f}%")
        if temp_path.stat().st_size < 1024 * 1024:
            raise RuntimeError("ダウンロードした yt-dlp.exe のサイズが不正です。")
        os.replace(temp_path, target)
        return target
    except Exception:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        raise


def prepare_build_ytdlp() -> Path:
    target = Path(__file__).resolve().parent / "tools" / "yt-dlp.exe"
    return download_latest_ytdlp(target, print)


def clean_progress_text(value: Any, fallback: str = "-") -> str:
    text = str(value or "").strip()
    return text if text else fallback


def parse_percent(value: str) -> float | None:
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)%", value)
    return float(match.group(1)) if match else None


class YouTubeDownloader:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"{APP_NAME} v{APP_VERSION}")
        self.root.geometry("820x720")
        self.root.minsize(760, 640)

        self.settings = load_settings()
        self.save_path = Path(self.settings.get("save_path") or default_download_dir())
        self.ffmpeg_dir = find_ffmpeg_dir()

        self.events: queue.Queue[tuple[Any, ...]] = queue.Queue()
        self.cancel_event = threading.Event()
        self.download_thread: threading.Thread | None = None
        self.ytdlp_lock = threading.Lock()
        self.current_process: subprocess.Popen[str] | None = None
        self.last_output_path: Path | None = None
        self.controls_to_lock: list[tk.Widget] = []

        self.url_var = tk.StringVar(value="")
        self.file_type_var = tk.StringVar(value=self.settings.get("file_type", "MP4"))
        self.video_quality_var = tk.StringVar(value=self.settings.get("video_quality", "1080p"))
        self.audio_quality_var = tk.StringVar(value=self.settings.get("audio_quality", "192kbps"))
        self.playlist_var = tk.BooleanVar(value=bool(self.settings.get("playlist", False)))
        self.auto_update_var = tk.BooleanVar(value=bool(self.settings.get("auto_update_ytdlp", True)))
        self.status_var = tk.StringVar(value="準備完了")
        self.detail_var = tk.StringVar(value="")
        self.ffmpeg_status_var = tk.StringVar(value="")
        self.ytdlp_status_var = tk.StringVar(value="")
        self.progress_var = tk.DoubleVar(value=0)

        self._configure_style()
        self._build_ui()
        self._update_quality_state()
        self._update_ffmpeg_status()
        self._update_ytdlp_status()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._drain_events)

        self.log(f"{APP_NAME} v{APP_VERSION} を起動しました")
        self.log(f"FFmpeg: {self.ffmpeg_dir if self.ffmpeg_dir else '未検出'}")
        self.log(f"yt-dlp: {self._engine_label()}")
        if self.auto_update_var.get():
            threading.Thread(target=self._startup_ytdlp_check, daemon=True).start()

    def _configure_style(self) -> None:
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        self.root.option_add("*Font", ("Yu Gothic UI", 10))
        style.configure("Title.TLabel", font=("Yu Gothic UI", 18, "bold"))
        style.configure("Status.TLabel", foreground="#34515e")
        style.configure("Accent.TButton", font=("Yu Gothic UI", 10, "bold"))

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=(18, 16))
        main.pack(fill="both", expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(7, weight=1)

        header = ttk.Frame(main)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text="YoutubeSave", style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, text=f"v{APP_VERSION}", style="Status.TLabel").grid(row=0, column=1, sticky="e")

        url_frame = ttk.LabelFrame(main, text="YouTube URL", padding=12)
        url_frame.grid(row=1, column=0, sticky="ew", pady=6)
        url_frame.columnconfigure(0, weight=1)
        self.url_entry = ttk.Entry(url_frame, textvariable=self.url_var)
        self.url_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        paste_button = ttk.Button(url_frame, text="貼り付け", command=self._paste_url)
        paste_button.grid(row=0, column=1, padx=(0, 6))
        clear_button = ttk.Button(url_frame, text="クリア", command=lambda: self.url_var.set(""))
        clear_button.grid(row=0, column=2)
        self.controls_to_lock.extend([self.url_entry, paste_button, clear_button])

        save_frame = ttk.LabelFrame(main, text="保存先", padding=12)
        save_frame.grid(row=2, column=0, sticky="ew", pady=6)
        save_frame.columnconfigure(0, weight=1)
        self.path_label = ttk.Label(save_frame, text=str(self.save_path), anchor="w", relief="sunken")
        self.path_label.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        browse_button = ttk.Button(save_frame, text="参照", command=self._browse_folder)
        browse_button.grid(row=0, column=1, padx=(0, 6))
        open_button = ttk.Button(save_frame, text="開く", command=self._open_save_folder)
        open_button.grid(row=0, column=2)
        self.controls_to_lock.extend([browse_button, open_button])

        options = ttk.LabelFrame(main, text="ダウンロード設定", padding=12)
        options.grid(row=3, column=0, sticky="ew", pady=6)
        for index in range(4):
            options.columnconfigure(index, weight=1)

        mp4_radio = ttk.Radiobutton(
            options,
            text="MP4 動画",
            variable=self.file_type_var,
            value="MP4",
            command=self._update_quality_state,
        )
        mp4_radio.grid(row=0, column=0, sticky="w", padx=(0, 12))
        mp3_radio = ttk.Radiobutton(
            options,
            text="MP3 音声",
            variable=self.file_type_var,
            value="MP3",
            command=self._update_quality_state,
        )
        mp3_radio.grid(row=0, column=1, sticky="w", padx=(0, 12))
        playlist_check = ttk.Checkbutton(options, text="プレイリスト全体", variable=self.playlist_var)
        playlist_check.grid(row=0, column=2, sticky="w", padx=(0, 12))
        auto_update_check = ttk.Checkbutton(options, text="yt-dlpを自動更新", variable=self.auto_update_var, command=self._save_current_settings)
        auto_update_check.grid(row=0, column=3, sticky="w")

        ttk.Label(options, text="動画品質").grid(row=1, column=0, sticky="w", pady=(12, 2))
        self.video_quality_combo = ttk.Combobox(
            options,
            textvariable=self.video_quality_var,
            values=VIDEO_QUALITIES,
            state="readonly",
            width=14,
        )
        self.video_quality_combo.grid(row=2, column=0, sticky="w", padx=(0, 12))

        ttk.Label(options, text="音声品質").grid(row=1, column=1, sticky="w", pady=(12, 2))
        self.audio_quality_combo = ttk.Combobox(
            options,
            textvariable=self.audio_quality_var,
            values=AUDIO_QUALITIES,
            state="readonly",
            width=14,
        )
        self.audio_quality_combo.grid(row=2, column=1, sticky="w", padx=(0, 12))

        ttk.Label(options, textvariable=self.ffmpeg_status_var, style="Status.TLabel").grid(row=2, column=2, columnspan=2, sticky="w")
        self.controls_to_lock.extend(
            [mp4_radio, mp3_radio, playlist_check, auto_update_check, self.video_quality_combo, self.audio_quality_combo]
        )

        engine_frame = ttk.LabelFrame(main, text="ダウンロードエンジン", padding=12)
        engine_frame.grid(row=4, column=0, sticky="ew", pady=6)
        engine_frame.columnconfigure(0, weight=1)
        ttk.Label(engine_frame, textvariable=self.ytdlp_status_var, anchor="w").grid(row=0, column=0, sticky="ew", padx=(0, 8))
        update_button = ttk.Button(engine_frame, text="yt-dlp更新", command=self._update_ytdlp)
        update_button.grid(row=0, column=1, padx=(0, 6))
        self.update_button = update_button
        self.controls_to_lock.append(update_button)

        actions = ttk.Frame(main)
        actions.grid(row=5, column=0, sticky="ew", pady=(12, 6))
        actions.columnconfigure(6, weight=1)
        self.download_button = ttk.Button(actions, text="ダウンロード開始", style="Accent.TButton", command=self._start_download)
        self.download_button.grid(row=0, column=0, padx=(0, 8))
        self.cancel_button = ttk.Button(actions, text="キャンセル", command=self._cancel_download, state="disabled")
        self.cancel_button.grid(row=0, column=1, padx=(0, 8))
        self.diagnose_button = ttk.Button(actions, text="診断", command=self._diagnose)
        self.diagnose_button.grid(row=0, column=2, padx=(0, 8))
        self.controls_to_lock.extend([self.diagnose_button])

        progress_frame = ttk.Frame(main)
        progress_frame.grid(row=6, column=0, sticky="ew", pady=6)
        progress_frame.columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(progress_frame, maximum=100, variable=self.progress_var, mode="determinate")
        self.progress.grid(row=0, column=0, sticky="ew")
        ttk.Label(progress_frame, textvariable=self.status_var).grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Label(progress_frame, textvariable=self.detail_var, style="Status.TLabel").grid(row=2, column=0, sticky="w")

        log_frame = ttk.LabelFrame(main, text="ログ", padding=12)
        log_frame.grid(row=7, column=0, sticky="nsew", pady=(6, 0))
        log_frame.columnconfigure(0, weight=1)
        log_frame.rowconfigure(0, weight=1)
        self.log_text = scrolledtext.ScrolledText(log_frame, height=12, state="disabled", wrap="word")
        self.log_text.grid(row=0, column=0, sticky="nsew")

    def _drain_events(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "log":
                    self._append_log(event[1])
                elif kind == "progress":
                    self._apply_progress(event[1], event[2])
                elif kind == "done":
                    self._finish_download(event[1], event[2], event[3])
                elif kind == "message":
                    getattr(messagebox, event[1])(event[2], event[3])
                elif kind == "busy":
                    self._set_busy(event[1])
                elif kind == "status":
                    self.status_var.set(event[1])
                    if len(event) > 2 and event[2] is not None:
                        self.detail_var.set(event[2])
                elif kind == "engine":
                    self._update_ytdlp_status()
        except queue.Empty:
            pass
        self.root.after(100, self._drain_events)

    def _emit(self, *event: Any) -> None:
        self.events.put(event)

    def log(self, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        self._emit("log", f"[{timestamp}] {message}")

    def _append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state="disabled")

    def _apply_progress(self, percent: float | None, detail: str) -> None:
        if percent is None:
            self.progress.configure(mode="indeterminate")
            self.progress.start(10)
        else:
            if str(self.progress.cget("mode")) != "determinate":
                self.progress.stop()
                self.progress.configure(mode="determinate")
            self.progress_var.set(max(0, min(100, percent)))
        self.detail_var.set(detail)

    def _set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        for widget in self.controls_to_lock:
            try:
                widget.configure(state=state)
            except tk.TclError:
                pass
        self.download_button.configure(state="disabled" if busy else "normal")
        self.cancel_button.configure(state="normal" if busy else "disabled")
        if not busy:
            self.progress.stop()
            self.progress.configure(mode="determinate")
            self.progress_var.set(0)
            self._update_quality_state()

    def _paste_url(self) -> None:
        try:
            text = self.root.clipboard_get().strip()
        except tk.TclError:
            self._show_warning("貼り付け", "クリップボードにテキストがありません。")
            return
        first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
        if first_line:
            self.url_var.set(first_line)
            self.url_entry.icursor(tk.END)

    def _browse_folder(self) -> None:
        folder = filedialog.askdirectory(initialdir=str(self.save_path))
        if folder:
            self.save_path = Path(folder)
            self.path_label.configure(text=str(self.save_path))
            self._save_current_settings()

    def _open_save_folder(self) -> None:
        self.save_path.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(self.save_path))  # type: ignore[attr-defined]
        except OSError:
            webbrowser.open(self.save_path.as_uri())

    def _update_quality_state(self) -> None:
        if self.file_type_var.get() == "MP3":
            self.video_quality_combo.configure(state="disabled")
            self.audio_quality_combo.configure(state="readonly")
        else:
            self.video_quality_combo.configure(state="readonly")
            self.audio_quality_combo.configure(state="disabled")

    def _update_ffmpeg_status(self) -> None:
        self.ffmpeg_status_var.set(f"FFmpeg OK: {self.ffmpeg_dir}" if self.ffmpeg_dir else "FFmpeg未検出")

    def _engine_label(self) -> str:
        exe = find_ytdlp_executable()
        if not exe:
            return "未取得"
        version = get_ytdlp_version(exe)
        source = "外部更新版" if exe == external_ytdlp_path() else "同梱版/PATH"
        return f"{version} ({source}: {exe})"

    def _update_ytdlp_status(self) -> None:
        self.ytdlp_status_var.set(f"yt-dlp: {self._engine_label()}")

    def _show_warning(self, title: str, message: str) -> None:
        messagebox.showwarning(title, message)

    def _show_error(self, title: str, message: str) -> None:
        messagebox.showerror(title, message)

    def _show_info(self, title: str, message: str) -> None:
        messagebox.showinfo(title, message)

    def _startup_ytdlp_check(self) -> None:
        try:
            self._ensure_ytdlp_executable(update=True, quiet=True)
        except Exception as exc:
            self.log(f"yt-dlp自動更新はスキップされました: {exc}")
        finally:
            self._emit("engine")

    def _ensure_ytdlp_executable(self, update: bool = False, quiet: bool = False) -> Path:
        with self.ytdlp_lock:
            external = external_ytdlp_path()
            bundled = bundled_ytdlp_path()

            if not external.exists() and bundled:
                external.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bundled, external)
                if not quiet:
                    self.log(f"同梱 yt-dlp.exe を外部更新領域へコピーしました: {external}")

            if not external.exists():
                external = download_latest_ytdlp(external, None if quiet else self.log)
                if not quiet:
                    self.log(f"yt-dlp.exe を取得しました: {external}")

            if update:
                before = get_ytdlp_version(external)
                result = run_command([str(external), "-U"], timeout=180)
                output = "\n".join([result.stdout.strip(), result.stderr.strip()]).strip()
                if output and not quiet:
                    for line in output.splitlines()[-12:]:
                        self.log(line)
                if result.returncode != 0:
                    if quiet:
                        raise RuntimeError("更新チェックに失敗しました")
                    self.log("自己更新に失敗したため、公式リリースを直接取得します。")
                    external = download_latest_ytdlp(external, self.log)
                after = get_ytdlp_version(external)
                if before != after:
                    self.log(f"yt-dlpを更新しました: {before} -> {after}")
                elif not quiet:
                    self.log(f"yt-dlpは最新版です: {after}")

            self._emit("engine")
            return external

    def _start_download(self) -> None:
        if self.download_thread and self.download_thread.is_alive():
            return

        url = self.url_var.get().strip()
        if not url:
            self._show_warning("URL未入力", "YouTube URLを入力してください。")
            return
        if not is_youtube_url(url):
            self._show_warning("URL確認", "YouTubeのURLを入力してください。")
            return

        self.ffmpeg_dir = find_ffmpeg_dir()
        self._update_ffmpeg_status()
        if not self.ffmpeg_dir:
            self._show_error(
                "FFmpegが必要です",
                "ffmpeg\\bin に ffmpeg.exe と ffprobe.exe を置くか、FFmpegをPATHに追加してください。",
            )
            return

        try:
            self.save_path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._show_error("保存先エラー", f"保存先を作成できませんでした。\n{exc}")
            return

        self._save_current_settings()
        self.cancel_event.clear()
        self.last_output_path = None
        self.progress_var.set(0)
        self.status_var.set("準備中")
        self.detail_var.set("")
        self._set_busy(True)

        self.download_thread = threading.Thread(target=self._download_worker, args=(url,), daemon=True)
        self.download_thread.start()

    def _cancel_download(self) -> None:
        if self.download_thread and self.download_thread.is_alive():
            self.cancel_event.set()
            self.status_var.set("キャンセル中")
            self.log("キャンセルを要求しました")
            self._terminate_current_process()

    def _download_worker(self, url: str) -> None:
        try:
            ytdlp = self._ensure_ytdlp_executable(update=False)
            if self.auto_update_var.get():
                try:
                    self._ensure_ytdlp_executable(update=True, quiet=True)
                    ytdlp = external_ytdlp_path()
                except Exception as exc:
                    self.log(f"yt-dlp自動更新はスキップされました: {exc}")
            self.log(f"開始: {url}")
            self.log(f"保存先: {self.save_path}")
            self.log(f"yt-dlp: {get_ytdlp_version(ytdlp)}")
            command = self._build_ytdlp_command(ytdlp, url)
            output_path = self._run_ytdlp_process(command)
            self._emit("done", True, "ダウンロードが完了しました。", output_path)
        except UserCancelled:
            self.log("キャンセルしました")
            self._emit("done", False, "キャンセルしました。", None)
        except Exception as exc:
            self.log(f"エラー: {exc}")
            self._emit("done", False, f"ダウンロード中にエラーが発生しました。\n{exc}", None)
        finally:
            self.current_process = None

    def _build_ytdlp_command(self, ytdlp: Path, url: str) -> list[str]:
        command = [
            str(ytdlp),
            "--newline",
            "--no-color",
            "--windows-filenames",
            "--trim-filenames",
            "180",
            "--paths",
            str(self.save_path),
            "-o",
            "%(title).180B [%(id)s].%(ext)s",
            "--ffmpeg-location",
            str(self.ffmpeg_dir),
            "--retries",
            "10",
            "--fragment-retries",
            "10",
            "--socket-timeout",
            "45",
            "--concurrent-fragments",
            "4",
            "--progress-template",
            "download:YS_PROGRESS|%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
            "--print",
            "after_move:YS_FILE|%(filepath)s",
            "-f",
            self._format_selector(),
        ]

        command.append("--yes-playlist" if self.playlist_var.get() else "--no-playlist")

        js_runtime = find_js_runtime()
        if js_runtime:
            command.extend(["--js-runtimes", js_runtime])

        if self.file_type_var.get() == "MP3":
            command.extend(["-x", "--audio-format", "mp3", "--audio-quality", self._audio_quality_cli()])
        else:
            command.extend(["--merge-output-format", "mp4"])

        command.append(url)
        return command

    def _format_selector(self) -> str:
        if self.file_type_var.get() == "MP3":
            return "bestaudio/best"

        selected = self.video_quality_var.get()
        heights = {
            "2160p": 2160,
            "1440p": 1440,
            "1080p": 1080,
            "720p": 720,
            "480p": 480,
            "360p": 360,
        }
        height = heights.get(selected)
        limit = f"[height<={height}]" if height else ""
        return (
            f"bv*{limit}[ext=mp4]+ba[ext=m4a]/"
            f"bv*{limit}+ba/"
            f"b{limit}[ext=mp4]/"
            f"b{limit}/best"
        )

    def _audio_quality_cli(self) -> str:
        selected = self.audio_quality_var.get()
        if selected == "最高品質":
            return "0"
        return selected.replace("kbps", "K")

    def _run_ytdlp_process(self, command: list[str]) -> Path | None:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
            **subprocess_startupinfo(),
        )
        self.current_process = process
        output_queue: queue.Queue[str] = queue.Queue()

        def reader() -> None:
            assert process.stdout is not None
            for line in process.stdout:
                output_queue.put(line.rstrip("\r\n"))

        threading.Thread(target=reader, daemon=True).start()

        while process.poll() is None:
            if self.cancel_event.is_set():
                self._terminate_current_process()
                raise UserCancelled()
            self._drain_process_output(output_queue)
            time.sleep(0.1)

        self._drain_process_output(output_queue)
        return_code = process.wait()
        if self.cancel_event.is_set():
            raise UserCancelled()
        if return_code != 0:
            raise RuntimeError(f"yt-dlp がエラー終了しました。終了コード: {return_code}")
        return self.last_output_path

    def _drain_process_output(self, output_queue: queue.Queue[str]) -> None:
        while True:
            try:
                line = output_queue.get_nowait()
            except queue.Empty:
                return
            self._handle_ytdlp_line(line)

    def _handle_ytdlp_line(self, line: str) -> None:
        if not line:
            return
        if line.startswith("YS_PROGRESS|"):
            _, percent_text, speed, eta = (line.split("|", 3) + ["-", "-", "-"])[:4]
            percent = parse_percent(percent_text)
            detail = f"{clean_progress_text(percent_text)} / 速度 {clean_progress_text(speed)} / 残り {clean_progress_text(eta)}"
            self._emit("status", "ダウンロード中", None)
            self._emit("progress", percent, detail)
            return
        if line.startswith("YS_FILE|"):
            path_text = line.split("|", 1)[1].strip()
            if path_text and path_text != "NA":
                self.last_output_path = Path(path_text)
                self.log(f"出力: {self.last_output_path}")
            return
        if "Deleting original file" in line:
            return
        if "[Merger]" in line or "[ExtractAudio]" in line or "[Fixup" in line:
            self._emit("status", "変換中", line)
            self.log(line)
            return
        if line.startswith("[download] Destination:") or line.startswith("[download] "):
            if "100%" in line or "Destination:" in line or "has already been downloaded" in line:
                self.log(line)
            return
        self.log(line)

    def _terminate_current_process(self) -> None:
        process = self.current_process
        if not process or process.poll() is not None:
            return
        try:
            process.terminate()
            process.wait(timeout=5)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass

    def _finish_download(self, success: bool, message: str, output_path: Path | None) -> None:
        self._set_busy(False)
        self._emit("engine")
        if success:
            self.status_var.set("完了")
            self.detail_var.set(str(output_path) if output_path else "")
            if output_path:
                self.log(f"完了: {output_path.name}")
            else:
                self.log("完了")
            self._show_info("完了", message)
        else:
            self.status_var.set("停止")
            self.detail_var.set("")
            if "キャンセル" in message:
                self._show_info("キャンセル", message)
            else:
                self._show_error("エラー", message)

    def _update_ytdlp(self) -> None:
        if self.download_thread and self.download_thread.is_alive():
            self._show_warning("実行中", "ダウンロード中は更新できません。")
            return
        self._set_busy(True)
        self.status_var.set("yt-dlp更新中")
        threading.Thread(target=self._update_ytdlp_worker, daemon=True).start()

    def _update_ytdlp_worker(self) -> None:
        try:
            self._ensure_ytdlp_executable(update=True, quiet=False)
            version = get_ytdlp_version(external_ytdlp_path())
            self._emit("message", "showinfo", "yt-dlp更新", f"更新が完了しました。\n現在のバージョン: {version}")
            self._emit("status", "更新完了", None)
        except (OSError, urllib.error.URLError, subprocess.SubprocessError, RuntimeError) as exc:
            self.log(f"yt-dlp更新エラー: {exc}")
            self._emit("message", "showerror", "yt-dlp更新", f"更新に失敗しました。\n{exc}")
            self._emit("status", "更新失敗", None)
        finally:
            self._emit("busy", False)
            self._emit("engine")

    def _diagnose(self) -> None:
        self.ffmpeg_dir = find_ffmpeg_dir()
        self._update_ffmpeg_status()
        self._update_ytdlp_status()
        self.log("診断結果")
        self.log(f"アプリ: {APP_NAME} v{APP_VERSION}")
        self.log(f"Python: {sys.version.split()[0]} ({sys.executable})")
        self.log(f"yt-dlp: {self._engine_label()}")
        self.log(f"外部更新領域: {external_ytdlp_path()}")
        self.log(f"同梱yt-dlp: {bundled_ytdlp_path() or 'なし'}")
        self.log(f"FFmpeg: {self.ffmpeg_dir if self.ffmpeg_dir else '未検出'}")
        self.log(f"JSランタイム: {find_js_runtime() or '未検出'}")
        self.log(f"保存先: {self.save_path}")
        self.log(f"設定ファイル: {config_file()}")

    def _save_current_settings(self) -> None:
        save_settings(
            {
                "save_path": str(self.save_path),
                "file_type": self.file_type_var.get(),
                "video_quality": self.video_quality_var.get(),
                "audio_quality": self.audio_quality_var.get(),
                "playlist": self.playlist_var.get(),
                "auto_update_ytdlp": self.auto_update_var.get(),
            }
        )

    def _on_close(self) -> None:
        if self.download_thread and self.download_thread.is_alive():
            should_close = messagebox.askyesno("確認", "ダウンロード中です。キャンセルして終了しますか？")
            if not should_close:
                return
            self.cancel_event.set()
            self._terminate_current_process()
        self._save_current_settings()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    YouTubeDownloader(root)
    root.mainloop()


def self_test() -> int:
    checks = {
        "ffmpeg": find_ffmpeg_dir() is not None,
        "url_parser": is_youtube_url("https://youtu.be/dQw4w9WgXcQ"),
        "yt_dlp": find_ytdlp_executable() is not None,
    }
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    if "--download-ytdlp" in sys.argv:
        print(prepare_build_ytdlp())
        raise SystemExit(0)
    if "--self-test" in sys.argv:
        raise SystemExit(self_test())
    main()
