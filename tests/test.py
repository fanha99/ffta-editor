#!/usr/bin/env python3
"""Run tests quietly: one line per suite, FAIL lines only when something breaks.

    python tests/test.py                 list the suites
    python tests/test.py NAME... [--boot]
    python tests/test.py all [--boot]

--boot also boots images in the emulator (minutes).  Full output of each suite
is kept in build/test/<name>.log.
"""
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import testlib as t

# name -> (script, arguments before any --boot)
SUITES = {
    'laws': ('laws_test.py', []),
    'worldmap': ('worldmap_test.py', []),
    'cards': ('cards_test.py', []),
    'missions': ('missions_test.py', []),
    'battlenumbers': ('battlenumbers_test.py', []),
    'battles': ('battles_test.py', []),
    'flags': ('flags_test.py', []),
    'icons': ('icons_test.py', []),
    'smalls': ('smalls_test.py', []),
    'screens': ('screens_test.py', []),
    'core': ('selftest.py', [t.ROM]),
    'text': ('text_roundtrip.py', [t.ROM]),
    'scripts': ('script_roundtrip.py', [t.ROM]),
    'preview': ('preview_test.py', []),
    'stage': ('stage_test.py', []),
    'review': ('review_test.py', []),
    'sheets': ('sheets_test.py', []),
    'labels': ('labels_test.py', []),
    'tracks': ('tracks_test.py', []),
    'sound': ('sound_test.py', []),
    'playdata': ('playdata_test.py', []),
    'mapdata': ('mapdata_test.py', []),
    'tmx': ('tmx_test.py', []),
    'workspace': ('workspace_test.py', []),
    'modbase': ('modbase_test.py', []),
    'modreport': ('modreport_test.py', []),
    'story': ('story_test.py', []),
    'slots': ('slots_test.py', []),
    'portraits': ('portraits_test.py', []),
    'ownpal': ('ownpal_test.py', []),
    'ui-main': ('ui_test.py', ['main']),
    'ui-records': ('ui_test.py', ['records']),
    'ui-quests': ('ui_test.py', ['quests']),
    'ui-maps': ('ui_test.py', ['maps']),
    'newbattle': ('newbattle_test.py', []),
    'campaign': ('campaign_test.py', []),
    'generic': ('generic_test.py', []),
    'clan': ('clan_test.py', []),
    'combos': ('combos_test.py', []),
    'files': ('files_test.py', []),
    'shipped': ('shipped_test.py', []),
    'effects': ('effects_test.py', []),
    'roster': ('roster_test.py', []),
    'picture': ('picture_test.py', []),
    'specials': ('specials_test.py', []),
    'newjobs': ('records_test.py', ['jobs']),
    'newitems': ('records_test.py', ['items']),
    'newabilities': ('records_test.py', ['abilities']),
    'music': ('music_test.py', []),
    'progress': ('progress_test.py', []),
    'spells': ('spells_test.py', []),
    'ai': ('ai_test.py', []),
    'quest': ('quest_test.py', []),
    'fftamod': ('fftamod_test.py', []),
    'banks': ('banks_test.py', []),
    'index': ('index_test.py', []),
    'bankimport': ('bankimport_test.py', []),
    'pic': ('pic_test.py', []),
    'view': ('view_test.py', []),
    'builds': ('builds_test.py', []),
}
# a name standing for several suites, which then run at the same time
GROUPS = {'ui': [n for n in SUITES if n.startswith('ui-')]}


def run(name):
    script, args = SUITES[name]
    if '--boot' in sys.argv and script.endswith('_test.py'):
        args = args + ['--boot']
    start = time.time()
    code, out = t.tool(script, *args)
    log = t.work(name + '.log')
    with open(log, 'w', encoding='utf-8') as f:
        f.write(out)
    return name, code, out, log, time.time() - start


def main():
    names = [a for a in sys.argv[1:] if a != '--boot']
    if names == ['all']:
        names = list(SUITES)
    names = [s for n in names for s in GROUPS.get(n, [n])]
    if not names or any(n not in SUITES for n in names):
        print(__doc__)
        print('suites: %s' % ' '.join([*SUITES, *GROUPS]))
        return 2
    # a failing check's detail can be in Vietnamese: the suites and this
    # print it, whatever the console's code page
    os.environ['PYTHONUTF8'] = '1'
    sys.stdout.reconfigure(errors='replace')
    bad = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name, code, out, log, secs in pool.map(run, names):
            lines = out.splitlines()
            fails = [s for s in lines if 'FAIL' in s]
            oks = sum(s.strip().startswith(('[ok]', 'ok ')) or s.rstrip().endswith(' ok')
                      or ' PASS ' in s
                      for s in lines)
            broken = code != 0 or fails
            bad += bool(broken)
            print('%-4s %-10s %3s ok %2d FAIL  %4.0fs  %s'
                  % ('FAIL' if broken else 'ok', name, oks or '-', len(fails), secs,
                     log))
            for s in (fails or lines[-8:]) if broken else []:
                print('     ' + s.strip()[:200])
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
