# Pioneer LD-V8000 -> YouTube LaserDisc emulator

A Python server that listens on a serial port, speaks the Pioneer
LD-V8000/LD-V4000-family RS-232 LaserDisc control protocol, and plays back a
YouTube playlist -- one video per LaserDisc "chapter" -- full-screen in
Chrome. Point any real Pioneer LD controller, barcode-driven kiosk
interface, or old interactive-video software at it and it should behave
like a disc is loaded.

## How it works

- `ld_protocol.py` -- parses/encodes the wire protocol (ASCII, `<CR>`-terminated,
  optional numeric argument + 2-letter mnemonic, `R\r`/`E0x\r` responses).
- `youtube_playlist.py` -- calls the YouTube Data API v3 `playlistItems.list`
  endpoint and turns the playlist into a 1-indexed chapter list (chapter 1 =
  first video).
- `browser_player.py` -- launches Chrome in `--kiosk` mode (borderless,
  fullscreen) pointed at `web/player.html`, which hosts a YouTube IFrame
  Player. Commands are sent into the page via Selenium's `execute_script`,
  calling JS functions (`ldLoadAndPlay`, `ldPlay`, `ldPause`, `ldSeek`, ...)
  defined in that page -- no extra IPC layer needed.
- `server.py` -- ties it together: reads the serial port byte by byte,
  splits on `<CR>`, parses each frame, and dispatches to the browser player.

## Setup

```bash
pip install -r requirements.txt
```

You also need:
- Google Chrome (or Chromium) and a matching `chromedriver` on your `PATH`.
- A YouTube Data API v3 key: https://console.cloud.google.com/apis/library/youtube.googleapis.com

Create a `.env` file in this directory (not checked into git -- see `.gitignore`):

```
YOUTUBE_API_KEY=AIza...
YOUTUBE_PLAYLIST_ID=PLxxxxxxxxxxxxxxxx
```

## Running

### Linux / macOS / WSL

```bash
./run.sh --port /dev/ttyUSB0 --baudrate 9600
```

`run.sh` loads `.env` and execs `server.py`. Any extra flags are passed
through, e.g. to override the playlist: `./run.sh --playlist PLotherOne`.

### Windows (native, not WSL)

Running directly on Windows avoids the USB passthrough dance WSL2 requires
(`usbipd-win`) for reaching a USB-to-serial adapter -- Windows sees the cable
natively as a `COM` port.

```powershell
.\run.ps1 --port COM3 --baudrate 9600
```

`run.ps1` loads `.env` the same way `run.sh` does. Requirements are the same
(`pip install -r requirements.txt`, Chrome + matching `chromedriver.exe` on
`PATH`). Check Device Manager -> Ports (COM & LPT) to find which `COM#` your
adapter enumerated as. `server.py` defaults `--port` to `COM3` on Windows and
`/dev/ttyUSB0` elsewhere, but pass `--port` explicitly if yours differs.

### Testing without real serial hardware

Use fake-serial mode and type commands on stdin:

```bash
./run.sh --fake-serial          # or: .\run.ps1 --fake-serial
5CH     # jump to chapter 5 and play
PA      # pause
PL      # resume
SF      # next chapter
SR      # previous chapter
90TM    # seek to 00:01:30 within the current chapter
```

Add `--headless` while testing on a machine with no display attached.

### Choosing which monitor the browser opens on

```bash
./run.sh --list-displays     # list detected monitors: index, position, size
./run.sh --display 1         # force it onto monitor index 1
```

If `--display` is omitted, it defaults to the first non-primary monitor
(falling back to the only monitor if there's just one) -- since the terminal
this is launched from is almost always on the primary display, this
generally opens the player on "the other screen" without any configuration.

## Command set implemented

| Command   | Meaning (real LD-V8000 semantics)              | Behavior here |
|-----------|--------------------------------------------------|---------------|
| `PL`      | Play                                              | Play/resume current chapter |
| `PA`      | Pause / still frame                               | Pause current video |
| `nCH`     | Chapter search (n = chapter number)               | Load & play playlist video #n |
| `nTM`     | Time search (n = seconds into the chapter)        | Seek within current video |
| `SF`      | Step forward (real device: single frame)          | **Repurposed:** next chapter |
| `SR`      | Step reverse (real device: single frame)          | **Repurposed:** previous chapter |
| `SC`      | Scan forward                                      | 4x playback rate |
| `SS`      | Scan stop                                         | Resume 1x playback rate |
| `OP`      | Open (power on)                                   | No-op ack (player is already initialized) |
| `CL`      | Close                                              | Stop playback, return to idle screen |
| `RJ`      | Reject / eject                                    | Stop playback, return to idle screen |
| `nRM`     | Repeat mode                                       | Accepted, not yet wired up |

`SF`/`SR` are the one deliberate deviation from the real protocol: the real
LD-V8000 steps a single video frame at a time, which has no equivalent in a
browser-embedded YouTube player. They're remapped to chapter skip, which is
the more useful behavior for a playlist jukebox. Everything else matches the
documented Pioneer command syntax (numeric prefix + 2-letter mnemonic +
`<CR>`, `R\r`/`E0x\r` responses).

Errors: `E01` malformed command, `E02` command not supported, `E03` missing
numeric argument, `E04` chapter/time out of range.
