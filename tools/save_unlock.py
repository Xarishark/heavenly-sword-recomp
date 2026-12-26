#!/usr/bin/env python3
"""Heavenly Sword (BCUS98132) USERDATA.DAT editor: unlock every chapter/checkpoint.

Usage:
  save_unlock.py IN_SAVE_DIR OUT_SAVE_DIR [options]
  save_unlock.py --dump SAVE_DIR_OR_USERDATA.DAT

Never edits in place: IN_SAVE_DIR is copied to OUT_SAVE_DIR (which must not
exist, or be empty) and only OUT/USERDATA.DAT is rewritten.

What it does (guest functions named below are the evidence):
  The save holds, per difficulty slot (3 of them), a u32 count and up to 44
  fixed 216-byte "checkpoint reached" records {s32 chapter, s32 checkpoint,
  f64 time, ...}. CHAPTER SELECT (guest func_002FFB90 / func_002FDFFC) unlocks
  chapter N when a record for the LAST checkpoint of chapter N-1 exists, and
  lets the cursor move onto checkpoint K of a chapter when record (N, K)
  exists. The game's own (debug) UnlockAllCheckpoints routine (func_004C1C70)
  simply creates a record for every (chapter, checkpoint >= 1) pair - exactly
  44 of them - and that is what this script reproduces.

Options:
  --all-difficulties   fill all three difficulty slots (default: only the
                       slot the save is currently playing, u32 at 0x30)
  --difficulty N       fill only slot N (0..2); may be repeated
  --hell               set "difficulty 0 completed" (byte 0xC8 |= 1): the
                       title menu then offers the difficulty (Hell mode) menu
  --glyphs             mark all 129 glyphs collected in the filled slots
  --latest CH:CP       make this record the last one (= "latest checkpoint",
                       used by Continue). Default order is ascending, so the
                       latest is chapter 6 checkpoint 4.
  --time SECONDS       f64 stored in new records (default 93784.0, the value
                       the game's own unlock routine writes)
"""
import argparse
import os
import shutil
import struct
import sys
import zlib

SIZE = 32768
CRC_END = 30784            # CRC32 covers [4, 30784)
VERSION = 0x1F
OFF_VERSION = 0x04
OFF_OPTIONS = 0x08         # 44 bytes, GameOptions; +40 = difficulty
OFF_DIFFICULTY = 0x30
OFF_BLOCK284 = 0x34        # manager+52 .. +336
OFF_COMPLETE_FLAGS = 0xC8  # block284+148: bit d = difficulty d completed
OFF_COUNTS = 0x150         # 3 x u32
OFF_RECORDS = 0x15C        # 3 slots x 44 records x 216 bytes
REC_SIZE = 216
MAX_RECS = 44
SLOT_SIZE = REC_SIZE * MAX_RECS  # 9504
OFF_GLYPHS = 0x70BC        # 3 x 129 u32, then u32 total, then 3 x u32
NUM_GLYPHS = 129
OFF_GLYPH_TOTAL = OFF_GLYPHS + 1548
OFF_GLYPH_PER_DIFF = OFF_GLYPHS + 1552
OFF_TAIL360 = 0x76D8       # 3 x 10 x {s32,-1; s32,-1; u32 0}

# content_neutral/data/gameinfo.xml (global.wad): ChapterNumber -> number of
# CheckpointInfoDef entries (CheckpointNumber 0..n-1; the last one is Final).
CHAPTER_CHECKPOINTS = {0: 2, 1: 7, 2: 12, 3: 12, 4: 8, 5: 5, 6: 5}


def crc_of(buf):
    return zlib.crc32(bytes(buf[4:CRC_END])) & 0xFFFFFFFF


def read_records(buf, slot):
    n = struct.unpack_from('>I', buf, OFF_COUNTS + 4 * slot)[0]
    n = min(n, MAX_RECS)  # the loader clamps the same way (func_000CC3FC)
    base = OFF_RECORDS + SLOT_SIZE * slot
    return [bytes(buf[base + REC_SIZE * i: base + REC_SIZE * (i + 1)]) for i in range(n)]


def rec_key(rec):
    return struct.unpack_from('>ii', rec, 0)


def new_record(chapter, checkpoint, time_value):
    # Mirrors the constructor in func_000CC94C, then the unlock routine's
    # store of the f64 at +8. Byte +40 ("hit flag") is left 0: the unlock
    # routine clears it on every record but the last, and the purgatory
    # setup clears the rest on first entry anyway.
    rec = bytearray(REC_SIZE)
    struct.pack_into('>ii', rec, 0, chapter, checkpoint)
    struct.pack_into('>d', rec, 8, time_value)
    return bytes(rec)


def dump(buf, out=sys.stdout):
    w = out.write
    stored = struct.unpack_from('>I', buf, 0)[0]
    w('size %d  crc stored %08x computed %08x (%s)\n' % (
        len(buf), stored, crc_of(buf), 'ok' if stored == crc_of(buf) else 'MISMATCH'))
    w('version 0x%x  difficulty %d  completed-flags 0x%02x\n' % (
        struct.unpack_from('>I', buf, OFF_VERSION)[0],
        struct.unpack_from('>I', buf, OFF_DIFFICULTY)[0], buf[OFF_COMPLETE_FLAGS]))
    for slot in range(3):
        recs = read_records(buf, slot)
        glyphs = sum(1 for k in range(NUM_GLYPHS) if struct.unpack_from(
            '>I', buf, OFF_GLYPHS + 4 * (slot * NUM_GLYPHS + k))[0] in (1, 2))
        w('difficulty slot %d: %d record(s), %d glyph(s)\n' % (slot, len(recs), glyphs))
        for i, r in enumerate(recs):
            ch, cp = rec_key(r)
            t = struct.unpack_from('>d', r, 8)[0]
            w('   #%02d chapter %d checkpoint %2d  time %-10g hitflag %d\n' % (i, ch, cp, t, r[40]))


