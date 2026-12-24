"""Walking on the world map as the game does it, from exported files only.

    walk = Walk(world, state)          # a worldview.World and a screen state
    for frame in walk.journey(20):     # to slot 20, one screen state a frame
        world.draw(frame)

Ported: the route (0804BB5C, 0804BBC0), a path point a frame and the facing
(08045260, 08044D90), the camera (08037428, 08038B58), the clans' steps and
who gives way (08044E44, 080447B4), the date (080360F8), area turf
(080CFAD4), a clan's days and showing (080CF690), a clan appearing
(080CF7F4), the missions on offer (worldmission.py) and stopping at a clan
(080D17C4).  Not ported: dispatches, so a journey ends at its goal or at a
clan; `arrival` then says whether a story mission starts or a town's menu
opens.  The dice are this module's, not the game's.

The state is worldview's, with for the walk:
    'party'    slot 1..30
    'markers'  [{'slot', 'looks' 0..2, 'behaviour' 0..5, 'goal', 'home',
                 'days' (120 stays), 'hidden', 'location' (a spawned one's)}],
                 slots 1..30
    'story'    the story step (save 0x2190): clans appear past the rule's
    'turf'     {location: days counted down}, for places freed or attacked
    'missions' [(mission id, status)] on offer; 'variables' {n: value}
"""
import random

from ffta.gamedata import worldmission

PAUSE = 7                           # 6 counted frames and the planning one


def arctan2(x, y):
    """The BIOS ArcTan2 (08141860): 0..0xFFFF counterclockwise from +x."""
    def arctan(i):
        a = -((i * i) >> 14)
        b = ((0xA9 * a) >> 14) + 0x390
        for k in (0x91C, 0xFB6, 0x16AA, 0x2081, 0x3651, 0xA2F9):
            b = ((b * a) >> 14) + k
        return (i * b) >> 16

    def ratio(n, d):                # toward zero, as the BIOS divides
        q = abs(n << 14) // abs(d)
        return q if (n < 0) == (d < 0) else -q

    if y == 0:
        return 0 if x >= 0 else 0x8000
    if x == 0:
        return 0x4000 if y >= 0 else 0xC000
    if y >= 0:
        if x >= 0:
            a = arctan(ratio(y, x)) if x >= y else 0x4000 - arctan(ratio(x, y))
        elif -x >= y:
            a = arctan(ratio(y, x)) + 0x8000
        else:
            a = 0x4000 - arctan(ratio(x, y))
    elif x <= 0:
        a = (arctan(ratio(y, x)) + 0x8000 if -x > -y
             else 0xC000 - arctan(ratio(x, y)))
    elif x >= -y:
        a = arctan(ratio(y, x)) + 0x10000
    else:
        a = 0xC000 - arctan(ratio(x, y))
    return a & 0xFFFF


class Figure:
    def __init__(self, world, slot, marker=None):
        self.marker = marker
        self.slot = slot
        self.x, self.y = world.slots[slot]
        self.facing, self.tick = 0, 0
        self.next, self.step, self.to = 0, None, None     # step None: still
        self.route = []


