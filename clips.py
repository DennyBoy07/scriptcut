"""ScriptCut — clip finding ("Create clips").

Scores transcript windows with transparent heuristics: question hooks,
numbers/money, energetic phrasing, keyword density. No fake "AI" score —
the score is a weighted sum of visible signals, shown in the UI.
"""
import re

HOOK_WORDS = {"how", "why", "what", "secret", "mistake", "never", "always",
              "stop", "start", "best", "worst", "truth", "free", "money",
              "amazing", "incredible", "shocking", "finally", "exactly"}
ENERGY_WORDS = {"love", "huge", "massive", "incredible", "unbelievable",
                "game", "change", "powerful", "breakthrough", "win", "grow"}
STOP = {"the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "is",
        "it", "you", "we", "i", "that", "this", "with", "for", "as", "at",
        "by", "from", "are", "was", "were", "be", "been", "have", "has"}


def _sentences(words):
    """Split kept words into sentences on . ! ? boundaries."""
    sents, cur = [], []
    for w in words:
        if not w.get("kept", True):
            continue
        cur.append(w)
        if w["w"].rstrip().endswith((".", "!", "?")):
            sents.append(cur)
            cur = []
    if cur:
        sents.append(cur)
    return sents


def score_segment(seg_words):
    """Score one sentence-group (0-100) with explainable signals."""
    text = " ".join(w["w"] for w in seg_words)
    low = [w["w"].strip(",.?!").lower() for w in seg_words]
    score, reasons = 0, []
    if low and low[0] in HOOK_WORDS:
        score += 25
        reasons.append("opens with a hook word")
    if "?" in text:
        score += 15
        reasons.append("asks a question")
    if re.search(r"\d", text):
        score += 15
        reasons.append("contains a number")
    hooks = sum(1 for w in low if w in HOOK_WORDS)
    score += min(15, hooks * 5)
    energy = sum(1 for w in low if w in ENERGY_WORDS)
    score += min(10, energy * 5)
    if energy:
        reasons.append("energetic phrasing")
    dur = seg_words[-1]["end"] - seg_words[0]["start"] if seg_words else 0
    if 15 <= dur <= 60:
        score += 10
        reasons.append("clip-friendly length")
    if len(seg_words) >= 12:
        score += 10
        reasons.append("substantive segment")
    return min(100, score), reasons


def find_clips(words, top_n=5, min_words=8):
    """Return the top clip candidates as {start, end, text, score, reasons}."""
    sents = _sentences(words)
    cands = []
    # score single sentences and pairs of adjacent sentences
    for size in (1, 2):
        for i in range(len(sents) - size + 1):
            group = [w for s in sents[i:i + size] for w in s]
            if len(group) < min_words:
                continue
            score, reasons = score_segment(group)
            cands.append({"start": round(group[0]["start"], 2),
                          "end": round(group[-1]["end"], 2),
                          "text": " ".join(w["w"] for w in group),
                          "score": score, "reasons": reasons})
    cands.sort(key=lambda c: -c["score"])
    # de-overlap: keep the best, drop candidates overlapping it heavily
    picked = []
    for c in cands:
        if any(not (c["end"] <= p["start"] or c["start"] >= p["end"]) for p in picked):
            continue
        picked.append(c)
        if len(picked) >= top_n:
            break
    return picked
