---
name: osai
description: "Build importable osu!standard beatmaps from a song name, URL, audio file, or existing .osz archive. Use for difficulty sets, mapper credits, optional backgrounds, and learning movement profiles from reference maps."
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
- Default levels are Easy, Normal, Hard and Insane. For six difficulties use `--levels Easy Normal Hard Insane Expert Extreme`. Use `--seed 2` for new patterns and `--artist` or `--title` for metadata corrections.
- Use the bundled movement profile by default. Choose `--style jumps` for explicit jump practice, wider jumps or a style close to the training sets. The default `balanced` style uses more compact spacing. Both keep quick runs compact.
- Archive input supplies audio and timing. Hit objects are regenerated. Raw audio uses a constant 4/4 estimate. Flag weak pulse detection or tempo changes. Use `--bpm 125 --offset 342` for a fixed tempo and downbeat in milliseconds or `--retime` to ignore archive timing.
- Use the requested output directory or the working directory. Return the actual path printed next to `Saved` as a clickable link. Include BPM, difficulties and mapper. Report star ratings only when measured.

## Learn from user-provided reference maps

When asked to learn or retrain, run `scripts/learn.py` on the supplied local .osz or .osu files. Include all references to retain, since fitting rebuilds the profile. No online lookup or image approval is needed for local analysis.

1. Write a candidate with `python3 "$HOME/.codex/skills/osai/scripts/learn.py" "Reference.osz" --out candidate.json`. Training reads every standard chart in the archives, including multi-song sets. Report the recording and chart counts and any style bias.
2. Compare candidate maps with the existing profile on the same song, timing, difficulties and seed. Pass `--profile candidate.json` for the candidate. Check object gaps, slider runs, spacing, changes of direction, and difficulty progression. Include a song outside the training set if available.
3. If asked to update the skill, install the tested candidate as `scripts/style.json`. Otherwise keep the candidate separate. Preserve mapper settings and keep source archives out of distributed packages. Explain that this fits local statistics and that playtesting remains useful.
