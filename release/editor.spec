# PyInstaller's recipe for FFTA Editor.exe, run by make_exe.py.
import os

ROOT = os.path.dirname(SPECPATH)

# Qt brings more than a widget window uses; a name here drops every file that
# starts with it
UNUSED = ('opengl32sw', 'd3dcompiler', 'Qt6Quick', 'Qt6Qml', 'Qt6Pdf',
          'Qt6OpenGL', 'Qt6Svg', 'Qt6VirtualKeyboard',
          'libcrypto', 'libssl', 'qpdf', 'qsvg', 'qtiff', 'qwebp',
          'qtga', 'qwbmp', 'qicns', 'qdirect2d', 'qminimal', 'qnetworklist',
          'qcertonly', 'qopenssl', 'qschannel', 'qtvirtualkeyboard',
          'qtuiotouch',
          # films: the scene player only sends samples out (QtMultimedia,
          # which needs QtNetwork)
          'ffmpegmediaplugin', 'avcodec', 'avformat', 'avutil', 'swresample',
          'swscale', 'Qt6MultimediaWidgets', 'QtMultimediaWidgets',
          # pictures are PNG
          'qjpeg', 'qgif', 'qico')


def used(entry):
    path = entry[0].replace('\\', '/')
    return not (path.startswith('PySide6/translations/')
                or path.rsplit('/', 1)[-1].startswith(UNUSED))


# without _hashlib and _ssl Python needs no OpenSSL; its own SHA-1 is built in
LEFT_OUT = ['_hashlib', '_ssl', 'ssl', 'tkinter',
            # only the command line tools disassemble
            'capstone',
            # brought by numpy or by what else is installed, not used
            'yaml', 'psutil', 'charset_normalizer', 'pywintypes', 'win32api',
            'numpy.random', 'numpy.fft', 'numpy.testing', 'numpy.f2py',
            'numpy.distutils', 'numpy.ma', 'numpy.polynomial',
            'typing_extensions', 'pytest', 'unittest', 'pydoc', 'pydoc_data',
            'doctest', 'asyncio', '_decimal', '_pydecimal',
            'PySide6.QtMultimediaWidgets']
a = Analysis([os.path.join(SPECPATH, 'entry.py')], pathex=[ROOT],
             # the spell routines and the scene effects are imported by name
             hiddenimports=[
                 'ffta.%s.%s' % (package, n[:-3])
                 for package in ('gfx.spells', 'scene')
                 for n in os.listdir(os.path.join(ROOT, 'ffta',
                                                  *package.split('.')))
                 if n.endswith('.py') and not n.startswith('__')],
             datas=[(os.path.join(ROOT, 'ffta', 'gfx', 'banks_*.json'),
                     'ffta/gfx')],
             excludes=LEFT_OUT)
exe = EXE(PYZ(a.pure), a.scripts, [e for e in a.binaries if used(e)],
          [e for e in a.datas if used(e)], name='FFTA Editor', console=False)
