"""Offline checks for mapper credits and per-map background consent."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import background
import map as generator
from source import Song, find_song


class SettingsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / 'config.json'
        self.config.write_text('{"author": "New Mapper"}', encoding='utf-8')
        audio = self.root / 'Artist - Title.ogg'
        audio.write_bytes(b'audio fixture')
        self.song = Song(audio, 'Artist', 'Title', [(0, 500, 4)])

    def test_mapper_settings(self):
        self.assertEqual(generator.mapper_name(self.config), 'New Mapper')
        self.assertEqual(generator.mapper_name(self.config, 'Once'), 'Once')
        for bad in [None, '', '  ', 12, 'User\nVersion:Other']:
            self.config.write_text(json.dumps({'author': bad}), encoding='utf-8')
            with self.assertRaises(ValueError):
                generator.mapper_name(self.config)

    def test_no_consent_no_network(self):
        self.song.background = ('bg.jpg', b'original')
        with (patch('background.find_video') as search, patch('background.urlopen') as request,
              patch('sys.stdin.isatty', return_value=True),
              patch('builtins.input', side_effect=['', 'no', 'maybe', EOFError()]),
              redirect_stdout(io.StringIO())):
            for _ in range(4):
                background.choose_background(self.song)
            background.choose_background(self.song, False)
            with patch('sys.stdin.isatty', return_value=False):
                background.choose_background(self.song)
            search.assert_not_called()
            request.assert_not_called()
            self.assertEqual(self.song.background, ('bg.jpg', b'original'))

    def test_confirm_once(self):
        with (patch('background.find_video', return_value=('abcdefghijk', 'Title', 'Artist')) as search,
              patch('background.thumbnail', return_value=('background.jpg', b'new')) as get,
              patch('sys.stdin.isatty', return_value=True),
              patch('builtins.input', side_effect=[' YES ', 'no']),
              redirect_stdout(io.StringIO())):
            background.choose_background(self.song)
            self.assertEqual(self.song.background, ('background.jpg', b'new'))
            background.choose_background(self.song)
            search.assert_called_once_with('Artist - Title')
            get.assert_called_once_with('abcdefghijk')

    def test_failed_image_keeps_original(self):
        self.song.video_id = 'abcdefghijk'
        self.song.background = ('bg.jpg', b'original')
        with (patch('background.find_video') as search,
              patch('background.urlopen', return_value=io.BytesIO(b'invalid image')),
              redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO())):
            background.choose_background(self.song, True)
            search.assert_not_called()
            self.assertEqual(self.song.background, ('bg.jpg', b'original'))

    def test_archive_uses_one_credit_and_one_background(self):
        args = ['map.py', 'Title', '--out', str(self.root), '--config', str(self.config),
                '--confirm-background-search', '--levels', 'Hard', 'Insane']
        self.song.video_id = 'abcdefghijk'
        with (patch.object(sys, 'argv', args), patch('map.resolve', return_value=self.song),
              patch('map.analyze') as analyze, patch('map.grid', return_value=[]),
              patch('map.draw', return_value=(['100,100,500,1,0'], [])),
              patch('background.thumbnail', return_value=('background.jpg', b'image')) as get,
              redirect_stdout(io.StringIO())):
            analyze.return_value.duration = 10000
            generator.main()
            get.assert_called_once()
        with ZipFile(self.root / 'Artist - Title (New Mapper).osz') as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read('background.jpg'), b'image')
            maps = [p for p in z.namelist() if p.endswith('.osu')]
            self.assertEqual(len(maps), 2)
            for path in maps:
                self.assertIn('(New Mapper)', path)
                self.assertIn(b'Creator:New Mapper\r\n', z.read(path))
                self.assertIn(b'0,0,"background.jpg",0,0', z.read(path))
        self.assertEqual(find_song('Title', [self.root]), self.song.audio)


if __name__ == '__main__':
    unittest.main()
