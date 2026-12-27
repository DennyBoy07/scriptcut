"""ScriptCut — media probing, Studio Sound filter chain, ffmpeg rendering.

All media work is real ffmpeg/ffprobe. Studio Sound here is an honest
filter-chain cleanup (afftdn noise reduction + highpass + loudnorm +
gentle de-esser EQ) — NOT Descript's neural model; the README and UI say so.
A DeepFilterNet slot is documented for a local neural upgrade.
"""
import json
import os
import subprocess

FFMPEG = "ffmpeg"
FFPROBE = "ffprobe"


def run(cmd, timeout=600):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def probe(path):
    """ffprobe: duration, format, streams. Returns dict or {'error': ...}."""
    if not os.path.exists(path):
        return {"error": "file not found"}
    cmd = [FFPROBE, "-v", "quiet", "-print_format", "json",
           "-show_format", "-show_streams", path]
    rc, out, err = run(cmd, timeout=60)
    if rc != 0:
        return {"error": err.strip() or "ffprobe failed"}
    try:
        data = json.loads(out)
    except ValueError:
        return {"error": "ffprobe returned invalid JSON"}
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    has_video = any(s.get("codec_type") == "video" for s in streams)
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return {"duration": float(fmt.get("duration") or 0),
            "format": fmt.get("format_name", ""),
            "size": int(fmt.get("size") or 0),
            "has_video": has_video, "has_audio": has_audio,
            "streams": [{"type": s.get("codec_type"), "codec": s.get("codec_name"),
                         "width": s.get("width"), "height": s.get("height")}
                        for s in streams]}


def studio_sound_filter(strength="medium"):
    """ffmpeg audio filter chain for the Studio Sound one-click cleanup."""
    chains = {
        "light": "highpass=f=80,afftdn=nr=8, loudnorm=I=-16:TP=-1.5:LRA=11",
        "medium": "highpass=f=80,afftdn=nr=14:nt=w, equalizer=f=6000:width_type=o:width=2:g=-4,"
                  "loudnorm=I=-16:TP=-1.5:LRA=11",
        "strong": "highpass=f=100,afftdn=nr=22:nt=w, equalizer=f=6000:width_type=o:width=2:g=-6,"
                  "equalizer=f=300:width_type=o:width=1:g=2, loudnorm=I=-16:TP=-1.5:LRA=11",
    }
    return chains.get(strength, chains["medium"])


def extract_audio(media_path, out_path):
    cmd = [FFMPEG, "-y", "-v", "error", "-i", media_path, "-vn",
           "-ac", "1", "-ar", "16000", out_path]
    return run(cmd)


def convert_audio(src, dst):
    """Audio converter tool: wav/mp3/m4a/ogg via ffmpeg."""
    cmd = [FFMPEG, "-y", "-v", "error", "-i", src, dst]
    rc, out, err = run(cmd)
    return {"ok": rc == 0, "error": err.strip() if rc else "", "out": dst}


def noise_remove(src, dst, strength="medium"):
    """Noise remover tool: Studio Sound chain, audio-only output."""
    cmd = [FFMPEG, "-y", "-v", "error", "-i", src, "-vn",
           "-af", studio_sound_filter(strength), dst]
    rc, out, err = run(cmd)
    return {"ok": rc == 0, "error": err.strip() if rc else "", "out": dst}


def green_screen_filter(key_color="0x00ff00", similarity=0.3, blend=0.1):
    """Real chromakey filter string (ffmpeg colorkey) for the Green Screen tool."""
    return f"colorkey={key_color}:{similarity}:{blend}"


def smooth_cut_filter(fade=0.08):
    """Short audio fades at each cut so jump cuts sound smooth, not clipped."""
    return f"afade=t=in:st=0:d={fade},afade=t=out:st=0:d={fade}"


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def generate_thumbnail(title, out_path, accent="0x6d28d9"):
    """Real 1280x720 YouTube thumbnail: solid accent background + big title text."""
    safe = (title or "ScriptCut")[:60].replace("'", "").replace(":", " - ")
    cmd = [FFMPEG, "-y", "-v", "error", "-f", "lavfi",
           "-i", f"color=c={accent}:s=1280x720:d=1",
           "-vf", f"drawtext=fontfile={FONT}:text='{safe}':fontsize=72:fontcolor=white:"
                  "x=(w-text_w)/2:y=(h-text_h)/2:box=1:boxcolor=black@0.45:boxborderw=24",
           "-frames:v", "1", out_path]
    rc, _o, err = run(cmd)
    return {"ok": rc == 0, "error": err.strip()[-300:] if rc else "", "out": out_path}


def generate_broll_card(label, out_path, duration=5.0):
    """Generated B-roll placeholder card: gradient + label, 5s 1080p video."""
    safe = (label or "B-roll")[:40].replace("'", "").replace(":", " - ")
    cmd = [FFMPEG, "-y", "-v", "error", "-f", "lavfi",
           "-i", f"gradients=s=1920x1080:c0=0x1a1a2e:c1=0x6d28d9:d={duration}",
           "-vf", f"drawtext=fontfile={FONT}:text='{safe}':fontsize=64:fontcolor=white:"
                  "x=(w-text_w)/2:y=(h-text_h)/2",
           "-t", str(duration), "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-an", out_path]
    rc, _o, err = run(cmd)
    return {"ok": rc == 0, "error": err.strip()[-300:] if rc else "", "out": out_path}


