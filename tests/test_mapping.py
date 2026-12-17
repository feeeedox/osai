"""Reference training and gameplay invariants, using synthetic data only."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from itertools import groupby
from math import hypot
from pathlib import Path
from statistics import median
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from learn import train
from motion import read_profile
from patterns import draw, LEVELS
from rhythm import Tick


def square(size, mode=0):
    points = [(80,80), (80+size,80), (80+size,80+size), (80,80+size)]
    body = [f'{x},{y},{200*i},{5 if i%4==0 else 1},0'
            for i,(x,y) in enumerate(points*15)]
    return (f'osu file format v14\n[General]\nAudioFilename: test.mp3\nMode: {mode}\n'
            '[TimingPoints]\n0,400,4,2,1,50,1,0\n[HitObjects]\n' + '\n'.join(body))


def play(name, bpm=150, style='balanced', seed=33, profile=None):
    beat = 60000/bpm
    ticks = [Tick(round(i*beat/4),beat,i%16,i//16,
                  1.25 if i%2==0 else .22,1,.75,i%128<64) for i in range(320)]
    with redirect_stdout(io.StringIO()):
        rows,_ = draw(ticks,name,beat*80,seed,[(0,beat,4)],style,profile)
    return [line.split(',') for line in rows]


class MovementTests(unittest.TestCase):
    def test_learn_only_statistics(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)/'references.osz'
            with ZipFile(src,'w') as archive:
                archive.writestr('a.osu',square(140))
                archive.writestr('b.osu',square(180))
                archive.writestr('duplicate.osu',square(140))
                archive.writestr('other.osu',square(100,3))
                archive.writestr('test.mp3',b'no audio required')
            model = train([src])
            self.assertEqual(model['recordings'],1)
            self.assertEqual(model['charts'],2)
            self.assertEqual(model['turn'],[90]*5)
            self.assertEqual(model['objects'],120)
            self.assertNotIn('test.mp3',json.dumps(model))
            self.assertEqual(model['continue'],1)
            self.assertNotEqual(play('Insane'),play('Insane',profile=model))

    def test_seed_and_style(self):
        rows = play('Insane')
        self.assertEqual(rows,play('Insane'))
        self.assertNotEqual(rows,play('Insane',seed=34))
        jumps = play('Insane',style='jumps')
        self.assertEqual([o[2] for o in rows], [o[2] for o in jumps])
        def spacing(objects):
            return median(hypot(int(x[0])-int(y[0]),int(x[1])-int(y[1]))
                          for x,y in zip(objects,objects[1:]) if int(x[3])&1)
        self.assertGreater(spacing(jumps),spacing(rows))

    def test_isolated_triples(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)/'triples.osu'
            rows = [f'{x},{y},{i*1000+j*200},1,0'
                    for i in range(30)
                    for j,(x,y) in enumerate([(80,80),(180,80),(180,180)])]
            src.write_text('[HitObjects]\n' + '\n'.join(rows))
            model = train([src])
            self.assertEqual(model['turns'],30)
            self.assertEqual(model['turn_change'],[0]*5)

    def test_layout_and_slider_releases(self):
        for name,level in LEVELS.items():
            for bpm in (90,144,190,220):
                with self.subTest(name=name,bpm=bpm):
                    rows = play(name,bpm)
                    end = 0
                    for obj in rows:
                        x,y,t,kind = map(int,obj[:4])
                        self.assertGreater(t,end)
                        self.assertTrue(44<=x<=468 and 44<=y<=340)
                        end = t
                        if kind&2:
                            end += float(obj[7])*60000/bpm/(level.speed*100)
                            for pair in obj[5].split('|')[1:]:
                                x,y = map(int,pair.split(':'))
                                self.assertTrue(44<=x<=468 and 44<=y<=340)
                        if kind&8:
                            end = int(obj[5])
                    for slider,group in groupby(rows,lambda obj:int(obj[3])&2):
                        if slider:
                            self.assertLessEqual(len(list(group)),2 if name in ('Easy','Normal') else 3)

    def test_invalid_profile(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d)/'broken.json'
            bad.write_text('{"distance": [5]}')
            with self.assertRaises(ValueError):
                read_profile(bad)


if __name__ == '__main__':
    unittest.main()
