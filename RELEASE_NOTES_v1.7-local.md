# Release Notes — `v1.7-local`

**Baseline commit:** `main` @ `1c8f5bb` (tag `v1.7-local`)  
**Release date:** 2026-12-31  
**Scope:** Local Windows 11 desktop release (unpushed; no paid API calls executed).

---

## Highlights Across Phases A–F

- **Phase A (Live Verification & Safe Migration):** Verified SQLite backup (`storage_backup_pre_v11_phase_a/`) and idempotent additive migration from `v1.0.1-local` → `v1.1-local` (14 → 16 tables).
- **Phase B (`v1.2-local` — Render Memory & Safety):** Wired `build_scene_reference_bundle()` into live single-scene and background worker render paths; added destructive re-split `GET /split/impact` + `HTTP 409` confirmation guard; enforced 20 MB streaming upload cap (`HTTP 413`); added FFmpeg-cached `256px` reference thumbnails (`.thumbs/`).
- **Phase C (`v1.3-local` — Veo 3.1 Adapter & Runway Cost Fix):** Added pure-stdlib `VeoVideoProvider`, extended `VIDEO_PROVIDER_CAPABILITIES` (`supported_resolutions`, `supports_native_audio`, `supports_last_frame`, `reference_forces_duration`), corrected Runway `gen4.5` cost estimate (`$0.12/s` vs `gen4_turbo` `$0.05/s`), and added Veo capability badges + guard summaries to `VideoPreparePanel`.
- **Phase D (`v1.4-local` — Hardening & Windows Packaging Readiness):** Added rotating secret-redacting file logger (`storage/logs/backend.log`), configurable backend URL in Settings (`flutter_secure_storage` + `--dart-define=STUDIO_BACKEND_URL`), safe `.thumbs/` & `exports/.cache/` view/cleanup endpoints (`HTTP 409` while jobs active), `start_studio.ps1` launcher, `THIRD_PARTY_NOTICES.md`, and eliminated all 3 synthetic `HTTPError` `ResourceWarning`s.
- **Phase E (`v1.5-local` & `v1.6-local` — Provider Fixes & Staging UX):** Omitted `ratio` on Runway `gen4.5` `image_to_video`, raised UTF-8 safe prompt cap to `2048` bytes, added `DELETE /v1/tasks/{id}` cancel endpoint + in-card button, flagged `veo-3.1-generate-preview` sunset (`Oct 22, 2026`) with configurable `VEO_MODEL`, closed the `budget_limit_usd` bypass on direct renders, added Runway model selector (`gen4_turbo` default), inline dry-run **Prompt Override & Restore**, multi-attempt **Staged Clips** history (`clips/.staging/`) with read-only preview/accept/confirmed reject, and explicit generated-audio preservation notices.
- **Phase F (`v1.7-local` — Optional Offline PDF & OCR Upgrades):** Added `backend/requirements-offline.txt` and installed prebuilt Windows x64 (`cp314`) wheels for **`pypdfium2==5.16.1`**, **`pillow==13.0.0`**, and **`rapidocr-onnxruntime==1.2.3`** (zero changes required to `pdf_processor.py`, `ocr_provider.py`, or `registry.py`; `requirements.txt` untouched). Updated `THIRD_PARTY_NOTICES.md` with verified dist-info licenses.

---

## Fresh Automated Verification Results (`main` @ `1c8f5bb`)

| Check | Result | Details |
|---|---|---|
| Backend `unittest discover -s tests` | **Passed** | **`142/142 OK`** in **`48.120s`**, **0 failures**, **0 `ResourceWarning`s**. Covers PDF rasterization (`pypdfium2` + `Pillow`), offline `RapidOCR`, character memory, video validation, strict `budget_limit_usd`, job cancellation, staged clip history/accept/reject, rotating redacted logging, and safe cache cleanup. |
| Frontend `flutter analyze` | **Passed** | **`No issues found!`** (`51.7s`). |
| Frontend `flutter test` | **Passed** | **`54/54 OK`** (covers `VideoPreparePanel`, Veo badges, Runway model selector, prompt override/restore, multi-attempt accept/reject/cancel, backend URL config, cache clear dialog, and `800×600` zero-overflow checks). |
| In-process API smoke check | **Passed** | `/health` → `ok` (`mock` mode); `/system/providers/all` → `rapidocr=True`, `ffmpeg=True`, `piper=False`, `kokoro_onnx=False`. |
| Launcher & FFmpeg check | **Passed** | `start_studio.ps1` AST syntax OK; external FFmpeg `9.0.2-full_build-www.gyan.dev` detected on `PATH` (not bundled). |

---

## Fresh Clean Windows Release Build

- Command: `Set-Location frontend; flutter clean; flutter build windows --release`
- Result: **Passed** (exit code `0`, total duration **`2m24s`**, Windows compile **`134.9s`**)
- Artifacts in `frontend/build/windows/x64/runner/Release/`:
  - `frontend.exe`: `91,136` bytes — **`31-12-2026 10:52:57`**
  - `data\app.so`: `8,340,360` bytes — **`31-12-2026 10:52:18`**

---

## Known Limitations & Intentional Exclusions

- **E8 skipped by user choice:** Live paid Runway and Veo API calls were not executed; cloud providers remain honestly classified as **implemented & mock-verified / live unverified**.
- **Veo 3.1 endpoint status:** `veo-3.1-generate-preview` was sunset Oct 22, 2026; set `VEO_MODEL` to an active Gemini replacement or configure Vertex AI GA before live use.
- **F3 deferred:** `piper-tts` (`OHF-Voice/piper1-gpl`, **GPL-3.0-or-later**) and `kokoro-onnx` remain uninstalled; fully offline narration falls back to local mock WAV (`edge-tts` requires internet).
- **External GPLv3 FFmpeg:** Invoked from `PATH`, not bundled in the repository or Release folder.

---

## Post-Tag Update (`main` @ `252bdb3`)

- **Paste Story Editor (`ed6eceb` / `252bdb3`):** Added the **Upload File** / **Paste Story** toggle inside the `UPLOAD SOURCE FILE` card (`paste_story_editor.dart`), uploading inline UTF-8 text directly to `POST /projects/{id}/upload` with filename sanitization and live character count.
- **Updated Flutter Test Count:** **`56/56 OK`** (includes 2 new tests in `frontend/test/paste_story_upload_test.dart`; `flutter analyze` `0` issues).
- **Manual Windows GUI Acceptance:** Passed the full 10-step manual Windows acceptance pass (including Paste Story editor, FFmpeg + `edge-tts` MP4 export, clean shutdown, and restart persistence).
