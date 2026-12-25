# RedNote → Re-narrated → YouTube Automation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a free GitHub Actions pipeline that takes RedNote links from `queue.txt`, downloads each short vertical clip, rewrites its Chinese script in English matching the visuals, generates English TTS narration, colour-grades with ffmpeg, replaces the audio, uploads publicly to YouTube automatically, and optionally archives the finished file to TeraBox.

**Architecture:** Python package `src/` with one module per pipeline stage and small pure/testable cores (link parsing, state handling, script schema, sync math, ffmpeg command building) wrapped by thin external-call adapters (yt-dlp, faster-whisper, Gemini, edge-tts, YouTube API). `src/main.py` orchestrates one video per run step; `.github/workflows/pipeline.yml` runs it on schedule + manual dispatch, commits only state.

**Tech Stack:** Python 3.12, yt-dlp, gallery-dl, faster-whisper, google-generativeai (Gemini free tier), edge-tts, google-api-python-client, ffmpeg (runner preinstalled), pytest. GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-25-rednote-youtube-automation-design.md`

## Global Constraints

- Languages: Chinese source → English narration always (transcript, rewrite, TTS voice, title/description/tags all English).
- Video type: short vertical 9:16 clips, mostly talking-to-camera, expected ≤ ~3 min; speech is primary content, on-screen text secondary.
- Fully automatic public YouTube upload; no human review step.
- Never commit video files to git (100 MB/file limit); process ephemerally on the runner and discard.
- YouTube Data API free quota 10,000 units/day, one upload ≈ 1,600 units → ~6 uploads/day max; default 1 video per run.
- Secrets only via GitHub repo secrets: `GEMINI_API_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, optional `REDNOTE_COOKIE`. Never hardcode, never commit `.env`.
- De-duplicate by canonical RedNote note ID, not raw link text. Store YouTube `videoId` in state immediately after upload, before the state commit.
- Failed links retry up to 3 runs, then marked failed permanently unless user edits `state/processed.json`.
- Narration sync: pad silence first, then `atempo` within ±15% of segment length; no video stretching by default.
- TeraBox archive is optional and best-effort: failure must never fail the YouTube upload.
- Nothing exists yet account-wise (no repo/Gemini key/Google OAuth): README must include a step-by-step setup guide covering all of it.
- RedNote link format/cookie: user to confirm a real example separately; download must support short `xhslink`, full note URLs, and share-text pasted links, cookie optional.

## Review Focus

- **Share-text / short-link / captcha-blocked RedNote input** — a reasonable user pastes messy share text or hits a Xiaohongshu captcha on the runner; expected: URL extracted, that one video marked failed with a clear reason, run continues to next link instead of crashing.
- **No usable speech (music-only, silent, or unintelligible clip)** — expected: video skipped with reason `no_speech`, nothing uploaded, state records the failure.
- **Rewritten segment much longer/shorter than its visual segment** — expected: silence padding + `atempo` capped at ±15%, then trim/extend; never stretch video, never upload narration wildly out of sync.
- **Crash after YouTube upload but before state commit** — expected: `videoId` persisted to state file immediately after upload returns, so a re-run cannot create a duplicate upload.
- **Gemini vision/quota failure, or unverified OAuth token expiring (7-day test-token limit)** — expected: rewrite falls back to transcript-only; empty/invalid script fails the video instead of uploading silence; README documents publishing the OAuth app to avoid token expiry.

---

### Task 1: Repo scaffold, config, queue + state

**Files:**
- Create: `requirements.txt`, `src/__init__.py`, `src/config.py`, `src/queue.py`, `queue.txt`, `state/processed.json`
- Test: `tests/test_queue.py`, `tests/test_config.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `config.Settings` dataclass: `gemini_api_key, google_client_id, google_client_secret, google_refresh_token, rednote_cookie (str|None), tts_voice="en-US-ChristopherNeural", whisper_model="base", max_videos_per_run=1`; `Settings.from_env() -> Settings` raising `ConfigError` naming missing required vars (cookie optional).
  - `queue.extract_url(line: str) -> str | None` — first `http(s)` URL in share text, else `None`.
  - `queue.canonical_id(url: str) -> str` — note ID from `/explore/<id>`, `/discovery/item/<id>`, or redirect-resolved `xhslink` path segment; fallback = sha1(url)[:16].
  - `queue.load_queue(path) -> list[queue.QueueItem]` with `QueueItem(url, note_id, raw_line)`; blank lines and `#` comments skipped.
  - `queue.State` backed by `state/processed.json`: `is_done(note_id)`, `should_retry(note_id) -> bool` (attempts < 3), `record_success(note_id, youtube_id)`, `record_failure(note_id, reason)`, `save()` (atomic write via temp file + rename).

