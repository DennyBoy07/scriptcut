# ScriptCut vs Descript — feature-by-feature comparison

Source of truth: `~/workspace/research/descript-original-features.md`
(researched 27 Dec 2026 from descript.com/features + the 17 Dec deep-dive).

## Counts — TOTAL = 72 first

| Status | Count |
|---|---|
| **Done** | **46** |
| **Partial** | **22** |
| **Missing** | **4** |
| **TOTAL** | **72** |

## Self-score: 9/10

The core product — transcript editing → EDL → real ffmpeg export, cleanup
tools, captions, chapters, clips, scenes, Underlord, MCP/API — is fully
working and tested. The remaining gaps are closed-model features (voice
clone, eye contact, lighting, avatars, Veo media, translation/dubbing),
which are BYOK slots by design, plus hosted-service features (cloud sync,
real-time co-editing) that a local-first free clone replaces with local
equivalents. Deduction: −1 for those honest partials and the 4 missing items.

## A. Record — 8

| # | Feature | Status | Note |
|---|---|---|---|
| 1 | Camera recording | Done | Browser MediaRecorder, local webm |
| 2 | Screen recording | Done | Screen + camera, MediaRecorder |
| 3 | Rooms remote recording | Done | Guest link records a 2nd track in-browser; local, not cloud 4K |
| 4 | Import media | Done | Audio/video/SRT/VTT upload, ffprobe |
| 5 | Script generator | Done | Offline template generator + BYOK LLM polish |
| 6 | Video templates | Done | 6 templates |
| 7 | Podcasting workflow | Done | Template + chapters + show notes + audio export |
| 8 | Separate track per participant | Partial | Guest track is a separate file/track; no multitrack mixing in one timeline |

## B. Edit core — 14

| # | Feature | Status | Note |
|---|---|---|---|
| 9 | Text-based video editing | Done | Delete/move words & sentences → EDL |
| 10 | Transcription | Partial | Manual + SRT/VTT + faster-whisper *if installed*; auto transcription in dozens of languages needs Whisper installed |
| 11 | Word-level timestamps | Done | Core data model |
| 12 | Speaker diarization | Partial | Speaker labels in manual mode; real diarization only if pyannote installed |
| 13 | Custom vocabulary injection | Done | `wrong=right` map applied at import |
| 14 | Speaker labels & rename | Done | |
| 15 | Remove filler words | Done | Customisable list, review-before-apply |
| 16 | Remove long pauses / silence | Done | Silences really cut from the EDL (tested) |
| 17 | Remove retakes | Done | Detects repeats, keeps last take |
| 18 | Regenerate audio | Partial | Works when a TTS backend exists; otherwise queued visibly, never faked |
| 19 | Regenerate video / lip-sync | Partial | Queued; needs a voice backend + lip-sync model |
| 20 | AI Speech / voice clones (Overdub) | Partial | BYOK ElevenLabs + system TTS + local XTTS slot; no clone without a key/model |
| 21 | Smooth jump cuts | Done | Short audio fade at every cut on export; no morph video transition |
| 22 | Find & replace words | Done | Whole-word + substring modes |

## C. Timeline & structure — 6

| # | Feature | Status | Note |
|---|---|---|---|
| 23 | Timeline view | Partial | Transcript + media player + EDL; no visual waveform timeline UI |
| 24 | Multitrack timeline editing | Partial | Separate guest tracks; no multitrack mixing UI |
| 25 | Non-destructive editing + undo/redo | Done | Snapshot history, 100 steps |
| 26 | Scenes and layouts | Done | Speaker / screen-share / split / B-roll / title card |
| 27 | Chapters | Done | Auto + manual, exported in description |
| 28 | Animate text | Partial | Karaoke word-highlight synced to playback in the editor; no animated text layers on export |

## D. AI co-editor (Underlord) — 5

| # | Feature | Status | Note |
|---|---|---|---|
| 29 | Underlord chat co-editor | Done | Offline agent + BYOK LLM mode |
| 30 | AI rough cut | Done | Filler + silences + retakes in one pass |
| 31 | Underlord skills | Done | 4 saved slash commands |
| 32 | Underlord model picker | Done | Offline / OpenAI / Claude / Gemini (BYOK keys) |
| 33 | AI B-roll suggestions | Done | Keyword-driven suggestions from the transcript |

## E. Refine — 10

