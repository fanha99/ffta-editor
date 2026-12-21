"""    python -m ffta.gfx.spells dump|apply ...     see assets.py
    python -m ffta.gfx.spells play ...           see ffta/gfx/spell.py
"""
import sys

from ffta.gfx import spell
from ffta.gfx.spells import assets

if sys.argv[1:2] == ['play']:
    sys.exit(spell.main(sys.argv[2:]))
sys.exit(assets.main(sys.argv[1:]))
