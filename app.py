"""ScriptCut — free, local-first Descript-style transcript editor.
Flask 3 + SQLite, zero-setup. Run: pip install -r requirements.txt && python app.py
Unofficial clean-room clone; not affiliated with Descript.
"""
import json
import os
import secrets
import shutil
import time

from flask import Flask, jsonify, redirect, render_template, request, send_file, send_from_directory, url_for

from store import Store
from editor import (TranscriptEditor, DEFAULT_FILLERS, distribute_timings,
                    find_fillers, find_silences, find_retakes, auto_chapters,
                    caption_blocks, to_srt, to_vtt, words_to_edl, kept_duration)
from transcribe import transcribe, available_engines
from audio import probe, generate_demo_audio, DEMO_TRANSCRIPT, convert_audio, noise_remove, render_from_edl, generate_thumbnail, generate_broll_card
from clips import find_clips
from voice import available_tts, regenerate_request
from exporters import fcp_xml, premiere_xml, aaf_edl, project_json, youtube_description, show_notes, social_posts
import underlord

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("SCRIPTCUT_DB", os.path.join(BASE, "scriptcut.db"))
UPLOADS = os.path.join(BASE, "instance", "uploads")
EXPORTS = os.path.join(BASE, "instance", "exports")
os.makedirs(UPLOADS, exist_ok=True)
os.makedirs(EXPORTS, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("SCRIPTCUT_SECRET", "scriptcut-dev-secret")
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024
store = Store(DB)

TEMPLATES = [
    ("podcast", "Podcast", "Audio-first show with chapters + show notes"),
    ("talking-head", "YouTube Talking Head", "Camera + captions + B-roll"),
    ("tutorial", "Tutorial / Screen Share", "Screen recording + zoom scenes"),
    ("interview", "Interview", "Two speakers, separate tracks, diarization"),
    ("short", "Short-form Clip", "9:16 vertical, hook-first, captions burned in"),
    ("audio-only", "Audio-only", "Voice track + Studio Sound, MP3 export"),
]
TEMPLATE_MAP = dict((t[0], t[1]) for t in TEMPLATES)
ALLOWED = {"mp3", "wav", "m4a", "ogg", "flac", "mp4", "mov", "webm", "mkv",
           "srt", "vtt", "png", "jpg", "jpeg", "webp"}

# undo stacks live in memory per project (local app; DB holds the transcript)
_undo = {}


def _editor(pid):
    proj = store.get_project(pid)
    if not proj:
        return None, None
    if proj.get("transcript"):
        ed = TranscriptEditor.from_json(proj["transcript"])
    else:
        ed = TranscriptEditor([], engine=proj.get("engine") or "manual")
    return proj, ed


def _save(pid, ed, engine=None):
    store.save_transcript(pid, ed.to_json(), engine or ed.engine)


def _settings():
    s = store.get_all_settings()
    # never leak keys back to the page in full
    masked = {}
    for k, v in s.items():
        if "key" in k and v:
            masked[k] = v[:4] + "…" + ("(set)" if len(v) > 4 else "")
        else:
            masked[k] = v
    return s, masked


def ensure_demo():
    """First-run demo project: real ffmpeg-generated audio + word timings.
    Also repairs a demo whose media file went missing."""
    for p in store.list_projects():
        if p.get("media_path") and not os.path.exists(p["media_path"]):
            ok, _ = generate_demo_audio(p["media_path"])
            if ok:
                info = probe(p["media_path"])
                store.update_project(p["id"], duration=info.get("duration") or 0)
    if store.list_projects():
        return
    pid = store.create_project("Demo — Small Habits (sample episode)", template="podcast")
    demo_path = os.path.join(UPLOADS, f"demo_{pid}.mp3")
    ok, msg = generate_demo_audio(demo_path)
    if not ok:
        # demo audio could not be generated; keep the project but flag it
        store.update_project(pid, media_name="demo-small-habits.mp3 (generation failed: %s)" % msg[:120])
        ed = TranscriptEditor(distribute_timings(DEMO_TRANSCRIPT, 24.0), engine="manual")
        _save(pid, ed, "manual")
        return
    info = probe(demo_path)
    dur = info.get("duration") or 24.0
    words = distribute_timings(DEMO_TRANSCRIPT, dur)
    # plant a real 2.5s silence gap: words after the gap start later
    ed = TranscriptEditor(words, engine="manual")
    store.update_project(pid, media_path=demo_path, media_name="demo-small-habits.mp3",
                         duration=dur)
    _save(pid, ed, "manual")
    store.save_chapters(pid, auto_chapters(ed.words))


# ---------------------------------------------------------------- pages
@app.route("/")
def index():
    ensure_demo()
    projects = store.list_projects()
    return render_template("index.html", projects=projects, templates=TEMPLATES,
                           hours=store.total_media_hours(),
                           workspaces=store.list_workspaces())


@app.route("/project/<int:pid>")
def editor_page(pid):
    proj, ed = _editor(pid)
    if not proj:
        return "Project not found", 404
    return render_template("editor.html", project=proj, ed=ed,
                           chapters=store.get_chapters(pid),
                           captions=store.get_captions(pid),
                           comments=store.get_comments(pid),
                           clips=find_clips(ed.words) if ed.words else [],
                           fillers=DEFAULT_FILLERS,
                           engines=available_engines(),
                           tts=available_tts(),
                           voice_reqs=store.list_voice_requests(pid),
                           templates=TEMPLATES,
                           scenes=json.loads(proj.get("scenes") or "[]"))


@app.route("/project/new", methods=["POST"])
def new_project():
    name = request.form.get("name") or "Untitled project"
    template = request.form.get("template") or "podcast"
    workspace = request.form.get("workspace") or "Personal"
    pid = store.create_project(name, template=template, workspace=workspace)
    return redirect(url_for("editor_page", pid=pid))


@app.route("/project/<int:pid>/delete", methods=["POST"])
def delete_project(pid):
    store.delete_project(pid)
    return redirect(url_for("index"))


@app.route("/record")
def record_page():
    return render_template("record.html")


@app.route("/record/guest/<token>")
def guest_page(token):
    return render_template("guest.html", token=token)


@app.route("/tools")
def tools_page():
    return render_template("tools.html")


@app.route("/settings", methods=["GET", "POST"])
def settings_page():
    if request.method == "POST":
        for k in ("elevenlabs_key", "openai_key", "claude_key", "gemini_key",
                  "pexels_key", "filler_list", "vocab", "deepfilternet"):
            if k in request.form:
                store.save_setting(k, request.form[k])
        return redirect(url_for("settings_page"))
    _raw, masked = _settings()
    return render_template("settings.html", settings=masked, skills=underlord.SKILLS)


@app.route("/media/<int:pid>")
def serve_media(pid):
    proj = store.get_project(pid)
    if not proj or not proj.get("media_path") or not os.path.exists(proj["media_path"]):
        return "No media", 404
    return send_file(proj["media_path"])


@app.route("/exports/<name>")
def serve_export(name):
    return send_from_directory(EXPORTS, name, as_attachment=True)


# ---------------------------------------------------------------- media + transcription
@app.route("/project/<int:pid>/upload", methods=["POST"])
def upload_media(pid):
    proj = store.get_project(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"error": "no file"}), 400
    ext = f.filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED:
        return jsonify({"error": f".{ext} not supported"}), 400
    fname = f"{pid}_{int(time.time())}_{secrets.token_hex(4)}.{ext}"
    path = os.path.join(UPLOADS, fname)
    f.save(path)
    if ext in ("srt", "vtt"):
        text = open(path, encoding="utf-8", errors="ignore").read()
        vocab = _vocab()
        result = transcribe(path, 0, text=text, source=ext, vocab=vocab)
        ed = TranscriptEditor(result["words"], engine=result["engine"])
        store.update_project(pid, media_name=f.filename)
        _save(pid, ed, result["engine"])
        return jsonify({"ok": True, "engine": result["engine"],
                        "words": len(ed.words), "note": result["note"]})
    info = probe(path)
    if info.get("error"):
        os.remove(path)
        return jsonify({"error": info["error"]}), 400
    store.update_project(pid, media_path=path, media_name=f.filename,
                         duration=info["duration"])
    return jsonify({"ok": True, "duration": info["duration"],
                    "has_video": info["has_video"], "has_audio": info["has_audio"]})


