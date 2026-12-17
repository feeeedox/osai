"""Beat selection, phrasing, slider construction and playfield layout for osu!standard."""
from dataclasses import dataclass
from math import cos, sin, pi, hypot, sqrt, atan2
from random import Random


@dataclass(frozen=True)
class Level:
    hp: int
    cs: float
    od: float
    ar: float
    speed: float
    spacing: int
    min_gap: int


LEVELS = {
    'Easy': Level(2, 2.8, 2, 4, 1.15, 100, 440),
    'Normal': Level(3, 3.2, 4, 5.5, 1.35, 122, 300),
    'Hard': Level(5, 3.7, 6, 8, 1.55, 162, 162),
    'Insane': Level(6, 4, 8, 9.2, 1.75, 201, 88),
}


def select(ticks, name, duration):
    level = LEVELS[name]
    candidates = []
    for tick in ticks:
        t, hit, energy = tick.t, tick.hit, tick.energy
        if t < 100 or t > duration-120 or energy < .045 or (energy < .19 and hit < .82):
            continue
        sub = tick.sub
        down = sub == 0
        beat = sub % 4 == 0
        if name == 'Easy':
            use = sub % 8 == 0 or (beat and hit > 1.1 and tick.loud)
        elif name == 'Normal':
            use = beat and (down or hit > .42 or (energy > .45 and sub == 8))
            use |= sub % 4 == 2 and hit > 1.05
        elif name == 'Hard':
            use = beat and (down or hit > .25 or energy > .52)
            use |= sub % 4 == 2 and hit > (.43 if tick.loud else .64)
            use |= sub % 2 == 1 and hit > 1.06
        else:
            use = beat and (down or hit > .2 or energy > .46)
            use |= sub % 4 == 2 and (hit > .39 or (tick.loud and energy > .56))
            use |= sub % 2 == 1 and hit > (.74 if tick.loud else .93)
        if use:
            priority = .64*down + .53*beat + .16*(sub%2==0) + hit + .12*tick.bass
            candidates.append((priority,tick))
    # Pick stronger attacks first so a weak pickup cannot displace the downbeat.
    chosen = {}
    for _,tick in sorted(candidates,key=lambda pair:-pair[0]):
        bucket = tick.t//level.min_gap
        if all(abs(tick.t-chosen[b].t)>=level.min_gap for b in (bucket-1,bucket,bucket+1) if b in chosen):
            chosen[bucket] = tick
    selected = sorted(chosen.values(),key=lambda x:x.t)
    if name in ('Hard','Insane'):
        # Leave space for a slider over selected pairs of eighth notes.
        def sustain(i, n):
            if not i or i+1 == len(selected) or n.sub%8 != 2:
                return False
            prev, nex = selected[i-1], selected[i+1]
            if abs(n.t-prev.t-n.beat/2)>1 or abs(nex.t-n.t-n.beat/2)>1:
                return False
            phrasing = (n.bar + n.sub//8) % (2 if name=='Hard' else 3)
            return phrasing==0 and (n.hit < prev.hit or n.hit < .9)
        selected = [n for i,n in enumerate(selected) if not sustain(i,n)]
    if len(selected)<3:
        raise ValueError(f'Too few accents for {name}. Check the timing.')
    return selected


def move(p, angle, distance):
    return round(p[0]+cos(angle)*distance), round(p[1]+sin(angle)*distance)


def inside(p):
    return 40 <= p[0] <= 472 and 40 <= p[1] <= 344


def distance(p,q):
    return hypot(p[0]-q[0],p[1]-q[1])


class Pen:
    """Trace arcs or zigzags, scoring alternate turns against recent paths and borders."""
    def __init__(self, level, seed):
        self.level = level
        self.rng = Random(seed)
        self.angle = self.rng.random()*2*pi
        self.pos = (256,192)
        self.recent = []
        self.end = -5000

    def head(self,tick,combo,index):
        dt = tick.t-self.end
        rng = self.rng
        if combo:
            self.turn = rng.choice([.44,.68,1.08,1.58,2.06]) * rng.choice([-1,1])
            self.zigzag = rng.random()<.36
        if dt > 1600:
            self.pos = (rng.randint(135,377),rng.randint(100,284))
            self.angle = atan2(192-self.pos[1],256-self.pos[0])
            self.recent = []
            return self.pos
        self.recent = [(points,t) for points,t in self.recent if tick.t-t<1080]
        aim = self.angle+self.turn*(-1 if self.zigzag and index%2 else 1)
        if dt < 155:
            aim = self.angle+self.turn*.3
        gap = max(80, 110-7*self.level.cs)
        stride = self.level.spacing * (1.13 if tick.loud else .96)
        stride *= (1.06 if combo else 1)*min(1.35,(dt/450)**.70)
        stride = min(300,max(gap,stride))
        choices = []
        for j in range(32):
            a = aim + (j-15.5)*pi/16
            for scale in (1,.83,.68):
                p = move(self.pos,a,max(gap,stride*scale))
                if not inside(p):
                    continue
                penalty = .17*abs(j-15.5)+3*(1-scale)
                for points,t in self.recent:
                    d = min(distance(p,q) for q in points)
                    penalty += max(0,gap-d)**2 * .013 * min(1,(1200-tick.t+t)/500)
                penalty += .004*max(0,distance(p,(256,192))-165)
                choices.append((penalty,a,p))
        _,self.angle,self.pos = min(choices)
        return self.pos

    def slider(self,length):
        # Quadratic Bézier with a known arc length. L is the straight variant.
        bend = self.rng.choice([0,.27,-.27,.42,-.42])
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
        return path,m,e


def draw(ticks,name,duration,seed,timing):
    notes = select(ticks,name,duration)
    level = LEVELS[name]
    pen = Pen(level,seed)
    objects,breaks = [],[]
    combo_len = 0
    last_bar = -1
    last_spin = -25000
    sliders = spinners = 0
    for i,n in enumerate(notes):
        t = n.t
        next_t = notes[i+1].t if i+1<len(notes) else duration
        gap = next_t-t
        if i and t-pen.end >= 3200:
            breaks.append(f'2,{round(pen.end)+240},{t-1400}')
        combo = (not i or t-pen.end>1400 or combo_len>=8 or
                 (n.bar!=last_bar and (combo_len>=4 or n.bar%4==0)))
        if combo:
            combo_len = 0
        sound = 4 if n.loud and n.sub==0 and n.bar%4==0 else 8 if n.hit>.81 and n.sub%8==4 else 0
        extra = 4 if combo else 0
        # A sustained ending or a long release can close a phrase with a spinner.
        if (gap>=max(2100,n.beat*4) and i>1 and t-last_spin>30000 and n.energy>.34
                and (i+1==len(notes) or n.bar%4==3)):
            end = t+round(min(3200,(int(gap/n.beat)-1)*n.beat))
            if end-t>=1400:
                objects.append(f'256,192,{t},12,0,{end},0:0:0:0:')
                last_spin,pen.end,pen.pos = t,end,(256,192)
                pen.recent = []
                spinners += 1
                combo_len = 8
                continue
        x,y = pen.head(n,combo,combo_len)
        points = [(x,y)]
        pen.end = t
        slider = None
        use_slider = gap>1.3*n.beat or n.sub%8==0 or n.hit<.68
        if name == 'Easy':
            use_slider = (n.bar+n.sub//8)%2==0 and (n.hit<1.25 or n.bar%4==0)
        if (gap >= n.beat-1 and use_slider
                and (i+1<len(notes) or n.energy>.35)):
            beats = 1.5 if gap>=2.45*n.beat else 1 if gap>=1.49*n.beat else .5
            length = beats*level.speed*100
            if (t+beats*n.beat<duration-80 and gap-beats*n.beat>=max(130,level.min_gap*.65)
                    and not any(t<red<t+beats*n.beat for red,_,_ in timing)):
                slider = pen.slider(length)
        if slider:
            curve,mid,tail = slider
            points.extend([mid,tail])
            pen.end += beats*n.beat
            objects.append(f'{x},{y},{t},{2+extra},0,{curve},1,{length:g},{sound}|0,0:0|0:0,0:0:0:0:')
            sliders += 1
        else:
            objects.append(f'{x},{y},{t},{1+extra},{sound},0:0:0:0:')
        if pen.end>next_t-1 or not inside((x,y)):
            raise ValueError(f'Invalid hit object at {t} ms.')
        pen.recent.append((points,pen.end))
        combo_len += 1
        last_bar = n.bar
    counts = [(len(objects), 'object'), (sliders, 'slider'), (spinners, 'spinner'), (len(breaks), 'break')]
    summary = ', '.join(f'{count} {label}' + ('' if count == 1 else 's') for count, label in counts)
    print(f'{name:16} {summary}')
    return objects,breaks
