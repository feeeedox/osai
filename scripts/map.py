#!/usr/bin/env python3
"""Build a standalone osu!standard beatmap set with osai."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED

sys.dont_write_bytecode = True
from source import resolve
from rhythm import analyze, estimate, grid
from patterns import LEVELS, draw
from motion import read_profile
from learn import PROFILE
from background import choose_background

CONFIG = Path(__file__).resolve().parents[1] / 'config.json'


def mapper_name(config=CONFIG, override=None):
    name = override
    if name is None:
        try:
            settings = json.loads(config.expanduser().read_text(encoding='utf-8'))
        except (OSError, ValueError) as err:
            raise ValueError(f'Cannot read {config}. {err}') from err
        name = settings.get('author') if isinstance(settings, dict) else None
    if not isinstance(name, str) or not name.strip() or not name.isprintable():
        raise ValueError('The author must be a non-empty, printable, single-line name.')
    return name.strip()


def safe(s):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', s).strip(' .')[:65] or 'Song'


def timing_lines(timing,ticks):
    lines = []
    loud = False
    for tick in ticks:
        if loud != tick.loud:
            loud = tick.loud
            lines.append((tick.t,1,f'{tick.t},-100,4,2,0,{65 if loud else 53},0,{int(loud)}'))
    for t,beat,meter in timing:
        lines.append((t,0,f'{t:.3f},{beat:.12f},{meter},2,0,53,1,0'))
    return '\n'.join(row for _,_,row in sorted(lines))


def write_map(song, audio, name, objects, breaks, preview, lines, author=None):
    if author is None:
        author = mapper_name()
    level = LEVELS[name]
    bg = f'0,0,"{song.background[0]}",0,0' if song.background else ''
    body = f"""osu file format v14

[General]
AudioFilename: {audio}
AudioLeadIn: 0
PreviewTime: {preview}
Countdown: 0
SampleSet: Soft
StackLeniency: 0.7
Mode: 0
WidescreenStoryboard: 1

[Editor]
BeatDivisor: 4
GridSize: 4
TimelineZoom: 1

[Metadata]
Title:{song.title}
TitleUnicode:{song.unicode_title}
Artist:{song.artist}
ArtistUnicode:{song.unicode_artist}
Creator:{author}
Version:{name}
Source:
Tags:generated osai
BeatmapID:0
BeatmapSetID:-1

[Difficulty]
HPDrainRate:{level.hp}
CircleSize:{level.cs}
OverallDifficulty:{level.od}
ApproachRate:{level.ar}
SliderMultiplier:{level.speed}
SliderTickRate:1

[Events]
{bg}
{chr(10).join(breaks)}

[TimingPoints]
{lines}

[Colours]
Combo1 : 255,110,128
Combo2 : 112,222,230
Combo3 : 255,199,102
Combo4 : 180,148,255