def render_from_edl(media_path, edl, out_path, studio_sound=False,
                    captions_path=None, crop=None, video=True,
                    strength="medium", smooth_cuts=False):
    """Render the kept EDL ranges with ffmpeg.

    Builds a concat of kept segments (re-encode, so cuts are frame-accurate),
    optionally applies the Studio Sound filter chain and burns captions.
    `smooth_cuts` adds a short audio fade at every cut so jump cuts sound
    smooth instead of clipped. Returns (ok, log). `crop` is (w, h) for clip
    reformat presets.
    """
    if not edl:
        return False, "EDL is empty — nothing kept to export."
    info = probe(media_path)
    if info.get("error"):
        return False, f"Cannot probe source media: {info['error']}"
    # Build per-segment temp files, then concat. Simpler and robust vs the
    # concat demuxer with -ss on the same input (which can drift on some
    # codecs), and lets us apply filters per segment uniformly.
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="scriptcut_seg_")
    seg_files = []
    log = []
    try:
        for i, seg in enumerate(edl):
            dur = seg["end"] - seg["start"]
            if dur <= 0.01:
                continue
            seg_path = os.path.join(tmpdir, f"seg{i:03d}.mp4" if video else f"seg{i:03d}.wav")
            cmd = [FFMPEG, "-y", "-v", "error", "-ss", str(seg["start"]),
                   "-t", str(round(dur, 3)), "-i", media_path]
            if video and not info.get("has_video"):
                # Audio-only source: generate a dark title-card video track
                # so the MP4 export is a real video, not an audio-only file.
                cmd += ["-f", "lavfi", "-i",
                        f"color=c=0x1a1a2e:s=1280x720:r=30:d={round(dur, 3)}"]
            if video:
                vf = []
                if crop:
                    vf.append(f"scale={crop[0]}:{crop[1]}:force_original_aspect_ratio=increase,"
                              f"crop={crop[0]}:{crop[1]}")
                if captions_path:
                    vf.append(f"subtitles={captions_path}:force_style='Fontsize=24,PrimaryColour=&HFFFFFF&,OutlineColour=&H000000&'")
                if vf:
                    cmd += ["-vf", ",".join(vf)]
                cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                        "-c:a", "aac", "-b:a", "128k"]
            else:
                cmd += ["-vn"]
            if studio_sound:
                af = [studio_sound_filter(strength)]
            else:
                af = []
            if smooth_cuts:
                # fade duration must fit inside the segment
                af.append(f"afade=t=in:st=0:d=0.08,afade=t=out:st={max(0, round(dur - 0.08, 3))}:d=0.08")
            if af:
                cmd += ["-af", ",".join(af)]
            if not video:
                cmd += ["-c:a", "libmp3lame" if out_path.endswith(".mp3") else "pcm_s16le"]
            cmd.append(seg_path)
            rc, _o, err = run(cmd)
            if rc != 0:
                return False, f"Segment {i} failed: {err.strip()[-400:]}"
            seg_files.append(seg_path)
        if not seg_files:
            return False, "No segments rendered."
        if len(seg_files) == 1:
            import shutil
            shutil.copyfile(seg_files[0], out_path)
            return True, "Rendered 1 kept segment."
        list_path = os.path.join(tmpdir, "list.txt")
        with open(list_path, "w") as f:
            for s in seg_files:
                f.write(f"file '{s}'\n")
        cmd = [FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0",
               "-i", list_path, "-c", "copy", out_path]
        rc, _o, err = run(cmd)
        if rc != 0:  # fall back to re-encode concat
            cmd = [FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0",
                   "-i", list_path,
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                   "-c:a", "aac", "-b:a", "128k", out_path]
            rc, _o, err = run(cmd)
        if rc != 0:
            return False, f"Concat failed: {err.strip()[-400:]}"
        return True, f"Rendered {len(seg_files)} kept segments."
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)


def generate_demo_audio(out_path, duration=24.0):
    """Generate a demo voice-like track: alternating tone bursts and silence
    so filler/silence tools have something real to chew on."""
    # 6 phrases of tone, separated by pauses (one 2.5s long pause on purpose)
    # sine 220Hz bursts with fades, joined with silence gaps.
    import tempfile
    tmpdir = tempfile.mkdtemp(prefix="scriptcut_demo_")
    parts = []
    # (tone_seconds, silence_after)
    plan = [(3.0, 0.4), (3.5, 0.5), (2.5, 2.5), (3.0, 0.4), (3.5, 0.6), (3.0, 0.0)]
    try:
        for i, (tone, sil) in enumerate(plan):
            p = os.path.join(tmpdir, f"p{i}.wav")
            rc, _o, err = run([FFMPEG, "-y", "-v", "error", "-f", "lavfi",
                               "-i", f"sine=frequency={200 + i * 20}:duration={tone}",
                               "-af", f"afade=t=in:st=0:d=0.1,afade=t=out:st={tone - 0.1}:d=0.1",
                               p])
            if rc != 0:
                return False, err
            parts.append(p)
            if sil > 0:
                sp = os.path.join(tmpdir, f"s{i}.wav")
                rc, _o, err = run([FFMPEG, "-y", "-v", "error", "-f", "lavfi",
                                   "-i", f"anullsrc=r=44100:cl=mono", "-t", str(sil), sp])
                if rc != 0:
                    return False, err
                parts.append(sp)
        list_path = os.path.join(tmpdir, "list.txt")
        with open(list_path, "w") as f:
            for p in parts:
                f.write(f"file '{p}'\n")
        rc, _o, err = run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0",
                           "-i", list_path, "-c:a", "libmp3lame", "-b:a", "128k", out_path])
        if rc != 0:
            return False, err
        return True, out_path
    finally:
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)


DEMO_TRANSCRIPT = (
    "Welcome back to the show. Um, today we are going to talk about how "
    "small habits compound over time. You know, most people overestimate "
    "what they can do in a day, and they underestimate what they can do "
    "in a year. So, so let us start with the first idea. Consistency beats "
    "intensity every single time."
)
