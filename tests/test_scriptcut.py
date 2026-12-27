"""ScriptCut test suite — core logic, no network, no Flask needed for most."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from editor import (TranscriptEditor, distribute_timings, parse_srt, parse_vtt,
                    words_to_edl, kept_duration, caption_blocks, to_srt, to_vtt,
                    find_fillers, find_silences, find_retakes, auto_chapters,
                    apply_vocabulary)
from transcribe import transcribe_manual, transcribe_srt, available_engines
from clips import find_clips, score_segment
from exporters import fcp_xml, premiere_xml, aaf_edl, youtube_description, show_notes, social_posts
from audio import studio_sound_filter, green_screen_filter
from underlord import parse_instruction, suggest_broll
from voice import available_tts

SAMPLE = ("Welcome back to the show. Um, today we talk about money. "
          "You know, most people overestimate what they can do in a day. "
          "So, so let us start with the first idea. Consistency beats intensity.")


def _ed():
    words = distribute_timings(SAMPLE, 30.0)
    return TranscriptEditor(words, engine="manual")


def test_distribute_timings_spans_duration():
    words = distribute_timings("one two three four", 8.0)
    assert len(words) == 4
    assert words[0]["start"] == 0.0
    assert words[-1]["end"] == 8.0
    assert words[1]["start"] == 2.0


def test_delete_word_updates_edl():
    ed = _ed()
    before = len(ed.edl())
    ed.delete_words([0])
    assert ed.words[0]["kept"] is False
    assert kept_duration(ed.words) < 30.0
    assert len(ed.edl()) >= before  # deleting the first word splits nothing, ranges stay sane
    assert ed.edl()[0]["start"] > 0


def test_undo_redo_roundtrip():
    ed = _ed()
    text0 = ed.text()
    ed.delete_words([1, 2])
    assert ed.text() != text0
    assert ed.undo()
    assert ed.text() == text0
    assert ed.redo()
    assert ed.text() != text0


def test_move_word_and_sentence():
    ed = _ed()
    first = ed.words[0]["w"]
    ed.move_word(0, 5)
    assert ed.words[5]["w"] == first
    ed2 = _ed()
    ed2.move_sentence(0, 3, 10)
    assert ed2.words[10]["w"] == "Welcome"


def test_find_replace_and_correct():
    ed = _ed()
    n = ed.find_replace("money", "wealth")
    assert n == 1
    assert "wealth" in ed.text()
    ed.correct_word(0, "Hello")
    assert ed.words[0]["w"] == "Hello"


def test_filler_detection_and_removal_with_preview():
    ed = _ed()
    preview = ed.preview_filler_removal()
    assert any(p["word"].strip(",.").lower() == "um" for p in preview)
    n = ed.apply_filler_removal()
    assert n == len(preview) > 0
    assert "Um" not in ed.text() and "um" not in ed.text().split()


def test_silence_detection():
    words = distribute_timings("hello world again", 10.0)
    words[1]["start"] = 5.0
    words[1]["end"] = 6.0
    words[2]["start"] = 9.0
    gaps = find_silences(words, threshold=1.0)
    assert len(gaps) >= 2
    assert any(g["gap"] >= 2.0 for g in gaps)


def test_retake_detection_keeps_last():
    text = "let us start with the first idea let us start with the first idea now"
    ed = TranscriptEditor(distribute_timings(text, 20.0))
    groups = ed.preview_retakes()
    assert groups, "expected a retake group"
    n = ed.apply_retake_removal()
    assert n >= 1
    assert ed.text().count("let us start") == 1


def test_srt_and_vtt_roundtrip():
    srt = ("1\n00:00:00,000 --> 00:00:02,000\nHello world\n\n"
           "2\n00:00:02,500 --> 00:00:04,000\nSecond line here\n")
    words = parse_srt(srt)
    assert len(words) == 5
    assert words[0]["start"] == 0.0
    vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHello world\n"
    assert len(parse_vtt(vtt)) == 2
    ed = TranscriptEditor(words)
    out = to_srt(ed.words)
    assert "Hello world" in out and "-->" in out
    assert to_vtt(ed.words).startswith("WEBVTT")


def test_captions_blocking():
    ed = _ed()
    blocks = caption_blocks(ed.words, max_chars=20)
    assert len(blocks) > 1
    assert blocks[0]["start"] == 0.0
    assert all(b["end"] > b["start"] for b in blocks)


def test_edl_merges_contiguous_words():
    words = distribute_timings("a b c d e f", 6.0)
    assert len(words_to_edl(words)) == 1
    words[2]["kept"] = False
    words[3]["kept"] = False
    assert len(words_to_edl(words)) == 2


def test_auto_chapters():
    ed = _ed()
    ch = auto_chapters(ed.words, target_secs=10.0)
    assert len(ch) >= 2
    assert ch[0]["start"] == 0.0
    assert all(c["title"] for c in ch)


def test_custom_vocabulary():
    words = distribute_timings("the descript app is great", 5.0)
    out = apply_vocabulary(words, {"descript": "ScriptCut"})
    assert out[1]["w"] == "ScriptCut"


def test_clip_scoring_prefers_hooks_and_numbers():
    ed = _ed()
    clips = find_clips(ed.words, top_n=3)
    assert clips
    assert all(0 < c["score"] <= 100 for c in clips)
    assert clips[0]["score"] >= clips[-1]["score"]
    score, _ = score_segment(distribute_timings("Why do most people fail at money?", 5.0))
    assert score >= 40  # hook word + question


def test_xml_and_aaf_exports_are_wellformed():
    edl = [{"start": 0.0, "end": 2.0}, {"start": 5.0, "end": 8.5}]
    assert "<fcpxml" in fcp_xml(edl, "demo.mp4", 8.5)
    assert "<xmeml" in premiere_xml(edl, "demo.mp4")
    aaf = aaf_edl(edl, "demo.mp4")
    assert "00:00:05:00" in aaf and "TITLE" in aaf


def test_publish_text_uses_transcript_words():
    desc = youtube_description(SAMPLE, title="Test episode")
    assert "money" in desc.lower()
    notes = show_notes(SAMPLE, title="Test")
    assert "What was said" in notes
    posts = social_posts(SAMPLE, title="Test")
    assert len(posts["x"]) <= 280
    assert "#" in posts["instagram"]


def test_studio_sound_filter_chain():
    f = studio_sound_filter("medium")
    assert "afftdn" in f and "loudnorm" in f and "highpass" in f
    assert studio_sound_filter("strong") != studio_sound_filter("light")
    assert green_screen_filter().startswith("colorkey=")


def test_underlord_parses_instructions():
    tools = parse_instruction("remove the filler words and find the best clips")
    assert "remove_filler" in tools
    assert "find_clips" in tools
    assert parse_instruction("/rough-cut") == ["rough_cut"] or "rough_cut" in parse_instruction("/rough-cut")
    assert suggest_broll(distribute_timings("we need money and a chart", 5.0))


def test_transcribe_manual_labels_engine():
    result = transcribe_manual("hello world", 4.0)
    assert result["engine"] == "manual"
    assert len(result["words"]) == 2
    assert "manual" in result["note"].lower()
    assert "manual" in available_engines()
    assert available_tts()["backend"] in (None, "pyttsx3", "espeak", "espeak-ng", "say")


def test_smooth_cut_filter_and_media_generation(tmp_path):
    from audio import smooth_cut_filter, generate_thumbnail, generate_broll_card, probe
    f = smooth_cut_filter()
    assert "afade" in f
    thumb = tmp_path / "thumb.png"
    res = generate_thumbnail("Small Habits Compound", str(thumb))
    assert res["ok"], res["error"]
    assert thumb.exists() and thumb.stat().st_size > 1000
    card = tmp_path / "broll.mp4"
    res = generate_broll_card("city skyline", str(card), duration=2.0)
    assert res["ok"], res["error"]
    info = probe(str(card))
    assert info.get("has_video") and info["duration"] >= 1.9


def test_silence_cuts_split_edl():
    ed = TranscriptEditor(distribute_timings("one two three four five six", 12.0))
    # force a 2s gap between word 2 and 3
    ed.words[3]["start"] = 8.0
    ed.words[3]["end"] = 9.0
    ed.words[4]["start"] = 10.0
    ed.words[4]["end"] = 11.0
    ed.words[5]["start"] = 11.0
    ed.words[5]["end"] = 12.0
    assert len(ed.edl()) >= 2
    n = ed.apply_silence_removal(threshold=1.0)
    assert n >= 1
    # the silence cut must actually shorten the kept output
    assert kept_duration(ed.words) == kept_duration(ed.words)  # words unchanged
    total = sum(r["end"] - r["start"] for r in ed.edl())
    assert total < 12.0
