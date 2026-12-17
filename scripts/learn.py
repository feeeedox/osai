"""Learn aggregate osu!standard movement and phrasing statistics from local charts."""
import argparse
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import numpy as np

PROFILE = Path(__file__).with_name('style.json')
QUANTILES = [.1, .25, .5, .75, .9]


def charts(paths):
    """Treat variants of the same recording as one group, including across sets."""
    for path in paths:
        if path.suffix.lower() == '.osu':
            if path.stat().st_size > 12 * 1024**2:
                raise ValueError(f'Chart too large: {path}')
            yield path.parent, path.read_bytes()
        elif path.suffix.lower() == '.osz':
            with ZipFile(path) as z:
                files = {f.filename.casefold(): (f.CRC, f.file_size) for f in z.infolist()}
                for entry in z.infolist():
                    if not entry.filename.lower().endswith('.osu'):
                        continue
                    if entry.file_size > 12 * 1024**2:
                        raise ValueError(f'Chart too large: {entry.filename}')
                    parent = Path(entry.filename).parent
                    yield (files, parent), z.read(entry)
        else:
            raise ValueError(f'Expected an .osu or .osz file: {path}')


def parse(data):
    fields, objects, timing = {}, [], []
    section = ''
    for line in data.decode('utf-8-sig', 'replace').splitlines():
        line = line.strip()
        if not line or line.startswith('//'):
            continue
        if line.startswith('['):
            section = line
        elif section in ('[General]', '[Metadata]') and ':' in line:
            key, value = line.split(':', 1)
            fields[key.strip()] = value.strip()
        elif section == '[TimingPoints]':
            parts = line.split(',')
            if float(parts[1]) > 0:
                timing.append((float(parts[0]), float(parts[1])))
        elif section == '[HitObjects]':
            x, y, t, kind = map(int, line.split(',')[:4])
            objects.append((x, y, t, kind))
    return fields, objects, sorted(timing)


def observations(objects, timing):
    stats = defaultdict(list)
    combo = section = 0
    previous_step = previous_turn = None
    for i, (x, y, t, kind) in enumerate(objects):
        if kind & 4 and combo:
            stats['combo'].append(min(8, combo))
            combo = 0
        combo += 1
        if i + 1 == len(objects):
            break
        while section + 1 < len(timing) and timing[section+1][0] <= t:
            section += 1
        nx, ny, nt, next_kind = objects[i+1]
        dt = nt - t
        if timing and 0 < dt <= 1800 and not kind & 8:
            beats = dt / timing[section][1]
            if beats >= .94:
                stats['slider_long' if beats >= 1.4 else 'slider_beat'].append(int(bool(kind & 2)))
        # Restrict motion learning to circle departures. A slider's tail can be
        # far from its head, and a spinner restarts the motion.
        dist = math.hypot(nx-x, ny-y)
        if not kind & 1 or next_kind & 8 or not 135 <= dt <= 260 or dist < 32:
            previous_step = previous_turn = None
            continue
        angle = math.atan2(ny-y, nx-x)
        stats['distance'].append(dist)
        if previous_step and abs(previous_step[0] - dt) <= 3:
            _, length, direction = previous_step
            turn = math.degrees((angle-direction+math.pi) % (2*math.pi) - math.pi)
            stats['turn'].append(abs(turn))
            stats['variation'].append(abs(dist/length-1))
            if previous_turn is not None:
                stats['continue'].append(int(turn * previous_turn > 0))
                stats['turn_change'].append(abs(abs(turn)-abs(previous_turn)))
            previous_turn = turn
        else:
            previous_turn = None
        previous_step = dt, dist, angle
    return stats


def train(paths):
    groups = defaultdict(list)
    seen = set()
    count = 0
    for source, data in charts(paths):
        fields, objects, timing = parse(data)
        if fields.get('Mode', '0') != '0' or len(objects) < 3:
            continue
        if fields.get('Tags', '').startswith('generated '):
            continue
        digest = hashlib.sha256(repr(objects).encode()).digest()
        if digest in seen:
            continue
        seen.add(digest)
        audio = fields.get('AudioFilename', '').replace('\\', '/').casefold()
        if isinstance(source, tuple):
            files, parent = source
            group = files.get(str(parent/audio).casefold(), audio or digest)
        else:
            group = (source, audio or digest)
        groups[group].append(observations(objects, timing))
        count += len(objects)

    def weighted(key, fallback=None):
        # Equal total weight per recording, then per eligible chart.
        rows = []
        for variants in groups.values():
            sets = [v[key] for v in variants if v[key]]
            for values in sets:
                rows.extend((x, 1/(len(sets)*len(values))) for x in values)
        if not rows:
            if fallback is not None:
                return np.array([fallback]), np.array([1.])
            raise ValueError(f'No examples for {key}. Include more varied standard maps.')
        x, weights = np.array(sorted(rows)).T
        return x, weights / weights.sum()

    pairs = sum(len(v['turn']) for vs in groups.values() for v in vs)
    if pairs < 30:
        raise ValueError('Need at least 30 evenly spaced turn examples (135–260 ms).')
    profile = dict(recordings=len(groups), charts=len(seen), objects=count, turns=pairs)
    for key in ('distance', 'turn', 'variation', 'turn_change'):
        # Isolated triples supply a turn but no pair of consecutive turns.
        # Keep the angle steady in that case.
        values, weights = weighted(key, 0 if key == 'turn_change' else None)
        profile[key] = np.interp(QUANTILES, np.cumsum(weights), values).round(4).tolist()
    for key, default in [('continue', .7), ('slider_beat', .45), ('slider_long', .7)]:
        values, weights = weighted(key, default)
        profile[key] = round(float(np.dot(values, weights)), 4)
    sizes, weights = weighted('combo', 4)
    profile['combo'] = np.bincount(sizes.astype(int), weights, minlength=9)[1:].round(4).tolist()
    return profile


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('references', type=Path, nargs='+')
    cli.add_argument('--out', type=Path, help='Write a JSON profile. By default only print it.')
    args = cli.parse_args()
    if args.out and args.out.suffix.lower() != '.json':
        cli.error('Choose a .json file for the profile.')
    result = json.dumps(train(args.references), indent=2) + '\n'
    if args.out:
        args.out.write_text(result, encoding='utf-8')
    print(result, end='')