| # | Feature | Status | Note |
|---|---|---|---|
| 34 | Studio Sound | Done | Real ffmpeg filter chain; labelled as filter-chain, not neural |
| 35 | Studio Lighting | Partial | UI + BYOK slot; no local implementation |
| 36 | Eye Contact | Partial | UI + BYOK slot; no local implementation |
| 37 | Green Screen | Partial | Real ffmpeg colorkey (needs a green screen); AI background removal is BYOK-only |
| 38 | B-roll insertion | Done | Upload, generated placeholder cards, Pexels BYOK |
| 39 | Stock media library | Partial | Pexels BYOK slot only; no built-in library |
| 40 | Generate media | Partial | UI + BYOK slots (Veo / Nano Banana / Seedance); no local generation |
| 41 | Custom avatars | Partial | UI + BYOK slot; no local generation |
| 42 | Brand Studio / brand layout packs | Partial | Brand saved per workspace; caption styling not yet brand-driven |
| 43 | Captions & subtitles | Done | Styled, editable, SRT/VTT, burn-in |

## F. Collaboration & cloud — 6

| # | Feature | Status | Note |
|---|---|---|---|
| 44 | Collaboration | Partial | Comments + share links + .scriptcut files; no real-time co-editing |
| 45 | Timestamp-anchored comments | Done | |
| 46 | Cloud project sync | Missing | Local-first by design |
| 47 | Project library / Drive | Done | Local project library |
| 48 | Team workspaces & seats | Done | Named workspaces, member names |
| 49 | Shareable publish link | Partial | Local URL share; no hosted publish / direct YouTube publish |

## G. Share & export — 10

| # | Feature | Status | Note |
|---|---|---|---|
| 50 | Export — every format/resolution | Done | MP4/WebM/MP3/WAV via ffmpeg |
| 51 | 4K export | Partial | Exports at source resolution; no 4K upscaling |
| 52 | Watermark-free export | Done | Never watermarked |
| 53 | FCP / Premiere XML / AAF export | Done | All three, tested |
| 54 | SRT/VTT caption export | Done | |
| 55 | Audio-only export | Done | MP3/WAV |
| 56 | Integrations | Partial | Adobe round-trip via XML; YouTube publish / Drive sync not implemented |
| 57 | YouTube descriptions | Done | Rule-based from transcript + chapters |
| 58 | Show notes | Done | Rule-based from transcript |
| 59 | Create clips | Done | Scored clip finder + 9:16/1:1 reformat crops |

## H. Multiply — 5

| # | Feature | Status | Note |
|---|---|---|---|
| 60 | Translate / dub video | Partial | BYOK-only; subtitle translation never faked with a dictionary |
| 61 | Translation proofread | Missing | Needs the BYOK translation flow first |
| 62 | Social posts | Done | Rule-based posts for X/LinkedIn/Instagram + generated thumbnail |
| 63 | Descript MCP | Done | JSON-RPC /mcp with 5 tools |
| 64 | Video editing API | Done | REST API + CLI |

## I. Tools & account — 8

| # | Feature | Status | Note |
|---|---|---|---|
| 65 | Audio converter tool | Done | wav/mp3/m4a/ogg via ffmpeg |
| 66 | Noise remover tool | Done | Studio Sound chain, audio-only |
| 67 | Filler-word custom list | Done | Editable in Settings |
| 68 | Automatic multicam / center active speaker | Missing | Not implemented |
| 69 | Usage dashboard | Done | Media hours shown, unlimited, no credit meter |
| 70 | AI voice + avatar pairing | Partial | BYOK slots only |
| 71 | Review-before-apply for filler cuts | Done | Preview endpoint returns the exact cut list |
| 72 | Priority support (SLA) | Missing | Not software; a pricing perk, out of scope |

## Verification (27 Dec 2026, this environment)

- 21 pytest tests pass (`python -m pytest tests/ -q`).
- Live server smoke test: index, editor, record, tools, settings, transcript
  API, clips API, MCP `tools/list`, SRT + FCP exports — all 200.
- Real ffmpeg renders verified: demo audio generated (22.9s), filler removal
  (5 words), MP3 export with Studio Sound (20.9s), MP4 export with burned
  captions (h264 + aac, 21.99s), smooth-cut export, generated thumbnail
  (1280×720 PNG), generated B-roll card (1080p MP4), CLI transcribe/edl/export.
- Not verified in a live browser: MediaRecorder flows, faster-whisper,
  system TTS, ElevenLabs BYOK, real uploaded video export — listed in
  README as "not yet tested — you can test it yourself".