class Walk:
    def __init__(self, world, state, rng=None):
        self.world = world
        self.state = dict(state)
        self.rng = rng or random.Random()
        self.links = {int(r['slot']): [
            tuple(int(v) for v in r['link%d' % k].split(':'))
            for k in range(1, 5) if r['link%d' % k]]
            for r in world.table('slots')}
        self.paths = {int(r['path']): [
            tuple(int(v) for v in p.split(',')) for p in r['points'].split()]
            for r in world.table('paths')}
        self.locked = {world.rules['locked_slot_bit%d' % bit]
                       for bit in (0, 1) if not state.get('open', 0) >> bit & 1}
        self.party = Figure(world, state['party'])
        self.markers = [Figure(world, m['slot'], dict(m))
                        for m in state.get('markers', [])]
        self.scroll = state['scroll']
        self.cursor = tuple(state['cursor'])
        self.scrolling = 0, 0, 0            # frames left, step, target
        self.month, self.day = state['month'], state['day']
        self.stopped = None

    # ----------------------------------------------------------------- routes

    def route(self, start, goal):
        """[start, ..., goal]: fewest paths, then fewest points; [] if none."""
        if start == goal:
            return []
        hops, cost, before = {start: 0}, {start: 0}, {}
        current = last = start - 1          # the game scans slots 0..31
        while True:
            slot = current + 1
            if slot in hops:
                for other, path in self.links.get(slot, []):
                    if other in self.locked:
                        continue
                    n = hops[slot] + 1
                    if other in hops and n > hops[other]:
                        continue
                    if hops.get(other) == n:
                        c = cost.get(slot, 0) + len(self.paths[path])
                        if c >= cost.get(other, 0xEFFF):
                            continue
                        cost[other] = c
                    hops[other] = n
                    before[other] = slot
                    last = current
            current = (current + 1) & 31
            if current == last:
                break
        if goal not in hops:
            return []
        out = [goal]
        while out[-1] != start:
            out.append(before[out[-1]])
        return out[::-1]

    def path_between(self, a, b):
        return next((p for other, p in self.links[a] if other == b), None)

    def adjacent(self, a, b):
        return a == b or self.path_between(a, b) is not None

    def point(self, a, b, path, n):
        """0804BD4C: the n-th point walking from a to b, (0, 0) past the end.
        Points are stored from the lower slot."""
        points = self.paths[path]
        if n >= len(points):
            return 0, 0
        return points[n] if a <= b else points[len(points) - 1 - n]

    def heading(self, a, b, path, start):
        sx = sy = 0
        for i in range(start, start + 5):
            p, q = self.point(a, b, path, i), self.point(a, b, path, i + 1)
            if p == (0, 0) or q == (0, 0):
                break
            sx, sy = sx + q[0] - p[0], sy + q[1] - p[1]
        return ((arctan2(sx, sy) >> 13) - 2) & 7

    # ------------------------------------------------------------------ frame

    def walk_frame(self, f):
        """08045260; True once the figure stands at the end of its path."""
        if f.step is None:
            return True
        a, b = f.slot, f.to
        path = self.path_between(a, b)
        off = self.point(a, b, path, f.step)
        if off == (0, 0):
            f.next += 1
            f.step, f.slot = None, b
            f.x, f.y = self.world.slots[b]
            return True
        if f.step % 5 == 0:
            facing = self.heading(a, b, path, f.step)
            if facing != f.facing:
                f.facing, f.tick = facing, 0        # the animation restarts
        x, y = self.world.slots[min(a, b)]
        f.x, f.y = x + off[0], y + off[1]
        f.step += 1
        return False

    def camera(self):
        """08037428 (follow) then 08038B58 (scroll, band of a walk)."""
        self.cursor = self.party.x + 6, self.party.y + 4
        frames, step, target = self.scrolling
        position = self.cursor[1] - self.scroll
        upper, lower = (self.world.rules[k]
                        for k in ('camera_top', 'camera_bottom'))
        if not upper <= position <= lower:
            distance = upper - position if position < upper else position - lower
            sign = -1 if position < upper else 1
            target = self.scroll + sign * distance
            if distance <= 3:
                frames, step = distance, sign
            else:
                frames = distance // (2 if distance <= 11 else 4)
                frames &= 0xFF
                step = sign * (distance // frames if frames else 0)
        if frames:
            frames -= 1
            self.scroll = self.scroll + step if frames else target
            if frames and step > 0:
                self.scroll = min(self.scroll, 330 - lower)
        if not 0 <= self.scroll <= 192:
            self.scroll, frames = min(max(self.scroll, 0), 192), 0
        self.scrolling = frames, step, target

    def screen(self):
        """The state worldview draws for this frame."""
        figures = [{'x': self.party.x, 'y': self.party.y,
                    'facing': self.party.facing, 'tick': self.party.tick}]
        for f in self.markers:
            m = f.marker
            figures.append({'x': f.x, 'y': f.y, 'facing': f.facing,
                            'tick': f.tick, 'kind': m['looks'] + 1,
                            'hidden': m['hidden']})
        return dict(self.state, figures=figures, cursor=self.cursor,
                    scroll=self.scroll, month=self.month, day=self.day,
                    party=self.party.slot, cursor_shown=False,
                    buttons=(0, 0))

    # ----------------------------------------------------------------- a path

    def pick(self, choices):
        """One of them, as `rand() % n` does in the game."""
        return choices[self.rng.randrange(len(choices))] if choices else None

    def clan_step(self, f, party_next):
        """08044E44: the slot a clan steps to next, None to stay."""
        if self.day & 1:
            return None
        m = f.marker
        neighbours = [o for o, _ in self.links[f.slot] if o not in self.locked]
        behaviour = m['behaviour']
        if behaviour == 1:
            route = self.route(f.slot, party_next)
            f.next = 0
            return route[1] if route else None
        if behaviour in (2, 4):
            if f.slot != m['goal']:
                step = (f.route[f.next + 1]
                        if f.next + 1 < len(f.route) else f.slot)
                if not self.adjacent(f.slot, step):
                    m['behaviour'] = 0
                return step if step != f.slot else None
            m['behaviour'] = 0 if behaviour == 2 else 3
            return self.pick(neighbours) if behaviour == 4 else None
        if behaviour == 3:
            return self.pick(neighbours)
        if behaviour == 5:
            if f.slot != m['home']:
                neighbours = [o for o in neighbours
                              if self.adjacent(o, m['home'])]
            return self.pick(neighbours)
        return None

    def plan(self, party_next):
        """Phase 1 of 080447B4: who moves during this path."""
        moves = {}
        for f in self.markers:
            step = self.clan_step(f, party_next)
            if step is not None and f.marker['behaviour']:
                moves[f] = step
        mine = self.path_between(self.party.slot, party_next)
        for f in list(moves):               # not along the party's path
            if self.path_between(f.slot, moves[f]) == mine:
                del moves[f]
        for i, f in enumerate(self.markers):        # one to a target
            for g in self.markers[i + 1:]:
                if f in moves and moves.get(g) == moves[f]:
                    del moves[g]
        again = True                        # not onto a clan that stays
        while again:
            again = False
            for f in self.markers:
                if f in moves:
                    continue
                for g in self.markers:
                    if g in moves and g is not f and moves[g] == f.slot:
                        del moves[g]
                        again = True
                        break
                if again:
                    break
        return moves

    def table(self, name, key):
        return {int(r[key]): r for r in self.world.table(name)}

    def rule(self, name):
        return next(int(r['value']) for r in self.world.table('clan_rules')
                    if r['rule'] == name)

    def dice(self, n):
        return self.rng.randrange(n)

    def turf(self):
        """080CFAD4: freed places are attacked, attacked ones run out of
        days and are lost (flag 0x580+n)."""
        places = dict(self.state['places'])
        counters = dict(self.state.get('turf', {}))
        freed = sum(1 for _, f in places.values() if f & 3 == 3)
        rows = None
        for location in sorted(places):
            slot, flags = places[location]
            if location < 7 or not flags & 1 or not flags & 10:
                continue
            rows = rows or self.table('locations', 'location')
            row, left = rows[location], counters.get(location, 0)
            if flags & 8:
                if left > 1:
                    counters[location] = left - 1
                    continue
                places[location] = slot, flags & 0xF5
                self.state['flags'] = (set(self.state.get('flags', ()))
                                       | {0x580 + location})
            elif left:
                counters[location] = left - 1
            elif self.dice(100) < 100 - int(
                    row['safe_percent'].split()[freed]):
                places[location] = slot, flags | 8
                counters[location] = int(row['days_to_respond']) & 0xFF
            else:
                base = int(row['attack_interval'])
                counters[location] = max(1, (base + (
                    self.dice(base >> 1) if base > 1 else 0)) & 0xFF)
        self.state['places'], self.state['turf'] = places, counters

    def spawn(self):
        """080CF7F4: maybe one more wandering clan, hidden until a day
        later."""
        if self.state.get('story', 0) <= self.rule('spawn_after_story_step'):
            return
        count = len(self.markers)
        if count > self.rule('spawn_if_clans_at_most'):
            return
        chance = self.table('clan_chance', 'active_clans')
        if self.dice(100) > int(chance[count]['percent_minus_1']):
            return
        weights = self.table('locations', 'location')
        placed = [(n, int(weights[n]['clan_weight']))
                  for n in sorted(self.state['places'])]
        total = sum(w for _, w in placed)
        if not total:
            return
        left = self.dice(total)
        for location, weight in placed:
            left -= weight
            if left < 0:
                break
        if any(f.marker.get('location') == location for f in self.markers):
            return
        clan = self.table('clans', 'location')[location]
        slot = self.state['places'][location][0]
        goal = clan['goal']
        if goal.startswith('s'):
            goal = int(goal[1:])
        else:
            goal = self.state['places'].get(int(goal), (slot, 0))[0]
        marker = {'slot': slot, 'looks': 0, 'location': location,
                  'behaviour': int(clan['behaviour']), 'goal': goal,
                  'home': slot, 'hidden': True,
                  'days': self.rule('clan_lifetime_days')}
        figure = Figure(self.world, slot, marker)
        if marker['behaviour'] in (2, 4):
            figure.route = self.route(slot, goal)
        self.markers.append(figure)

    def arrival(self):
        """('clan', figure), ('mission', id) or ('town', location) where the
        party stands: a clan there fights first, then a running story or
        place mission starts (080D17C4); else a place with a facility opens
        its menu."""
        if self.stopped:
            return 'clan', self.stopped
        listed = self.state.get('missions', ())
        for location, (slot, _) in self.state['places'].items():
            if slot == self.party.slot and listed:
                begun = worldmission.start(self.world, listed, location)
                if begun:
                    return 'mission', begun[0]
        towns = {int(r['location']) for r in self.world.table('facilities')
                 if any(int(v) for k, v in r.items()
                        if k not in ('location', 'name'))}
        for location, (slot, _) in self.state['places'].items():
            if slot == self.party.slot and location in towns:
                return 'town', location
        return None

    def day_step(self):
        """What a path walked changes: the date, then the clans."""
        if self.day <= 19:
            self.day += 1
        else:
            self.day = 1
            self.month = self.month + 1 if self.month <= 4 else 1
        self.turf()
        flags = set(self.state.get('flags', ()))
        listed, days = worldmission.expire(
            self.world, self.state.get('missions', ()),
            self.state.get('days', {}))
        old = {i for i, _ in listed}
        gone = []
        listed = worldmission.board(
            self.world, flags, self.state.get('variables', {}), self.month,
            set(self.state['places']), listed, self.rng,
            self.state.setdefault('rolled', {}),
            self.state.get('clan_levels'), gone)
        for i in gone:
            days.pop(i, None)
        for i, _ in listed:
            if i not in old or i in gone:
                days[i] = worldmission.days_of(self.world, i)
        self.state['missions'], self.state['days'] = listed, days
        self.state['returned'] = worldmission.dispatches(
            self.world, listed, self.state.setdefault('dispatch', {}), flags)
        stood = {self.party.slot} | {f.slot for f in self.markers
                                     if not f.marker['hidden']}
        for f in self.markers:              # one hidden clan is shown a day
            if f.marker['hidden'] and f.slot not in stood:
                f.marker['hidden'] = False
                break
        for f in list(self.markers):        # 080CF690
            m = f.marker
            if m['hidden']:
                continue
            if m['days'] not in (0, 120):
                m['days'] -= 1
            if m['days'] == 0:
                self.markers.remove(f)
        if len(self.markers) == 5:          # all records taken: one leaves
            old = [f for f in self.markers if not f.marker['hidden']
                   and f.marker['days'] < self.world.rules['clan_leaving_days']]
            if old:
                self.markers.remove(min(old, key=lambda f: f.marker['days']))
        self.spawn()

    def journey(self, goal):
        """One screen state a frame until the party stands at `goal` or meets
        a clan (then `stopped` is its figure)."""
        route = self.route(self.party.slot, goal)
        if not route:
            return
        for f in self.markers:
            if f.marker['behaviour'] in (2, 4):
                f.route, f.next = self.route(f.slot, f.marker['goal']), 0
        for leg, party_next in enumerate(route[1:]):
            moves = self.plan(party_next)
            for f, to in list(moves.items()) + [(self.party, party_next)]:
                f.to, f.step = to, 0
            arrived = False
            while not arrived:
                self.camera()
                arrived = self.walk_frame(self.party)
                for f in moves:
                    arrived = self.walk_frame(f) and arrived
                if arrived:
                    self.day_step()
                    self.stopped = next(
                        (f for f in self.markers if not f.marker['hidden']
                         and f.slot == self.party.slot), None)
                yield self.screen()
                for f in [self.party] + self.markers:
                    f.tick += 1
            if self.stopped or leg == len(route) - 2:
                return
            for _ in range(PAUSE):
                self.camera()
                yield self.screen()
                for f in [self.party] + self.markers:
                    f.tick += 1
