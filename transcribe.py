"""ScriptCut — transcription engines.

Pluggable interface. Built-in paths that work offline in this environment:
  * "manual"   — user pastes/types a transcript; timings are distributed
                 across the media duration (editable afterwards).
  * "srt"/"vtt" — import an existing SRT/VTT file as the transcript.
  * "faster-whisper" — used ONLY if the library is actually importable;
                 never claimed when it isn't.
The UI must always show which engine produced the transcript.
"""
import os

from editor import distribute_timings, parse_srt, parse_vtt, apply_vocabulary

ENGINE_MANUAL = "manual"
ENGINE_SRT = "srt"
ENGINE_VTT = "vtt"
ENGINE_WHISPER = "faster-whisper"


def available_engines():
    engines = [ENGINE_MANUAL, ENGINE_SRT, ENGINE_VTT]
    try:
        import faster_whisper  # noqa: F401
        engines.append(ENGINE_WHISPER)
    except Exception:
        pass
    return engines


def transcribe_manual(text, duration, speakers=None, vocab=None):
    words = distribute_timings(text, duration, speakers)
    if vocab:
        words = apply_vocabulary(words, vocab)
    return {"engine": ENGINE_MANUAL, "words": words,
            "note": "Manual transcript — timings distributed evenly; "
                    "click any word to adjust its start/end."}


def transcribe_srt(text, vocab=None):
    words = parse_srt(text)
    if vocab:
        words = apply_vocabulary(words, vocab)
    return {"engine": ENGINE_SRT, "words": words,
            "note": "Transcript imported from SRT file."}


def transcribe_vtt(text, vocab=None):
    words = parse_vtt(text)
    if vocab:
        words = apply_vocabulary(words, vocab)
    return {"engine": ENGINE_VTT, "words": words,
            "note": "Transcript imported from WebVTT file."}


def transcribe_whisper(media_path, model="tiny", language=None):
    """Real faster-whisper path — only runs when the library exists."""
    from faster_whisper import WhisperModel
    model_obj = WhisperModel(model, device="cpu", compute_type="int8")
    segments, _info = model_obj.transcribe(media_path, language=language)
    words = []
    for seg in segments:
        for w in getattr(seg, "words", []) or []:
            words.append({"w": w.word.strip(), "start": round(w.start, 3),
                          "end": round(w.end, 3), "speaker": "Speaker 1",
                          "filler": False})
    if not words:  # model gave segments but no word timestamps
        for seg in segments:
            words.extend(distribute_timings(seg.text, seg.end - seg.start))
    return {"engine": ENGINE_WHISPER, "words": words,
            "note": f"Transcribed with faster-whisper ({model}) — word timestamps."}


def transcribe(media_path, duration, text=None, source="manual",
               vocab=None, model="tiny"):
    """Dispatch by source. Returns the transcript dict used by the editor."""
    if source == ENGINE_WHISPER:
        if ENGINE_WHISPER not in available_engines():
            raise RuntimeError("faster-whisper is not installed; use manual or SRT/VTT import.")
        return transcribe_whisper(media_path, model=model)
    if source == ENGINE_SRT:
        return transcribe_srt(text or "", vocab)
    if source == ENGINE_VTT:
        return transcribe_vtt(text or "", vocab)
    return transcribe_manual(text or "", duration, vocab=vocab)
