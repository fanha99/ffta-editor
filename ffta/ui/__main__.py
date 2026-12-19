import sys

try:
    from ffta.ui.app import main
except ModuleNotFoundError as e:
    if e.name != 'PySide6':
        raise
    sys.exit('FFTA Editor needs PySide6: pip install -r requirements-ui.txt')

sys.exit(main(sys.argv[1:]))
