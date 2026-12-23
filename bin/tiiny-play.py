#!/usr/bin/env python3
"""Play one WAV file: tiiny-play.py WHO FILE [VOLUME]. For `say` and `music --play`.

VOLUME is 0 to 100, on the scale a desktop's volume slider uses (the cube of the
fraction, so 50 is 18 dB down). The samples are scaled here, in a temporary copy,
because the four players disagree: aplay has no volume option, and paplay, pw-play
and ffplay each count differently. FILE itself is never changed.

Exit codes: 0 played, 1 the player failed or the audio can't be turned down,
3 no player.
"""
import array
import os
import shutil
import struct
import subprocess
import sys
import tempfile

PLAYERS = (("paplay",), ("pw-play",), ("aplay",),
           ("ffplay", "-autoexit", "-nodisp", "-loglevel", "error"))
PCM, FLOAT, EXTENSIBLE = 1, 3, 0xFFFE
SAMPLES = {(PCM, 16): "h", (PCM, 32): "i", (FLOAT, 32): "f"}


def scaled(raw, volume):
    """The WAV `raw` at `volume`, or ValueError with what is wrong with it."""
    if raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError("it is not a WAV file")
    pos, kind = 12, None
    while pos + 8 <= len(raw):
        name, size = struct.unpack_from("<4sI", raw, pos)
        pos += 8
        if name == b"fmt ":
            tag, _, _, _, _, bits = struct.unpack_from("<HHIIHH", raw, pos)
            if tag == EXTENSIBLE:  # the real tag opens the sub-format field
                tag, = struct.unpack_from("<H", raw, pos + 24)
            kind = (tag, bits)
        elif name == b"data":
            if kind not in SAMPLES:
                raise ValueError("its sample format is not one ttt can change: %s" % (kind,))
            samples = array.array(SAMPLES[kind])
            # A streamed file may give a size of 0 or 0xFFFFFFFF: take what is there.
            end = pos + size if 0 < size <= len(raw) - pos else len(raw)
            end -= (end - pos) % samples.itemsize
            samples.frombytes(raw[pos:end])
            if sys.byteorder == "big":
                samples.byteswap()
            gain = (volume / 100) ** 3
            quiet = (s * gain for s in samples)
            samples = array.array(samples.typecode,
                                  quiet if kind[0] == FLOAT else map(int, quiet))
            if sys.byteorder == "big":
                samples.byteswap()
            return raw[:pos] + samples.tobytes() + raw[end:]
        pos += size + size % 2
    raise ValueError("it has no audio data")


def main(who, path, volume=100):
    player = next((p for p in PLAYERS if shutil.which(p[0])), None)
    if not player:
        print("ttt %s: no audio player found (paplay, pw-play, aplay or ffplay)" % who,
              file=sys.stderr)
        return 3
    with tempfile.TemporaryDirectory(prefix="ttt-play-") as tmp:
        if volume < 100:
            try:
                with open(path, "rb") as f:
                    quiet = scaled(f.read(), volume)
            except (OSError, ValueError, struct.error) as e:
                # Playing it at full volume instead would be a nasty surprise.
                print("ttt %s: not played: can't change the volume of this audio (%s)"
                      % (who, e), file=sys.stderr)
                return 1
            path = os.path.join(tmp, "play.wav")
            with open(path, "wb") as f:
                f.write(quiet)
        rc = subprocess.run([*player, path]).returncode
    if rc:
        print("ttt %s: %s failed (exit %d)" % (who, player[0], rc), file=sys.stderr)
    return 1 if rc else 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
    except KeyboardInterrupt:
        sys.exit(130)
