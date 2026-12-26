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
