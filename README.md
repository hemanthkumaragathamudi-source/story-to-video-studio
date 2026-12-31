# Story to Video Studio

AI-assisted Windows desktop studio for turning written stories (`.txt`, `.md`, `.docx`), scanned/text `.pdf` documents, and anime/manhwa comic panels (`.png`, `.jpg`, `.jpeg`) into narrated, animated MP4 scenes — built with a **Flutter** monochrome desktop UI, **FastAPI** backend, **SQLite (WAL)** persistence, and **FFmpeg** video assembly.

**Current Local Release:** `v1.7-local`

---

## Key Features

- **Story, Document & PDF Import** — Import `.txt`, `.md`, `.docx`, and `.pdf` files. Text PDFs are extracted via `pypdf`; optional **`pypdfium2` + `Pillow`** (`backend/requirements-offline.txt`) rasterize scanned/image-only PDF pages to PNG.
- **Paste Story Editor** — Toggle between **Upload File** and **Paste Story** inside the `UPLOAD SOURCE FILE` card to paste, write, or edit a story inline and upload UTF-8 text directly to `POST /projects/{id}/upload` without creating an external `.txt` file.
- **Offline & BYOK OCR** — Optional local CPU OCR via **`rapidocr-onnxruntime`** (`backend/requirements-offline.txt`, zero network calls or API keys) with reading-order sorting (`ltr` / `rtl_vertical`), plus optional **Gemini Vision** panel analysis (`X-Gemini-Key`).
- **Rule-Based & AI Scene Extraction** — Split stories into numbered storyboard scenes (title, narration, visual prompt, camera angle, duration) offline by default, or optionally via **Gemini** / **Groq**. Includes full scene/shot CRUD, reordering, duplication, split/merge, review statuses, and destructive re-split `HTTP 409` confirmation guard.
- **Persistent Character Memory** — Extended character profiles (`body_type`, `height`, `hair`, `outfit`, `art_style`, `facial_features`, `eye_color`, `character_role`, `consistency_mode`, `consistency_instructions`), per-character **outfits**, multi-image **reference galleries** (20 MB upload cap, magic-byte validation, cached `256px` FFmpeg thumbnails in `.thumbs/`), `scenes(id)`-keyed character/outfit assignments surviving reorder, read-only text suggestions, and deterministic reference-bundle compilation.
- **Local FFmpeg Animation & Visual Effects** — Smooth sub-pixel Ken Burns motion (`3840×2160` pre-scale before `zoompan`, output `1280×720` `24fps` H.264 `yuv420p` `setsar=1`), 14 camera motions, `xfade` transitions, optional FFmpeg VFX overlays, and clearly labeled mock SVG placeholders.
- **Audio, Voices, Music, SFX & Subtitles** — Free neural **`edge-tts`** (8 curated + full English library, rate/pitch tuning, multi-speaker line stitching with pauses, offline mock WAV fallback), optional **ElevenLabs** BYOK TTS, background music (volume, fade-in/out, loop, ducking), timed SFX events, audio license credits, and **SRT / ASS** subtitle export (soft-sub or burn-in).
- **Persistent Jobs, Hardening & Cache Controls** — Single-worker SQLite WAL background job queue (`max_workers=1`, restart recovery, cancellation, retry), rotating secret-redacting log file (`storage/logs/backend.log`), configurable backend URL in Settings, safe `.thumbs/` & `exports/.cache/` size view and cleanup (`HTTP 409` while jobs are active), export invalidation, and post-export validation.
- **Safe Paid-Clip Staging Workflow** — Paid cloud renders write to `clips/.staging/scene_{n}_{tag}.mp4` with per-attempt metadata (newest-first history) so users can **Preview**, **Accept** (atomic `os.replace()` + export stale flag), **Reject** (confirmed deletion without touching other attempts or active clip), or **Cancel Remote Task**. Includes inline dry-run **Prompt Override & Restore** (never mutates SQLite `scenes.visual_prompt`). Generated video audio never silently overwrites project dialogue/voice/music/SFX.
- **Monochrome Dark / Light UI** — Minimalist Flutter Windows desktop interface with live **Dark / Light Monochrome** themes and a dedicated **Settings** screen (Appearance, API Keys, Backend Connection, Cache, Provider Health).

