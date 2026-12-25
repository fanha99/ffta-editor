import os

ROOT = os.path.dirname(SPECPATH)

UNUSED = ('opengl32sw', 'd3dcompiler', 'Qt6Quick', 'Qt6Qml', 'Qt6Pdf',
          'Qt6OpenGL', 'Qt6Svg', 'Qt6VirtualKeyboard',
          'libcrypto', 'libssl', 'qpdf', 'qsvg', 'qtiff', 'qwebp',
          'qtga', 'qwbmp', 'qicns', 'qdirect2d', 'qminimal', 'qnetworklist',
          'qcertonly', 'qopenssl', 'qschannel', 'qtvirtualkeyboard',
          'qtuiotouch',
          'ffmpegmediaplugin', 'avcodec', 'avformat', 'avutil', 'swresample',
          'swscale', 'Qt6MultimediaWidgets', 'QtMultimediaWidgets',
          'qjpeg', 'qgif', 'qico')
NEEDED_ON_LINUX = ('Qt6OpenGL', 'Qt6Svg')
if os.name != 'nt':
    UNUSED = tuple(n for n in UNUSED if n not in NEEDED_ON_LINUX)


def used(entry):
    path = entry[0].replace('\\', '/')
    name = path.rsplit('/', 1)[-1]
    plain = name[3:] if os.name != 'nt' and name.startswith('lib') else name
    return not (path.startswith(('PySide6/translations/',
                                 'PySide6/Qt/translations/'))
                or name.startswith(UNUSED) or plain.startswith(UNUSED))


LEFT_OUT = ['_hashlib', '_ssl', 'ssl', 'tkinter',
            'capstone',
            'yaml', 'psutil', 'charset_normalizer', 'pywintypes', 'win32api',
            'numpy.random', 'numpy.fft', 'numpy.testing', 'numpy.f2py',
            'numpy.distutils', 'numpy.ma', 'numpy.polynomial',
            'typing_extensions', 'pytest', 'unittest', 'pydoc', 'pydoc_data',
            'doctest', 'asyncio', '_decimal', '_pydecimal',
            'PySide6.QtMultimediaWidgets']
a = Analysis([os.path.join(SPECPATH, 'entry.py')], pathex=[ROOT],
             hiddenimports=[
                 'ffta.%s.%s' % (package, n[:-3])
                 for package in ('gfx.spells', 'scene')
                 for n in os.listdir(os.path.join(ROOT, 'ffta',
                                                  *package.split('.')))
                 if n.endswith('.py') and not n.startswith('__')],
             datas=[(os.path.join(ROOT, 'ffta', 'gfx', 'banks_*.json'),
                     'ffta/gfx'),
                    (os.path.join(ROOT, 'ffta', 'gfx', 'spells', 'poses.json'),
                     'ffta/gfx/spells')],
             excludes=LEFT_OUT)
exe = EXE(PYZ(a.pure), a.scripts, [e for e in a.binaries if used(e)],
          [e for e in a.datas if used(e)], name='FFTA Editor', console=False)
