"""Use song accents and relative movement statistics to plan original paths."""
import json
from math import atan2, cos, hypot, pi, radians, sin, sqrt
from random import Random

from learn import PROFILE


def read_profile(path=PROFILE):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError('Expected a JSON movement profile.')
    def valid(value, limit):
        return type(value) in (float, int) and 0 <= value <= limit

    for key, limit in [('turn', 180), ('turn_change', 180), ('variation', 25), ('distance', 800)]:
        row = data.get(key, [])
        if (not isinstance(row, list) or len(row) != 5
                or not all(valid(v, limit) for v in row) or sorted(row) != row):
            raise ValueError(f'Invalid movement profile. Check {key}.')
    if not isinstance(data.get('combo'), list) or len(data['combo']) != 8 or not any(data['combo']):
        raise ValueError('Missing combo length distribution.')
    for value in [*data['combo'], *(data.get(k, -1) for k in
                                   ('continue', 'slider_beat', 'slider_long'))]:
        if not valid(value, 1):
            raise ValueError('Invalid probability in movement profile.')
    return data


def distance(p, q):
    return hypot(p[0]-q[0], p[1]-q[1])


def move(p, angle, length):
    return round(p[0]+cos(angle)*length), round(p[1]+sin(angle)*length)


def inside(p):
    return 44 <= p[0] <= 468 and 44 <= p[1] <= 340


