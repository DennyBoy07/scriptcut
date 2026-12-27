"""ScriptCut — transcript data model and editing engine.

The core of a Descript-style editor: a word-level transcript where every
word carries start/end times, and every edit updates an Edit Decision List
(EDL) mapping kept words back to source-media time ranges. Pure functions
and a small class; no Flask, no I/O, fully unit-testable.
"""
import copy
import json
import re

DEFAULT_FILLERS = ["um", "uh", "like", "you know", "er", "hmm", "ah",
                   "you know what I mean", "basically", "actually", "so"]

# ---------------------------------------------------------------- words
def distribute_timings(text, duration, speakers=None):
    """Spread words evenly across `duration` seconds (manual-transcript path).

    Words get equal slots; punctuation-only tokens are attached to the
    previous word's slot. Returns a list of word dicts.
    """
    tokens = [t for t in re.split(r"\s+", (text or "").strip()) if t]
    if not tokens or duration <= 0:
        return []
    slot = duration / len(tokens)
    words = []
    for i, tok in enumerate(tokens):
        spk = "Speaker 1"
        if speakers:
            # naive diarization hint: split on "Name:" prefixes in the text
            spk = speakers[i % len(speakers)] if isinstance(speakers, list) else speakers
        words.append({"w": tok, "start": round(i * slot, 3),
                      "end": round((i + 1) * slot, 3), "speaker": spk,
                      "filler": tok.strip(",.?!").lower() in DEFAULT_FILLERS})
    return words


def parse_srt(text):
    """Parse SRT into word dicts (one word per cue word, timings split evenly)."""
    cues = []
    blocks = re.split(r"\n\s*\n", (text or "").strip())
    for block in blocks:
        lines = [l for l in block.strip().splitlines() if l.strip()]
        if len(lines) < 2:
            continue
        m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*"
                     r"(\d+):(\d+):(\d+)[,.](\d+)", lines[1] if re.match(r"^\d+$", lines[0]) else lines[0])
        if not m:
            continue
        def ts(a, b, c, d):
            return int(a) * 3600 + int(b) * 60 + int(c) + int(d) / 1000.0
        start, end = ts(*m.groups()[:4]), ts(*m.groups()[4:])
        body = " ".join(lines[2:] if re.match(r"^\d+$", lines[0]) else lines[1:])
        body = re.sub(r"<[^>]+>", "", body)
        for w in distribute_timings(body, end - start):
            w["start"] = round(start + w["start"], 3)
            w["end"] = round(start + w["end"], 3)
            cues.append(w)
    return cues


def parse_vtt(text):
    """Parse WebVTT the same way (drops the WEBVTT header and NOTE blocks)."""
    text = re.sub(r"^WEBVTT[^\n]*\n", "", text or "", flags=re.I)
    text = re.sub(r"(?m)^NOTE.*(\n.*)*?\n\n", "", text)
    return parse_srt(text)


def apply_vocabulary(words, vocab):
    """Apply a custom-vocabulary corrections map {wrong: right} to word text."""
    if not vocab:
        return words
    low = {k.lower(): v for k, v in vocab.items()}
    for w in words:
        key = w["w"].strip(",.?!").lower()
        if key in low:
            suffix = w["w"][len(w["w"].rstrip(",.?!")):]
            w["w"] = low[key] + suffix
    return words


# ---------------------------------------------------------------- EDL
def words_to_edl(words, min_gap=0.05, cuts=None):
    """Merge kept words into contiguous source ranges (the Edit Decision List).
    `cuts` are explicit removed ranges (e.g. long silences) that split ranges."""
    kept = [w for w in words if w.get("kept", True)]
    if not kept:
        return []
    ranges, cur = [], {"start": kept[0]["start"], "end": kept[0]["end"]}
    for w in kept[1:]:
        if w["start"] - cur["end"] <= min_gap:
            cur["end"] = max(cur["end"], w["end"])
        else:
            ranges.append(cur)
            cur = {"start": w["start"], "end": w["end"]}
    ranges.append(cur)
    for cut in (cuts or []):
        split = []
        for r in ranges:
            if cut["end"] <= r["start"] or cut["start"] >= r["end"]:
                split.append(r)
            else:
                if cut["start"] > r["start"]:
                    split.append({"start": r["start"], "end": cut["start"]})
                if cut["end"] < r["end"]:
                    split.append({"start": cut["end"], "end": r["end"]})
        ranges = [r for r in split if r["end"] - r["start"] > 0.01]
    return ranges


def kept_duration(words):
    return round(sum(w["end"] - w["start"] for w in words if w.get("kept", True)), 3)


