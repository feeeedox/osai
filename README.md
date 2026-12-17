# osai

I built osai because I love playing osu! and kept running into the same problem. I'd hear a song, imagine how much fun it would be to play, then search for it and find no beatmap. I wanted to be able to pick a song I love and play it that evening.

osai turns a song into an osu!standard `.osz` file. I can give it a song name, an audio file, a link, or an existing beatmap archive. It analyzes the rhythm and builds new patterns for each difficulty.

## Make your first map

Use Python 3.10 or later with `ffmpeg` and `ffprobe` on your PATH. From the project folder, install the Python packages in your preferred virtual environment.

```sh
python3 -m pip install numpy scipy
python3 scripts/map.py "Artist - Song.mp3" --levels Hard Insane
```

Drag the resulting `.osz` into osu! to import it. The generator saves it in your current folder and adds a number if the filename is already taken.

For online song lookup, install yt-dlp. Background lookup also uses Pillow to validate the image.

```sh
python3 -m pip install yt-dlp Pillow
python3 scripts/map.py "Artist - Song" --online --out "$HOME/Downloads"
```

Name lookup checks the current folder, Downloads, Music and Musik first. Use `--search DIR` to pick a different search folder. With `--online`, the generator searches YouTube for audio when it finds no local match. You can also pass a direct media URL. Check the selected recording before sharing a map.

## Change “Mapped by”

Edit [config.json](config.json) next to this README. Set `author` to the name you want osu! to display.

```json
{
  "author": "Your osu! name"
}
```

The default is `osai`. The generator writes the name to the `Creator` field of every new difficulty and uses a filename-safe version in the archive and map filenames. Existing maps stay unchanged.

Use `--author` for one run or `--config` to select another settings file. A command-line name takes priority.

```sh
python3 scripts/map.py "Song.ogg" --author "MyMapperName"
python3 scripts/map.py "Song.ogg" --config "my-settings.json"
```

## Choose a background

The terminal asks for permission before looking up an image. Type `yes` to use the matching YouTube video thumbnail as the background for every difficulty in this set. The generator reuses the selected video's ID when available. Otherwise, it searches YouTube using the artist and song title.

Press **Enter** or type `no` to skip the lookup. If the source is an existing `.osz`, its embedded background stays in place unless a new image passes validation. A failed search still produces a playable archive.

- `--online` enables audio search only.
- `--skip-background-search` skips the question and all background requests.
- In non-interactive sessions, the default is to skip. Use `--confirm-background-search` only with explicit approval for that mapset. The choice is never saved.

## Use it with Codex

Copy the project folder to `~/.codex/skills/osai` and start a new chat. The installed skill reads its own `~/.codex/skills/osai/config.json`. If you keep a separate development copy, edit the config in the copy you run.

> $osai Make an osu!standard map for Artist, Song with Hard and Insane difficulties. Credit MyMapperName.

Codex asks about the background separately. One answer covers all difficulties in the set.

## Timing and difficulty

The default set includes Easy, Normal, Hard and Insane. Add Expert and Extreme for a six-level set. Actual star ratings depend on the song and the resulting objects.

```sh
python3 scripts/map.py "Song.ogg" --levels Easy Normal Hard Insane Expert Extreme --style jumps
```

| Option | Effect |
| --- | --- |
| `--levels Normal Hard` | Generate only the listed difficulties. |
| `--seed 2` | Change the movement patterns. |
| `--style balanced` | Use the default spacing and phrasing. |
| `--style jumps` | Widen jumps on Hard and above while keeping fast bursts compact. |
| `--profile my-style.json` | Use a locally trained movement profile for this run. |
| `--artist "Artist" --title "Song"` | Correct the song metadata. |
| `--bpm 155 --offset 120` | Set a constant 155 BPM with a downbeat at 120 ms. |
| `--retime` | Analyze the audio again instead of using the source archive's timing. |

For a new audio file, osai estimates a steady 4/4 pulse. For an existing archive, it can reuse multiple timing sections. Check the result in the osu! editor, especially for live recordings and tempo changes. Use `python3 scripts/map.py --help` for the full list of options.

## Learn from reference beatmaps

The bundled [movement profile](scripts/style.json) comes from 21 charts across 10 recordings in Mizu's Jump Training sets 1 and 2. They emphasize jumps and include dedicated slider drills. I keep Easy and Normal more restrained and limit consecutive sliders so a practice drill doesn't take over a whole song.

The trainer measures distances and turns in evenly spaced runs, how often a turn continues in the same direction, combo lengths and slider use. It gives each recording equal weight and splits that weight between its variants. The profile stores aggregate statistics. It contains no music, images, individual object sequences or absolute positions.

The generator uses the song's accents to select notes. Repeated rhythms can bring back a familiar shape. During fast sequences it checks upcoming steps to avoid awkward turns near an edge.

To try a different style, use your own local osu!standard maps. This example trains a separate profile and uses it for one song.

```sh
python3 scripts/learn.py "Practice.osz" "Another map.osu" --out my-style.json
python3 scripts/map.py "Song.ogg" --profile my-style.json --seed 2
```

Each run fits a new profile from the supplied inputs. Include previous references if you want to keep their influence. The trainer needs at least 30 turns between evenly timed steps of 135–260 ms. It skips duplicate object layouts, other game modes and charts tagged as generated. Omit `--out` to print the statistics without writing a file.

Compare the same song and seed with and without the new profile. Try a song outside the training set too. Once you like the result, replace `scripts/style.json` in the copy you run. This updates local pattern generation without training the language model.