class Pen:
    """Preview turns before committing a step, especially near playfield edges."""
    def __init__(self, level, seed, profile, style):
        self.level = level
        self.rng = Random(seed)
        self.model = profile
        self.jumps = style == 'jumps' and level.ar >= 7
        self.angle = self.rng.random()*2*pi
        self.pos = (256, 192)
        self.recent = []
        self.end = -5000
        self.last_dt = 0
        self.last_distance = 0
        self.side = 1
        self.turn = 0
        self.step = 0
        self.motifs = {}

    def sample(self, key):
        return self.rng.choices(self.model[key], weights=(.17, .2, .26, .2, .17))[0]

    def plan(self, tick, dt, motif):
        level = self.level
        fast = dt < 135
        jump = 135 <= dt <= 275 and level.ar >= 7
        continuing = abs(self.last_dt-dt) <= 3 and self.step < 5
        if not continuing:
            self.step = 0
            # Repeated musical cells get a familiar shape, sometimes mirrored.
            if motif not in self.motifs:
                self.motifs[motif] = self.sample('turn'), self.sample('distance')
            turn, base = self.motifs[motif]
            self.side = self.rng.choice((-1, 1))
            self.turn = min(151, max(66, turn))
            self.scale = min(1.24, max(.79, base/181))
        elif jump:
            if self.rng.random() > self.model['continue']:
                self.side *= -1
            drift = self.sample('turn_change') * self.rng.choice((-1, 1))
            self.turn = min(155, max(65, self.turn+drift))
        if fast:
            # Rapid runs need flowing arcs, even in a jump-focused set.
            turn = self.side * (.32 if continuing else .58)
            stride = (dt/115)**.55 * max(57, level.spacing*.32)
        elif jump:
            turn = self.side * radians(self.turn)
            stride = level.spacing * (.97 if self.jumps else .79) * self.scale
            stride *= (dt/200)**.48
            if continuing:
                variation = min(.26, self.sample('variation'))
                stride = .67*self.last_distance*(1+self.rng.choice((-1, 1))*variation)+.33*stride
        else:
            turn = self.side * radians(self.turn * .72)
            stride = level.spacing*min(1.32, (dt/430)**.6)
        drive = .92 + .08*min(tick.hit, 1.3) + .09*tick.loud
        if continuing:
            drive = 1 + .35*(drive-1)
        radius = 54.4-4.48*level.cs
        gap = 2*radius + 5
        # A soft ceiling keeps the cursor reachable on fast songs.
        stride = max(gap if not fast else 62, min(300, stride*drive, dt*level.spacing/193))
        self.step += 1
        return turn, stride, gap

    def head(self, tick, motif, follow):
        dt = tick.t-self.end
        if dt > 1600:
            self.pos = (self.rng.randint(135,377), self.rng.randint(100,284))
            self.angle = atan2(192-self.pos[1], 256-self.pos[0])
            self.recent = []
            self.last_dt = 0
            return self.pos
        self.recent = [(points,t) for points,t in self.recent if tick.t-t<970]
        turn, stride, gap = self.plan(tick, dt, motif)
        best = None
        center = (256,192)
        # Try the intended contour, its mirror and progressively wider corrections.
        for sign in (1, -1):
            for delta in (0, 10, -10, 23, -23, 42, -42, 70, -70, 105, -105, 145, -145, 180):
                direction = self.angle + sign*turn + radians(delta)
                cost = (sign<0)*1.25 + abs(delta)*.035
                if best and cost >= best[0]:
                    continue
                for factor in (1, .84, .68):
                    point = move(self.pos, direction, max(62, stride*factor))
                    if not inside(point):
                        continue
                    penalty = cost + 4*(1-factor)
                    penalty += .005*max(0, distance(point,center)-170)
                    for points, t in self.recent:
                        nearest = min(distance(point,q) for q in points)
                        margin = gap if tick.t-t<530 else .72*gap
                        if t==self.end and dt<135:
                            margin = 61
                        penalty += .016*max(0,margin-nearest)**2
                        if tick.t-t<470:
                            penalty += .2*max(0,62-nearest)**2
                    if follow:
                        # Avoid painting the next two steps into a corner or
                        # returning to the head that is still on screen.
                        future = point
                        for j in range(1, follow+1):
                            future = move(future, direction+j*sign*turn, stride)
                            if not inside(future):
                                penalty += 1.9/j
                                break
                            penalty += max(0, gap-distance(future, self.pos))*.03/j
                    if best is None or penalty<best[0]:
                        best = penalty, direction, point, sign
        if best is None or best[0] > 9:
            # A tight corner can force a return onto a recent note. Search a
            # finer range of reachable alternatives before accepting that.
            for step in range(36):
                direction = self.angle + step*pi/18
                for length in (gap, min(210, max(stride, dt*self.level.spacing/178))):
                    point = move(self.pos, direction, length)
                    if not inside(point):
                        continue
                    penalty = 8 + abs(length-stride)*.04 + 1-cos(direction-self.angle-turn)
                    for points, t in self.recent:
                        margin = 69 if tick.t-t<470 else 48
                        nearest = min(distance(point,q) for q in points)
                        penalty += .12*max(0,margin-nearest)**2
                    if best is None or penalty<best[0]:
                        best = penalty, direction, point, 1
        _, self.angle, point, sign = best
        self.side *= sign
        self.last_dt = dt
        self.last_distance = distance(self.pos, point)
        self.pos = point
        return point

    def slider(self, length):
        # A quadratic arc with a measured length keeps the planned tail close
        # to the position the player actually leaves the slider from.
        bend = self.side * self.rng.choice([0, .22, .32, .4])
        chord = length/sum(sqrt(1+(2*bend*(1-2*(i+.5)/24))**2)/24 for i in range(24))
        result = []
        for j in range(24):
            a = self.angle + (j-12)*pi/12
            end = move(self.pos,a,chord)
            control = move(move(self.pos,a,chord/2),a+pi/2,bend*chord)
            if not (inside(control) and inside(end)):
                continue
            mid = tuple((s+2*c+e)/4 for s,c,e in zip(self.pos,control,end))
            penalty = abs(j-12)*.28
            for points,_ in self.recent:
                penalty += max(0,76-min(distance(p,q) for p in (mid,end) for q in points))*.1
            result.append((penalty,a,control,mid,end))
        if not result:
            return None
        _,a,c,m,e = min(result)
        path = (f'B|{c[0]}:{c[1]}|' if bend else 'L|')+f'{e[0]}:{e[1]}'
        self.angle = a-atan2(2*bend,1)
        self.pos = e
        self.last_dt = 0
        return path,m,e
