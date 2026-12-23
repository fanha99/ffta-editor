#!/usr/bin/env python3
"""The sound files of an export (ffta/sound/playfiles.py): the image made of
them, a build of them unedited and edited, and what a build refuses.

    python tests/sound_test.py
"""
import csv
import os
import shutil
import struct
import wave

import testlib as t

from ffta import campaign, playdata
from ffta.sound import audio, midisong, mixer, playfiles, tracks

B = 0x08000000


def _voice(rom, voice):
    try:
        mixer.Note(rom, voice, 60, 1, None)
    except (IndexError, ValueError, KeyError, ZeroDivisionError, struct.error,
            OverflowError):
        pass                            # a slot nothing names may be junk


def _group(rom, address, done):
    if address in done or not audio.in_rom(rom, address):
        return
    done.add(address)
    rom[address - B:address - B + audio.VOICES * audio.VOICE_REC]
    for voice in audio.voice_group(rom, address)['voices']:
        if voice['type'] in (audio.KEYSPLIT, audio.PERCUSSION):
            if voice['type'] == audio.KEYSPLIT and audio.in_rom(rom,
                                                                voice['b']):
                rom[voice['b'] - B:voice['b'] - B + 128]
            _group(rom, voice['a'], done)
        else:
            _voice(rom, voice)


def read_sound(rom):
    """Everything of the sound a player can reach: the bytes the image holds."""
    groups, seen = set(), set()
    for song in audio.songs(rom):
        header = song['header']
        if header:
            _group(rom, header['voicegroup'], groups)
            for at in header['track']:
                if at not in seen:
                    seen.add(at)
                    list(tracks.events(rom, at))


def unedited(rom, root):
    engine = os.path.join(root, 'engine')
    playdata.export(rom, engine)
    reference = playdata._Recorder(rom)
    with playdata._recording():
        read_sound(reference)
    used = reference.used
    image = playdata.image(engine)
    wrong = [i for i in range(len(rom)) if used[i] and image[i] != rom[i]]
    t.check('the image has the ROM\'s byte at all %d the sound reads'
            % sum(used), not wrong, ['%08X' % (B + i) for i in wrong[:5]])
    with open(os.path.join(engine, 'play.bin'), 'rb') as f:
        held = f.read()
    left, at = 0, 0
    with open(os.path.join(engine, 'play.tsv'), encoding='utf-8') as f:
        next(f)
        for line in f:
            address, length = line.split('\t')
            o, n = int(address, 16) - B, int(length)
            left += sum(used[o:o + n])
            at += n
    t.check('play.bin holds no sound byte', not left and at == len(held), left)
    b, _ = campaign.build(rom, {'audio': os.path.join(root, 'audio')})
    t.check('unedited files build the ROM', b.result() == rom)


def edit_table(path, row_of, **cells):
    with open(path, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    for row in rows:
        if row_of(row):
            row.update(cells)
            break
    else:
        raise AssertionError('no such row in ' + path)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, list(rows[0]), delimiter='\t',
                           lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def edit_text(path, was, now):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    assert was in text, was
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text.replace(was, now, 1))


