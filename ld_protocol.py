"""
Pioneer LD-V8000 / LD-V4000-compatible RS-232 command protocol.

Command set modeled on Pioneer's published RS-232C command reference for the
LD-V4400/LD-V8000 industrial LaserDisc players (and the near-identical
protocol shared by later Pioneer disc players). Commands are ASCII, may be
preceded by a decimal numeric argument, use a two-letter mnemonic, and are
terminated with a carriage return (0x0D). The player acknowledges each
command with "R\r" on success or "E<nn>\r" on error.

    [number] MN <CR>

Examples:
    "PL\r"      -> Play
    "5CH\r"     -> Chapter search: jump to chapter 5 and play
    "90TM\r"    -> Time search: seek to 00:01:30 within the current chapter
    "PA\r"      -> Pause (still frame)

Only the subset of the real command set that maps onto "play a chapter from
a YouTube playlist" is implemented. Two commands (SF/SR) are repurposed from
their real meaning (single-frame step) to "next/previous chapter" because a
browser-embedded YouTube player has no frame-accurate step interface -- that
deviation is called out below.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Optional


class ErrorCode(Enum):
    COMM_ERROR = "E01"        # malformed / unparseable command
    NOT_AVAILABLE = "E02"     # command understood but not supported here
    MISSING_ARGUMENT = "E03"  # command requires a numeric argument
    SEARCH_ERROR = "E04"      # chapter/time out of range


class CommandKind(Enum):
    OPEN = auto()           # OP  - power on / initialize player+browser
    CLOSE = auto()          # CL  - return to idle/ready state
    REJECT = auto()         # RJ  - stop and eject (reset to idle)
    PLAY = auto()           # PL  - play
    PAUSE = auto()          # PA  - pause / still frame
    CHAPTER = auto()        # nCH - chapter search-and-play (n = chapter/track)
    TIME = auto()           # nTM - time search within current chapter (n = seconds)
    STEP_FORWARD = auto()   # SF  - next chapter (repurposed from frame step)
    STEP_REVERSE = auto()   # SR  - previous chapter (repurposed from frame step)
    SCAN_FORWARD = auto()   # SC  - fast-forward scan
    SCAN_STOP = auto()      # SS  - resume normal speed
    REPEAT_MODE = auto()    # nRM - 0 = off, 1 = repeat chapter, 2 = repeat playlist
    UNDOCUMENTED = auto()   # ?P, SA, FR, NF, bare CH - accepted and logged, but their
                             # real-world behavior isn't in the command reference we have,
                             # so they're treated as a no-op rather than rejected.


# Two-letter mnemonic -> command kind
_MNEMONICS = {
    "OP": CommandKind.OPEN,
    "CL": CommandKind.CLOSE,
    "RJ": CommandKind.REJECT,
    "PL": CommandKind.PLAY,
    "PA": CommandKind.PAUSE,
    "CH": CommandKind.CHAPTER,
    "TM": CommandKind.TIME,
    "SF": CommandKind.STEP_FORWARD,
    "SR": CommandKind.STEP_REVERSE,
    "SC": CommandKind.SCAN_FORWARD,
    "SS": CommandKind.SCAN_STOP,
    "RM": CommandKind.REPEAT_MODE,
    "?P": CommandKind.UNDOCUMENTED,
    "SA": CommandKind.UNDOCUMENTED,
    "FR": CommandKind.UNDOCUMENTED,
    "NF": CommandKind.UNDOCUMENTED,
}

_REQUIRES_ARGUMENT = {CommandKind.CHAPTER, CommandKind.TIME, CommandKind.REPEAT_MODE}

CR = "\r"


@dataclass
class Command:
    kind: CommandKind
    argument: Optional[int] = None
    mnemonic: Optional[str] = None


class ProtocolError(Exception):
    def __init__(self, code: ErrorCode):
        self.code = code
        super().__init__(code.value)


def parse_command(raw: str) -> Command:
    """Parse a single CR-terminated command frame (CR already stripped)."""
    raw = raw.strip()
    if not raw:
        raise ProtocolError(ErrorCode.COMM_ERROR)

    digits = ""
    i = 0
    while i < len(raw) and raw[i].isdigit():
        digits += raw[i]
        i += 1

    mnemonic = raw[i:].upper()
    kind = _MNEMONICS.get(mnemonic)
    if kind is None:
        raise ProtocolError(ErrorCode.COMM_ERROR)

    # Bare "CH" (no chapter number) isn't documented in our command
    # reference -- unlike "nCH" chapter search, treat it as an undocumented
    # no-op instead of demanding a missing argument.
    if kind is CommandKind.CHAPTER and digits == "":
        kind = CommandKind.UNDOCUMENTED

    if kind in _REQUIRES_ARGUMENT and digits == "":
        raise ProtocolError(ErrorCode.MISSING_ARGUMENT)

    argument = int(digits) if digits != "" else None
    return Command(kind=kind, argument=argument, mnemonic=mnemonic)


def ack() -> str:
    return "R" + CR


def nak(code: ErrorCode) -> str:
    return code.value + CR
