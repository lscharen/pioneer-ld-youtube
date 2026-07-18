#!/usr/bin/env python3
"""Serial-port server that speaks the Pioneer LD-V8000-compatible LaserDisc
protocol (see ld_protocol.py) and plays back a YouTube playlist -- one
playlist video per LD "chapter" -- in a full-screen browser window.

Usage:
    export YOUTUBE_API_KEY=...          # Windows: $env:YOUTUBE_API_KEY = "..."
    python3 server.py --port /dev/ttyUSB0 --playlist PLxxxxxxxxxxxxxxxx
    python  server.py --port COM3       --playlist PLxxxxxxxxxxxxxxxx   # Windows

For testing without a real serial controller or display: omit --port (or
pass --fake-serial) to type commands on stdin instead of using a real serial
port, --headless to skip opening a real browser window (chapter/state changes
are still fully exercised), and --no-kiosk to open the browser as a regular
window instead of full-screen kiosk mode.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

import serial

import ld_protocol as ldp
from browser_player import BrowserPlayer
from youtube_playlist import PlaylistError, fetch_playlist_chapters

log = logging.getLogger("ld_server")

DEFAULT_SERIAL_PORT = "COM3" if sys.platform.startswith("win") else "/dev/ttyUSB0"


def handle_command(player: BrowserPlayer, cmd: ldp.Command) -> str:
    try:
        if cmd.kind is ldp.CommandKind.OPEN:
            pass  # browser/player already initialized at startup
        elif cmd.kind is ldp.CommandKind.CLOSE:
            player.stop()
        elif cmd.kind is ldp.CommandKind.REJECT:
            player.stop()
        elif cmd.kind is ldp.CommandKind.PLAY:
            player.play()
        elif cmd.kind is ldp.CommandKind.PAUSE:
            player.pause()
        elif cmd.kind is ldp.CommandKind.CHAPTER:
            player.goto_chapter(cmd.argument)
        elif cmd.kind is ldp.CommandKind.TIME:
            player.seek_seconds(cmd.argument)
        elif cmd.kind is ldp.CommandKind.STEP_FORWARD:
            player.next_chapter()
        elif cmd.kind is ldp.CommandKind.STEP_REVERSE:
            player.previous_chapter()
        elif cmd.kind is ldp.CommandKind.SCAN_FORWARD:
            player.scan_forward()
        elif cmd.kind is ldp.CommandKind.SCAN_STOP:
            player.scan_stop()
        elif cmd.kind is ldp.CommandKind.REPEAT_MODE:
            pass  # not yet implemented; accepted so callers don't error out
        elif cmd.kind is ldp.CommandKind.UNDOCUMENTED:
            log.info(
                "undocumented command %s (argument=%s); accepted as no-op, behavior unknown",
                cmd.mnemonic,
                cmd.argument,
            )
        else:
            return ldp.nak(ldp.ErrorCode.NOT_AVAILABLE)
    except ValueError:
        return ldp.nak(ldp.ErrorCode.SEARCH_ERROR)
    except Exception:
        log.exception("command failed: %s", cmd)
        return ldp.nak(ldp.ErrorCode.COMM_ERROR)

    return ldp.ack()


def run_serial_loop(port_path: str, baudrate: int, player: BrowserPlayer, echo: bool = False):
    with serial.Serial(port_path, baudrate=baudrate, timeout=1) as port:
        log.info("listening on %s @ %d baud", port_path, baudrate)
        buf = ""
        while True:
            chunk = port.read(1)
            if not chunk:
                continue
            if echo:
                sys.stdout.write(f">> {chunk!r}\n")
                sys.stdout.flush()
            char = chunk.decode("ascii", errors="ignore")
            if char == ldp.CR:
                response = dispatch_line(player, buf)
                buf = ""
                port.write(response.encode("ascii"))
            else:
                buf += char


def run_stdin_loop(player: BrowserPlayer, echo: bool = False):
    log.info("fake-serial mode: type commands like '5CH', 'PL', 'PA', 'SF' then Enter")
    for line in sys.stdin:
        line = line.strip()
        if echo:
            sys.stdout.write(f">> {line!r}\n")
            sys.stdout.flush()
        response = dispatch_line(player, line)
        sys.stdout.write(f"<< {response!r}\n")
        sys.stdout.flush()


def dispatch_line(player: BrowserPlayer, line: str) -> str:
    line = line.replace("\r", "").replace("\n", "")
    try:
        cmd = ldp.parse_command(line)
    except ldp.ProtocolError as e:
        log.warning("bad command %r: %s", line, e.code)
        return ldp.nak(e.code)
    log.info("command: %r -> %s", line, cmd)
    return handle_command(player, cmd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--playlist",
        default=os.environ.get("YOUTUBE_PLAYLIST_ID"),
        help="YouTube playlist ID (default: $YOUTUBE_PLAYLIST_ID from .env)",
    )
    parser.add_argument("--api-key", default=None, help="YouTube Data API key (or set YOUTUBE_API_KEY)")
    parser.add_argument(
        "--port",
        default=None,
        help=f"Serial port device (default: {DEFAULT_SERIAL_PORT} on this platform). "
        "If omitted entirely, commands are read from stdin instead of a serial port.",
    )
    parser.add_argument("--baudrate", type=int, default=4800)
    parser.add_argument("--fake-serial", action="store_true", help="Read commands from stdin instead of a real serial port")
    parser.add_argument("--headless", action="store_true", help="Run Chrome headless (for testing without a display)")
    parser.add_argument(
        "--no-kiosk",
        action="store_true",
        help="Open the browser as a regular window instead of full-screen kiosk mode (for development)",
    )
    parser.add_argument(
        "--display",
        type=int,
        default=None,
        help="0-based monitor index to open the browser on (see --list-displays). "
        "If omitted, defaults to the first non-primary monitor (falling back to the "
        "only monitor if there's just one).",
    )
    parser.add_argument(
        "--list-displays",
        action="store_true",
        help="List detected monitors (index, position, size) and exit",
    )
    parser.add_argument("--http-port", type=int, default=8843)
    parser.add_argument(
        "--echo",
        action="store_true",
        help="Print raw data received from the serial port (or stdin) before parsing it as commands",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)-8s %(message)s",
    )

    if args.list_displays:
        from screeninfo import get_monitors

        for i, m in enumerate(get_monitors()):
            primary = " (primary)" if m.is_primary else ""
            print(f"{i}: {m.width}x{m.height} at ({m.x},{m.y}){primary}")
        sys.exit(0)

    if not args.playlist:
        log.error("No playlist ID given. Pass --playlist or set YOUTUBE_PLAYLIST_ID in .env")
        sys.exit(1)

    try:
        chapters = fetch_playlist_chapters(args.playlist, api_key=args.api_key)
    except PlaylistError as e:
        log.error("%s", e)
        sys.exit(1)
    log.info("loaded %d chapters from playlist %s", len(chapters), args.playlist)
    for c in chapters:
        log.debug("  chapter %3d: %s (%s)", c.number, c.title, c.video_id)

    use_stdin = args.fake_serial or args.port is None

    player = BrowserPlayer(
        chapters,
        http_port=args.http_port,
        headless=args.headless,
        kiosk=not args.no_kiosk,
        display=args.display,
    )
    try:
        if use_stdin:
            if args.port is None and not args.fake_serial:
                log.info("No --port given; reading commands from stdin instead")
            run_stdin_loop(player, echo=args.echo)
        else:
            run_serial_loop(args.port, args.baudrate, player, echo=args.echo)
    except KeyboardInterrupt:
        pass
    finally:
        player.close()


if __name__ == "__main__":
    main()