---

## Tech Stack

| Layer | Technology |
|---|---|
| Desktop Frontend | Flutter (Dart, Windows x64), `http`, `file_picker`, `flutter_secure_storage`, `flutter_svg` |
| Backend API | Python 3.14, FastAPI, Uvicorn, Pydantic |
| Database | SQLite (built-in `sqlite3`, WAL mode, foreign keys ON) at `storage/studio.db` |
| Video / Audio Engine | External **FFmpeg** & **`ffprobe`** on `PATH` (GPLv3 — **not** bundled) |
| Default Neural TTS | `edge-tts` (free online Microsoft endpoint; falls back to mock WAV offline) |
| Optional Offline Upgrades | `backend/requirements-offline.txt` (`pypdfium2`, `pillow`, `rapidocr-onnxruntime`) |

---

## Windows Installation & Startup

### Prerequisites
- **Python 3.11+** (verified on Python `3.14.7` Windows x64)
- **Flutter SDK** with Windows desktop toolchain enabled
- **FFmpeg** & **`ffprobe`** on `PATH` (e.g., `winget install Gyan.FFmpeg`)

### 1. Install Backend Dependencies
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Optional: enable scanned PDF rasterization + offline CPU RapidOCR
.\.venv\Scripts\python.exe -m pip install -r requirements-offline.txt
```

### 2. Build Frontend Release Executable
```powershell
cd frontend
flutter pub get
flutter build windows --release
```
Output: `frontend\build\windows\x64\runner\Release\frontend.exe`

### 3. One-Command Windows Launch (`start_studio.ps1`)
From the repository root:
```powershell
.\start_studio.ps1
```
- Checks `backend\.venv\Scripts\python.exe`, `ffmpeg` on `PATH` (warns if missing), and `frontend.exe`.
- Reuses an existing healthy backend on port `8000` (configurable via `-Port`), otherwise starts hidden `uvicorn`, waits for `/health`, launches the desktop app, and cleanly stops **only** the backend process it started on exit.
- **Backend URL override:** Open **Settings → Backend Connection** (or build with `--dart-define=STUDIO_BACKEND_URL=http://host:port`). Default: `http://127.0.0.1:8000`.
- **Logs:** Rotating redacted backend log written to `storage\logs\backend.log` (`STUDIO_LOG_MAX_BYTES`, `STUDIO_LOG_BACKUP_COUNT`).

---

## Video & Offline Provider Status

| Provider / Engine | Domain | Status | Notes |
|---|---|---|---|
| **`ffmpeg`** | Video (default) | **Implemented & verified** | Free local CPU Ken Burns on static keyframes (`$0.00`; not AI video generation). |
| **`mock`** | Video | **Implemented & verified** | Dry-run stub only; writes no fake MP4. |
| **`runway`** (`gen4_turbo` / `gen4.5`) | Video (BYOK Paid) | **Implemented & mock-verified / live unverified** | Defaults to cost-safe `gen4_turbo` (`$0.05/s`); `gen4.5` (`$0.12/s`) omits `ratio` on `image_to_video`; UTF-8 safe `2048`-byte prompt cap; `DELETE /v1/tasks/{id}` cancel; staged-clip accept/reject. **E8 live smoke test skipped.** |
| **`veo`** (Google Veo 3.1) | Video (BYOK Paid) | **Implemented & mock-verified / live unverified** | Dry-run prepare & UI badges ready (1–3 refs, forced `8s`, native audio). **Note:** `veo-3.1-generate-preview` was sunset Oct 22, 2026; set `VEO_MODEL` to an active Gemini replacement or Vertex AI GA target before live use. **Disconnected from live render.** |
| **`pypdfium2` + `Pillow`** | PDF render | **Implemented & verified (optional)** | Installed via `backend/requirements-offline.txt`; rasterizes scanned PDF pages to PNG. |
| **`rapidocr-onnxruntime`** | Local OCR | **Implemented & verified (optional)** | Installed via `backend/requirements-offline.txt`; offline CPU OCR (zero API keys). |
| **`edge-tts`** | TTS | **Implemented & verified** | Free online neural TTS; offline mock WAV fallback. |
| **`piper-tts` / `kokoro-onnx`** | Offline TTS | **Deferred (not installed)** | `piper-tts` (`OHF-Voice/piper1-gpl`) is **GPL-3.0-or-later**; existing stub requires updating to `piper_tts` / `synthesize_wav` before enabling. |

