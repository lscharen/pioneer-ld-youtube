"""Drives a real, full-screen browser window as the "LaserDisc" video output.

Chrome is launched in --kiosk mode (borderless, fullscreen) pointed at a
small local page (web/player.html) that hosts the YouTube IFrame Player API.
Playback commands are sent to that page via Selenium's execute_script,
calling the ld*() functions defined in player.html. This is the "remote
command a browser" approach: no extra websocket/message-passing layer is
needed because chromedriver already gives us a synchronous JS execution
channel into the page.
"""

from __future__ import annotations

import http.server
import logging
import os
import threading
import time
from typing import List, Optional

from screeninfo import get_monitors
from selenium import webdriver
from selenium.webdriver.chrome.options import Options

from youtube_playlist import Chapter

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")

log = logging.getLogger("ld_server.browser")


def _select_monitor(display: Optional[int]):
    """Pick which physical monitor to open the browser window on.

    If `display` is given, it's a 0-based index into screeninfo's monitor
    list (see `--list-displays`). Otherwise, default to the first
    non-primary monitor: the terminal this program is launched from is
    almost always on the primary display, so "not primary" is a reasonable
    proxy for "a different screen than the one running this program."
    Falls back to the only monitor available, or None if detection fails
    or there are no monitors to choose from.
    """
    try:
        monitors = get_monitors()
    except Exception:
        log.warning("could not enumerate monitors; opening on the default display", exc_info=True)
        return None

    if not monitors:
        return None

    if display is not None:
        if display < 0 or display >= len(monitors):
            raise ValueError(f"--display {display} out of range (0-{len(monitors) - 1})")
        return monitors[display]

    for m in monitors:
        if not m.is_primary:
            return m
    return monitors[0]


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass


def _serve_web_dir(port: int) -> http.server.HTTPServer:
    handler = lambda *a, **kw: _QuietHandler(*a, directory=WEB_DIR, **kw)
    httpd = http.server.HTTPServer(("127.0.0.1", port), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd


class BrowserPlayer:
    """Controls the fullscreen browser tab that stands in for the LaserDisc
    video output. Chapter numbers here are 1-indexed to match the LD-V8000
    "nCH" command; chapter 1 == first video in the YouTube playlist."""

    def __init__(
        self,
        chapters: List[Chapter],
        http_port: int = 8843,
        headless: bool = False,
        kiosk: bool = True,
        display: Optional[int] = None,
    ):
        self.chapters = chapters
        self.current_chapter: Optional[int] = None
        self._httpd = _serve_web_dir(http_port)

        options = Options()
        if headless:
            # Headless is only useful for testing the command plumbing --
            # a real installation should omit this so the video is visible.
            options.add_argument("--headless=new")
        monitor = _select_monitor(display)
        if monitor is not None:
            # Positioning (and sizing) the window onto the target monitor
            # before --kiosk is what makes kiosk mode fullscreen on that
            # monitor instead of wherever Chrome opens by default.
            options.add_argument(f"--window-position={monitor.x},{monitor.y}")
            options.add_argument(f"--window-size={monitor.width},{monitor.height}")
            log.info(
                "opening browser on display at (%d,%d) %dx%d%s",
                monitor.x,
                monitor.y,
                monitor.width,
                monitor.height,
                " (primary)" if monitor.is_primary else "",
            )
        if kiosk:
            options.add_argument("--kiosk")
        options.add_argument("--autoplay-policy=no-user-gesture-required")
        options.add_argument("--noerrdialogs")
        options.add_argument("--disable-infobars")
        options.add_argument("--no-first-run")
        self.driver = webdriver.Chrome(options=options)
        self.driver.get(f"http://127.0.0.1:{http_port}/player.html")
        self._wait_until_ready()

    def _wait_until_ready(self, timeout: float = 15.0):
        deadline = time.time() + timeout
        while time.time() < deadline:
            state = self.driver.execute_script("return ldGetState();")
            if state.get("ready"):
                return
            time.sleep(0.2)
        raise RuntimeError("YouTube IFrame player did not become ready in time")

    def _chapter(self, number: int) -> Chapter:
        if number < 1 or number > len(self.chapters):
            raise ValueError(f"chapter {number} out of range (1-{len(self.chapters)})")
        return self.chapters[number - 1]

    # -- LD-V8000 command implementations -----------------------------

    def goto_chapter(self, number: int, start_seconds: float = 0):
        chapter = self._chapter(number)
        self.driver.execute_script(
            "ldLoadAndPlay(arguments[0], arguments[1]);", chapter.video_id, start_seconds
        )
        self.current_chapter = number

    def play(self):
        if self.current_chapter is None:
            self.goto_chapter(1)
        else:
            self.driver.execute_script("ldPlay();")

    def pause(self):
        self.driver.execute_script("ldPause();")

    def seek_seconds(self, seconds: float):
        self.driver.execute_script("ldSeek(arguments[0]);", seconds)

    def next_chapter(self):
        if self.current_chapter is None:
            self.goto_chapter(1)
        else:
            self.goto_chapter(min(self.current_chapter + 1, len(self.chapters)))

    def previous_chapter(self):
        if self.current_chapter is None:
            self.goto_chapter(1)
        else:
            self.goto_chapter(max(self.current_chapter - 1, 1))

    def scan_forward(self, rate: float = 4.0):
        self.driver.execute_script("ldSetRate(arguments[0]);", rate)

    def scan_stop(self):
        self.driver.execute_script("ldSetRate(1.0);")

    def stop(self):
        self.driver.execute_script("ldStop();")
        self.current_chapter = None

    def get_state(self) -> dict:
        return self.driver.execute_script("return ldGetState();")

    def close(self):
        try:
            self.driver.quit()
        finally:
            self._httpd.shutdown()