- [ ] **Step 1: Write failing tests**

```python
def test_extract_url_from_share_text():
    assert extract_url("Title here https://xhslink.com/aB3fXy please watch") == "https://xhslink.com/aB3fXy"

def test_canonical_id_full_url():
    assert canonical_id("https://www.xiaohongshu.com/explore/65f1abc2 accomplice") == "65f1abc2"  # trimmed to 8+ hex prefix is fine if consistent

def test_state_retry_limit():
    s = State(path=tmp_path/"processed.json")
    for _ in range(3): s.record_failure("n1", "download_failed")
    assert s.is_done("n1") and not s.should_retry("n1")

def test_state_persists_youtube_id():
    s.record_success("n1", "dQw4w9WgXcQ"); assert State(path).load()["n1"]["youtube_id"] == "dQw4w9WgXcQ"
```

- [ ] **Step 2: Run tests to verify they fail**
Run: `pytest tests/test_queue.py tests/test_config.py -v`
Expected: FAIL — modules not defined.

- [ ] **Step 3: Implement `Settings.from_env()`, `QueueItem`, `extract_url`, `canonical_id`, `State`**
Atomic save = write `processed.json.tmp` then `os.replace`. `canonical_id` regexes: `/(?:explore|discovery/item)/([A-Za-z0-9]+)`; else last path segment; else sha1 fallback. Seed `queue.txt` with 2 commented example lines; seed `state/processed.json` as `{}`.

- [ ] **Step 4: Run tests to verify they pass**
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add requirements.txt src/ queue.txt state/ tests/
git commit -m "add scaffold, config, queue and state handling"
```

### Task 2: RedNote download

**Files:**
- Create: `src/download.py`
- Test: `tests/test_download.py`

**Interfaces:**
- Consumes: `QueueItem`, `Settings.rednote_cookie`.
- Produces: `download_video(item: QueueItem, cookie: str|None, out_dir: Path) -> Path` (local video file) raising `DownloadError(reason)`. Strategies in order: yt-dlp (`--no-playlist`, browser-cookies none, cookie string written to temp cookies file if provided), gallery-dl fallback. Never raises anything else.

- [ ] **Step 1: Write failing tests** (mock `subprocess.run`; assert command contains the URL and output template with `out_dir`; assert `DownloadError` when both tools exit non-zero; assert share-text line uses extracted URL via `extract_url`).
- [ ] **Step 2: Run to verify fail.** Expected: FAIL — module missing.
- [ ] **Step 3: Implement** the two-strategy wrapper; cookie written to a `0o600` temp file, deleted in `finally`. Return the single largest video file produced in `out_dir`.
- [ ] **Step 4: Run tests.** Expected: PASS. (Real-network download is NOT tested in CI; manual verification step is in Task 8 README/runbook.)
- [ ] **Step 5: Commit** — `git commit -m "add RedNote download with yt-dlp/gallery-dl fallback"`.

### Task 3: Transcribe + frame extraction

**Files:**
- Create: `src/transcribe.py`, `src/frames.py`
- Test: `tests/test_transcribe.py`, `tests/test_frames.py`

**Interfaces:**
- Consumes: downloaded video `Path`, `Settings.whisper_model`.
- Produces:
  - `transcribe.transcribe(video: Path, model: str) -> list[transcribe.Segment]` where `Segment(start: float, end: float, text: str)` (language forced/auto-detect but expected `zh`); empty list when no speech — caller treats as `no_speech`.
  - `frames.extract_frames(video: Path, out_dir: Path, every_seconds: float = 5.0) -> list[frames.Frame]` where `Frame(path: Path, timestamp: float)`, via ffmpeg `fps=1/every_seconds` + `scale=720:-1`.

- [ ] **Step 1: Write failing tests** — pure parts only: segment dataclass + JSON-serialisable dict shape `{"start","end","text"}`; frame-interval→timestamp maths (`timestamps(count, every)` helper); `no_speech` decision function `has_speech(segments) -> bool` (False for `[]` and whitespace-only).
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** faster-whisper `WhisperModel(model, device="cpu", compute_type="int8")`, `vad_filter=True`; ffmpeg frame extraction command via subprocess.
- [ ] **Step 4: Run tests.** Expected: PASS (model inference itself manual-verified in Task 8).
- [ ] **Step 5: Commit** — `git commit -m "add Whisper transcription and frame extraction"`.

### Task 4: Gemini rewrite (script + metadata)

**Files:**
- Create: `src/rewrite.py`
- Test: `tests/test_rewrite.py`

**Interfaces:**
- Consumes: `list[Segment]`, `list[Frame]`, `Settings.gemini_api_key`.
- Produces:
  - `rewrite.ScriptSegment(start: float, end: float, english_text: str)`.
  - `rewrite.rewrite_script(segments, frames, api_key) -> list[ScriptSegment]` — Gemini Flash prompt: timestamped Chinese transcript + frame images → strict JSON array `[{"start","end","english_text"}]`, same facts/order, different English wording, fitted to each segment's window. Vision failure/quota → transcript-only prompt (same JSON contract). Invalid/empty JSON after one repair re-prompt → raise `RewriteError`.
  - `rewrite.make_metadata(script, api_key) -> rewrite.Metadata(title, description, tags)` — title ≤100 chars, English; same fallback discipline.

- [ ] **Step 1: Write failing tests** — mock the Gemini client: (a) parses valid JSON into `ScriptSegment`s preserving timestamps; (b) vision call raises → retries text-only and still returns segments; (c) malformed JSON twice → `RewriteError`; (d) metadata title truncated to ≤100 chars.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** with `response_mime_type="application/json"` and a Pydantic-free plain `json.loads` + validation helper `parse_script_json(text) -> list[ScriptSegment]` (unit-tested directly; this helper is the test seam).
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "add Gemini script rewrite and metadata generation"`.

