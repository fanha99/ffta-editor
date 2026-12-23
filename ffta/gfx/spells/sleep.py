"""Sleep (animation 33): routine 0x080E8B24 and its per-target child
0x080E8A30.  One particle object, then the burst when the child is done.
"""
from ffta.gfx.spell import Burst
from ffta.gfx.spells.numbers import Num, Own


class Sleep(Burst):
    ANIMATION = 33
    SEQUENCE = 0x08398264
    BURST, BASE = 0x088EDF80, 0x3C7
    SCRIPTS = (0x08949784, 0x08949798, 0x089497AC, 0x0894AB00)
    BLEND, SOUND = 0x0894D7E4, 0x083982B4
    PARTICLES = 0x08398288
    LATE = Num(0x080E8C32, what='frames before the burst particles')
    COUNT = Num(0x080E8A8A, what='particles count')
    HOLD_TO = Own('hold.sleep', 101,      # until its child ends
                  '33: the last cell stays to this frame')
