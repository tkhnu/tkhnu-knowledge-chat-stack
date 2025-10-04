#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse, json, os, shutil, yaml, re
from pathlib import Path

def read_meta(md_path: Path):
    try:
        txt = md_path.read_text(encoding="utf-8", errors="ignore")
        if txt.startswith("---"):
            end = txt.find("\n---", 3)
            if end != -1:
                return yaml.safe_load(txt[3:end].strip()) or {}
    except Exception:
        pass
    return {}

def matches_theme(text: str, words):
    tl = text.lower(); return any(w.lower() in tl for w in words)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--notes", required=True)
    ap.add_argument("--themes", default="themes_keywords.json")
    ap.add_argument("--out", default="themes")
    ap.add_argument("--copy", action="store_true")
    args = ap.parse_args()

    themes = json.loads(Path(args.themes).read_text(encoding="utf-8"))
    notes_root = Path(args.notes); out_root = Path(args.out); out_root.mkdir(parents=True, exist_ok=True)

    md_files = list(notes_root.rglob("*.md"))
    for md in md_files:
        meta = read_meta(md)
        fields = " ".join([meta.get("title",""), " ".join(meta.get("tags") or []), md.read_text(encoding="utf-8", errors="ignore")])
        for theme, words in themes.items():
            if words and matches_theme(fields, words):
                tdir = out_root / theme; tdir.mkdir(parents=True, exist_ok=True)
                target = tdir / md.name
                if args.copy: shutil.copy2(md, target)
                else:
                    try:
                        if target.exists(): target.unlink()
                        os.symlink(md.resolve(), target)
                    except OSError:
                        shutil.copy2(md, target)

    print(f"[OK] Themed folders created in {out_root}")

if __name__ == "__main__":
    main()
