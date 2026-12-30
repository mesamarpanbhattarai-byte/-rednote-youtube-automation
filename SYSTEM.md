# System Map — RedNote → YouTube Automation

## Pipeline (per video, preview-first in development)
```
RedNote link (queue.txt / keeper)
  -> download (rednote-api -> yt-dlp -> gallery-dl)
  -> transcribe (Whisper) + frames
  -> rewrite (Gemini vision, word-budgeted; chunked fallback via Groq/OpenRouter/NVIDIA/FreeLLM/OrcaRouter)
  -> strict critic panel (script vs real transcript; avg < 85 -> revise once)
  -> research metadata (every AI proposes title/description/tags/hashtags
     from official YouTube principles; synthesize best; critics attack it)
  -> voice (Fish Audio "In This Town" raw | edge-tts fallback; continuous
     paragraph chunks anchored to timestamps; pitch/speed vars in GitHub)
  -> Cleanvoice polish (studio_sound + normalize, no cuts)
  -> zoom-crop grade (presets/grade.txt) + background-music bed (optional)
  -> USER VERIFIES PREVIEW  (nothing uploads before this)
  -> upload (YouTube Data API, synthetic-media disclosure ON)
  -> Keeper + State lock (never repeats)
```

## Repeat protection (3 locks)
1. `links-keeper.json` — every provided link registered; statuses
   provided/previewed/verified/uploaded/private/removed; blocked =
   verified/uploaded/private/removed. Checked before processing/uploading.
2. `state/processed.json` — pipeline done-list, written together with keeper
   on every upload (`record_everywhere`).
3. Duplicate YouTube-ID detection in keeper.
Cloud workflow commits both files back after every run.

## Audience feedback loop
`work/channel_audit_run.py` (needs analytics-scope token, see below) fetches
retention curves + metrics for uploaded videos, finds drop-off timestamps,
maps them to script lines, writes `audience-brief.md`. Rewrite/research
prompts auto-include that brief, so the next video is made from real
viewer behaviour: what people loved (kept) and where they skipped (fixed).
`--watch 24` snapshots hourly for 24h: view velocity + stuck detection.

## Known glitches & mitigations (learned the hard way)
| Glitch | Mitigation |
|---|---|
| Gemini free quota 20 req/day/model (429) | Fallback providers for rewrite/metadata; critics degrade gracefully |
| ElevenLabs free API 402 (library voices) | Removed; Fish Audio is the voice provider |
| Fish limits: ~450 char/request-ish, model must be `model` HEADER | 450-char chunking + merge in code; default `s3-pro-free` |
| Groq Cloudflare 403 (error 1010) | Browser User-Agent header in `_openai_chat` |
| OrcaRouter free lock (account age) / 402 credits | Provider coded+ready; fails soft until unlocked |
| FreeLLM app is localhost-only Windows app | Local runs only; cloud cannot reach it (not Vercel-deployable) |
| Local upload connection resets (WinError 10054) | Resumable chunk retries; curl fallback path; GitHub-hosted uploads unaffected |
| Cleanvoice credits burn per regeneration | Cache voice stages; reuse files when script unchanged |
| Mono/stereo concat duration inflation | All voice parts mono 48kHz; concat-verify duration |
| Sentence-end cutting from trimming | Fit speeds (<=1.5x) + uses following gap; anchored concat |
| Per-line dead-air gaps | Continuous paragraph chunks (voice.py chunking) |
| Testing-mode OAuth refresh tokens expire ~7 days | Re-run local auth flow (~2 min) when uploads fail with auth errors; or Publish app in consent Audience |
| DNS/network hiccups on this PC | Safe to retry; caches resume per stage |
| ffmpeg rubberband missing | Pitch step skipped with warning; verify with `python -m src.verifier` |

## Budgets (rough, check live balances in verifier)
- YouTube Data API: ~10k units/day, one upload ≈ 1600 units (~6/day)
- Gemini free: 20 generate requests/day per model
- Cleanvoice: credits ≈ minutes of audio (check `python -m src.verifier`)
- Fish Audio: depends on plan/model (`s2.1-pro-free`/`s3-pro-free` free tiers)
- ElevenLabs: removed (free API blocked by 402)

## Multi-channel (5-10 channels)
- Registry: `channels.json` (ids, names, Google project per channel).
- Queue routing: plain lines go to `main`; prefix `ch2: <url>` or `[shorts] <url>`
  routes that link to that channel. Unknown/unconfigured channels are skipped
  with `channel_not_configured` (never crash the run).
