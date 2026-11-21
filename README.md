# ClipForge

Turn a streamer's recorded live video (VOD) into vertical 9:16 clips: webcam on top, gameplay below. You thumbs-up or thumbs-down each clip, and the clip picker learns your taste.

**Status:** step 2 of 4, the clipping pipeline with a command line. The web app with the drag-to-edit layout editor comes next.

## How it works

1. **Measure audio energy.** Finds where the stream gets loud relative to its own baseline (shouts, hype, big reactions).
2. **Transcribe** (optional). Any OpenAI-compatible Whisper endpoint (OpenAI or Groq) gives timestamped speech.
3. **Find candidates.** Every window of your chosen length gets a feature vector: loudness, bursts, build-up, speech rate, hype words and so on.
4. **Claude judges the shortlist** (optional). It scores each moment, writes a title, and sees your past liked and disliked clips as examples.
5. **The learned ranker picks the final clips.** It's a Bayesian logistic regression over the features, refit from every rating, with Thompson sampling so it sometimes tries less-certain picks. This is a contextual bandit, the simplest form of reinforcement learning.
6. **Detect the webcam and render.** OpenCV finds the face, places the webcam crop, and ffmpeg stacks the webcam over the content at 1080x1920.

Without any API keys it still works, using audio energy alone.

## Run it on your computer

You need Python 3.10+ and ffmpeg.

- **macOS:** `brew install python ffmpeg`
- **Windows:** install Python from python.org, then `winget install ffmpeg`
- **Linux:** `sudo apt install python3-venv ffmpeg`

```bash
git clone https://github.com/slefcourt27/clipforge.git
cd clipforge
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env    # then paste your API keys into .env (optional)
```

Make clips:

```bash
python -m clipforge clip path/to/stream.mp4 --clips 5 --length 45
```

Clips land in `data/jobs/<job id>/`. Rate them, and the next run uses what it learned:

```bash
python -m clipforge rate <clip id> up
python -m clipforge rate <clip id> down
python -m clipforge weights     # see what the ranker has learned
```

## API keys (optional)

| Key | What it adds | Rough cost |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` | Claude judges moments, writes titles and learns from your examples | A few cents per VOD |
| `WHISPER_API_KEY` | Speech transcription, needed for Claude to judge content | About $0.36/hour of video on OpenAI, less on Groq |

## Tests

```bash
pytest -q
```

The tests build a synthetic 2-minute video with two loud bursts and check that the clips land on them, render at 1080x1920, re-render with an edited layout, and that the ranker learns a preference.
