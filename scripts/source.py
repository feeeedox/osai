"""Resolve audio and optional timing, without unpacking arbitrary archive paths."""
import json
import re
import shutil
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile

FORMATS = {'.mp3', '.ogg', '.wav', '.opus', '.m4a', '.flac', '.aac', '.webm', '.mp4', '.osz'}
MAX_SECONDS = 1800


def run(cmd, timeout=180):
    p = subprocess.run(cmd, capture_output=True, timeout=timeout)
    if p.returncode:
        raise ValueError(f"{cmd[0]} failed. " + p.stderr.decode(errors="replace")[-600:])
    return p.stdout


def words(s):
    s = unicodedata.normalize("NFKD", s.casefold())
    return re.findall(r"[^\W_]+", ''.join(c for c in s if not unicodedata.combining(c)))


def clean(s):
    return ' '.join(s.split())[:120]


def metadata(path):
    info = json.loads(run(['ffprobe', '-v', 'error', '-protocol_whitelist', 'file,pipe',
                           '-show_entries', 'format=duration:format_tags=artist,title:stream=codec_name,codec_type:stream_tags=artist,title',
                           '-of', 'json', str(path)]))
    audio = next((s for s in info['streams'] if s['codec_type'] == 'audio'), None)
    if not audio:
        raise ValueError('No audio stream found.')
    tags = {k.lower(): clean(v) for f in (info['format'], audio) for k, v in f.get('tags', {}).items()}
    if float(info['format'].get('duration', 0)) > MAX_SECONDS:
        raise ValueError("Choose an audio clip up to 30 minutes long.")
    return audio['codec_name'], tags


def generated_archive(path):
    if path.suffix.lower() != '.osz':
        return False
    if ' (osai)' in path.stem:
        return True
    try:
        with ZipFile(path) as z:
            if z.comment == b'osai':
                return True
            # Earlier exports used a generated tag before archive comments were added.
            for entry in z.infolist():
                if entry.filename.lower().endswith('.osu'):
                    with z.open(entry) as chart:
                        return b'\nTags:generated ' in chart.read(4096)
            return False
    except (OSError, BadZipFile):
        return False


def find_song(query, dirs):
    wanted = set(words(query))
    if not wanted:
        raise ValueError('Enter a song title.')
    hits = {}
    for folder in dict.fromkeys(dirs):
        if not folder.is_dir():
            continue
        for p in folder.rglob('*'):
            if p.suffix.lower() not in FORMATS or not p.is_file() or any(
                    part.startswith('.') for part in p.relative_to(folder).parts):
                continue
            tokens = set(words(p.stem))
            if wanted <= tokens:
                exact = wanted == tokens
                hits[p.resolve()] = (not generated_archive(p), exact, p.suffix.lower() == '.osz')
    if hits:
        best = [p for p, score in hits.items() if score == max(hits.values())]
        if len(best) > 1:
            raise ValueError("Multiple files match. Specify a file path.\n" + "\n".join(map(str, best[:8])))
        return best[0]


def downloader():
    if not shutil.which("yt-dlp"):
        raise ValueError("Online sources require yt-dlp.")
    return ['yt-dlp', '--ignore-config', '--no-playlist', '--quiet', '--no-warnings',
            '--socket-timeout', '15', '--retries', '2']


def find_video(query):
    base = downloader()
    data = json.loads(run(base + ['--flat-playlist', '-J', '--', 'ytsearch6:' + query]))
    choices = []
    wanted = set(words(query))
    for i, item in enumerate(data.get('entries') or []):
        if not item or not item.get('id'):
            continue
        title = item.get('title') or ''
        channel = item.get('channel') or item.get('uploader') or ''
        tokens = set(words(title + ' ' + channel))
        if not wanted <= tokens or (tokens - wanted) & set('cover karaoke live remix slowed sped instrumental nightcore reaction short tutorial'.split()):
            continue
        if not 30 <= (item.get('duration') or 0) <= MAX_SECONDS:
            continue
        score = 4 * channel.endswith(' - Topic') + 2 * ('audio' in tokens) + ('official' in tokens)
        choices.append((score, -i, item['id'], title, channel))
    if not choices:
        raise ValueError("No matching recording found. Supply a file or a direct link.")
    _, _, video, title, channel = max(choices)
    return video, title, channel


def fetch(query, folder, url):
    base = downloader()
    if not url:
        video, title, channel = find_video(query)
        url = 'https://www.youtube.com/watch?v=' + video
        print(f'Online match     {title} ({channel})')
    print(f'Source           {url}')
    data = run(base + ['--max-filesize', '150M', '--match-filter', '!is_live & duration <=? 1800',
                       '-f', 'bestaudio/best', '-o', str(folder/'song.%(ext)s'), '--print', 'after_move:%()j',
                       '--', url], timeout=360)
    if not data.strip():
        raise ValueError('No matching audio found at this URL.')
    item = json.loads(data.splitlines()[-1])
    path = Path(item['filepath'])
    if path.parent.resolve() != folder.resolve() or not path.is_file():
        raise ValueError('Download failed.')
    artist = item.get('artist') or (item.get('uploader') or '').removesuffix(' - Topic')
    title = item.get('track') or item.get('title') or query
    if not item.get('track'):
        parts = re.split(r'\s+[-–—]\s+|:\s+', title, maxsplit=1)
        if len(parts) == 2 and (set(words(parts[0])) <= set(words(artist)) or
                                set(words(parts[0])) <= set(words(query)) or
                                ' - ' in title):
            artist, title = parts
        title = re.sub(r'\s*[\[(](?:official )?(?:music video|video|audio|lyric video|lyrics)[\])]\s*$', '', title, flags=re.I)
    video_id = item.get('id') if item.get('extractor_key') == 'Youtube' else None
    return path, artist, title, video_id