- Secrets per channel: `main` uses `GOOGLE_*` (no suffix); channel `chN` uses
  `GOOGLE_CLIENT_ID_CHN` / `GOOGLE_CLIENT_SECRET_CHN` / `GOOGLE_REFRESH_TOKEN_CHN`
  in GitHub Secrets (workflow env pre-wired for CH2-CH5). AI providers
  (Fish/Gemini/Groq/OpenRouter/NVIDIA/Cleanvoice) are shared across channels.
- Keeper is global: a source link uploaded on ANY channel is blocked forever
  on all channels (cross-channel repeat protection). Each keeper entry records
  its `channel` + YouTube link.
- Adding a channel (~10 min of clicks, once per channel): sign in with that
  channel's Google account -> create/select Google Cloud project -> enable
  YouTube Data API v3 + Analytics API -> OAuth consent (External, add the
  channel email as test user) -> Desktop OAuth client -> download JSON ->
  agent runs the local sign-in flow once -> agent adds secrets + registry
  entry. Use a separate Cloud project per channel for separate API quota
  (~10k units/day each ≈ 6 uploads/day each).
- Bottlenecks at scale are quotas/credits (Cleanvoice minutes, Gemini
  20/day/project, Fish chars, YouTube units), not the channel count.

## Content styles & planner
- Styles: `roblox`, `girls`, `funny`, `other`. Tag queue lines with `[style]`
  (optionally combined with channel routing: `[funny] ch2: <url>`).
  Style is stored on the keeper entry and attributed in channel audits.
- `python -m src.planner --out content-plan.md` scores each style from real
  audit data (views log-scale + retention + CTR; untried styles get an
  exploration bonus), picks the best upload window from publish-hour data,
  and writes a dated slot plan (style, topic idea, format, queue line).
  The plan weights the winning style most but keeps testing the others.
- `audience-brief.md` (from retention analysis) is injected into rewrite and
  research prompts, so loved beats are repeated and skip points are fixed
  in the next video automatically.

## First-30-Seconds Viewer Agent
`src/first30.py` simulates 4 viewer types (curious kid, casual scroller,
loyal fan, parent) on the opening 30s: hook score, who leaves at which
second, estimated skip rate, and concrete fixes. `apply_first30_fixes`
rewrites only segments starting before 30s (timings/tail untouched) via
the critic-revision path — original kept if every provider fails.
Wired into `process_one` after script critique, before voice.

## Viral research agent
`work/viral_research_run.py <youtube-urls...>` fetches Data API metrics
for reference videos, extracts why they spread (velocity, duration sweet
spot, title words, engagement, publish hours) into `viral-patterns.md`,
which the research-metadata prompt must apply. Eyes-skill deep dives
(editing DNA, first-seconds pacing) complement the metrics pass.

## Universal render rules (user, Dec 27 2026)
- **4K always:** renders upscale to 2160x3840 (grade.py + ranking.py), CRF 17, yuv420p.
- **Original sound kept:** source audio mixed low under narration (never stripped).
- **Whole-video critic:** `src/video_critic.py` analyzes every render (format, loudness→auto-fixed to −14 LUFS, sync drift vs script, frozen/black cuts, captions) and saves `video-critic.json`.
- **Captions always:** burned from the script ASS (`src/captions.py`) at grade time when the cut has none.
- **Fun scene description:** upload description opens with a 🔥 one-liner from the first scene/hook.