[HitObjects]
{chr(10).join(objects)}
"""
    return body.replace('\n','\r\n').encode('utf-8')


def build(args, folder):
    author = mapper_name(args.config, args.author)
    profile = read_profile(args.profile.expanduser())
    song = resolve(args, folder)
    print(f'Song             {song.artist} – {song.title}')
    print(f'Mapped by        {author}')
    print(f'Movement style   {args.style}')
    choose_background(song, args.background)
    a = analyze(song.audio)
    timing = song.timing
    if not timing or args.bpm or args.offset is not None or args.retime:
        timing = estimate(a,args.bpm,args.offset)
    else:
        print('Timing           from the source archive')
    print(f'Tempo            {60000/timing[0][1]:g} BPM at {timing[0][0]:g} ms')
    if len(timing) > 1:
        print(f'Timing sections  {len(timing)}')
    ticks = grid(a,timing)
    preview = next((t.t for t in ticks if t.loud and t.sub==0 and 5000<t.t<a.duration-10000),int(.3*a.duration))
    lines = timing_lines(timing,ticks)
    base = f'{safe(song.artist)[:32]} - {safe(song.title)[:40]} ({safe(author)[:32]})'
    base = base.encode('utf-8')[:205].decode('utf-8', 'ignore')
    audio = 'audio'+song.audio.suffix.lower()
    seed = int.from_bytes(hashlib.sha256((song.artist+'\n'+song.title).encode()).digest()[:8],'big') + args.seed
    maps = {}
    for name in dict.fromkeys(args.levels):
        objects, breaks = draw(ticks,name,a.duration,seed,timing,args.style,profile)
        maps[f'{base} [{name}].osu'] = write_map(song,audio,name,objects,breaks,preview,lines,author)
    archive = folder/'result.osz'
    with ZipFile(archive,'w') as z:
        z.comment = b'osai'
        z.write(song.audio,audio)
        if song.background:
            z.writestr(*song.background)
        for filename,content in maps.items():
            z.writestr(filename,content,compress_type=ZIP_DEFLATED)
    with ZipFile(archive) as z:
        if (z.testzip() or not z.getinfo(audio).file_size
                or (song.background and z.read(song.background[0]) != song.background[1])
                or any(z.read(k)!=v for k,v in maps.items())):
            raise ValueError('Archive verification failed.')
    dest = args.out.expanduser().resolve()
    dest.mkdir(exist_ok=True,parents=True)
    for i in range(1,10000):
        output = dest / (base + ('' if i==1 else f' {i}') + '.osz')
        try:
            with output.open('xb') as f, archive.open('rb') as src:
                shutil.copyfileobj(src,f)
            print(f'Saved            {output}')
            return
        except FileExistsError:
            continue
    raise ValueError('No available output filename.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('song',help='Song title, local audio file, .osz archive or HTTP(S) URL')
    parser.add_argument('--search',type=Path,action='append',help='Local search directory (repeatable)')
    parser.add_argument('--online',action='store_true',help='Search YouTube for audio if no local file matches')
    parser.add_argument('--out',type=Path,default=Path.cwd(),help='Output directory')
    parser.add_argument('--config', type=Path, default=CONFIG, help='Read mapper settings from a JSON file')
    parser.add_argument('--author', help='Override the "Mapped by" name for this run')
    bg = parser.add_mutually_exclusive_group()
    bg.add_argument('--confirm-background-search', dest='background', action='store_const', const=True,
                    help='Explicitly approve a YouTube background search for this map only')
    bg.add_argument('--skip-background-search', dest='background', action='store_const', const=False,
                    help='Skip the prompt and keep any embedded background')
    parser.add_argument('--levels',type=str.title,nargs='+',choices=LEVELS,
                        default=['Easy','Normal','Hard','Insane'],
                        help='Select difficulties (default: Easy through Insane)')
    parser.add_argument('--style', choices=['balanced','jumps'], default='balanced',
                        help='Use balanced patterns or wider jumps on Hard and above')
    parser.add_argument('--profile', type=Path, default=PROFILE,
                        help='Use a JSON movement profile produced by learn.py')
    parser.add_argument('--artist', help='Override the song artist')
    parser.add_argument('--title', help='Override the song title')
    parser.add_argument('--bpm',type=float,help='Set a constant tempo for the entire map')
    parser.add_argument('--offset',type=float,help='First downbeat in milliseconds')
    parser.add_argument('--retime',action='store_true',help='Recalculate timing even for .osz input')
    parser.add_argument('--seed',type=int,default=0,help='Choose a pattern variation')
    args = parser.parse_args()
    if args.bpm is not None and not 30<=args.bpm<=300:
        parser.error('BPM must be between 30 and 300.')
    if args.offset is not None and not -60000<=args.offset<=60000:
        parser.error('Offset must be between -60000 and 60000 ms.')
    with tempfile.TemporaryDirectory(prefix='osai-') as tmp:
        build(args,Path(tmp))


if __name__ == '__main__':
    try:
        main()
    except (OSError,ValueError,subprocess.TimeoutExpired,BadZipFile) as err:
        sys.exit(f'Error: {err}')
