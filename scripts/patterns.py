"""Beat selection, phrasing, slider construction and playfield layout for osu!standard."""
from collections import defaultdict
from dataclasses import dataclass
from random import Random
from motion import Pen, distance, inside, read_profile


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
    'Normal': Level(3, 3.2, 4, 5.5, 1.35, 130, 245),
    'Hard': Level(5, 3.7, 6, 8, 1.55, 159, 134),
    'Insane': Level(6, 4, 8, 9.2, 1.75, 195, 88),
    'Expert': Level(6, 4.2, 8.6, 9.5, 1.85, 239, 82),
    'Extreme': Level(6, 4.4, 9.2, 9.8, 1.95, 292, 77),
}


def select(ticks, name, duration):
    level = LEVELS[name]
    candidates = []
    # Credit recurring accents even if a single hit is quieter. Compare the
    # same metric position in the two adjacent bars, within a tempo section.
    positions = {(n.bar, n.sub): n for n in ticks}
    intensity = {'Insane': 0, 'Expert': 1, 'Extreme': 2}.get(name, 0)
    for tick in ticks:
        t, hit, energy = tick.t, tick.hit, tick.energy
        if t < 100 or t > duration-120 or energy < .045 or (energy < .19 and hit < .82):
            continue
        sub = tick.sub
        neighbors = [positions.get((tick.bar+i, sub)) for i in (-1, 1)]
        repeat = sum(1 for n in neighbors if n and abs(n.beat-tick.beat)<1 and n.hit>.56)
        accent = hit + .09*repeat
        down = sub == 0
        beat = sub % 4 == 0
        if name == 'Easy':
            use = sub % 8 == 0 or (beat and accent > 1.1 and tick.loud)
        elif name == 'Normal':
            use = beat and (down or accent > .43 or (energy > .45 and sub == 8))
            use |= sub % 4 == 2 and accent > 1.14
            # At high BPM, make room for a sustained note instead of forcing
            # a tiny jump immediately after the tail of a half-beat slider.
            if tick.beat < 365 and sub%8 == 4 and (not tick.loud or tick.bar%2):
                use = False
        elif name == 'Hard':
            use = beat and (down or hit > .25 or energy > .52)
            use |= sub % 4 == 2 and accent > (.58 if tick.loud else .76)
            use |= sub % 2 == 1 and hit > 1.16 and repeat > 0
        else:
            use = beat and (down or hit > .2 or energy > .46)
            use |= sub % 4 == 2 and (accent > .52-.09*intensity or (tick.loud and energy > .55))
            # Sixteenths belong to a burst. Require evidence on both sides
            # instead of scattering isolated pickups through a slower phrase.
            if sub % 2:
                left = positions.get((tick.bar, sub-1))
                right = positions.get((tick.bar, sub+1), positions.get((tick.bar+1, 0)))
                threshold = (1.04 if tick.loud else 1.20)-.19*intensity
                supported = left and right and min(left.hit,right.hit)>.30
                use = accent > threshold and (supported or hit>1.38)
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
    if name in ('Hard','Insane','Expert','Extreme'):
        # Leave space for a slider over selected pairs of eighth notes.
        def sustain(i, n):
            if not i or i+1 == len(selected) or n.sub%8 != 2:
                return False
            prev, nex = selected[i-1], selected[i+1]
            if abs(n.t-prev.t-n.beat/2)>1 or abs(nex.t-n.t-n.beat/2)>1:
                return False
            phrase = (n.bar + n.sub//8) % (2 + intensity)
            return phrase==0 and (n.hit < prev.hit or n.hit < .9)
        selected = [n for i,n in enumerate(selected) if not sustain(i,n)]
    if len(selected)<3:
        raise ValueError(f'Too few accents for {name}. Check the timing.')
    return selected


def phrasing(notes):
    """Match repeated bar rhythms, without tying movement to absolute positions."""
    bars = defaultdict(list)
    for n in notes:
        bars[n.bar].append(n.sub)
    return {i: tuple(subs) for i, subs in bars.items()}


def should_slide(n, gap, name, model, rng, run):
    # The examples include slider drills. Limit their influence on ordinary songs.
    if run >= (2 if name in ('Easy','Normal') else 3) or gap < n.beat-1:
        return False
    long = gap >= 1.4*n.beat
    rate = model['slider_long' if long else 'slider_beat']
    chance = .75*rate if long else .57*rate
    if name in ('Easy','Normal'):
        chance *= .66
    if n.hit > 1.15:
        chance -= .13
    if n.sub % 8 == 0:
        chance += .11
    return rng.random() < chance


def draw(ticks,name,duration,seed,timing,style="balanced",profile=None):
    notes = select(ticks,name,duration)
    level = LEVELS[name]
    model = profile or read_profile()
    pen = Pen(level,seed,model,style)
    rng = Random(seed+int(level.ar*100))
    rhythms = phrasing(notes)
    combo_target = 4
    slider_run = 0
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
        on_phrase = n.bar!=last_bar and (combo_len>=3 or n.bar%4==0 and combo_len>=2)
        boundary = combo_len>=combo_target and (n.sub%2==0 or t-pen.end>155)
        combo = not i or t-pen.end>1400 or combo_len>=8 or on_phrase or boundary
        if combo:
            combo_len = 0
            combo_target = max(2, rng.choices(range(1,9), weights=model['combo'])[0])
        sound = 4 if n.loud and n.sub==0 and n.bar%4==0 else 8 if n.hit>.81 and n.sub%8==4 else 0
        extra = 4 if combo else 0
        # A sustained ending or a long release can close a phrase with a spinner.
        if (gap>=max(2100,n.beat*4) and i>1 and t-last_spin>30000 and n.energy>.34
                and t-pen.end >= max(200, distance(pen.pos,(256,192))*215/level.spacing)
                and (i+1==len(notes) or n.bar%4==3)):
            end = t+round(min(3200,(int(gap/n.beat)-1)*n.beat))
            if end-t>=1400:
                objects.append(f'256,192,{t},12,0,{end},0:0:0:0:')
                last_spin,pen.end,pen.pos = t,end,(256,192)
                pen.recent = []
                pen.last_dt = slider_run = 0
                spinners += 1
                combo_len = 8
                continue
        follow = 0
        dt = t-pen.end
        if dt < n.beat*.91:
            for j in range(i+1, min(i+3,len(notes))):
                if abs(notes[j].t-notes[j-1].t-dt)>3:
                    break
                follow += 1
        motif = (rhythms[n.bar], n.sub, n.loud, n.bar%2)
        x,y = pen.head(n, motif, follow)
        points = [(x,y)]
        pen.end = t
        slider = None
        use_slider = should_slide(n,gap,name,model,rng,slider_run)
        if use_slider and (i+1<len(notes) or n.energy>.35):
            beats = 1.5 if gap>=2.45*n.beat else 1 if gap>=1.49*n.beat else .5
            length = beats*level.speed*100
            release = {'Easy': 250, 'Normal': 178}.get(name, 130)
            if (t+beats*n.beat<duration-80 and gap-beats*n.beat>=release
                    and not any(t<red<t+beats*n.beat for red,_,_ in timing)):
                slider = pen.slider(length)
        if slider:
            curve,mid,tail = slider
            points.extend([mid,tail])
            pen.end += beats*n.beat
            objects.append(f'{x},{y},{t},{2+extra},0,{curve},1,{length:g},{sound}|0,0:0|0:0,0:0:0:0:')
            sliders += 1
            slider_run += 1
        else:
            slider_run = 0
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
