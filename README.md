# cmc2xm

Converts Atari **Chaos Music Composer** songs (`.cmc`) to **FastTracker 2** modules (`.xm`).

Only the notes are converted. The XM contains the notes, instrument numbers and tempo,
but **no samples**, so it plays silent until you load your own samples/instruments in a
tracker (MilkyTracker, OpenMPT, FT2 clone, …).

Requires Python 3.8+ and no other packages.

```
./cmc2xm.py SONG.CMC                 # writes SONG.xm (subsong 0)
./cmc2xm.py -i SONG.CMC              # show song table and subsongs
./cmc2xm.py -s 2 SONG.CMC -o x.xm    # convert subsong 2
./cmc2xm.py -a SONG.CMC              # all subsongs: SONG.0.xm, SONG.1.xm, ...
./cmc2xm.py -t 12 SONG.CMC           # transpose by 12 instead of the default 24
```

## How the conversion works

* CMC channels 1–3 become XM channels 1–3. Channel 4 is otherwise empty and carries the
  `Fxx` (set speed) effects.
* The CMC tempo (frames per row at 50 Hz) becomes the XM speed, with BPM 125 (50 Hz).
* The song table is followed the way the CMC player follows it: JUMP/UP/DOWN, TEMPO,
  REPLAY (unrolled), STOP and BREAK are applied, and `$FE` lines are skipped. The XM restart
  position is set to where the song loops. Identical song lines share one XM pattern.
* A CMC file can hold several subsongs, each starting after a STOP or BREAK line. Use `-i`
  to list them, `-s N` to pick one, or `-a` to convert them all into numbered files.
* CMC instrument `n` becomes XM instrument `n+1`. Empty, named instrument slots are written so
  you can see which ones the song uses (`--no-instruments` turns this off).
* Files patched by Jaskier (signature byte `$30`) use 48-row patterns.

Song-table semantics follow `ParseCmcSong` from [ASAP](https://asap.sourceforge.net/).
Format notes are in `cmc.md` and `xm.txt`. The original 1997 Turbo Pascal version is
`cmc2xm.pas`.
