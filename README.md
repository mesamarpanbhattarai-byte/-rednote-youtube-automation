# RedNote → Re-narrated → YouTube (free automation)

Paste RedNote (Xiaohongshu) links into `queue.txt`. On a schedule, GitHub Actions:
downloads the clip, transcribes the Chinese speech, rewrites the script in English
matching the visuals (Gemini), generates an English voiceover (free TTS), colour-grades
with ffmpeg, replaces the audio, and uploads publicly to YouTube. TeraBox archive is
best-effort/manual (see below).

> Monetisation honesty: reworded narration over the same visuals is likely treated by
> YouTube as reused content. This pipeline can get views; Partner Program approval is
> not guaranteed. You are responsible for rights to source videos and audio.

## Setup (once, ~20 minutes, all free)

### 1. GitHub repo
1. Create a **public** repo on github.com (public = free Actions minutes).
2. Push this folder's contents to it.
3. Edit `queue.txt`: one RedNote link per line (short `xhslink`, full URL, or pasted
   share text all work).

### 2. Gemini API key (free tier)
1. Go to https://aistudio.google.com/apikey and create an API key.
2. Save it for step 5.

### 3. Google / YouTube OAuth (free)
1. https://console.cloud.google.com → create a project.
2. APIs & Services → Library → enable **YouTube Data API v3**.
3. APIs & Services → OAuth consent screen → External → fill the app name/support
   email → **Publish app** (publishing avoids the 7-day test-token expiry; Google may
   ask for an audit before unrestricted public uploads — uploads still work for your
   own channel while pending in most cases).
4. Credentials → Create → OAuth client ID (Web application) → add redirect URI
   `http://localhost:8080/` → save Client ID + Secret.
5. Get a refresh token once, locally:
   ```bash
   pip install google-auth google-auth-oauthlib
   python - <<'PY'
   from google_auth_oauthlib.flow import InstalledAppFlow
   flow = InstalledAppFlow.from_client_secrets_file("client_secret.json",
       ["https://www.googleapis.com/auth/youtube.upload"])
   creds = flow.run_local_server(port=8080)
   print("REFRESH_TOKEN:", creds.refresh_token)
   PY
   ```
   (Download the client-secret JSON from step 3 first. Keep both files secret — never commit them.)

### 4. (Optional) RedNote cookie
Downloading works first via the free `rednote-api` service
(https://github.com/hostinger-bot/rednote-api, MIT). If a link fails, add a logged-in
Xiaohongshu cookie string as the `REDNOTE_COOKIE` secret and it will also try yt-dlp /
gallery-dl. You can also self-host rednote-api and set repo variable
`REDNOTE_API_BASE` to your instance URL.

### 5. Add GitHub secrets
Repo → Settings → Secrets and variables → Actions → New repository secret:
`GEMINI_API_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`
(and optionally `REDNOTE_COOKIE`).

### 6. First run
Actions tab → "RedNote to YouTube pipeline" → Run workflow. Watch the log; the
processed video appears on your channel, and `state/processed.json` is committed back
so it is never uploaded twice. Failed links retry up to 3 runs, then are skipped
(edit `state/processed.json` to re-queue manually).

## TeraBox storage
TeraBox has no reliable free automation API, so the finished MP4 is **not** auto-copied.
To archive: open the workflow run → Artifacts (or re-render locally), download the MP4,
upload to TeraBox manually. The YouTube upload never depends on TeraBox.

## Local dry-run (no upload)
```bash
pip install -r requirements.txt
# needs ffmpeg installed; set the env vars from steps 2-3 first
python -m src.main --dry-run
```
Output MP4s land in `work/<note-id>/`.

## Limits to know
- YouTube free API quota ≈ 6 uploads/day. Default: 1 video per run, every 6 hours.
- Gemini free tier rate-limits rewrites; failures fall back to transcript-only, and
  genuinely failed videos are marked failed (not uploaded silent).
- Videos are processed on the runner and never stored in git.

## Voice: Fish Audio (optional) + pitch/speed
- If `FISH_API_KEY` **and** `FISH_VOICE_ID` are set, narration uses the Fish Audio
  API (`POST /v1/tts`, voice via `reference_id`, model via the `model` header,
  e.g. `s2.1-pro-free`); long lines are split into ≤450-char parts and merged.
  Otherwise the free edge-tts voice (`TTS_VOICE`) is used. Any Fish failure falls
  back to edge-tts automatically.
- Pitch: `TTS_PITCH_FACTOR` (default `1.0` plain) shifts pitch via ffmpeg
  `rubberband`; speed: `TTS_SPEED_FACTOR` (default `1.0`) base pace multiplier
  applied before per-segment sync fitting. The viral Roblox recipe is pitch
  `1.36` + speed `1.3` — set the GitHub variables to use it.

## Critic panel (before upload)
Before recording the voice, free AI critics review the rewritten script against the
original transcript; the metadata (title/description/tags) is reviewed too. Any critic
key that is present joins the panel: Gemini (`GEMINI_API_KEY`, already required),
Groq (`GROQ_API_KEY`, `GROQ_MODEL`), OpenRouter (`OPENROUTER_API_KEY`,
`OPENROUTER_MODEL`, use a `:free` model), or a generic OpenAI-compatible endpoint
(`FREE_LLM_API_KEY` + `FREE_LLM_BASE_URL` + `FREE_LLM_MODEL`). Each critic returns
score/good/bad/fix. If the average score is < 80, Gemini revises the script once
(same timestamps/count enforced) / metadata once; the full report is printed in the
Actions log. Critics failing/down never block the upload.

## Configuration
- Grade preset: `presets/grade.txt` (ffmpeg filters, one per line).
- TTS voice / Whisper model: env `TTS_VOICE` (default `en-US-ChristopherNeural`),
  `WHISPER_MODEL` (default `base`).
- Download API endpoint: `REDNOTE_API_BASE` (default the public rednote-api instance).
- Gemini model: `GEMINI_MODEL` (default `gemini-flash-latest`).
