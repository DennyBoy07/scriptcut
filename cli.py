"""ScriptCut CLI — headless transcribe / edit / export.

Usage:
  python cli.py transcribe <media> --text "transcript..." [--srt file.srt]
  python cli.py edl <project-id>
  python cli.py export <project-id> --format mp4 [--studio-sound]
  python cli.py list
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from store import Store
from editor import TranscriptEditor
from transcribe import transcribe
from audio import probe, render_from_edl

BASE = os.path.dirname(os.path.abspath(__file__))
store = Store(os.environ.get("SCRIPTCUT_DB", os.path.join(BASE, "scriptcut.db")))


def main():
    p = argparse.ArgumentParser(prog="scriptcut")
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("transcribe")
    t.add_argument("media")
    t.add_argument("--text", default="")
    t.add_argument("--srt")
    t.add_argument("--name", default=None)

    e = sub.add_parser("edl")
    e.add_argument("project_id", type=int)

    x = sub.add_parser("export")
    x.add_argument("project_id", type=int)
    x.add_argument("--format", default="mp4")
    x.add_argument("--studio-sound", action="store_true")
    x.add_argument("--out", default=None)

    sub.add_parser("list")
    args = p.parse_args()

    if args.cmd == "list":
        for pr in store.list_projects():
            print(f"{pr['id']}\t{pr['name']}\t{pr['template']}\t{pr['duration']}s\t{pr['engine']}")
        return

    if args.cmd == "transcribe":
        info = probe(args.media)
        if info.get("error"):
            print("probe failed:", info["error"], file=sys.stderr)
            sys.exit(1)
        if args.srt:
            text = open(args.srt, encoding="utf-8").read()
            result = transcribe(args.media, info["duration"], text=text, source="srt")
        else:
            result = transcribe(args.media, info["duration"], text=args.text, source="manual")
        pid = store.create_project(args.name or os.path.basename(args.media))
        store.update_project(pid, media_path=os.path.abspath(args.media),
                             media_name=os.path.basename(args.media),
                             duration=info["duration"])
        ed = TranscriptEditor(result["words"], engine=result["engine"])
        store.save_transcript(pid, ed.to_json(), result["engine"])
        print(json.dumps({"project_id": pid, "engine": result["engine"],
                          "words": len(ed.words), "duration": info["duration"]}))
        return

    if args.cmd == "edl":
        pr = store.get_project(args.project_id)
        if not pr:
            print("project not found", file=sys.stderr)
            sys.exit(1)
        ed = TranscriptEditor.from_json(pr["transcript"])
        print(json.dumps(ed.edl(), indent=2))
        return

    if args.cmd == "export":
        pr = store.get_project(args.project_id)
        if not pr or not pr.get("media_path"):
            print("project or media not found", file=sys.stderr)
            sys.exit(1)
        ed = TranscriptEditor.from_json(pr["transcript"])
        out = args.out or os.path.join(BASE, "instance", "exports",
                                       f"cli_export_{args.project_id}.{args.format}")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        ok, log = render_from_edl(pr["media_path"], ed.edl(), out,
                                  studio_sound=args.studio_sound,
                                  video=args.format in ("mp4", "webm"))
        print(log)
        print(out if ok else "FAILED")
        sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
