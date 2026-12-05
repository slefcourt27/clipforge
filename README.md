# ClipForge

Paste a Twitch or Kick VOD, get ranked 9:16 clips with trending captions, hooks and voice effects. Spec: `BUILD_SPEC.md` (kept outside the repo).

```
apps/web          Next.js 16 app: UI, API routes, Auth.js (Twitch + Kick), Drizzle schema
workers/          Python jobs (run on Modal, or locally with `npm run worker`)
  ingest/         Twitch Helix + GQL chat, Kick, yt-dlp downloads
  signals/        chat, audio, speech, gameplay features
  fusion/         scoring (2-family rule), windows, Claude ranking
  render/         EDL -> ffmpeg (layouts, ASS captions, voice FX, loudnorm)
  trends/         weekly per-game trend job
  games/          per-game YAML config
packages/shared   presets (caption styles, voice FX) + TS types shared with the browser
infra/            migrations, fonts script
eval/             precision@10 scorer (spec 13)
```

## Run locally

Needs Node 22+, Python 3.11+, Postgres, and ffmpeg built with libass + librubberband (`brew install ffmpeg-full`).

```bash
cp .env.example .env               # fill DATABASE_URL, AUTH_SECRET at minimum
ln -sf ../../.env apps/web/.env.local
npm install
python3 -m venv .venv && .venv/bin/pip install numpy pyyaml pytest httpx "psycopg[binary]" boto3 pyarrow anthropic yt-dlp
npm run db:migrate && npm run seed
npm run dev                        # web on :3000
npm run worker                     # local job runner (instead of Modal)
```

Tests: `npm test` (vitest + pytest). Real-render tests need `FFMPEG=/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg`.

## Deploy

1. Postgres on Neon; run `npm run db:migrate` and `npm run seed` against it.
2. `modal secret create clipforge-env` with every key from `.env`, then `modal deploy workers/modal_app.py`. Put the printed web URL + `/enqueue` in `MODAL_ENQUEUE_URL`. After that, pushes to `main` that touch `workers/` redeploy automatically (`.github/workflows/modal-deploy.yml`; needs repo secrets `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`).
3. Deploy `apps/web` to Vercel (root directory `apps/web`), same env vars.
4. Register OAuth callbacks: `https://<domain>/api/auth/callback/twitch` and `/kick`.
5. Stripe webhook: `https://<domain>/api/stripe/webhook` for `checkout.session.completed` and `customer.subscription.*`.
6. R2 bucket CORS: allow GET and PUT from your domain and expose the `ETag` header (the editor draws the preview video onto a canvas; uploads go to R2 in parts and need each part's ETag).
7. Add your email to `ADMIN_EMAILS` for `/admin/jobs`, `/admin/trends`, `/admin/costs`.