def load_userdata(path):
    if os.path.isdir(path):
        path = os.path.join(path, 'USERDATA.DAT')
    with open(path, 'rb') as f:
        return bytearray(f.read())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('src', nargs='?')
    ap.add_argument('dst', nargs='?')
    ap.add_argument('--dump', metavar='SAVE')
    ap.add_argument('--all-difficulties', action='store_true')
    ap.add_argument('--difficulty', type=int, action='append', choices=(0, 1, 2))
    ap.add_argument('--hell', action='store_true')
    ap.add_argument('--glyphs', action='store_true')
    ap.add_argument('--latest', metavar='CH:CP')
    ap.add_argument('--time', type=float, default=93784.0)
    ap.add_argument('--ignore-crc', action='store_true', help='accept an input whose CRC is already wrong')
    a = ap.parse_args()

    if a.dump:
        dump(load_userdata(a.dump))
        return 0
    if not a.src or not a.dst:
        ap.error('need IN_SAVE_DIR and OUT_SAVE_DIR (or --dump)')

    src = os.path.abspath(a.src)
    dst = os.path.abspath(a.dst)
    if not os.path.isfile(os.path.join(src, 'USERDATA.DAT')):
        sys.exit('no USERDATA.DAT in %s' % src)
    if dst == src or dst.startswith(src + os.sep) or src.startswith(dst + os.sep):
        sys.exit('output folder must be separate from the input folder')
    if os.path.exists(dst) and os.listdir(dst):
        sys.exit('output folder exists and is not empty: %s' % dst)

    buf = load_userdata(src)
    if len(buf) != SIZE:
        sys.exit('USERDATA.DAT is %d bytes, expected %d' % (len(buf), SIZE))
    if struct.unpack_from('>I', buf, OFF_VERSION)[0] != VERSION:
        sys.exit('unexpected save version (want 0x%x)' % VERSION)
    if struct.unpack_from('>I', buf, 0)[0] != crc_of(buf) and not a.ignore_crc:
        sys.exit('input CRC does not match; pass --ignore-crc to edit it anyway')

    cur = struct.unpack_from('>I', buf, OFF_DIFFICULTY)[0]
    if a.all_difficulties:
        slots = [0, 1, 2]
    elif a.difficulty:
        slots = sorted(set(a.difficulty))
    else:
        if cur > 2:
            sys.exit('difficulty field is %d; pass --difficulty explicitly' % cur)
        slots = [cur]

    latest = None
    if a.latest:
        ch, cp = (int(x) for x in a.latest.split(':'))
        if ch not in CHAPTER_CHECKPOINTS or not 1 <= cp < CHAPTER_CHECKPOINTS[ch]:
            sys.exit('--latest must name an existing checkpoint >= 1')
        latest = (ch, cp)

    wanted = [(ch, cp) for ch in sorted(CHAPTER_CHECKPOINTS)
              for cp in range(1, CHAPTER_CHECKPOINTS[ch])]
    assert len(wanted) == MAX_RECS

    for slot in slots:
        have = {}
        for r in read_records(buf, slot):
            have.setdefault(rec_key(r), r)       # keep the player's own data
        recs = dict(have)
        for key in wanted:
            if key not in recs:
                recs[key] = new_record(key[0], key[1], a.time)
        order = sorted(recs)
        if latest:
            order.remove(latest)
            order.append(latest)
        if len(order) > MAX_RECS:
            # unknown extra records (not in gameinfo.xml): drop them last
            extra = [k for k in order if k not in wanted]
            sys.exit('slot %d holds unexpected records %r; refusing' % (slot, extra))
        base = OFF_RECORDS + SLOT_SIZE * slot
        buf[base: base + SLOT_SIZE] = bytes(SLOT_SIZE)
        for i, key in enumerate(order):
            rec = bytearray(recs[key])
            rec[40] = 0                           # no pending "hit" flag
            buf[base + REC_SIZE * i: base + REC_SIZE * (i + 1)] = rec
        struct.pack_into('>I', buf, OFF_COUNTS + 4 * slot, len(order))

        if a.glyphs:
            # func_000C770C(block, slot, 129): state 1 for each glyph, then
            # the running total and the per-difficulty count.
            for k in range(NUM_GLYPHS):
                struct.pack_into('>I', buf, OFF_GLYPHS + 4 * (slot * NUM_GLYPHS + k), 1)
            struct.pack_into('>I', buf, OFF_GLYPH_PER_DIFF + 4 * slot, NUM_GLYPHS)
            if slot == cur:
                struct.pack_into('>I', buf, OFF_GLYPH_TOTAL, NUM_GLYPHS)

    if a.hell:
        buf[OFF_COMPLETE_FLAGS] |= 0x01

    struct.pack_into('>I', buf, 0, crc_of(buf))
    assert len(buf) == SIZE

    if os.path.exists(dst):
        os.rmdir(dst)
    shutil.copytree(src, dst)
    with open(os.path.join(dst, 'USERDATA.DAT'), 'wb') as f:
        f.write(buf)
    print('wrote %s' % os.path.join(dst, 'USERDATA.DAT'))
    dump(buf)
    return 0


if __name__ == '__main__':
    sys.exit(main())
