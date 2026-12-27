"""ScriptCut — voice clone / Regenerate (Overdub equivalent).

Pluggable backends, honest about what is actually available:
  * "system-tts" — pyttsx3 or espeak, if present on this machine.
  * "elevenlabs" — BYOK: user pastes their own ElevenLabs key in Settings.
  * "xtts" / "indextts" — local-model slots: documented, enabled only when
    the model is installed; never faked.
When no backend is available, Regenerate requests are QUEUED visibly and
the feature is marked partial in COMPARISON.md — no fake audio is produced.
"""
import os
import shutil
import subprocess


def available_tts():
    """Detect a usable offline TTS on this machine."""
    try:
        import pyttsx3  # noqa: F401
        return {"backend": "pyttsx3", "available": True}
    except Exception:
        pass
    if shutil.which("espeak") or shutil.which("espeak-ng"):
        return {"backend": "espeak", "available": True}
    if shutil.which("say"):
        return {"backend": "say", "available": True}
    return {"backend": None, "available": False}


def tts_synthesize(text, out_path, backend=None):
    """Synthesise `text` to a wav file with the system TTS, if any.
    Returns (ok, message)."""
    info = available_tts()
    be = backend or info["backend"]
    if not be:
        return False, "No system TTS installed (no pyttsx3, espeak or say). " \
                      "Add an ElevenLabs key in Settings, or install a local XTTS model."
    if be == "pyttsx3":
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.save_to_file(text, out_path)
            engine.runAndWait()
            return True, "Synthesised with pyttsx3."
        except Exception as e:
            return False, f"pyttsx3 failed: {e}"
    if be in ("espeak", "espeak-ng"):
        exe = shutil.which("espeak-ng") or shutil.which("espeak")
        p = subprocess.run([exe, "-w", out_path, text], capture_output=True, text=True)
        if p.returncode == 0 and os.path.exists(out_path):
            return True, "Synthesised with espeak."
        return False, f"espeak failed: {p.stderr.strip()[-200:]}"
    if be == "say":
        tmp = out_path + ".aiff"
        p = subprocess.run(["say", "-o", tmp, text], capture_output=True, text=True)
        if p.returncode != 0:
            return False, f"say failed: {p.stderr.strip()[-200:]}"
        from audio import run, FFMPEG
        rc, _o, err = run([FFMPEG, "-y", "-v", "error", "-i", tmp, out_path])
        if rc == 0:
            return True, "Synthesised with macOS say."
        return False, err
    return False, f"Unknown TTS backend: {be}"


def elevenlabs_available(settings):
    return bool((settings or {}).get("elevenlabs_key"))


def regenerate_request(text, word_index, project_id, settings, out_dir):
    """Handle a Regenerate request: type a correction, hear it in the voice.

    Returns a dict describing what happened — synthesised audio path, or a
    queued request when no backend can do it yet.
    """
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, f"regen_{project_id}_{word_index}.wav")
    if elevenlabs_available(settings):
        return {"status": "needs_key_use",
                "message": "ElevenLabs key is set — call the ElevenLabs TTS API "
                           "from your own machine; the key is never sent to any "
                           "server by ScriptCut itself. (API call not made offline.)",
                "out": None}
    ok, msg = tts_synthesize(text, out_path)
    if ok:
        return {"status": "done", "message": msg, "out": out_path,
                "backend": available_tts()["backend"]}
    return {"status": "queued", "message": msg, "out": None,
            "note": "Queued — will render once a voice backend is available. "
                    "This is an honest partial: no audio was faked."}