---

## Cost & Privacy Model

- **Free / Local default:** `production_mode = free_local` blocks all paid cloud video/audio calls by default.
- **Bring Your Own Key (BYOK):** Optional keys (`Gemini`, `Groq`, `ElevenLabs`, `Runway`) are encrypted locally via Windows Credential Manager (`flutter_secure_storage`), sent only in per-request headers (`X-Gemini-Key`, `X-Groq-Key`, `X-ElevenLabs-Key`, `X-Runway-Key`), redacted in error responses and `storage/logs/backend.log`, and never saved to SQLite or committed to Git.
- **Explicit Paid Approval & Strict Budget Cap:** Paid renders require `production_mode = premium`, `offline_mode = false`, `X-Confirm-Paid: true` / `confirm_paid=true`, **and** must stay within `budget_limit_usd` (strictly enforced — `X-Confirm-Paid: true` does **not** bypass budget caps; returns `HTTP 402`).
- **Dry-run Prepare (`$0.00`):** `POST /projects/{id}/scenes/{scene_id}/video/prepare` validates capabilities, prompt overrides, forced durations, and cost/budget flags with zero API calls.

---

## Known Limitations

- **Live paid cloud video unverified (E8 skipped):** Runway and Veo paths are verified solely with mocked HTTP tests; no live paid API calls have been executed.
- **Veo 3.1 live endpoint:** Requires configuring an active model ID (`VEO_MODEL`) or Vertex AI GA auth before live use.
- **Offline neural TTS deferred (F3):** Neither `piper-tts` nor `kokoro-onnx` is installed; fully offline narration falls back to mock WAV (`edge-tts` requires internet).
- **External GPLv3 FFmpeg:** Invoked strictly from `PATH` and **not** bundled. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **CPU-only hardware:** Local generative AI video models are impractical on 16 GB RAM / CPU-only Windows laptops; local FFmpeg Ken Burns remains the recommended zero-cost engine.

---

## Troubleshooting

- **Backend won't start or stays Offline:** Check `storage\logs\backend.log`, confirm `backend\.venv\Scripts\python.exe` exists, verify **Settings → Backend Connection** matches the running port (default `http://127.0.0.1:8000`), and click **Test /health**.
- **FFmpeg: Missing badge:** Install FFmpeg (`winget install Gyan.FFmpeg`) and restart the terminal/app so `ffmpeg` and `ffprobe` are on `PATH`.
- **Paid render returns `HTTP 402`:** Either `approval_required` (missing `X-Confirm-Paid: true`) or `budget_exceeded` (raise the project's `budget_limit_usd` — confirmation alone does not override the budget cap).
- **Provider returns `HTTP 400` / `401` / `403` / `409`:** Check API key validity in Settings, ensure `offline_mode` is disabled, verify `production_mode = premium`, and for Runway confirm only `gen4_turbo` or `gen4.5` is selected.
- **Export / clip replace fails (`file_locked` / `HTTP 409`):** Close any media player holding `scene_{n}.mp4` or `final.mp4` open and retry.
- **Clear stale thumbnails / export cache:** Open **Settings → Cache → Clear Cache** (blocked with `HTTP 409` while jobs are queued/running; originals and final exports are never deleted).