def sine(path, rate, frames):
    with wave.open(path, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(1)
        w.setframerate(rate)
        w.writeframes(bytes(96 if i // 20 & 1 else 160 for i in range(frames)))


def table(folder, name):
    with open(os.path.join(folder, name), encoding='utf-8') as f:
        return list(csv.DictReader(f, delimiter='\t'))


def edited(rom, root):
    was = os.path.join(root, 'audio')
    d = os.path.join(root, 'edit', 'audio')
    shutil.copytree(was, d)

    def at(*names):
        return os.path.join(d, *names)

    sample = table(d, 'samples.tsv')[0]
    address = int(sample['address'], 0)
    name = 'sample_%08X.wav' % address
    sine(at(name), 8000, 400)
    edit_table(at('samples.tsv'), lambda r: r == sample, loop_start='0')
    voice = next(r for r in table(d, 'voices.tsv') if r['type'] == '0x00')
    edit_table(at('voices.tsv'), lambda r: r == voice, attack='128', pan='5')
    key = table(d, 'keys.tsv')[0]
    edit_table(at('keys.tsv'), lambda r: r == key, k0='3')
    wav = table(d, 'waves.tsv')[0]
    edit_table(at('waves.tsv'), lambda r: r == wav, s0='15', s1='1')
    songs = table(d, 'songs.tsv')
    other = next(r for r in songs[13:50] if r['header'] != songs[12]['header'])
    edit_table(at('songs.tsv'), lambda r: r['slot'] == '12',
               header=other['header'])
    # a louder first track, and one note longer by its gate byte
    song = at('songs', '011.txt')
    with open(song, encoding='utf-8') as f:
        lines = f.read().split('\n')
    volume = next(x for x in lines if x.startswith('  volume '))
    edit_text(song, volume, '  volume 1')
    edit_text(song, '  end', '  wait 96\n  end')

    b, _ = campaign.build(rom, {'audio': d})
    out = b.result()
    o = address - B
    flags, pitch, loop, length = struct.unpack_from('<4I', out, o)
    t.check('a new WAV is written with its own rate',
            (pitch, length, out[o + 16:o + 20]) == (8000 * 1024, 400,
                                                    b'\x20' * 4),
            (pitch, length))
    v = int(voice['group'], 0) - B + 12 * int(voice['slot'])
    t.check('voice, key table and wave are written',
            (out[v + 2], out[v + 8], out[int(key['address'], 0) - B],
             out[int(wav['address'], 0) - B]) == (5, 128, 3, 0xF1))
    t.check('a slot takes another song',
            audio.songs(out)[12]['header']['addr']
            == int(other['header'], 0))

    def played(source, slot):
        header = audio.songs(source)[slot]['header']
        return [midisong._play(source, start)    # one pass, not the loop
                for start in header['track']]

    first, then = played(rom, 11)[0], played(out, 11)[0]
    t.check('an edited track is written',
            ('volume', [1]) in then and len(then) >= len(first))
    edit = os.path.join(root, 'edit', 'engine')
    shutil.copytree(os.path.join(root, 'engine'), edit)
    image = playdata.image(edit)
    past = o + 16 + 400         # the frame a build adds for the mixer
    differ = [i for i in range(len(rom))
              if out[i] != rom[i] and image[i] != out[i] and i != past]
    t.check('the players\' image has what the build writes', not differ,
            ['%08X' % (B + i) for i in differ[:5]])
    m = mixer.Mixer(image)
    m.play(11)
    t.check('the mixer plays the edited song', any(m.frame() for _ in range(60)))


def refusals(rom, root):
    was = os.path.join(root, 'audio')
    d = os.path.join(root, 'bad', 'audio')

    def refused(label, change, words, project=()):
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(was, d)
        change()
        try:
            campaign.build(rom, dict(project, audio=d))
        except ValueError as e:
            t.check(label, words in str(e), e)
        else:
            t.check(label, False, 'built')

    def at(*names):
        return os.path.join(d, *names)

    sample = table(was, 'samples.tsv')[0]
    name = 'sample_%08X.wav' % int(sample['address'], 0)
    voice = next(r for r in table(was, 'voices.tsv') if r['type'] == '0x00')
    one = lambda r: (r['group'], r['slot']) == (voice['group'], voice['slot'])
    refused('a sample longer than its block',
            lambda: sine(at(name), 8000, 1 << 19), 'holds')
    refused('a voice without its sample',
            lambda: edit_table(at('voices.tsv'), one, a='0x08000000'),
            'not the address of a sample')
    refused('a voice that is not there',
            lambda: edit_table(at('voices.tsv'), one, slot='200'),
            'cannot be added')
    refused('a key past 127', lambda: edit_table(
        at('keys.tsv'), lambda r: True, k0='200'), '0..127')
    refused('a wave point past 15', lambda: edit_table(
        at('waves.tsv'), lambda r: True, s0='16'), '0..15')
    refused('a slot pointing at no song', lambda: edit_table(
        at('songs.tsv'), lambda r: r['slot'] == '12', header='0x08000000'),
        'not the address of a song')
    song = at('songs', '011.txt')
    refused('tracks too long for their block', lambda: edit_text(
        song, '  end', '  wait 96\n' * 2000 + '  end'), 'too long')
    refused('an event that does not exist', lambda: edit_text(
        song, '  end', '  jump 1\n  end'), 'no event')
    refused('a label that does not exist', lambda: edit_text(
        song, '  goto L1\n', '  goto L999\n'), 'no label')
    refused('a track without its end', lambda: edit_text(
        song, '  end', ''), 'end')
    mid = os.path.join(root, 'bad', '11.mid')
    midisong.export_song(rom, 11, mid)
    refused('a slot edited in audio/ and replaced by music/',
            lambda: edit_text(song, '  end', '  wait 96\n  end'),
            'keep one', {'music': {'11': mid}})


def main():
    rom = t.rom()
    root = os.path.dirname(t.work('sound', 'x'))
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root)
    unedited(rom, root)
    edited(rom, root)
    refusals(rom, root)
    t.finish()


main()