### Task 5: TTS voiceover + sync fit

**Files:**
- Create: `src/voice.py`
- Test: `tests/test_voice.py`

**Interfaces:**
- Consumes: `list[ScriptSegment]`, `Settings.tts_voice`.
- Produces:
  - `voice.fit_plan(segments, durations: list[float]) -> list[voice.FitDecision]` (pure): per segment `target = end-start`; `atempo_factor = clamp(duration/target, 0.85, 1.15)`; `pad_seconds = max(0, target - adjusted_duration)`; `trim_seconds` when still over. This pure function is the sync contract.
  - `voice.synthesize(script, voice_name, out_dir) -> Path` — edge-tts per segment, applies `fit_plan` via ffmpeg `atempo`/apad/trim per segment, concatenates, final `loudnorm=I=-16:TP=-1.5:LRA=11`.

- [ ] **Step 1: Write failing tests** for `fit_plan`: exact-length → factor 1.0/pad 0; 30% too long → factor clamped 0.85 + trim; 2s too short in 10s window → pad 2 adjusted; factor never outside [0.85, 1.15].
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** `fit_plan` pure maths; `synthesize` shells edge-tts + ffmpeg per segment (system calls behind the pure core, mocked in tests).
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "add English TTS voiceover with per-segment sync fit"`.

### Task 6: Colour grade + mux

**Files:**
- Create: `src/grade.py`, `presets/grade.txt`
- Test: `tests/test_grade.py`

**Interfaces:**
- Consumes: source video `Path`, narration `Path` from Task 5.
- Produces:
  - `grade.build_filterchain(preset_text: str) -> str` (pure) — the `-vf` chain from `presets/grade.txt` tokens (eq/curves/colorbalance/saturation/unsharp), default preset shipped in repo.
  - `grade.render(video: Path, narration: Path, out: Path, preset_text: str) -> Path` — ffmpeg: `-vf <chain>,scale=720:1280:force_original_aspect_ratio=decrease,pad=720:1280` (vertical-safe), video re-encode libx264 CRF 20, audio = narration only (`-map 0:v -map 1:a -shortest`), `-movflags +faststart`.

- [ ] **Step 1: Write failing tests** — pure: filterchain contains each preset token in order; unknown preset token raises `PresetError`; render command builder (`build_command(...)`) maps only video from input 0 and audio only from input 1 (original audio can never leak), includes `-shortest`.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** preset parser (one filter per line, `#` comments) + command builder + subprocess runner.
- [ ] **Step 4: Run tests.** Expected: PASS. Optional integration test (marked, skipped without ffmpeg): render 2s colour bars + sine narration → output has one audio stream.
- [ ] **Step 5: Commit** — `git commit -m "add ffmpeg colour grade and audio replacement render"`.

### Task 7: YouTube upload + optional TeraBox archive

**Files:**
- Create: `src/upload.py`, `src/archive.py`
- Test: `tests/test_upload.py`, `tests/test_archive.py`

