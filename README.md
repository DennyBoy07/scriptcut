# ScriptCut — free transcript-based video & audio editor

Edit video and audio by editing its transcript — a clean-room, MIT-licensed,
**unofficial free clone of Descript**. Not affiliated with Descript in any way.

Free by default: **unlimited media hours, no watermark, no credit meter** —
it beats Descript's free tier outright on limits.

## Run it

```bash
pip install -r requirements.txt
python app.py
# open http://127.0.0.1:5050
```

Requires `ffmpeg` / `ffprobe` on PATH (used for all real media work).
Python 3.12, Flask + SQLite, no build step, no paid keys, no network calls
to paid services.

A demo project ("Demo — Small Habits") is created on first run with a real
ffmpeg-generated audio file and a pre-built word-level transcript, so the
whole editor works end-to-end offline with zero uploads.

## What works

- **Transcript editor (the core):** word-level model (word, start, end,
  speaker, filler flag). Delete / move / reorder words and sentences,
  find & replace, correct a word, adjust word timings by clicking. Every
  edit updates an Edit Decision List (EDL) mapping kept words to source
  time ranges. Undo/redo.
- **Transcription:** manual transcript (timings distributed across the
  media duration, editable), SRT/VTT import, and faster-whisper **only if
  installed** — the UI always labels which engine produced the transcript.
  Never claims Whisper ran when it didn't.
- **Cleanup:** filler-word removal (customisable list, review-before-apply),
  long-pause/silence removal (silences are really cut from the EDL),
  retake detection (repeated phrase attempts — keeps the last take),
  smooth jump cuts (short audio fade at each cut).
- **Studio Sound (honest label):** an ffmpeg filter chain (afftdn noise
  reduction + highpass + loudnorm + de-esser EQ) applied on export — a
  filter-chain cleanup, **not** Descript's neural model. DeepFilterNet slot
  in Settings for a local neural upgrade.
- **Voice clone / Regenerate:** pluggable backends — system TTS
  (pyttsx3/espeak, if installed), BYOK ElevenLabs key, local XTTS/IndexTTS
  slot. With no backend, Regenerate requests are **queued visibly** — no
  fake audio is ever produced.
- **Captions:** styled captions from the transcript, editable text/timing,
  burn-in on export, SRT + VTT export.
- **Chapters, clips, scenes:** auto chapters, clip finder (scored with
  visible heuristics: hook words, questions, numbers), scenes & layouts
  (speaker, screen-share, split, B-roll, title card), generated B-roll
  placeholder cards + Pexels BYOK slot.
- **Recording:** camera + screen via browser MediaRecorder (local webm);
  Rooms-style guest link that records a second track in the browser.
  Labelled honestly: local browser recording, not cloud 4K.
- **Templates:** Podcast, YouTube Talking Head, Tutorial/Screen Share,
  Interview, Short-form Clip, Audio-only.
- **Underlord AI co-editor:** offline rule-based agent that actually runs
  editor tools (remove filler, rough cut, chapters, clips, captions,
  B-roll, description, show notes) with no key; BYOK LLM mode
  (OpenAI/Claude/Gemini key in Settings) parses plain-language instructions
  into tool calls. Saved slash-command skills + model picker in the UI.
- **Export:** MP4/WebM/MP3/WAV rendered with ffmpeg from the EDL
  (concatenated kept segments, optional Studio Sound, optional burned
  captions, 9:16 / 1:1 reformat crops), FCP XML, Premiere XML, AAF-style
  EDL, project JSON, `.scriptcut` project files (export/import).
  Export shows real ffmpeg progress/errors, not fake success.
- **Publish text:** YouTube descriptions, show notes and social posts
  generated from the project's own transcript words, plus a real
  generated 1280×720 thumbnail.
- **Tools:** audio converter (wav/mp3/m4a/ogg), noise remover, green
  screen via real ffmpeg colorkey, script generator (offline template +
  BYOK polish).
- **Collaboration:** timestamp-anchored comments, shareable project link
  (local URL), team workspaces with member names and Brand Studio
  (colours/fonts/logo per workspace).
- **MCP + REST API + CLI:** JSON-RPC MCP endpoint (`/mcp`) with
  transcribe/edit/clip/caption tools, REST API
  (`/api/projects`, `/api/projects/<id>/transcript|edl|clips`), and
  `cli.py` for headless transcribe/edit/export.
- **Extras:** speaker labels & rename, custom vocabulary map, usage
  dashboard (media hours — unlimited), keyboard shortcuts, dark mode
  (follows system preference).

## Honest partials (BYOK / closed-model / hosted-service only)

- Eye Contact, Studio Lighting, custom avatars, AI media generation
  (Veo / Nano Banana / Seedance), AI voice+avatar pairing, translation &
  dubbing (30+ languages): UI + workflow + BYOK key slots. Subtitle
  translation and dubbing are BYOK-only — an offline dictionary is not
  real translation, so it is not faked.
- Regenerate video / lip-sync: queued until a voice backend + lip-sync
  model is available.
- Real-time co-editing and cloud project sync: local comments + share
  links + `.scriptcut` files instead (CRDT sync is a hosted service in
  the original).
- Speaker diarization: speaker labels in manual-transcript mode; real
  diarization only if pyannote is installed (it isn't in this environment).
- 4K export: exports at source resolution; no 4K upscaling.

Full feature-by-feature comparison: see `COMPARISON.md`.

## Not yet tested — you can test it yourself

- Voice recording in a real browser (MediaRecorder flows are implemented
  but were only smoke-tested via HTTP, not in a live browser session).
- faster-whisper transcription (library not installed here).
- pyttsx3 / espeak TTS and the ElevenLabs BYOK path (no TTS installed,
  no key provided).
- Real microphone / camera input; guest-link recording end-to-end.
- Export of a real uploaded video file (exports were tested on the
  generated demo audio and generated B-roll cards).
- YouTube publish / Google Drive sync (not implemented — BYOK/integration
  slot only).

## Tests

```bash
python -m pytest tests/ -q   # 21 tests
```

## Layout

- `app.py` — Flask app, routes, REST + MCP
- `editor.py` — transcript model, EDL, cleanup detection, undo/redo
- `transcribe.py` — pluggable transcription engines
- `audio.py` — ffprobe, Studio Sound chain, ffmpeg rendering, thumbnails, B-roll cards
- `voice.py` — voice clone / Regenerate backends
- `clips.py` — clip scoring
- `underlord.py` — AI co-editor (offline agent + BYOK LLM)
- `exporters.py` — FCP/Premiere XML, AAF EDL, publish-text generators
- `store.py` — SQLite store
- `cli.py` — headless CLI
- `templates/`, `static/` — UI

## Licence

MIT — see `LICENSE`. Clean-room code, no Descript branding, no copied
assets.
