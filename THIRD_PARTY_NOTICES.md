# Third-Party Notices

Story-to-Video AI Studio uses the following third-party software, libraries, and optional external services. All trademarks and copyrights belong to their respective owners.

---

## 1. External System Dependencies (NOT Bundled)

| Tool | Local Build Inspected | License | Distribution Note |
|---|---|---|---|
| **FFmpeg** | `9.0.2-full_build-www.gyan.dev` (`--enable-gpl --enable-version3 --enable-shared`) | **GPLv3** | Invoked strictly as an **external CLI executable from `PATH`**. FFmpeg binaries are **not** committed, bundled, or redistributed with this repository or its Release output. Any future bundle that redistributes a GPLv3 FFmpeg build must comply with GPLv3 terms (or substitute an LGPL build). |

---

## 2. Python Backend Dependencies (`backend/requirements.txt`)

Versions and license expressions verified from installed `backend/.venv` package metadata:

| Package | Installed Version | License |
|---|---|---|
| `fastapi` | `0.168.4` | MIT |
| `uvicorn` (`uvicorn[standard]`) | `0.58.0` | BSD-3-Clause |
| `python-multipart` | `0.0.37` | Apache-2.0 |
| `pydantic` | `2.14.4` | MIT |
| `python-dotenv` | `1.2.4` | BSD-3-Clause |
| `edge-tts` | `7.4.2` | LGPL-3.0-only AND MIT |
| `pypdf` | `7.4.2` | BSD-3-Clause |

### Optional Offline Python Dependencies (`backend/requirements-offline.txt`)
Lazy-imported optional packages for local scanned-PDF rasterization and offline CPU OCR (not required in mandatory `backend/requirements.txt`):

| Package | Pinned / Resolved Version | License | Notes |
|---|---|---|---|
| `pypdfium2` | `5.16.1` | BSD-3-Clause / Apache-2.0 | Scanned PDF page rasterization (PDFium). |
| `Pillow` (`pillow`) | `13.0.0` | MIT-CMU / HPND | Image rendering & PNG encoding helper. |
| `rapidocr-onnxruntime` | `1.2.3` | Apache-2.0 | Offline CPU OCR engine (bundled PP-OCR models Apache-2.0). |
| `onnxruntime` *(transitive)* | `1.32.0` | MIT | CPU inference runtime for RapidOCR. |
| `opencv-python` *(transitive)* | `5.1.0.95` | Apache-2.0 | Image preprocessing dependency for RapidOCR. |

### Optional / Uninstalled Python Packages
The backend supports lazy, optional imports for these packages without requiring them in `requirements.txt`:

- `piper-tts` — local neural TTS (`OHF-Voice/piper1-gpl`, **GPL-3.0-or-later**; deferred, not installed)
- `kokoro-onnx` — local neural TTS (MIT wrapper / Apache-2.0 weights / GPLv3 `espeak-ng` dependency; deferred, not installed)

---

## 3. Flutter / Dart Dependencies (`frontend/pubspec.yaml`)

| Package | Constraint | License |
|---|---|---|
| `flutter` (SDK) | SDK | BSD-3-Clause |
| `cupertino_icons` | `^1.0.8` | MIT |
| `http` | `^1.7.0` | BSD-3-Clause |
| `file_picker` | `^13.6.3` | MIT |
| `flutter_secure_storage` | `^11.2.0` | BSD-3-Clause |
| `flutter_svg` | `^2.6.0` | MIT |
| `flutter_lints` (dev) | `^6.0.0` | BSD-3-Clause |

---

## 4. External Cloud / AI Services (Optional BYOK)

API keys are supplied by the user per request (never committed or stored in SQLite) and are governed by each provider's respective terms of service:

- **Google Gemini API / Google Veo 3.1 API** (`X-Gemini-Key`)
- **Groq API** (`X-Groq-Key`)
- **Runway API** (`X-Runway-Key`)
- **ElevenLabs API** (`X-ElevenLabs-Key`)
- **Microsoft Edge TTS online service** (accessed via `edge-tts` when online and not in `offline_mode`)