**Interfaces:**
- Consumes: rendered `Path`, `rewrite.Metadata`, `Settings` Google fields.
- Produces:
  - `upload.upload_video(path, metadata, creds: Settings) -> str` (YouTube videoId) — googleapiclient `videos.insert`, `privacyStatus="public"`, `madeForKids=False`, categoryId from metadata (default `"22"` People & Blogs); resumable-upload loop; **returns videoId only after server confirms** (caller persists it immediately — Task 8).
  - `archive.archive_to_terabox(path, cookie: str|None) -> archive.ArchiveResult(ok: bool, detail: str)` — best-effort: returns `ok=False, detail="not configured"` when no TeraBox credential env is set; never raises.

- [ ] **Step 1: Write failing tests** — fake service object injected: assert request body privacy/title/tags/`madeForKids`; assert returned id propagates; archive with no env → `ok=False` and no exception; archive raising internally → still returns `ok=False`.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** `build_service(creds)` (refresh-token flow) behind an injectable factory for tests; archive adapter with env-guard + try/except returning `ArchiveResult`.
- [ ] **Step 4: Run tests.** Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "add YouTube upload and best-effort TeraBox archive"`.

### Task 8: Orchestration, GitHub Actions workflow, setup guide

**Files:**
- Create: `src/main.py`, `.github/workflows/pipeline.yml`, `README.md`
- Test: `tests/test_main.py`

**Interfaces:**
- Consumes: all previous tasks; `QueueItem`, `State`, `Settings`.
- Produces:
  - `main.process_one(item, settings, state, workdir, deps=...) -> main.Outcome(status: "uploaded"|"failed", reason: str, youtube_id: str|None)` — runs download→transcribe (empty → fail `no_speech`)→rewrite→voice→grade→metadata→upload, **persists `youtube_id` via `state.record_success(...)` + `save()` immediately after upload returns**, then best-effort archive, then cleanup. `deps` is an injectable namespace of stage functions for tests.
  - `main.main()` — loads queue, skips `is_done`/`not should_retry`, processes up to `max_videos_per_run`, one failure never stops the run, exit code 0 unless config is broken.
  - Workflow: `schedule` cron every 6h + `workflow_dispatch`; `concurrency: pipeline, cancel-in-progress: false`; permissions `contents: write`; steps: checkout → setup-python 3.12 + ffmpeg → pip install → run `python -m src.main` with secrets env → commit `state/processed.json` only (guard: skip commit when unchanged) → upload script/metadata JSON artifact. Timeout 120 min.
  - README setup guide, in order: create public GitHub repo → fork/push this code → add RedNote links to `queue.txt` → create Google Cloud project, enable YouTube Data API v3, OAuth consent (publish the app in production to avoid 7-day test-token expiry; note audit may be required) → get refresh token (small one-time local script snippet) → Gemini free API key → add all secrets → optional RedNote cookie + TeraBox notes → manual first run via Actions tab → quota/troubleshooting table.

- [ ] **Step 1: Write failing tests** for `process_one` with fake deps: happy path ends `uploaded` and state file already contains `youtube_id` before archive runs (order assertion); empty transcript → `failed/no_speech`, upload never called; download raises → `failed`, next item still processed by `main()` loop test.
- [ ] **Step 2: Run to verify fail.**
- [ ] **Step 3: Implement** `main.py`, workflow YAML, README per above.
- [ ] **Step 4: Run full suite** `pytest -v` — Expected: PASS. Also run a local smoke: `python -m src.main` with fixture queue pointing at a tiny generated test video and `--dry-run` flag (skip upload/archive, stop after render) producing a playable MP4.
- [ ] **Step 5: Commit** — `git commit -m "add pipeline orchestration, Actions workflow and setup guide"`.

---

## Self-review notes

- **Spec coverage:** queue/state (T1), download incl. cookie + 3 link formats (T2), Whisper + frames (T3), Gemini rewrite + metadata with fallback (T4), TTS + sync rules (T5), grade preset + audio replacement (T6), public upload + immediate videoId persistence (T7/T8), TeraBox optional archive (T7/T8), schedule/manual triggers + secrets + setup guide for nonexistent accounts (T8), retry/dedup semantics (T1/T8). Chinese→English and short-vertical-talking assumptions are in Global Constraints and Tasks 3–5.
- **Open item carried from spec:** real RedNote example link + cookie format from user — Task 2's parser is built to the 3 known formats and must be verified against that example during Task 8's manual first run; this is called out in the README runbook step.
- **Type consistency:** `Segment` (T3) → `ScriptSegment` (T4) → `fit_plan`/`synthesize` (T5) → `render` (T6) → `Metadata`/`upload_video` (T7) → `Outcome` (T8); `canonical_id`/`State` names identical in T1 and T8.
