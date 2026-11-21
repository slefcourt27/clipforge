# ClipForge

Turn a streamer's recorded live video (VOD) into vertical 9:16 clips: webcam on top, gameplay below. You thumbs-up or thumbs-down each clip, and the clip picker learns your taste.

**Status:** working prototype. Web app with upload, thumbs up/down, and a drag-to-edit layout editor. Deployment and ads come next.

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

Start the website:

```bash
uvicorn clipforge.web:app --reload
```

Open http://localhost:8000, upload a stream recording, pick how many clips and how long, and click **Make clips**. Then:

- Press thumbs up or down under each clip. The "What it has learned" panel updates right away.
- Press **Edit layout** to drag the webcam (blue) and content (orange) boxes, change the webcam height, and re-render.

Or use the command line. Make clips:

```bash
python -m clipforge clip path/to/stream.mp4 --clips 5 --length 45
```

Clips land in `data/jobs/<job id>/`. Rate them, and the next run uses what it learned:

```bash
python -m clipforge rate <clip id> up
python -m clipforge rate <clip id> down
python -m clipforge weights     # see what the ranker has learned
```

## Deploy

The repo includes a `Dockerfile` and a `render.yaml`. On [Render](https://render.com): **New > Blueprint**, pick this repo, paste your API keys, and deploy. That's a Starter instance (about $7/month) plus a 10 GB disk for videos (about $2.50/month).

Before sharing it publicly, add sign-in and an upload size limit: right now anyone with the URL could upload video and spend your API credits.

## Ads

Set `ADSENSE_CLIENT=ca-pub-...` in `.env` once Google approves the site, and the two sidebar slots turn into AdSense units. Until then they show "Ad space".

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
