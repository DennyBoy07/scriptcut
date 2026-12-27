"""ScriptCut — SQLite store: projects, workspaces, comments, chapters,
captions, settings, voice requests. Single file, stdlib sqlite3.
"""
import json
import os
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, template TEXT DEFAULT 'podcast',
    workspace TEXT DEFAULT 'Personal',
    media_path TEXT, media_name TEXT, duration REAL DEFAULT 0,
    transcript TEXT, engine TEXT DEFAULT 'manual',
    scenes TEXT DEFAULT '[]', created REAL, updated REAL
);
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER, author TEXT, text TEXT, at_time REAL, created REAL
);
CREATE TABLE IF NOT EXISTS chapters (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER, start REAL, title TEXT
);
CREATE TABLE IF NOT EXISTS captions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER, start REAL, end REAL, text TEXT
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS voice_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER, text TEXT, word_index INTEGER,
    status TEXT, message TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS workspaces (
    name TEXT PRIMARY KEY, members TEXT DEFAULT '[]',
    brand TEXT DEFAULT '{}'
);
"""


class Store:
    def __init__(self, db_path):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.execute("INSERT OR IGNORE INTO workspaces (name) VALUES ('Personal')")
        self.conn.commit()

    # -- projects ------------------------------------------------------
    def create_project(self, name, template="podcast", workspace="Personal"):
        now = time.time()
        cur = self.conn.execute(
            "INSERT INTO projects (name, template, workspace, created, updated) "
            "VALUES (?,?,?,?,?)", (name, template, workspace, now, now))
        self.conn.commit()
        return cur.lastrowid

    def get_project(self, pid):
        row = self.conn.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone()
        return dict(row) if row else None

    def list_projects(self):
        rows = self.conn.execute(
            "SELECT * FROM projects ORDER BY updated DESC").fetchall()
        return [dict(r) for r in rows]

    def update_project(self, pid, **kw):
        sets = ", ".join(f"{k}=?" for k in kw) + ", updated=?"
        self.conn.execute(f"UPDATE projects SET {sets} WHERE id=?",
                          (*kw.values(), time.time(), pid))
        self.conn.commit()

    def delete_project(self, pid):
        self.conn.execute("DELETE FROM projects WHERE id=?", (pid,))
        self.conn.execute("DELETE FROM comments WHERE project_id=?", (pid,))
        self.conn.execute("DELETE FROM chapters WHERE project_id=?", (pid,))
        self.conn.execute("DELETE FROM captions WHERE project_id=?", (pid,))
        self.conn.commit()

    # -- transcript ----------------------------------------------------
    def save_transcript(self, pid, transcript_json, engine):
        self.update_project(pid, transcript=transcript_json, engine=engine)

    # -- chapters / captions -------------------------------------------
    def save_chapters(self, pid, chapters):
        self.conn.execute("DELETE FROM chapters WHERE project_id=?", (pid,))
        for c in chapters:
            self.conn.execute("INSERT INTO chapters (project_id, start, title) VALUES (?,?,?)",
                              (pid, c["start"], c["title"]))
        self.conn.commit()

    def get_chapters(self, pid):
        rows = self.conn.execute(
            "SELECT start, title FROM chapters WHERE project_id=? ORDER BY start", (pid,)).fetchall()
        return [dict(r) for r in rows]

    def save_captions(self, pid, blocks):
        self.conn.execute("DELETE FROM captions WHERE project_id=?", (pid,))
        for b in blocks:
            self.conn.execute("INSERT INTO captions (project_id, start, end, text) VALUES (?,?,?,?)",
                              (pid, b["start"], b["end"], b["text"]))
        self.conn.commit()

    def get_captions(self, pid):
        rows = self.conn.execute(
            "SELECT start, end, text FROM captions WHERE project_id=? ORDER BY start", (pid,)).fetchall()
        return [dict(r) for r in rows]

    # -- comments -------------------------------------------------------
    def add_comment(self, pid, author, text, at_time):
        cur = self.conn.execute(
            "INSERT INTO comments (project_id, author, text, at_time, created) "
            "VALUES (?,?,?,?,?)", (pid, author, text, at_time, time.time()))
        self.conn.commit()
        return cur.lastrowid

    def get_comments(self, pid):
        rows = self.conn.execute(
            "SELECT * FROM comments WHERE project_id=? ORDER BY at_time", (pid,)).fetchall()
        return [dict(r) for r in rows]

    # -- workspaces -----------------------------------------------------
    def list_workspaces(self):
        rows = self.conn.execute("SELECT * FROM workspaces").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["members"] = json.loads(d["members"] or "[]")
            d["brand"] = json.loads(d["brand"] or "{}")
            out.append(d)
        return out

    def create_workspace(self, name, members=None):
        self.conn.execute("INSERT OR IGNORE INTO workspaces (name, members) VALUES (?,?)",
                          (name, json.dumps(members or [])))
        self.conn.commit()

    def set_brand(self, name, brand):
        self.conn.execute("UPDATE workspaces SET brand=? WHERE name=?",
                          (json.dumps(brand), name))
        self.conn.commit()

    # -- settings / voice ----------------------------------------------
    def get_setting(self, key, default=""):
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def save_setting(self, key, value):
        self.conn.execute("INSERT INTO settings (key, value) VALUES (?,?) "
                          "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          (key, value if isinstance(value, str) else json.dumps(value)))
        self.conn.commit()

    def get_all_settings(self):
        rows = self.conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}

    def add_voice_request(self, pid, text, word_index, status, message):
        cur = self.conn.execute(
            "INSERT INTO voice_requests (project_id, text, word_index, status, message, created) "
            "VALUES (?,?,?,?,?,?)", (pid, text, word_index, status, message, time.time()))
        self.conn.commit()
        return cur.lastrowid

    def list_voice_requests(self, pid):
        rows = self.conn.execute(
            "SELECT * FROM voice_requests WHERE project_id=? ORDER BY created DESC", (pid,)).fetchall()
        return [dict(r) for r in rows]

    def total_media_hours(self):
        row = self.conn.execute("SELECT COALESCE(SUM(duration),0) AS s FROM projects").fetchone()
        return round((row["s"] or 0) / 3600, 2)
