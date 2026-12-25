# RedNote → Re-narrated → YouTube Automation (GitHub Actions, free)

## Intent
Fully automatic, free pipeline: take RedNote (Xiaohongshu) video links from a queue,
download each video, rewrite its script in different words that still match the visuals,
generate a new voiceover, colour-grade the picture, replace the audio, and upload to
YouTube publicly with no human review.

## Goals
- One queue file in the repo drives everything; processed links are never re-done.
- Original audio removed; new TTS narration (rewritten script) is the only audio.
- Colour grade via ffmpeg presets (no paid editor).
- Auto title/description/tags; fully automatic public upload via YouTube Data API.
- Runs entirely on GitHub Actions free tier (public repo) + Gemini free tier + edge-tts.

## Non-goals
- Storing videos in git or long-term cloud storage.
- Guaranteeing YouTube monetisation (see Risks).
- Bypassing RedNote login walls/captchas at scale.

## Constraints
- GitHub Actions: ephemeral runner (~14 GB disk), public-repo minutes, job timeout.
- GitHub file limit 100 MB — videos must never be committed; process and discard.
- YouTube Data API free quota 10,000 units/day; one upload ≈ 1,600 units → ~6/day.
- Gemini free tier rate limits apply to rewrite/metadata/vision calls.
- RedNote has no official API; download depends on share-link parsing / yt-dlp / gallery-dl
  and may need a logged-in cookie. It can break without notice.
- Unverified Google OAuth app: test-user limits initially; public upload may need
  YouTube API audit for unrestricted use.

## Risks (stated plainly)
- Rewritten narration over identical visuals is likely "reused content" under YouTube's
  monetisation policy. Views are possible; Partner Program approval is unlikely.
- Rights: source videos and any music in them belong to their creators. User is
  responsible for rights/licences.
- edge-tts is an unofficial free endpoint; voices/availability can change.

## Approach chosen
Option 2 — Cloud / GitHub Actions (user picked over local PC and no-code).
Rewrite engine: free cloud LLM (Gemini), per user choice.

Rejected:
- Local PC Python: free and more reliable for download, but only runs when PC is on.
- No-code n8n/Make: video steps need custom code anyway; paid tiers creep in.

## Pipeline (per video)
1. **Queue/state**: `queue.txt` (one RedNote link per line) + `state/processed.json`.
   Workflow picks the first unprocessed link; on success appends it to processed
   and commits state back (GITHUB_TOKEN, contents: write). Concurrency group = 1 run.
2. **Download**: try yt-dlp, then gallery-dl / direct share-page media extraction.
   Optional `REDNOTE_COOKIE` secret. Failure = log, mark failed with reason, next link.
3. **Understand**: faster-whisper (small/base, CPU) transcript with timestamps;
   ffmpeg extracts frames (e.g. 1 per ~5s or per scene) for visual reference.
4. **Rewrite**: Gemini Flash (free tier) prompt = timestamped transcript + frame
   descriptions → new script, same facts/order, different wording, per-segment
   timestamps so narration fits each visual beat. Fallback: transcript-only if
   vision call fails.
5. **Voice**: edge-tts per segment (chosen English voice), concatenated; silence pad
   trimmed; loudnorm to -16 LUFS.
6. **Grade + mux**: ffmpeg preset chain (eq/curves/colorbalance/saturation/sharpen,
   output ≤720p for quota/time initially, preset name in queue line optional).
   Original audio dropped; `-shortest`; output MP4 (H.264/AAC).
7. **Metadata**: Gemini generates title (≤100 chars), description, tags from script.
8. **Upload**: googleapiclient with refresh-token secret; public, not made-for-kids,
   category from metadata; upload is resumable within the job.
9. **Cleanup**: save script/metadata JSON as a workflow artifact + log; delete media;
   commit state. Never commit video.
10. **Archive (optional, user-requested)**: copy the finished video to the user's
    TeraBox account as storage/backup. TeraBox has no reliable free automation API,
    so this step is best-effort only: failure must never fail the YouTube upload.
    Fallback documented in README: download the workflow artifact and upload to
    TeraBox manually. YouTube upload remains the primary, required path.

## State / retry semantics (builder's call)
- De-duplicate by canonical RedNote note ID, not raw link text (short `xhslink`
  and long URL to the same note = one video).
- Store the YouTube `videoId` in state immediately after upload, before the
  state commit, so a crash cannot cause a duplicate upload.
- Failed links: retry up to 3 runs, then mark failed permanently unless the
  user edits `processed.json` to re-queue manually.

## Narration sync (builder's call)
- Per-segment mismatch handled by silence padding, then `atempo` speed adjust
  within ±15%; beyond that, trim trailing silence / slightly extend the segment.
  No video stretching by default.

## Triggers
- `schedule` cron (default every 6 hours) and `workflow_dispatch` (manual run button).
- Optional input: max videos per run (default 1, respecting quota).

## Secrets (GitHub repo secrets, user adds once)
- `GEMINI_API_KEY`
- `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`
- `REDNOTE_COOKIE` (optional)

## Repo layout (to be built after approval)
- `.github/workflows/pipeline.yml`
- `src/download.py`, `src/transcribe.py`, `src/rewrite.py`, `src/voice.py`,
  `src/grade.py`, `src/upload.py`, `src/main.py`
- `queue.txt`, `state/processed.json`, `presets/grade.txt`
- `requirements.txt`, `README.md` (setup: Google Cloud project, Gemini key, secrets)

## Decisions from user (2026-12-25)
- **Languages**: Chinese source → English narration always. Whisper transcribes
  Chinese; Gemini rewrites into English; edge-tts English voice; English
  title/description/tags.
- **Video type**: short vertical clips (9:16), mostly talking-to-camera,
  expected ≤ ~3 min. Primary content is speech; on-screen text is secondary
  (frames still sent to Gemini for visual context, OCR not a primary path).
- **Accounts**: nothing exists yet (no GitHub repo, Gemini key, or Google/
  YouTube OAuth). The plan must include creating all of it, with a simple
  step-by-step setup guide in the README.
- **TeraBox**: requested for storage — optional best-effort archive copy after
  YouTube upload (see step 10); never blocks the upload.
- **RedNote link format / cookie**: user will confirm example links and cookie
  availability separately ("will think and send a way"). Download step must
  support short `xhslink`, full note URLs, and share-text pasted links, with
  optional cookie secret; exact parser approach to be confirmed against a
  real example before that module is built.

## Builder calls left open
- Exact whisper model size vs runner time (start small/base).
- Default TTS voice and grade preset (sensible defaults, user-tweakable in presets/).
- Cron cadence and videos-per-run (defaults above; user can change).
