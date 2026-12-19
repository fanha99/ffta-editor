#!/usr/bin/env python3
"""The AI's per-effect rules: read, round trip, edit, refuse (static only).

    python tests/ai_test.py
"""
import csv
import os
import struct

import testlib as t

from ffta.battle import ai
from ffta.core.build import B, RomBuilder


def rewrite(path, key, edits):
    with open(path, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    for row in rows:
        row.update(edits.get(row[key], {}))
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter='\t')
        w.writeheader()
        w.writerows(rows)


def main():
    rom = t.rom()
    rules, gates = ai.read_rules(rom)
    t.check('92 rules in 66 bodies, 85 rolls',
            (len(rules), len({r['address'] for r in rules}), len(gates))
            == (92, 66, 85))
    t.check('every roll is 11 of 101 on the actor and 50 on anyone else',
            all((g['chance'], g['who']) in ((11, {'self'}), (50, {'other'}))
                for g in gates.values()))
    t.check('rule 5 accepts and rule 14 refuses with no roll',
            (rules[4]['address'], rules[13]['address'])
            == (ai.ACCEPT, ai.NEXT))

    d = os.path.dirname(t.work('ai', 'x'))
    ai.dump(rom, d)
    b = RomBuilder(rom)
    t.check('an unedited dump changes nothing',
            ai.apply(b, d) == 0 and b.result()[:len(rom)] == rom)

    rewrite(os.path.join(d, 'ai_rules.tsv'), 'rule',
            {'19': {'judged_like': '5'}})
    rewrite(os.path.join(d, 'ai_gates.tsv'), 'gate',
            {'0x080C37FE': {'chance': '101'}})
    b = RomBuilder(rom)
    n = ai.apply(b, d)
    out = b.result()
    entry = ai.TABLE - B + 4 * 18
    at = 0x080C37FE - B
    changed = set(t.diff_offsets(rom, out[:len(rom)]))
    t.check('two edits change one table word and one byte',
            n == 2 and changed <= set(range(entry, entry + 4)) | {at}
            and at in changed, sorted(map(hex, changed)))
    after_rules, after_gates = ai.read_rules(out)
    t.check('read back: rule 19 accepts, the roll always passes',
            after_rules[18]['address'] == ai.ACCEPT
            and after_gates[0x080C37FE]['chance'] == 101
            and len(after_gates) == 83)

    status, checks = ai.readers(rom), ai.read_checks(rom)
    t.check('a reader for every named status bit but Controlled',
            set(status) == {n for row in ai.STATUS for n in row
                            if n and n != 'Controlled'}, len(status))
    t.check('the calls decode and encode the same',
            all(ai._call(at, ai._call_target(rom, at))
                == rom[at - B:at - B + 4] for at in checks))
    frog = min(at for at, c in checks.items()
               if c['status'] == 'Frog' and c['wants'] == 'without')
    ai.dump(rom, d)
    rewrite(os.path.join(d, 'ai_checks.tsv'), 'check',
            {'0x%08X' % frog: {'status': 'Poison'}})
    b = RomBuilder(rom)
    n = ai.apply(b, d)
    out = b.result()
    t.check('retargeting one test changes one call',
            n == 1 and set(t.diff_offsets(rom, out[:len(rom)]))
            <= set(range(frog - B, frog - B + 4))
            and ai.read_checks(out)[frog]['status'] == 'Poison'
            and ai.read_checks(out)[frog]['wants'] == 'without')

    def refused(label, name, key, ident, edit):
        ai.dump(rom, d)
        rewrite(os.path.join(d, name), key, {ident: edit})
        try:
            ai.apply(RomBuilder(rom), d)
        except SystemExit:
            return t.check('refused: ' + label, True)
        return t.check('refused: ' + label, False)

    refused('a rule that does not exist', 'ai_rules.tsv', 'rule', '1',
            {'judged_like': '93'})
    refused('a chance of 0', 'ai_gates.tsv', 'gate', '0x080C37FE',
            {'chance': '0'})
    refused('a chance over 101', 'ai_gates.tsv', 'gate', '0x080C37FE',
            {'chance': '102'})
    refused('a status with no test', 'ai_checks.tsv', 'check',
            '0x%08X' % frog, {'status': 'Hungry'})
    refused('an address that is no test', 'ai_checks.tsv', 'check',
            '0x%08X' % frog, {'check': '0x080C3800'})
    refused('an address that is no roll', 'ai_gates.tsv', 'gate',
            '0x080C37FE', {'gate': '0x080C3800'})


if __name__ == '__main__':
    main()
    t.finish()