def read_entry(z, name, limit):
    if z.getinfo(name).file_size > limit * 1024**2:
        raise ValueError('Archive entry exceeds the size limit.')
    return z.read(name)


@dataclass
class Song:
    audio: Path
    artist: str
    title: str
    timing: list
    background: tuple | None = None
    unicode_artist: str = ''
    unicode_title: str = ''
    video_id: str | None = None


def archive(path, folder):
    with ZipFile(path) as z:
        names = {n.replace('\\', '/').casefold(): n for n in z.namelist()}
        for name in z.namelist():
            if not name.lower().endswith('.osu'):
                continue
            content = read_entry(z, name, 12).decode('utf-8-sig', 'replace').replace('\r','')
            fields = dict(re.findall(r'^(\w+):[ \t]*(.*)$', content, re.M))
            parent = Path(name.replace('\\','/')).parent
            def entry(s):
                return names.get(str(parent / s.strip().replace('\\', '/')).casefold())
            audio = entry(fields.get('AudioFilename',''))
            if not audio:
                continue
            ext = Path(audio).suffix.lower()
            if ext not in FORMATS - {'.osz'}:
                continue
            local = folder / ('source' + ext)
            local.write_bytes(read_entry(z, audio, 180))
            bg = None
            match = re.search(r'^(?:0|Background),\s*0,\s*"([^"]+)"', content, re.M)
            image = entry(match[1]) if match else None
            if image and Path(image).suffix.lower() in {'.png','.jpg','.jpeg'}:
                bg = ('bg'+Path(image).suffix.lower(), read_entry(z, image, 32))
            timing = []
            section = content.partition('[TimingPoints]')[2].split('[')[0]
            for line in section.splitlines():
                parts = line.split(',')
                if len(parts) >= 7 and parts[6].strip() == '1':
                    t, beat, meter = float(parts[0]), float(parts[1]), int(parts[2])
                    if -60000 <= t <= MAX_SECONDS*1000 and 100 <= beat <= 3000 and 1 <= meter <= 16:
                        timing.append((t, beat, meter))
            return Song(local, fields.get("Artist",""), fields.get("Title",""), sorted(timing), bg,
                        fields.get("ArtistUnicode",""), fields.get("TitleUnicode",""))
    raise ValueError("No referenced audio file found in the .osz archive.")


def resolve(args, folder):
    query = args.song.strip()
    url = query if re.match('https?://', query) else None
    path = None if url else Path(query).expanduser()
    artist = title = ''
    video_id = None
    if path and not path.is_file():
        if query.startswith(('/', './', '../', '~/')) or path.suffix.lower() in FORMATS:
            raise ValueError(f'File not found: {path}')
        roots = args.search or [Path.cwd(), Path.home()/'Downloads', Path.home()/'Music', Path.home()/'Musik']
        path = find_song(query, roots)
        if not path and not args.online:
            raise ValueError('No local match. Use --online to search by title or provide a path or URL.')
    if path:
        path = path.resolve()
        print(f'Source           {path}')
    else:
        path, artist, title, video_id = fetch(query, folder, url)
    if path.suffix.lower() == '.osz':
        song = archive(path, folder)
    else:
        if not title:
            left, sep, title = re.sub(r'^\d+[. ]+','',path.stem).partition(' - ')
            artist, title = (left, title) if sep else ('', left)
        song = Song(path, artist, title, [], video_id=video_id)
    codec, tags = metadata(song.audio)
    if path.suffix.lower() != '.osz':
        song.artist = tags.get('artist') or song.artist
        song.title = tags.get('title') or song.title
    song.artist = clean(args.artist or song.artist or 'Unknown Artist')
    song.title = clean(args.title or song.title or path.stem)
    song.unicode_artist = clean(args.artist or song.unicode_artist or song.artist)
    song.unicode_title = clean(args.title or song.unicode_title or song.title)
    if (song.audio.suffix.lower(), codec) not in {('.mp3','mp3'), ('.ogg','vorbis')}:
        dest = folder/'audio.ogg'
        run(['ffmpeg','-nostdin','-v','error','-protocol_whitelist','file,pipe','-i',str(song.audio),
             '-map','0:a:0','-vn','-map_metadata','-1','-ac','2','-ar','44100','-c:a','libvorbis','-q:a','6',str(dest)])
        song.audio = dest
    return song