## Standing upload approval (user, Dec 27 2026)
**Create and upload WITHOUT asking** - the user revoked per-video preview
approval. Upload directly after ALL gates pass: mistake counter not
blocking, critics/first-30/SEO applied, yuv420p delivery checks, Gaming
category 15, synthetic disclosure on, keeper lock. Report link after.
(Preview files are still rendered; they're just not gated on approval.)

## Shorts-only rule (STRICT, user, Dec 27 2026)
**Every upload is a Short until the user says "long" for that video.**
**Channel lock: Roblox Shorts ONLY** (`src/channel_lock.py`) - style must
be `roblox` on channel `main`; anything else is blocked at upload and
logged as `wrong_style_for_channel`. Override only via `ALLOW_NON_ROBLOX=1`
when the user explicitly allows it.
**Sources: RedNote ONLY** (YouTube autosourcing refused unless
`ALLOW_YOUTUBE_SOURCE=1` explicitly set by the user for that run).
**Music: Numbers ONLY** (`src/music.py` refuses any file whose name does
not contain "numbers"; canonical file `assets/numbers.mp3`).
Gate (`src/shorts_gate.py`): duration <=179s AND vertical (width<height),
enforced in `main.py` and `work/upload_link.py` before upload. Violation
logs `not_short_format` in the mistake counter and blocks. Only override:
`ALLOW_LONG=1` env, set only when the user explicitly says long.

## Mistake Counter (strict)
`src/mistakes.py` + `mistakes.json`: every mistake is recorded with count +
evidence. The brief (worst repeats first) is injected into rewrite and
research prompts. Metadata mistakes (title >60 chars, tags <10, thin
description), weak first-30 hooks, and non-yuv420p renders are auto-logged
in `process_one`. **Strict gate:** the same mistake 3x unresolved BLOCKS
the upload stage (`mistake_blocked:<ids>`) until fixed + resolved.
CLI: `python -m src.mistakes list|add <id> "<title>" "<evidence>"|resolve <id>|check`

## Auto-sourcing (no pasting links)
`python -m src.autosource` searches YouTube for sector Shorts
("in this town roblox" etc.), keeps 25–179s, dedupes vs keeper + queue
room, enqueues to inbox + queue.txt. Cloud pipeline (6h cron) processes.
RedNote has NO search API (link-resolving only). The Apify actor
`automation_studio/rednote-trend-forecaster` was tested Dec 27 with
roblox/Chinese/skincare keywords: runs succeed, dataset always empty
(actor broken or needs XHS login cookies) — `src/rednote_scout.py` kept
for if it's fixed; YouTube autosource is the working path.

## Editing Styles (feel matters - user, Dec 29)
`src/editing_styles.py` - every render uses a named style with a recipe
(filterchain + exposure target + zoom mode + audio mix), routed by
channel/hint: main = Cinematic Realistic, ch2 = Pop Ranking,
horror hints = Horror Dark, satisfying = Clean passthrough. Auto-exposure
measures source luma per video and lands it on the style target (no more
fixed-brightness blowout).

**STRICT SOURCE MUTE (user, Dec 30 - supersedes "keep original sound"):**
the freshly downloaded RedNote video's own audio is NEVER mixed into the
final render (two sounds playing at once = complaint). Enforced in 3
layers: `mix_original()` in `src/music.py` never decodes the source and
raises on gain>0; every style has `orig_gain=0.0`; `render()` refuses any
style with orig_gain!=0. Final audio = narration + Numbers bed only.
`muted_copy()`/`is_silent()` in music.py provide a silent-track copy and
verification. Preview cache always regenerates final audio (no stale
source-BGM mixes).

## Video Identifier (auto-routing)
`src/classifier.py` scores transcript/title keywords and routes each
video to its locked channel: roblox (incl. horror) → main/roblox,
funny fails/ranking/SFX → ch2/funny, anything else → unrouted (user
decision, never guessed). Wired into autosource enqueue (unrouted
skipped) and the preview builder's segments stage (queue-room item
channel/style auto-corrected from the transcript).

## Quality Level-Up (Dec 29, from Jack Craig + Zack learnings)
- Retention Engine v2: PROOF beat required at 55-80% (numbers/results
  language) + auto-fix appending evidence clause from script numbers.
- First-30 hook scoring: money/stakes pattern ($, %, millions) bonus.
- SEO: question titles earn a click bonus (open-loop curiosity).
- Captions: per-style accent (pop_ranking = yellow karaoke, others white).

## Viral Formula (permanent memory - Jack Craig + Zack D. Films)
Saved to Iconik harness memory (space: Viral Formula) Dec 29. Apply to
EVERY script/metadata before upload:
- **Hook (0-3s):** stakes/money/question in the very first line - never a
  greeting or slow intro. Premise contract by ~9s, first real content by 15s.
- **Ideation curve:** Hook 0-10% -> Conflict peak ~30% -> Comeback dip ~50%
  (restate the core question in new words) -> Rising action -> Payoff spike
  85-100% + seamless loop ending (final frame flows into first frame).
- **Completion compulsion:** title is an open-loop QUESTION (+emoji);
  do not answer it before the final 15%.
- **Density:** narration ~200 words/min, no dead pauses; a visual change
  (cut/zoom/caption) at least every ~4s; 1-3 word karaoke captions.
- **Universal relatability:** everyday body/machine/school/money topics
  everyone has lived - abstract niche-only topics underperform.
- **Proof beats:** real screen/data proof moments mid-video (analytics,
  results) = credibility peaks; comeback restate near 60% re-hooks drift.

## Daily commands
- Verify system: `python -m src.verifier --out docs/channel-checklist.md`
- Channel audit once: `python work/channel_audit_run.py --once`
- Channel audit 24h watch: `python work/channel_audit_run.py --watch 24`
- Get analytics token: `python work/get_analytics_token.py` (browser approve once)
- Keeper: `python -m src.keeper list|add|preview|verify|uploaded|private|removed|check <url>`
