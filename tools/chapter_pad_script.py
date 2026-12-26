#!/usr/bin/env python3
"""Print PAD_SCRIPT/PAD_STICK that start a chosen chapter from CHAPTER SELECT.

    eval "$(tools/chapter_pad_script.py 3 --checkpoint 2)"
    PAD_SCRIPT="$PAD_SCRIPT" PAD_STICK="$PAD_STICK" tools/probe.sh ch3 400 \
        PAD_SCRIPT="$PAD_SCRIPT" PAD_STICK="$PAD_STICK"

Needs a save with the chapters unlocked (tools/save_unlock.py) as the live
autosave. With such a save the title flow is: autosave notice (CROSS, 34 s),
title menu (CROSS, 47 s), stick down onto CHAPTER SELECT (58 s), CROSS opens
the wheel on CHAPTER ONE (61 s). RIGHT turns the wheel one chapter, UP walks
the cursor up the checkpoint stone (checkpoint 0 is where it starts), CROSS
starts the selected checkpoint. Timings from the allch1/ch2cal probes on the
Mac (2026-12-26). After the start, CROSS is pulsed every few seconds to skip
the chapter's opening cutscenes (in play it is a harmless attack).

Look at the frame dumps before measuring: a cutscene runs at the game's
30 fps cap and is not gameplay.
"""
import argparse

CROSS, UP, RIGHT = 0x4000, 0x0010, 0x0020
TITLE = [34, 47, 61]          # notice, title menu, open the chapter wheel
STICK = "128,255,128,128,58,58.12"   # left stick down: onto CHAPTER SELECT


def script(chapter, checkpoint, step, pulse_to, every):
    ev = [(t, CROSS) for t in TITLE]
    t = 74
    for _ in range(chapter - 1):
        ev.append((t, RIGHT)); t += step
    for _ in range(checkpoint):
        ev.append((t, UP)); t += step
    ev.append((t, CROSS))
    ev += [(p, CROSS) for p in range(t + every, pulse_to + 1, every)]
    return ','.join(f'{a}:0x{m:04x},{a + 1}:0x0' for a, m in ev), t


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('chapter', type=int, help='1-6')
    ap.add_argument('--checkpoint', type=int, default=0,
                    help='checkpoint on the stone, 0 = the first (default)')
    ap.add_argument('--step', type=int, default=3, help='seconds between menu presses')
    ap.add_argument('--pulse-to', type=int, default=300,
                    help='keep pulsing CROSS until this second (default 300)')
    ap.add_argument('--every', type=int, default=4, help='seconds between pulses')
    a = ap.parse_args()
    if not 1 <= a.chapter <= 6 or a.checkpoint < 0 or a.step < 2 or a.every < 2:
        ap.error('chapter 1-6, checkpoint >= 0, step and every >= 2')
    s, start = script(a.chapter, a.checkpoint, a.step, a.pulse_to, a.every)
    print(f"PAD_SCRIPT='{s}'")
    print(f"PAD_STICK='{STICK}'")
    print(f"# chapter starts at ~{start} s")


if __name__ == '__main__':
    main()
