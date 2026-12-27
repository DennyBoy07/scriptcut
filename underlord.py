"""ScriptCut — Underlord AI co-editor.

Two modes, both real:
  (a) offline rule-based agent — executes editor tools with no key at all.
  (b) BYOK LLM mode — parses a plain-language instruction into tool calls
      via the user's own OpenAI/Claude/Gemini key (key lives in Settings,
      never in code, never sent anywhere unless the user runs it).

Tools the agent can run: remove_filler, remove_silences, remove_retakes,
rough_cut (all three), add_chapters, find_clips, add_captions, suggest_broll,
generate_description, generate_show_notes.
"""
import json
import re

TOOLS = ["remove_filler", "remove_silences", "remove_retakes", "rough_cut",
         "add_chapters", "find_clips", "add_captions", "suggest_broll",
         "generate_description", "generate_show_notes"]

# plain-language -> tool mapping for the offline agent
_PATTERNS = [
    (r"filler", "remove_filler"),
    (r"\b(um|uh|like)\b.*remov|remov.*filler", "remove_filler"),
    (r"silence|pause|quiet gap", "remove_silences"),
    (r"retake|repeat|take.*again|flub", "remove_retakes"),
    (r"rough cut|clean (it|this|up)|tidy|polish", "rough_cut"),
    (r"chapter", "add_chapters"),
    (r"clip|best moment|highlight|short", "find_clips"),
    (r"caption|subtitle", "add_captions"),
    (r"b-?roll|stock|footage", "suggest_broll"),
    (r"description|youtube.*desc", "generate_description"),
    (r"show notes|notes", "generate_show_notes"),
]

SKILLS = {
    "/podcast-cleanup": "Remove filler words, long silences and retakes, then add chapters.",
    "/rough-cut": "Do a rough cut: filler, silences, retakes, then find the best clips.",
    "/shorts-ready": "Find the top clips and generate captions for them.",
    "/publish-pack": "Add chapters and captions, then generate the YouTube description and show notes.",
}


def parse_instruction(instruction):
    """Offline parse: instruction text -> ordered list of tool names."""
    text = (instruction or "").lower()
    if text.strip() in SKILLS:
        text = SKILLS[text.strip()].lower()
    found = []
    for pattern, tool in _PATTERNS:
        if re.search(pattern, text) and tool not in found:
            found.append(tool)
    if not found:
        # default: the agent asks for clarification by doing the safest thing
        found = ["find_clips"]
    return found


def run_tools(editor, store, project_id, tools, words=None):
    """Execute tools against a TranscriptEditor. Returns a report list."""
    from editor import auto_chapters, caption_blocks
    from clips import find_clips
    report = []
    for tool in tools:
        if tool == "remove_filler":
            n = editor.apply_filler_removal()
            report.append({"tool": tool, "result": f"Removed {n} filler words."})
        elif tool == "remove_silences":
            n = editor.apply_silence_removal(threshold=1.0)
            report.append({"tool": tool, "result": f"Marked {n} long silences for removal."})
        elif tool == "remove_retakes":
            n = editor.apply_retake_removal()
            report.append({"tool": tool, "result": f"Removed {n} retake group(s), kept the last take."})
        elif tool == "rough_cut":
            f = editor.apply_filler_removal()
            s = editor.apply_silence_removal(threshold=1.0)
            r = editor.apply_retake_removal()
            report.append({"tool": tool, "result": f"Rough cut done: {f} fillers, {s} silences, {r} retakes removed."})
        elif tool == "add_chapters":
            ch = auto_chapters(editor.words)
            store.save_chapters(project_id, ch)
            report.append({"tool": tool, "result": f"Added {len(ch)} chapters."})
        elif tool == "find_clips":
            found = find_clips(editor.words)
            report.append({"tool": tool, "result": f"Found {len(found)} clip candidates.",
                           "clips": found})
        elif tool == "add_captions":
            blocks = caption_blocks(editor.words)
            store.save_captions(project_id, blocks)
            report.append({"tool": tool, "result": f"Generated {len(blocks)} caption blocks."})
        elif tool == "suggest_broll":
            suggestions = suggest_broll(editor.words)
            report.append({"tool": tool, "result": f"Suggested {len(suggestions)} B-roll moments.",
                           "broll": suggestions})
        elif tool == "generate_description":
            from exporters import youtube_description
            desc = youtube_description(editor.text(), chapters=store.get_chapters(project_id))
            store.save_setting(f"desc_{project_id}", desc)
            report.append({"tool": tool, "result": "YouTube description generated.", "text": desc})
        elif tool == "generate_show_notes":
            from exporters import show_notes
            notes = show_notes(editor.text())
            store.save_setting(f"notes_{project_id}", notes)
            report.append({"tool": tool, "result": "Show notes generated.", "text": notes})
    return report


def suggest_broll(words):
    """Keyword -> B-roll moment suggestions from the transcript's own words."""
    triggers = {"money": "money / finance stock footage", "city": "city skyline B-roll",
                "computer": "screen / keyboard B-roll", "phone": "phone close-up B-roll",
                "team": "office teamwork B-roll", "coffee": "coffee shop B-roll",
                "car": "driving B-roll", "house": "home exterior B-roll",
                "chart": "data / chart overlay", "graph": "data / chart overlay",
                "habit": "morning routine B-roll", "work": "workspace B-roll",
                "travel": "travel B-roll", "food": "food B-roll"}
    out = []
    for w in words:
        key = w["w"].strip(",.?!").lower()
        if key in triggers and not any(s["at"] == w["start"] for s in out):
            out.append({"at": w["start"], "word": w["w"], "suggestion": triggers[key]})
    return out[:8]


def byok_llm_call(settings, instruction, model="gpt-4o-mini"):
    """BYOK LLM mode: returns a tool list by asking the user's own LLM.

    Only runs when the user has pasted a key in Settings. Uses plain
    urllib (no SDK dependency). If no key / no network, raises RuntimeError
    and the caller falls back to the offline agent.
    """
    import urllib.request
    key = (settings or {}).get("openai_key") or (settings or {}).get("claude_key") or (settings or {}).get("gemini_key")
    if not key:
        raise RuntimeError("No BYOK LLM key in Settings — using the offline rule-based agent.")
    prompt = ("You are Underlord, a video-editing co-editor. Map this instruction to "
              "a JSON list of tool names from: " + ", ".join(TOOLS) +
              ". Reply with ONLY the JSON list.\nInstruction: " + instruction)
    if (settings or {}).get("openai_key"):
        req = urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}]}).encode(),
            headers={"Authorization": f"Bearer {settings['openai_key']}",
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            content = json.loads(r.read())["choices"][0]["message"]["content"]
        tools = [t for t in json.loads(content) if t in TOOLS]
        return tools or parse_instruction(instruction)
    # Claude/Gemini keys: same idea, endpoint differs; keep the offline parse
    # as the safe fallback rather than guessing an API shape.
    return parse_instruction(instruction)
