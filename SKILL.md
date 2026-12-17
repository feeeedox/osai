---
name: osai
description: "Build importable osu!standard beatmaps from a song name, URL, audio file, or existing .osz archive. Use for new maps, difficulty sets, mapper credits, and optional song backgrounds."
---

# Build an osu!standard map with osai

Run `scripts/map.py` from this skill with Python 3.10+, NumPy, SciPy, ffmpeg and ffprobe. Online lookup uses yt-dlp. Downloaded images require Pillow. Quote song names and file paths as single arguments.

## Background consent

Ask the user once per mapset whether to look up a matching YouTube thumbnail for the background. Explain that this may send the song title and artist to YouTube and replace an embedded background. Offer Yes and No, with No as the default. Honor an explicit choice already made for this mapset. Skip the question for offline-only requests and explicit refusals.

- Pass `--confirm-background-search` **only after the user explicitly approves this background search**. Never infer approval from a song URL, online audio lookup, previous mapset, or existing configuration.
- On refusal or no response, use `--skip-background-search`. The generator keeps any image from a source archive. Do not fetch an image separately without permission.
- If the lookup fails, finish the export and tell the user which background, if any, was included.

## Generate and check

```sh
python3 "$HOME/.codex/skills/osai/scripts/map.py" "Artist - Song" --online --skip-background-search --out "$HOME/Downloads"
```

- Prefer the supplied path or URL. Name lookup checks the working directory, Downloads, Music and Musik. Use `--search DIR` to replace the search roots. Add `--online` for permitted audio searches. Verify the matched artist, title and recording before delivery. Ask for the version or source if ambiguous.
- Read the mapper name from the skill's `config.json`. Use `--author "Name"` for a one-time credit or `--config PATH` for a separate JSON file. Edit defaults only on request.
- Default levels are Easy, Normal, Hard and Insane. Use `--levels Hard Insane` for a subset, `--seed 2` for new patterns and `--artist` or `--title` for metadata corrections.
- Archive input supplies audio and timing. Hit objects are regenerated. Raw audio uses a constant 4/4 estimate. Flag weak pulse detection or tempo changes. Use `--bpm 125 --offset 342` for a fixed tempo and downbeat in milliseconds or `--retime` to ignore archive timing.
- Use the requested output directory or the working directory. Return the actual path printed next to `Saved` as a clickable link. Include BPM, difficulties and mapper. Report star ratings only when measured.
