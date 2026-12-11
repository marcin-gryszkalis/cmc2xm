#!/usr/bin/env python3
"""CMC2XM - convert Atari Chaos Music Composer (.cmc) songs to FastTracker 2 (.xm).

Only the note data is converted: the XM gets the notes, instrument numbers
and tempo of the CMC song, but no samples.  Load your own samples/instruments
into the resulting module in a tracker.

Originally written in Turbo Pascal by Marcin Gryszkalis (c) 1997,
rewritten in Python in 2026.
"""

import argparse
import os
import struct
import sys

VERSION = "2.0.0"

# ---------------------------------------------------------------------------
# CMC format (offsets are relative to the start of the file, i.e. they include
# the 6-byte Atari DOS binary header: $FFFF, load start, load end).
# ---------------------------------------------------------------------------
DOS_HDR = 6
OFS_SIGNATURE = DOS_HDR + 0x00   # 19 bytes, inverse-video " cmc data file "...
OFS_TEMPO = DOS_HDR + 0x13
OFS_PAT_LSB = DOS_HDR + 0x14     # 64 bytes
OFS_PAT_MSB = DOS_HDR + 0x54     # 64 bytes
OFS_SONG = DOS_HDR + 0x200       # 3 tracks of 0x55 lines each
SONG_LINES = 0x55
NUM_PATTERNS = 64
NUM_INSTRUMENTS = 26
MIN_SIZE = DOS_HDR + 0x300

CMC_SIGNATURE = bytes([0xA0, 0xE3, 0xED, 0xE3, 0xA0, 0xE4, 0xE1, 0xF4,
                       0xE1, 0xA0, 0xE6, 0xE9, 0xEC, 0xE5, 0xA0])

# Song-line commands (first track, high nibble with low nibble forced to $F).
CMD_STOP, CMD_JUMP, CMD_UP, CMD_DOWN = 0x8F, 0x9F, 0xAF, 0xBF
CMD_TEMPO, CMD_REPLAY, CMD_BREAK = 0xCF, 0xDF, 0xEF
CMD_NAMES = {CMD_STOP: "STOP", CMD_JUMP: "JUMP", CMD_UP: "UP", CMD_DOWN: "DOWN",
             CMD_TEMPO: "TEMPO", CMD_REPLAY: "REPLAY", CMD_BREAK: "BREAK"}

# XM limits
XM_CHANNELS = 4          # 3 CMC channels + 1 spare used for tempo effects
XM_MAX_ORDERS = 256
XM_MAX_PATTERNS = 256
XM_MAX_SPEED = 31


class CmcError(Exception):
    pass


def warn(msg):
    print(f"warning: {msg}", file=sys.stderr)


