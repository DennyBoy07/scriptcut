"""ScriptCut — exporters: FCP/Premiere XML, AAF-style EDL, project JSON,
and rule-based text generators (YouTube description, show notes, social
posts) built from the project's own transcript words.
"""
import json
import re
import xml.etree.ElementTree as ET
from xml.dom import minidom


def _pretty(elem):
    return minidom.parseString(ET.tostring(elem)).toprettyxml(indent="  ")


def fcp_xml(edl, media_name="media.mp4", duration=0.0):
    """Final Cut Pro XML (fcpxml 1.9-ish) with one clip per kept range."""
    root = ET.Element("fcpxml", version="1.9")
    resources = ET.SubElement(root, "resources")
    ET.SubElement(resources, "format", id="r1", name="FFVideoFormat1080p30",
                  frameDuration="1/30s", width="1920", height="1080")
    ET.SubElement(resources, "asset", id="r2", name=media_name, start="0s",
                  duration=f"{duration}s", hasVideo="1", hasAudio="1")
    library = ET.SubElement(root, "library")
    event = ET.SubElement(library, "event", name="ScriptCut Export")
    project = ET.SubElement(event, "project", name="ScriptCut Export")
    seq = ET.SubElement(project, "sequence", format="r1", duration=f"{duration}s",
                        tcStart="0s", tcFormat="NDF", audioLayout="stereo",
                        audioRate="48k")
    spine = ET.SubElement(seq, "spine")
    offset = 0.0
    for seg in edl:
        dur = seg["end"] - seg["start"]
        clip = ET.SubElement(spine, "clip", name=media_name,
                             offset=f"{offset}s", duration=f"{dur}s",
                             start=f"{seg['start']}s")
        ET.SubElement(clip, "video", ref="r2", offset=f"{seg['start']}s",
                      duration=f"{dur}s")
        offset += dur
    return _pretty(root)


def premiere_xml(edl, media_name="media.mp4"):
    """Premiere Pro sequence XML (XMEML-style) with one clipitem per range."""
    root = ET.Element("xmeml", version="4")
    seq = ET.SubElement(root, "sequence", id="seq-1")
    ET.SubElement(seq, "name").text = "ScriptCut Export"
    ET.SubElement(seq, "duration").text = str(int(sum(s["end"] - s["start"] for s in edl) * 30))
    ET.SubElement(seq, "rate").append(ET.Element("timebase"))
    seq.find("rate/timebase").text = "30"
    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    track = ET.SubElement(video, "track")
    for i, seg in enumerate(edl):
        item = ET.SubElement(track, "clipitem", id=f"clip-{i}")
        ET.SubElement(item, "name").text = media_name
        ET.SubElement(item, "start").text = str(int(seg["start"] * 30))
        ET.SubElement(item, "end").text = str(int(seg["end"] * 30))
        ET.SubElement(item, "in").text = str(int(seg["start"] * 30))
        ET.SubElement(item, "out").text = str(int(seg["end"] * 30))
        f = ET.SubElement(item, "file", id=f"file-{i}")
        ET.SubElement(f, "name").text = media_name
        ET.SubElement(f, "pathurl").text = media_name
    return _pretty(root)


def aaf_edl(edl, media_name="media.mp4"):
    """AAF-style Edit Decision List (plain-text CMX-3600 style, labelled)."""
    lines = ["TITLE: ScriptCut Export", f"FCM: NON-DROP FRAME",
             f"SOURCE: {media_name}", ""]
    out_start = 0.0
    for i, seg in enumerate(edl, 1):
        dur = seg["end"] - seg["start"]
        lines.append(f"{i:03d}  AX       V     C        "
                     f"{_tc(seg['start'])} {_tc(seg['end'])} "
                     f"{_tc(out_start)} {_tc(out_start + dur)}")
        out_start += dur
    lines.append("")
    lines.append("* ScriptCut AAF-style EDL — import as an EDL; full AAF binary "
                 "round-trip is a Pro Tools feature, not included.")
    return "\n".join(lines)


def _tc(sec):
    total = int(round(sec * 30))
    return "%02d:%02d:%02d:%02d" % (total // 108000, (total // 1800) % 60,
                                   (total // 30) % 60, total % 30)


def project_json(project, transcript, chapters, captions, comments):
    return json.dumps({"app": "ScriptCut", "version": 1,
                       "project": project, "transcript": transcript,
                       "chapters": chapters, "captions": captions,
                       "comments": comments}, indent=2)


# ------------------------------------------------ text generators
def _keywords(text, n=8):
    stop = {"the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "is",
            "it", "you", "we", "i", "that", "this", "with", "for", "as", "at",
            "by", "from", "are", "was", "were", "be", "been", "have", "has",
            "so", "um", "uh", "like", "know"}
    counts = {}
    for w in re.findall(r"[A-Za-z][A-Za-z\-']+", text.lower()):
        if w not in stop and len(w) > 2:
            counts[w] = counts.get(w, 0) + 1
    return [w for w, _ in sorted(counts.items(), key=lambda kv: -kv[1])[:n]]


def _first_sentences(text, n=2):
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
    return " ".join(sents[:n])


def youtube_description(transcript_text, chapters=None, title=""):
    kws = _keywords(transcript_text)
    desc = []
    if title:
        desc.append(title)
        desc.append("")
    desc.append(_first_sentences(transcript_text, 2))
    desc.append("")
    if chapters:
        desc.append("Chapters:")
        for c in chapters:
            m, s = divmod(int(c["start"]), 60)
            desc.append(f"{m:02d}:{s:02d} — {c['title']}")
        desc.append("")
    if kws:
        desc.append("Topics covered: " + ", ".join(kws))
        desc.append("")
        desc.append("Keywords: " + ", ".join(kws))
    return "\n".join(desc).strip()


def show_notes(transcript_text, title=""):
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", transcript_text.strip()) if s.strip()]
    kws = _keywords(transcript_text, 6)
    lines = []
    if title:
        lines.append(f"# {title}")
        lines.append("")
    lines.append("## What was said")
    for s in sents[:6]:
        lines.append(f"- {s}")
    lines.append("")
    lines.append("## Key topics")
    for k in kws:
        lines.append(f"- {k}")
    return "\n".join(lines)


def social_posts(transcript_text, title=""):
    hook = _first_sentences(transcript_text, 1)
    kws = _keywords(transcript_text, 5)
    tags = " ".join("#" + k.replace(" ", "") for k in kws)
    return {
        "x": f"{hook} {tags}"[:280],
        "linkedin": f"{title or 'New episode'}\n\n{hook}\n\nKey topics: {', '.join(kws)}",
        "instagram": f"{hook}\n\n{tags}",
        "youtube_short": hook,
    }
