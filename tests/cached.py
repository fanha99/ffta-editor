#!/usr/bin/env python3
"""A workspace extraction, done once and copied by whoever needs it again.

    python tests/cached.py <module or script> [arguments]

runs it as `python -m` or `python` would, but workspace._extract() of a whole
ROM comes from build/test/extract/.  An entry is named by a hash of the ROM
image and of every file under ffta/, so any change to either extracts anew.
With EXTRACT_REAL=1 the extraction is done for real and then kept, for the
check that is about extracting.
"""
import contextlib
import glob
import hashlib
import io
import os
import pickle
import runpy
import shutil
import sys

import testlib as t

CACHE = os.path.join(t.WORK, 'extract')
_code = []


def code_hash():
    """Of the path and bytes of every file under ffta/, and the Python."""
    if not _code:
        digest = hashlib.sha256(sys.version.encode())
        base = os.path.join(t.ROOT, 'ffta')
        for folder, folders, names in os.walk(base):
            folders[:] = sorted(f for f in folders if f != '__pycache__')
            for name in sorted(names):
                if name.endswith('.pyc'):
                    continue
                path = os.path.join(folder, name)
                with open(path, 'rb') as f:
                    data = f.read()
                rel = os.path.relpath(path, base).replace(os.sep, '/')
                digest.update(b'%s\0%d\0' % (rel.encode(), len(data)) + data)
        _code.append(digest.hexdigest()[:16])
    return _code[0]


@contextlib.contextmanager
def locked(path):
    """One process at a time; the lock goes with a process that dies."""
    with open(path, 'a+b') as f:
        if os.name == 'nt':
            import msvcrt
            f.seek(0)
            while True:
                try:        # gives up after ten tries, a second apart
                    msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
                    break
                except OSError:
                    pass
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
            yield


def _copy(source, out):
    # copyfile: the copies are new files with new times, as extracted ones are
    shutil.copytree(source, out, copy_function=shutil.copyfile,
                    dirs_exist_ok=True)


def _prune():
    """Drop the entries of other versions of ffta/."""
    for path in glob.glob(os.path.join(CACHE, '*')):
        if not os.path.basename(path).startswith(code_hash()):
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    os.remove(path)


def install():
    from ffta import workspace
    real = workspace._extract

    def extract(rom, out, failed=None, only=None):
        if failed is not None or only is not None:
            return real(rom, out, failed, only)
        entry = os.path.join(CACHE, '%s-%s' % (
            code_hash(), hashlib.sha256(rom).hexdigest()[:16]))
        files, record = os.path.join(entry, 'files'), entry + '.pickle'
        os.makedirs(CACHE, exist_ok=True)
        fill = os.environ.get('EXTRACT_REAL') == '1'
        with locked(entry + '.lock'):
            # record is written last: an entry without it is half made
            if fill or not os.path.isfile(record):
                _prune()
                shutil.rmtree(entry, ignore_errors=True)
                if os.path.exists(record):
                    os.remove(record)
                said = io.StringIO()
                into = out if fill else files
                with contextlib.redirect_stdout(said):
                    result = real(rom, into)
                if fill:
                    _copy(out, files)
                text = said.getvalue().replace(into, '{out}')
                with open(record, 'wb') as f:
                    pickle.dump((text, result), f)
            with open(record, 'rb') as f:
                text, result = pickle.load(f)
            if not fill:
                _copy(files, out)
        sys.stdout.write(text.replace('{out}', out))
        return result

    workspace._extract = extract
    return workspace


def main(argv):
    script, args = argv[0], argv[1:]
    workspace = install()
    sys.argv = [script, *args]
    if script == 'ffta.workspace':
        return workspace.main(args)
    sys.path[0] = os.path.dirname(os.path.abspath(script))
    runpy.run_path(script, run_name='__main__')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