class CmcModule:
    def __init__(self, data):
        if len(data) < MIN_SIZE:
            raise CmcError(f"file too short ({len(data)} bytes)")
        if data[0:2] not in (b"\xff\xff", b"\x00\x00"):
            raise CmcError("not an Atari DOS binary file (missing $FFFF header)")
        self.data = data
        self.load_start, self.load_end = struct.unpack_from("<HH", data, 2)
        self.signature = data[OFS_SIGNATURE:OFS_SIGNATURE + 19]
        if self.signature[1:15] != CMC_SIGNATURE[1:]:
            warn("unrecognised CMC signature, trying anyway")
        # Jaskier's patch marks files with 48-row patterns by changing the
        # first signature byte from $A0 to $30.
        self.rows = 48 if self.signature[0] == 0x30 else 64
        self.tempo = data[OFS_TEMPO]
        self.tracks = [data[OFS_SONG + t * SONG_LINES:OFS_SONG + (t + 1) * SONG_LINES]
                       for t in range(3)]
        self.pattern_addr = [data[OFS_PAT_LSB + i] | (data[OFS_PAT_MSB + i] << 8)
                             for i in range(NUM_PATTERNS)]
        self.patterns = [self._parse_pattern(i) for i in range(NUM_PATTERNS)]

    @property
    def title(self):
        """Signature text decoded from Atari inverse video."""
        return "".join(chr(b & 0x7F) if 0x20 <= (b & 0x7F) < 0x7F else "."
                       for b in self.signature)

    def _parse_pattern(self, num):
        """Return a list of `rows` cells, each None or (note 1..63, instrument or None)."""
        addr = self.pattern_addr[num]
        ofs = addr - self.load_start + DOS_HDR
        if addr < self.load_start or not (MIN_SIZE <= ofs < len(self.data)):
            return None  # unused pattern
        cells = [None] * self.rows
        row = 0
        instrument = None
        overflow = False
        while ofs < len(self.data):
            b = self.data[ofs]
            ofs += 1
            if b == 0xFF:                      # end of pattern
                break
            if b < NUM_INSTRUMENTS:            # $00-$19: instrument for next note
                instrument = b
            elif 0x40 <= b <= 0x7E:            # $40-$7E: note
                if row < self.rows:
                    cells[row] = (b - 0x3F, instrument)
                else:
                    overflow = True
                row += 1
            elif b >= 0x80:                    # $80-$BD: skip (b - $7F) rows
                row += b - 0x7F
        if overflow:
            warn(f"pattern ${num:02X} has notes beyond row {self.rows}, ignored")
        return cells

    def line(self, pos):
        return tuple(t[pos] for t in self.tracks)

    def last_line(self):
        """Index of the last meaningful song line (same heuristic as ASAP)."""
        pos = SONG_LINES - 1
        while pos > 0:
            pos -= 1
            t0, t1, t2 = self.line(pos)
            if t0 < 0xB0 or t1 < 0x40 or t2 < 0x40:
                break
        return pos

    def subsong_starts(self):
        """Song lines where (sub)songs begin: line 0 and each line after STOP/BREAK."""
        starts = [0]
        for pos in range(self.last_line()):
            if self.tracks[0][pos] in (CMD_STOP, CMD_BREAK):
                starts.append(pos + 1)
        return starts


class Step:
    """One played song line: which CMC pattern each channel plays, and at what tempo."""
    __slots__ = ("pos", "patterns", "tempo")

    def __init__(self, pos, patterns, tempo):
        self.pos, self.patterns, self.tempo = pos, patterns, tempo


def walk_song(cmc, start):
    """Follow the song from line `start` like the CMC player does.

    Returns (steps, restart_index, end_reason).  REPLAY loops are unrolled,
    jumps/tempo changes are resolved.  restart_index is the step the song
    loops back to (None if it stops).
    Logic follows ParseCmcSong from ASAP (asap.sourceforge.net).
    """
    SEEN_NOW, SEEN_BEFORE, SEEN_REPEAT = 1, 2, 3
    tempo = cmc.tempo
    rep_start = rep_end = rep_times = 0
    seen = [0] * SONG_LINES
    first_step = {}      # song line -> index of the first step playing it
    steps = []
    pos = start
    while 0 <= pos < SONG_LINES:
        if pos == rep_end and rep_times > 0:
            for i in range(SONG_LINES):
                if seen[i] in (SEEN_NOW, SEEN_REPEAT):
                    seen[i] = 0
            rep_times -= 1
            pos = rep_start
        if seen[pos]:
            if seen[pos] == SEEN_NOW:          # endless loop of commands only
                return steps, None, "command loop"
            return steps, first_step.get(pos, 0), f"loops to line ${pos:02X}"
        seen[pos] = SEEN_NOW
        p1, p2, p3 = cmc.line(pos)
        if 0xFE in (p1, p2, p3):               # empty line, skipped
            pos += 1
            continue
        cmd = p1 | 0x0F
        if cmd == CMD_STOP:
            return steps, None, f"STOP at line ${pos:02X}"
        if cmd == CMD_JUMP:
            pos = p2
        elif cmd == CMD_UP:
            pos -= p2
        elif cmd == CMD_DOWN:
            pos += p2
        elif cmd == CMD_TEMPO:
            if p2 >= 0x80:
                return steps, None, f"TEMPO ${p2:02X} (stop) at line ${pos:02X}"
            tempo = p2
            pos += 1
        elif cmd == CMD_REPLAY:
            pos += 1
            rep_start, rep_end, rep_times = pos, pos + p2, p3 - 1
        elif cmd == CMD_BREAK:
            return steps, 0, f"BREAK at line ${pos:02X}, loops to start"
        else:                                  # normal line: play patterns
            mark = SEEN_REPEAT if rep_times > 0 else SEEN_BEFORE
            for i in range(SONG_LINES):
                if seen[i] == SEEN_NOW:
                    seen[i] = mark
            first_step.setdefault(pos, len(steps))
            steps.append(Step(pos, (p1, p2, p3), tempo))
            pos += 1
    return steps, None, "end of song table"