# ---------------------------------------------------------------- captions
def caption_blocks(words, max_chars=42, max_dur=4.0):
    """Group kept words into caption blocks for SRT/VTT/burn-in."""
    kept = [w for w in words if w.get("kept", True)]
    blocks, cur = [], []
    for w in kept:
        cur.append(w)
        text = " ".join(x["w"] for x in cur)
        if len(text) >= max_chars or (cur and w["end"] - cur[0]["start"] >= max_dur):
            blocks.append({"start": cur[0]["start"], "end": w["end"], "text": text})
            cur = []
    if cur:
        blocks.append({"start": cur[0]["start"], "end": cur[-1]["end"],
                       "text": " ".join(x["w"] for x in cur)})
    return blocks


def _fmt_srt_time(sec):
    ms = int(round(sec * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, (ms // 60000) % 60,
                                   (ms // 1000) % 60, ms % 1000)


def _fmt_vtt_time(sec):
    return _fmt_srt_time(sec).replace(",", ".")


def to_srt(words, **kw):
    out = []
    for i, b in enumerate(caption_blocks(words, **kw), 1):
        out.append(f"{i}\n{_fmt_srt_time(b['start'])} --> {_fmt_srt_time(b['end'])}\n{b['text']}\n")
    return "\n".join(out)


def to_vtt(words, **kw):
    out = ["WEBVTT\n"]
    for b in caption_blocks(words, **kw):
        out.append(f"{_fmt_vtt_time(b['start'])} --> {_fmt_vtt_time(b['end'])}\n{b['text']}\n")
    return "\n".join(out)


# ---------------------------------------------------------------- detection
def find_fillers(words, filler_list=None):
    """Return indices of filler words (review-before-apply list)."""
    fillers = set((filler_list if filler_list is not None else DEFAULT_FILLERS))
    multi = {f for f in fillers if " " in f}
    idxs = []
    text_words = [w["w"].strip(",.?!").lower() for w in words]
    for i, w in enumerate(words):
        if text_words[i] in fillers:
            idxs.append(i)
    # multi-word fillers ("you know")
    for phrase in multi:
        parts = phrase.split()
        for i in range(len(words) - len(parts) + 1):
            if text_words[i:i + len(parts)] == parts:
                idxs.extend(range(i, i + len(parts)))
    return sorted(set(idxs))


def find_silences(words, threshold=1.0):
    """Gaps between consecutive kept words longer than `threshold` seconds."""
    kept = [w for w in words if w.get("kept", True)]
    gaps = []
    for a, b in zip(kept, kept[1:]):
        gap = b["start"] - a["end"]
        if gap >= threshold:
            gaps.append({"after_word": a["w"], "start": round(a["end"], 3),
                         "end": round(b["start"], 3), "gap": round(gap, 3)})
    return gaps


def find_retakes(words, window=12):
    """Repeated phrase attempts: same 3+ word sequence appearing twice close
    together (a retake). Returns groups; the convention is keep the LAST."""
    seqs = []
    norm = [w["w"].strip(",.?!").lower() for w in words]
    n = len(norm)
    for length in (6, 5, 4, 3):
        i = 0
        while i + length <= n:
            phrase = tuple(norm[i:i + length])
            if len(set(phrase)) < 2:
                i += 1
                continue
            for j in range(i + 1, min(n - length + 1, i + window)):
                if tuple(norm[j:j + length]) == phrase:
                    seqs.append({"phrase": " ".join(phrase),
                                 "first": (i, i + length), "last": (j, j + length)})
                    i = j + length - 1
                    break
            i += 1
    # de-duplicate overlapping hits, keep the longest
    seqs.sort(key=lambda s: s["last"][1] - s["last"][0], reverse=True)
    kept, used = [], set()
    for s in seqs:
        span = set(range(s["first"][0], s["last"][1]))
        if span & used:
            continue
        used |= span
        kept.append(s)
    return sorted(kept, key=lambda s: s["first"][0])


def auto_chapters(words, target_secs=120.0):
    """Chapter markers: split on long silences, else every ~target_secs."""
    chapters, start_idx, start_t = [], 0, (words[0]["start"] if words else 0.0)
    silences = {round(g["start"], 2) for g in find_silences(words, threshold=2.0)}
    for i, w in enumerate(words):
        if i > start_idx and (w["start"] - start_t >= target_secs or
                              round(w["start"], 2) in silences):
            title = " ".join(x["w"] for x in words[start_idx:start_idx + 5])
            chapters.append({"start": start_t, "title": title.strip(" ,.") or "Chapter"})
            start_idx, start_t = i, w["start"]
    if words:
        title = " ".join(x["w"] for x in words[start_idx:start_idx + 5])
        chapters.append({"start": start_t, "title": title.strip(" ,.") or "Chapter"})
    return chapters


# ---------------------------------------------------------------- editor
class TranscriptEditor:
    """Mutable transcript with undo/redo. `words` is the source of truth;
    `edl()` is always derived, so edits can never desync from the EDL."""

    def __init__(self, words, engine="manual"):
        self.words = copy.deepcopy(words)
        for w in self.words:
            w.setdefault("kept", True)
            w.setdefault("speaker", "Speaker 1")
            w.setdefault("filler", False)
        self.engine = engine
        self.cuts = []
        self._undo, self._redo = [], []

    # -- history ------------------------------------------------------
    def _snap(self):
        self._undo.append((copy.deepcopy(self.words), copy.deepcopy(getattr(self, "cuts", []))))
        self._redo.clear()
        if len(self._undo) > 100:
            self._undo.pop(0)

    def undo(self):
        if not self._undo:
            return False
        self._redo.append((copy.deepcopy(self.words), copy.deepcopy(getattr(self, "cuts", []))))
        self.words, self.cuts = self._undo.pop()
        return True

    def redo(self):
        if not self._redo:
            return False
        self._undo.append((copy.deepcopy(self.words), copy.deepcopy(getattr(self, "cuts", []))))
        self.words, self.cuts = self._redo.pop()
        return True

    # -- basic --------------------------------------------------------
    def text(self):
        return " ".join(w["w"] for w in self.words if w.get("kept", True))

    def edl(self):
        return words_to_edl(self.words, cuts=getattr(self, "cuts", []))

    def to_json(self):
        return json.dumps({"engine": self.engine, "words": self.words,
                           "cuts": getattr(self, "cuts", [])})

    @classmethod
    def from_json(cls, raw):
        data = json.loads(raw) if isinstance(raw, str) else raw
        ed = cls(data.get("words", []), data.get("engine", "manual"))
        ed.cuts = data.get("cuts", [])
        return ed

    # -- edits --------------------------------------------------------
    def delete_words(self, indices):
        self._snap()
        for i in sorted(set(indices), reverse=True):
            if 0 <= i < len(self.words):
                self.words[i]["kept"] = False
        return self

    def restore_words(self, indices):
        self._snap()
        for i in indices:
            if 0 <= i < len(self.words):
                self.words[i]["kept"] = True
        return self

    def correct_word(self, index, new_text):
        self._snap()
        if 0 <= index < len(self.words):
            self.words[index]["w"] = new_text
        return self

    def set_word_timing(self, index, start, end):
        self._snap()
        if 0 <= index < len(self.words) and 0 <= start < end:
            self.words[index]["start"] = round(start, 3)
            self.words[index]["end"] = round(end, 3)
        return self

    def move_word(self, index, new_index):
        self._snap()
        if 0 <= index < len(self.words):
            w = self.words.pop(index)
            self.words.insert(max(0, min(new_index, len(self.words))), w)
        return self

    def move_sentence(self, start_idx, end_idx, new_index):
        """Move words[start_idx:end_idx] to before new_index."""
        self._snap()
        seg = self.words[start_idx:end_idx]
        rest = self.words[:start_idx] + self.words[end_idx:]
        new_index = max(0, min(new_index, len(rest)))
        self.words = rest[:new_index] + seg + rest[new_index:]
        return self

    def find_replace(self, find, replace, whole_word=True):
        self._snap()
        count = 0
        for w in self.words:
            if whole_word:
                if w["w"].strip(",.?!").lower() == find.strip().lower():
                    core = w["w"]
                    suffix = core[len(core.rstrip(",.?!")):]
                    w["w"] = replace + suffix
                    count += 1
            elif find.lower() in w["w"].lower():
                w["w"] = re.sub(re.escape(find), replace, w["w"], flags=re.I)
                count += 1
        return count

    def split_segment(self, index):
        """Mark a segment break after word `index` (for scenes/chapters)."""
        self._snap()
        if 0 <= index < len(self.words):
            self.words[index]["segment_break"] = True
        return self

    def rename_speaker(self, old, new):
        self._snap()
        for w in self.words:
            if w.get("speaker") == old:
                w["speaker"] = new
        return self

    # -- cleanup tools (preview -> apply) ------------------------------
    def preview_filler_removal(self, filler_list=None):
        idxs = find_fillers(self.words, filler_list)
        return [{"index": i, "word": self.words[i]["w"],
                 "start": self.words[i]["start"]} for i in idxs]

    def apply_filler_removal(self, filler_list=None):
        idxs = find_fillers(self.words, filler_list)
        if idxs:
            self.delete_words(idxs)
        return len(idxs)

    def preview_silence_removal(self, threshold=1.0):
        return find_silences(self.words, threshold)

    def apply_silence_removal(self, threshold=1.0):
        """Removing a silence = cutting the gap from the EDL. Gaps are not
        words, so we record them as explicit cut ranges on the editor."""
        gaps = find_silences(self.words, threshold)
        self._snap()
        self.cuts = getattr(self, "cuts", [])
        for g in gaps:
            self.cuts.append({"start": g["start"], "end": g["end"], "kind": "silence"})
        return len(gaps)

    def preview_retakes(self):
        return find_retakes(self.words)

    def apply_retake_removal(self):
        groups = find_retakes(self.words)
        idxs = []
        for g in groups:
            idxs.extend(range(g["first"][0], g["first"][1]))
        if idxs:
            self.delete_words(idxs)
        return len(groups)
