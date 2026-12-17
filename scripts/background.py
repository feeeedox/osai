"""Optional, per-map YouTube thumbnail lookup."""
import re
import sys
from http.client import HTTPException
from io import BytesIO
from subprocess import TimeoutExpired
from urllib.request import urlopen

from source import find_video


def confirm_search(song):
    if not sys.stdin.isatty():
        return False
    action = 'replace the embedded image' if song.background else 'add it to the map'
    try:
        answer = input(f'Look up a YouTube thumbnail for this song and {action}? '
                       'This may send the song title and artist to YouTube. [y/N] ')
    except EOFError:
        return False
    return answer.strip().casefold() in ('y', 'yes')


def thumbnail(video_id):
    from PIL import Image

    if not re.fullmatch(r'[A-Za-z0-9_-]{11}', video_id):
        raise ValueError('Invalid YouTube video ID.')
    limit = 8 * 1024 * 1024
    for size in ('maxresdefault', 'sddefault', 'hqdefault'):
        url = f'https://i.ytimg.com/vi/{video_id}/{size}.jpg'
        try:
            with urlopen(url, timeout=8) as response:
                data = response.read(limit + 1)
            if len(data) > limit:
                continue
            with Image.open(BytesIO(data), formats=['JPEG']) as image:
                if image.width < 480 or image.height < 270 or image.width * image.height > 8_500_000:
                    continue
                image.load()
            return 'background.jpg', data
        except (OSError, HTTPException, Image.DecompressionBombError, ValueError):
            continue
    raise ValueError('No usable YouTube thumbnail was available.')


def choose_background(song, approval=None):
    if approval is None:
        approval = confirm_search(song)
    if approval is True:
        try:
            video_id = song.video_id
            if not video_id:
                query = song.title if song.artist == 'Unknown Artist' else f'{song.artist} - {song.title}'
                video_id, title, channel = find_video(query)
                print(f'Image match      {title} ({channel})')
            song.background = thumbnail(video_id)
            print(f'Background       https://www.youtube.com/watch?v={video_id}')
            return
        except (OSError, ValueError, TimeoutExpired, ImportError) as err:
            print(f'Warning          Background lookup failed. {err}', file=sys.stderr)
    print('Background       ' + ('from the source archive' if song.background else 'none'))