# ---------------------------------------------------------------------------
# XM writer
# ---------------------------------------------------------------------------

def xm_speed(tempo):
    if tempo < 1:
        warn(f"tempo {tempo} not representable in XM, using 1")
        return 1
    if tempo > XM_MAX_SPEED:
        warn(f"tempo {tempo} too high for XM (max {XM_MAX_SPEED}), clamped")
        return XM_MAX_SPEED
    return tempo


def pack_pattern(cmc, patterns, speed, transpose):
    """Build packed XM pattern data for one song line."""
    out = bytearray()
    for row in range(cmc.rows):
        for ch in range(XM_CHANNELS):
            cell = None
            if ch < 3 and patterns[ch] < NUM_PATTERNS and cmc.patterns[patterns[ch]]:
                cell = cmc.patterns[patterns[ch]][row]
            if cell:
                note, ins = cell
                xm_note = note + transpose
                if not 1 <= xm_note <= 96:
                    warn(f"note out of XM range after transposition ({xm_note}), skipped")
                    out.append(0x80)
                elif ins is None:
                    out += bytes([0x81, xm_note])
                else:
                    out += bytes([0x83, xm_note, ins + 1])
            elif ch == 3 and row == 0 and speed is not None:
                out += bytes([0x98, 0x0F, speed])   # effect F: set speed
            else:
                out.append(0x80)
    return bytes(out)


def build_xm(cmc, steps, restart, title, transpose, with_instruments):
    if not steps:
        raise CmcError("song plays no patterns")
    if len(steps) > XM_MAX_ORDERS:
        warn(f"song has {len(steps)} positions, truncated to {XM_MAX_ORDERS}")
        steps = steps[:XM_MAX_ORDERS]
        if restart is not None and restart >= XM_MAX_ORDERS:
            restart = None

    initial_speed = xm_speed(steps[0].tempo)
    speeds = [xm_speed(s.tempo) for s in steps]

    # Decide where a "set speed" effect is needed.
    set_speed = [None] * len(steps)
    for i in range(1, len(steps)):
        if speeds[i] != speeds[i - 1]:
            set_speed[i] = speeds[i]
    if restart is not None and speeds[restart] != speeds[-1]:
        set_speed[restart] = speeds[restart]

    # Identical song lines share one XM pattern.
    pattern_index = {}
    pattern_data = []
    orders = []
    for step, spd in zip(steps, set_speed):
        key = (step.patterns, spd)
        if key not in pattern_index:
            if len(pattern_data) >= XM_MAX_PATTERNS:
                raise CmcError("too many distinct patterns for XM")
            pattern_index[key] = len(pattern_data)
            pattern_data.append(pack_pattern(cmc, step.patterns, spd, transpose))
        orders.append(pattern_index[key])

    used_ins = {cell[1] for p in cmc.patterns if p for cell in p if cell and cell[1] is not None}
    num_ins = (max(used_ins) + 1) if (with_instruments and used_ins) else 0

    out = bytearray()
    out += b"Extended Module: "
    out += title.encode("ascii", "replace")[:20].ljust(20, b"\0")
    out += b"\x1a"
    out += f"CMC2XM {VERSION}".encode().ljust(20, b" ")
    out += struct.pack("<H", 0x0104)
    out += struct.pack("<IHHHHHHHH", 276, len(orders), restart or 0, XM_CHANNELS,
                       len(pattern_data), num_ins, 1, initial_speed, 125)
    out += bytes(orders).ljust(256, b"\0")

    for data in pattern_data:
        out += struct.pack("<IBHH", 9, 0, cmc.rows, len(data))
        out += data

    for i in range(num_ins):
        name = f"CMC instrument {i:02X}" if i in used_ins else ""
        out += struct.pack("<I22sBH", 29, name.encode().ljust(22, b"\0"), 0, 0)
    return bytes(out)


