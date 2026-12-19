#!/usr/bin/env python3
"""Boot many (image, key script, frame count, save) jobs side by side."""
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import testlib as t
from ffta.core.mgba import command
from ffta.core.ppm2png import convert


def run(folder, images, jobs):
    """jobs: {tag: (image name, keys path, frames, save path)} -> {tag: hash}.

    The longest runs start first.  Each frame is left in
    build/test/<folder>/<tag>.png.
    """
    roms = {}
    for name, image in images.items():
        roms[name] = t.work(folder, name + '.gba')
        with open(roms[name], 'wb') as f:
            f.write(image)

    def shot(tag):
        name, keys, frames, save = jobs[tag]
        stem = t.work(folder, tag)
        shutil.copy(save, stem + '.sav')        # the game may write to it
        p = subprocess.run(
            [*command(t.RECOMP), 'frames', roms[name], '--frames', str(frames),
             '--input', keys, '--sav', stem + '.sav', '--out', stem + '.ppm'],
            capture_output=True, text=True, timeout=1800)
        if 'hash:' not in p.stdout:
            raise SystemExit('%s did not boot:\n%s' % (tag,
                                                       p.stdout + p.stderr))
        convert(stem + '.ppm')
        return tag, p.stdout.split('hash:')[1].split()[0]

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        return dict(pool.map(shot, sorted(jobs, key=lambda n: -jobs[n][2])))


def erased_save(folder):
    """An erased cartridge, so the title screen starts a New Game."""
    path = t.work(folder, 'erased.sav')
    with open(path, 'wb') as f:
        f.write(b'\xFF' * 0x10000)
    return path