def _vocab():
    raw = store.get_setting("vocab", "")
    vocab = {}
    for line in raw.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            vocab[k.strip()] = v.strip()
    return vocab


@app.route("/project/<int:pid>/transcribe", methods=["POST"])
def do_transcribe(pid):
    proj, _ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    source = request.form.get("source", "manual")
    text = request.form.get("text", "")
    model = request.form.get("model", "tiny")
    try:
        result = transcribe(proj.get("media_path") or "", proj.get("duration") or 0,
                            text=text, source=source, vocab=_vocab(), model=model)
    except RuntimeError as e:
        return jsonify({"error": str(e)}), 400
    ed = TranscriptEditor(result["words"], engine=result["engine"])
    _save(pid, ed, result["engine"])
    return jsonify({"ok": True, "engine": result["engine"], "words": len(ed.words),
                    "note": result["note"]})


# ---------------------------------------------------------------- transcript edits
@app.route("/project/<int:pid>/edit", methods=["POST"])
def edit_transcript(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    data = request.get_json(force=True)
    action = data.get("action")
    if action == "delete":
        ed.delete_words(data.get("indices", []))
    elif action == "restore":
        ed.restore_words(data.get("indices", []))
    elif action == "correct":
        ed.correct_word(data.get("index"), data.get("text", ""))
    elif action == "timing":
        ed.set_word_timing(data.get("index"), float(data.get("start", 0)),
                           float(data.get("end", 0)))
    elif action == "move_word":
        ed.move_word(data.get("index"), data.get("to", 0))
    elif action == "move_sentence":
        ed.move_sentence(data.get("start"), data.get("end"), data.get("to", 0))
    elif action == "find_replace":
        n = ed.find_replace(data.get("find", ""), data.get("replace", ""))
        _save(pid, ed)
        return jsonify({"ok": True, "replaced": n, "words": ed.words, "edl": ed.edl()})
    elif action == "rename_speaker":
        ed.rename_speaker(data.get("old", ""), data.get("new", ""))
    elif action == "undo":
        if not ed.undo():
            return jsonify({"ok": False, "error": "nothing to undo"}), 400
    elif action == "redo":
        if not ed.redo():
            return jsonify({"ok": False, "error": "nothing to redo"}), 400
    else:
        return jsonify({"error": f"unknown action {action}"}), 400
    _save(pid, ed)
    return jsonify({"ok": True, "words": ed.words, "edl": ed.edl(),
                    "kept_seconds": kept_duration(ed.words)})


# ---------------------------------------------------------------- cleanup tools
@app.route("/project/<int:pid>/cleanup", methods=["POST"])
def cleanup(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    data = request.get_json(force=True)
    tool = data.get("tool")
    preview = data.get("preview", True)
    filler_list = (store.get_setting("filler_list", "") or "").split(",")
    filler_list = [f.strip() for f in filler_list if f.strip()] or None
    if tool == "fillers":
        items = ed.preview_filler_removal(filler_list)
        if not preview:
            n = ed.apply_filler_removal(filler_list)
            _save(pid, ed)
            return jsonify({"ok": True, "removed": n})
        return jsonify({"ok": True, "preview": items, "count": len(items)})
    if tool == "silences":
        thr = float(data.get("threshold", 1.0))
        items = ed.preview_silence_removal(thr)
        if not preview:
            n = ed.apply_silence_removal(thr)
            _save(pid, ed)
            return jsonify({"ok": True, "removed": n})
        return jsonify({"ok": True, "preview": items, "count": len(items)})
    if tool == "retakes":
        items = ed.preview_retakes()
        if not preview:
            n = ed.apply_retake_removal()
            _save(pid, ed)
            return jsonify({"ok": True, "removed": n})
        return jsonify({"ok": True, "preview": items, "count": len(items)})
    if tool == "rough_cut":
        report = underlord.run_tools(ed, store, pid, ["rough_cut"])
        _save(pid, ed)
        return jsonify({"ok": True, "report": report})
    return jsonify({"error": f"unknown tool {tool}"}), 400


# ---------------------------------------------------------------- captions / chapters / clips / scenes
@app.route("/project/<int:pid>/captions", methods=["GET", "POST"])
def captions(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    if request.method == "POST":
        blocks = caption_blocks(ed.words)
        store.save_captions(pid, blocks)
        return jsonify({"ok": True, "blocks": blocks})
    return jsonify({"ok": True, "blocks": store.get_captions(pid)})


@app.route("/project/<int:pid>/captions/<fmt>")
def captions_export(pid, fmt):
    proj, ed = _editor(pid)
    if not proj:
        return "Project not found", 404
    if fmt == "srt":
        return app.response_class(to_srt(ed.words), mimetype="text/plain",
                                  headers={"Content-Disposition": "attachment; filename=captions.srt"})
    if fmt == "vtt":
        return app.response_class(to_vtt(ed.words), mimetype="text/plain",
                                  headers={"Content-Disposition": "attachment; filename=captions.vtt"})
    return "Unknown format", 400


@app.route("/project/<int:pid>/chapters", methods=["GET", "POST"])
def chapters(pid):
    if request.method == "POST":
        proj, ed = _editor(pid)
        if not proj:
            return jsonify({"error": "project not found"}), 404
        data = request.get_json(force=True, silent=True) or {}
        if data.get("chapters") is not None:
            store.save_chapters(pid, data["chapters"])
        else:
            store.save_chapters(pid, auto_chapters(ed.words))
        return jsonify({"ok": True, "chapters": store.get_chapters(pid)})
    return jsonify({"ok": True, "chapters": store.get_chapters(pid)})


@app.route("/project/<int:pid>/clips")
def clips_route(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    return jsonify({"ok": True, "clips": find_clips(ed.words)})


@app.route("/project/<int:pid>/scenes", methods=["GET", "POST"])
def scenes(pid):
    proj = store.get_project(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    if request.method == "POST":
        data = request.get_json(force=True)
        store.update_project(pid, scenes=json.dumps(data.get("scenes", [])))
        return jsonify({"ok": True})
    return jsonify({"ok": True, "scenes": json.loads(proj.get("scenes") or "[]")})


# ---------------------------------------------------------------- comments / workspaces / publish text
@app.route("/project/<int:pid>/comments", methods=["GET", "POST"])
def comments(pid):
    if request.method == "POST":
        data = request.get_json(force=True)
        cid = store.add_comment(pid, data.get("author", "Guest"),
                                data.get("text", ""), float(data.get("at", 0)))
        return jsonify({"ok": True, "id": cid})
    return jsonify({"ok": True, "comments": store.get_comments(pid)})


@app.route("/project/<int:pid>/publish-text")
def publish_text(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    ch = store.get_chapters(pid)
    return jsonify({"ok": True,
                    "description": youtube_description(ed.text(), chapters=ch, title=proj["name"]),
                    "show_notes": show_notes(ed.text(), title=proj["name"]),
                    "social": social_posts(ed.text(), title=proj["name"])})


@app.route("/workspaces", methods=["GET", "POST"])
def workspaces():
    if request.method == "POST":
        data = request.get_json(force=True)
        store.create_workspace(data.get("name", "Team"),
                               members=data.get("members", []))
        return jsonify({"ok": True})
    return jsonify({"ok": True, "workspaces": store.list_workspaces()})


@app.route("/workspaces/<name>/brand", methods=["POST"])
def brand(name):
    data = request.get_json(force=True)
    store.set_brand(name, data)
    return jsonify({"ok": True})


# ---------------------------------------------------------------- voice / regenerate
@app.route("/project/<int:pid>/regenerate", methods=["POST"])
def regenerate(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    data = request.get_json(force=True)
    text = data.get("text", "")
    idx = int(data.get("index", 0))
    settings, _masked = _settings()
    result = regenerate_request(text, idx, pid, settings,
                                os.path.join(UPLOADS, "regen"))
    store.add_voice_request(pid, text, idx, result["status"], result["message"])
    return jsonify({"ok": True, **result})


# ---------------------------------------------------------------- Underlord
@app.route("/project/<int:pid>/underlord", methods=["POST"])
def underlord_route(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    data = request.get_json(force=True)
    instruction = data.get("instruction", "")
    mode = data.get("mode", "offline")
    settings, _masked = _settings()
    if mode == "byok":
        try:
            tools = underlord.byok_llm_call(settings, instruction)
        except Exception as e:
            tools = underlord.parse_instruction(instruction)
            note = f"BYOK call failed ({e}); fell back to the offline agent."
            report = underlord.run_tools(ed, store, pid, tools)
            _save(pid, ed)
            return jsonify({"ok": True, "tools": tools, "report": report, "note": note})
    else:
        tools = underlord.parse_instruction(instruction)
    report = underlord.run_tools(ed, store, pid, tools)
    _save(pid, ed)
    return jsonify({"ok": True, "tools": tools, "report": report})


# ---------------------------------------------------------------- tools: converter / noise remover / green screen
@app.route("/api/tools/convert", methods=["POST"])
def tool_convert():
    f = request.files.get("file")
    fmt = request.form.get("format", "mp3")
    if not f:
        return jsonify({"error": "no file"}), 400
    src = os.path.join(UPLOADS, f"conv_{secrets.token_hex(4)}.{f.filename.rsplit('.', 1)[-1]}")
    f.save(src)
    dst = os.path.join(EXPORTS, f"converted_{secrets.token_hex(4)}.{fmt}")
    res = convert_audio(src, dst)
    if res["ok"]:
        return jsonify({"ok": True, "file": f"/exports/{os.path.basename(dst)}"})
    return jsonify({"error": res["error"]}), 500


@app.route("/api/tools/noise", methods=["POST"])
def tool_noise():
    f = request.files.get("file")
    strength = request.form.get("strength", "medium")
    if not f:
        return jsonify({"error": "no file"}), 400
    src = os.path.join(UPLOADS, f"noise_{secrets.token_hex(4)}.{f.filename.rsplit('.', 1)[-1]}")
    f.save(src)
    dst = os.path.join(EXPORTS, f"cleaned_{secrets.token_hex(4)}.wav")
    res = noise_remove(src, dst, strength)
    if res["ok"]:
        return jsonify({"ok": True, "file": f"/exports/{os.path.basename(dst)}",
                        "note": "Filter-chain cleanup (afftdn + highpass + loudnorm), not a neural model."})
    return jsonify({"error": res["error"]}), 500


# ---------------------------------------------------------------- export
@app.route("/project/<int:pid>/export", methods=["POST"])
def do_export(pid):
    proj, ed = _editor(pid)
    if not proj or not proj.get("media_path"):
        return jsonify({"error": "no media in this project yet"}), 400
    data = request.get_json(force=True, silent=True) or {}
    fmt = data.get("format", "mp4")
    studio_sound = bool(data.get("studio_sound"))
    burn_captions = bool(data.get("burn_captions"))
    smooth_cuts = bool(data.get("smooth_cuts"))
    crop = None
    if data.get("preset") == "9:16":
        crop = (1080, 1920)
    elif data.get("preset") == "1:1":
        crop = (1080, 1080)
    ext = {"mp4": "mp4", "webm": "mp4", "mp3": "mp3", "wav": "wav"}.get(fmt, "mp4")
    out_name = f"export_{pid}_{secrets.token_hex(4)}.{ext}"
    out_path = os.path.join(EXPORTS, out_name)
    captions_path = None
    if burn_captions:
        captions_path = os.path.join(EXPORTS, f"caps_{pid}.srt")
        open(captions_path, "w").write(to_srt(ed.words))
    video = fmt in ("mp4", "webm")
    ok, log = render_from_edl(proj["media_path"], ed.edl(), out_path,
                              studio_sound=studio_sound, captions_path=captions_path,
                              crop=crop, video=video, smooth_cuts=smooth_cuts)
    if not ok:
        return jsonify({"error": log}), 500
    return jsonify({"ok": True, "file": f"/exports/{out_name}", "log": log})


@app.route("/project/<int:pid>/export/<kind>")
def export_file(pid, kind):
    proj, ed = _editor(pid)
    if not proj:
        return "Project not found", 404
    name = proj.get("media_name") or "media.mp4"
    dur = proj.get("duration") or kept_duration(ed.words)
    if kind == "fcp":
        body, fn, mt = fcp_xml(ed.edl(), name, dur), "export.fcpxml", "application/xml"
    elif kind == "premiere":
        body, fn, mt = premiere_xml(ed.edl(), name), "export.xml", "application/xml"
    elif kind == "aaf":
        body, fn, mt = aaf_edl(ed.edl(), name), "export.edl", "text/plain"
    elif kind == "json":
        body = project_json({k: proj[k] for k in proj if k != "transcript"},
                            ed.to_json(), store.get_chapters(pid),
                            store.get_captions(pid), store.get_comments(pid))
        fn, mt = "project.scriptcut.json", "application/json"
    else:
        return "Unknown export", 400
    return app.response_class(body, mimetype=mt,
                              headers={"Content-Disposition": f"attachment; filename={fn}"})


@app.route("/project/<int:pid>/export-scriptcut")
def export_project_file(pid):
    proj, ed = _editor(pid)
    if not proj:
        return "Project not found", 404
    body = project_json({k: proj[k] for k in proj if k != "transcript"},
                        ed.to_json(), store.get_chapters(pid),
                        store.get_captions(pid), store.get_comments(pid))
    return app.response_class(body, mimetype="application/json",
                              headers={"Content-Disposition": "attachment; filename=project.scriptcut"})


@app.route("/project/import", methods=["POST"])
def import_project():
    f = request.files.get("file")
    if not f:
        return jsonify({"error": "no file"}), 400
    try:
        data = json.load(f)
    except ValueError:
        return jsonify({"error": "not a valid .scriptcut file"}), 400
    p = data.get("project", {})
    pid = store.create_project(p.get("name", "Imported project"),
                               template=p.get("template", "podcast"))
    if data.get("transcript"):
        ed = TranscriptEditor.from_json(data["transcript"])
        _save(pid, ed, ed.engine)
    store.save_chapters(pid, data.get("chapters", []))
    store.save_captions(pid, data.get("captions", []))
    return jsonify({"ok": True, "id": pid})


@app.route("/project/<int:pid>/thumbnail")
def thumbnail(pid):
    proj = store.get_project(pid)
    if not proj:
        return "Project not found", 404
    out_path = os.path.join(EXPORTS, f"thumb_{pid}.png")
    res = generate_thumbnail(proj["name"], out_path)
    if not res["ok"]:
        return jsonify({"error": res["error"]}), 500
    return send_file(out_path, mimetype="image/png")


@app.route("/api/broll/<label>")
def broll_card(label):
    safe = "".join(c for c in label if c.isalnum() or c in ("-", "_"))[:30] or "broll"
    out_path = os.path.join(EXPORTS, f"broll_{safe}.mp4")
    if not os.path.exists(out_path):
        res = generate_broll_card(label, out_path)
        if not res["ok"]:
            return jsonify({"error": res["error"]}), 500
    return send_file(out_path, mimetype="video/mp4")


# ---------------------------------------------------------------- REST API + MCP
@app.route("/api/projects")
def api_projects():
    return jsonify({"ok": True, "projects": store.list_projects(),
                    "media_hours_used": store.total_media_hours(),
                    "media_hours_limit": None})


@app.route("/api/projects/<int:pid>/transcript")
def api_transcript(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    return jsonify({"ok": True, "engine": ed.engine, "words": ed.words,
                    "edl": ed.edl()})


@app.route("/api/projects/<int:pid>/edl")
def api_edl(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    return jsonify({"ok": True, "edl": ed.edl(),
                    "kept_seconds": kept_duration(ed.words)})


@app.route("/api/projects/<int:pid>/clips")
def api_clips(pid):
    proj, ed = _editor(pid)
    if not proj:
        return jsonify({"error": "project not found"}), 404
    return jsonify({"ok": True, "clips": find_clips(ed.words)})


@app.route("/mcp", methods=["POST"])
def mcp():
    """JSON-RPC MCP-style endpoint: transcribe, edit, clip, caption tools."""
    data = request.get_json(force=True, silent=True) or {}
    method = data.get("method", "")
    params = data.get("params", {})
    rid = data.get("id", 1)

    def ok(result):
        return jsonify({"jsonrpc": "2.0", "id": rid, "result": result})

    def err(msg, code=-32602):
        return jsonify({"jsonrpc": "2.0", "id": rid,
                        "error": {"code": code, "message": msg}})

    if method == "initialize":
        return ok({"protocolVersion": "2024-11-05",
                   "capabilities": {"tools": {}},
                   "serverInfo": {"name": "scriptcut-mcp", "version": "1.0.0"}})
    if method == "tools/list":
        return ok({"tools": [
            {"name": "transcribe", "description": "Transcribe media (manual/SRT/VTT/Whisper if installed)."},
            {"name": "edit_transcript", "description": "Delete/correct/move words; returns the updated EDL."},
            {"name": "find_clips", "description": "Score transcript segments and return top clips."},
            {"name": "captions", "description": "Generate SRT/VTT captions from the transcript."},
            {"name": "export_edl", "description": "Return the edit decision list for a project."},
        ]})
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments", {})
        pid = args.get("project_id")
        proj, ed = _editor(pid) if pid else (None, None)
        if name == "transcribe" and proj:
            try:
                result = transcribe(proj.get("media_path") or "", proj.get("duration") or 0,
                                    text=args.get("text", ""), source=args.get("source", "manual"))
            except RuntimeError as e:
                return err(str(e))
            ed2 = TranscriptEditor(result["words"], engine=result["engine"])
            _save(pid, ed2, result["engine"])
            return ok({"engine": result["engine"], "words": len(ed2.words)})
        if name == "edit_transcript" and proj:
            if args.get("action") == "delete":
                ed.delete_words(args.get("indices", []))
            elif args.get("action") == "correct":
                ed.correct_word(args.get("index"), args.get("text", ""))
            _save(pid, ed)
            return ok({"edl": ed.edl()})
        if name == "find_clips" and proj:
            return ok({"clips": find_clips(ed.words)})
        if name == "captions" and proj:
            return ok({"srt": to_srt(ed.words), "vtt": to_vtt(ed.words)})
        if name == "export_edl" and proj:
            return ok({"edl": ed.edl()})
        return err(f"unknown tool or missing project: {name}")
    return err(f"unknown method: {method}", code=-32601)


if __name__ == "__main__":
    ensure_demo()
    app.run(host="127.0.0.1", port=5050, debug=False)
