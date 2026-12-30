# Story to Video Studio

AI-assisted Windows desktop studio for turning written stories (`.txt`, `.md`) and anime/manhwa comic panels (`.png`, `.jpg`, `.jpeg`, `.pdf`) into narrated, animated MP4 scenes — built with a **FastAPI** backend, **SQLite** persistence, **FFmpeg** video assembly, and a **Flutter** monochrome desktop UI.

## Features

- **Story-to-Scene Splitter** — Split uploaded `.txt` / `.md` stories into numbered storyboard scenes with title, narration, visual prompt, camera angle, and duration estimate. Works out of the box with a free rule-based splitter, or optionally upgrades to **Gemini** / **Groq**.
- **Manhwa / Comic Panel Vision** — Upload a `.png`, `.jpg`, or `.jpeg` comic panel to extract speech-bubble dialogue, speakers, narration, camera angle, detected characters, and visual prompt via **Gemini Vision** (`X-Gemini-Key`).
- **Character Sheet** — Store recurring characters with voice presets, structured visual traits (`body_type`, `height`, `hair`, `outfit`, `art_style`), inline editing (`PATCH`), and uploaded reference image thumbnails. Character traits are passed automatically into scene keyframes and panel analysis.
- **Free Neural & Multi-Speaker TTS Audio** — Uses **`edge-tts`** (no API key required) with a curated list of 8 English male/female voices (`GET /audio/voices`). Automatically parses mixed narrator + `Speaker: dialogue` scripts, assigns each character's voice, and stitches line segments into a normalized `48 kHz` stereo MP3 with FFmpeg. Falls back cleanly to a local mock WAV when offline. Supports optional **ElevenLabs** BYOK TTS.
- **Local FFmpeg Scene Rendering & Export** — Generates smooth, sub-pixel Ken Burns MP4 clips (`3840×2160` pre-scale before `zoompan`, output `1280×720` `24fps` H.264 `yuv420p` `setsar=1`) from PNG/JPG keyframes and concatenates all rendered clips (with optional narration audio) into `storage/projects/<project_id>/exports/final.mp4`. Supports optional **Runway** BYOK video generation.
- **Monochrome Dark / Light UI** — Minimalist Flutter Windows dashboard with a live **Dark Monochrome / Light Monochrome** toggle and a dedicated **Settings** screen behind the top-bar gear icon.

## Free / Mock Mode

No paid API keys are required to run the studio:
- Story splitting uses the local rule-based splitter.
- Scene keyframes generate zero-cost monochrome SVG placeholders (or upload your own `.png` / `.jpg` / `.jpeg` images to render real MP4 clips).
- Narration uses free neural **`edge-tts`** (falling back cleanly to local mock WAV if offline).
- Video rendering and final MP4 export run 100% locally via **FFmpeg**.

## Prerequisites

- **Python 3.11+**
- **Flutter SDK** with Windows desktop toolchain enabled
- **FFmpeg** (and `ffprobe`) available on `PATH` (for example: `winget install Gyan.FFmpeg`)

## Setup & Running

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Health check: `http://127.0.0.1:8000/health`
- Interactive API docs (Swagger UI): `http://127.0.0.1:8000/docs`
- SQLite database: `storage/studio.db` (auto-initialized and migrated on startup; ignored by Git)
- Uploaded & generated assets: `storage/projects/<project_id>/` (ignored by Git)

### 2. Frontend (Flutter Windows)

Run in development mode:

```powershell
cd frontend
flutter pub get
flutter run -d windows
```

Build the Windows release executable:

```powershell
cd frontend
flutter build windows --release
```

The release executable is written to:

```text
frontend\build\windows\x64\runner\Release\frontend.exe
```

## Optional BYOK API Keys

Open **Settings** (gear icon in the top bar) to configure optional keys:

- **Gemini API Key** — AI story splitting and Manhwa Panel Vision (`X-Gemini-Key`)
- **Groq API Key** — AI story splitting fallback (`X-Groq-Key`)
- **ElevenLabs API Key** — Premium TTS narration (`X-ElevenLabs-Key`)
- **Runway API Key** — Cloud image-to-video clip generation (`X-Runway-Key`)

Keys are stored **encrypted locally** in Windows Credential Manager via `flutter_secure_storage`, transmitted only as per-request HTTP headers, redacted in backend error responses, and never logged, saved to SQLite, or committed to Git. Leave any field empty to stay in Free / Mock mode for that provider.

## Persistent Character Memory & Reference-Guided Video (v1.1-local)

- **Character Profiles & Reference Gallery:** Extended character sheets (`facial_features`, `eye_color`, `character_role`, `consistency_mode`: `locked` / `unlocked` / `custom`, `consistency_instructions`), plus categorized multi-reference galleries (`face`, `full_body`, `front`, `side`, `back`, `expressions`, `outfit`, `custom`) with primary flag, dimension probing, atomic replacement, reordering, and orphan file cleanup on character delete.
- **Outfit Management:** Per-character outfits (`character_outfits`) with single-default toggling and non-destructive deletion (detaching linked references without deleting image files).
- **Scene Character Memory:** Stable `scenes(id)`-keyed character/outfit assignments (`scene_character_assignments`) surviving scene reordering, read-only `Suggest from Text` matching (never auto-assigns), and deterministic reference-bundle compilation (`primary → outfit match → remaining sorted`).
- **Honest Video Provider Capability Matrix (`POST /projects/{id}/scenes/{scene_id}/video/prepare`, dry-run \$0.00):**

| Provider | `image_to_video` | `multi_reference` | `max_reference_images` | `character_identity` | `negative_prompt` |
|---|---|---|---|---|---|
| `ffmpeg` (Local Ken Burns) | Yes *(static keyframe)* | No | `0` | No | No |
| `mock` (Stub) | Yes *(no MP4)* | No | `0` | No | No |
| `runway` (BYOK Paid) | Yes | No | `1` | No | No |

Live paid AI generation is **never** executed automatically — all paid requests require `production_mode = premium`, `offline_mode = false`, sufficient `budget_limit_usd`, and explicit confirmation (`X-Confirm-Paid: true`).