# ---------------------------------------------------------------------------
# Info dump / CLI
# ---------------------------------------------------------------------------

def song_cell(value, track):
    if value == 0xFE:
        return "--"
    if track == 0 and value >= 0x80 and (value | 0x0F) in CMD_NAMES:
        return CMD_NAMES[value | 0x0F][:2]
    if value == 0xFF:
        return ".."
    return f"{value:02X}"


def print_info(cmc, path):
    print(f"File:            {path}")
    print(f"Signature:       {cmc.title!r}")
    print(f"Load address:    ${cmc.load_start:04X}-${cmc.load_end:04X}")
    print(f"Tempo:           {cmc.tempo}")
    print(f"Pattern rows:    {cmc.rows}")
    used = [i for i, p in enumerate(cmc.patterns) if p]
    print(f"Patterns:        {len(used)} ({' '.join(f'{i:02X}' for i in used)})")
    print("Song (line: track1 track2 track3, command abbreviations: "
          "ST JU UP DO TE RE BR):")
    last = cmc.last_line()
    for pos in range(last + 1):
        t = cmc.line(pos)
        print(f"  {pos:02X}: {song_cell(t[0], 0)} {song_cell(t[1], 1)} {song_cell(t[2], 2)}")
    print("Subsongs:")
    for n, start in enumerate(cmc.subsong_starts()):
        steps, restart, reason = walk_song(cmc, start)
        print(f"  {n}: starts at line ${start:02X}, {len(steps)} positions, {reason}")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Convert Atari Chaos Music Composer (.cmc) songs to FastTracker 2 "
                    "(.xm) modules. Only notes are converted; the XM has no samples.")
    ap.add_argument("input", help="input .cmc file")
    ap.add_argument("-o", "--output",
                    help="output .xm file (default: input name with .xm); with --all, "
                         "the subsong number is inserted before the extension")
    songs = ap.add_mutually_exclusive_group()
    songs.add_argument("-s", "--song", type=int, default=0,
                       help="subsong number to convert (default 0, see --info)")
    songs.add_argument("-a", "--all", action="store_true",
                       help="convert every subsong to numbered files (NAME.0.xm, NAME.1.xm, ...)")
    ap.add_argument("-t", "--transpose", type=int, default=24,
                    help="semitones added to CMC notes (default 24: CMC C-1 -> XM C-3)")
    ap.add_argument("-i", "--info", action="store_true",
                    help="show song details and subsongs, do not write anything")
    ap.add_argument("--no-instruments", action="store_true",
                    help="do not write empty, named instrument slots")
    ap.add_argument("-V", "--version", action="version", version=f"%(prog)s {VERSION}")
    args = ap.parse_args(argv)

    try:
        with open(args.input, "rb") as f:
            cmc = CmcModule(f.read())
        if args.info:
            print_info(cmc, args.input)
            return 0
        starts = cmc.subsong_starts()
        if not args.all and not 0 <= args.song < len(starts):
            raise CmcError(f"no subsong {args.song} (file has {len(starts)})")
    except (OSError, CmcError) as e:
        print(f"cmc2xm: {e}", file=sys.stderr)
        return 1

    stem = os.path.splitext(os.path.basename(args.input))[0]
    out_base, out_ext = os.path.splitext(args.output or os.path.splitext(args.input)[0] + ".xm")
    if args.all:
        songs = range(len(starts))
    else:
        songs = [args.song]
    failed = 0
    for song in songs:
        out = f"{out_base}.{song}{out_ext}" if args.all else out_base + out_ext
        title = f"{stem} #{song}" if args.all else stem
        try:
            steps, restart, reason = walk_song(cmc, starts[song])
            xm = build_xm(cmc, steps, restart, title, args.transpose,
                          not args.no_instruments)
            with open(out, "wb") as f:
                f.write(xm)
        except (OSError, CmcError) as e:
            print(f"cmc2xm: subsong {song}: {e}", file=sys.stderr)
            failed += 1
            continue
        print(f"{args.input} -> {out}: subsong {song} of {len(starts)}, "
              f"{len(steps)} positions, {reason}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
