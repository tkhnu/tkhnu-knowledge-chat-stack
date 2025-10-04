#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse, json, re
from pathlib import Path
from datetime import datetime
import yaml

def slugify(text: str, max_len: int = 80) -> str:
    import re
    text = re.sub(r"\s+", "-", (text or "untitled").strip().lower())
    text = re.sub(r"[^a-z0-9\-_]+", "", text)
    return text[:max_len] or "untitled"

def find_json_array(html: str) -> list:
    m = re.search(r"var\s+jsonData\s*=\s*(\[\s*{.*?}\s*\]);", html, flags=re.DOTALL)
    if not m: raise RuntimeError("Could not locate jsonData array in HTML export.")
    return json.loads(m.group(1))

def flatten_messages(mapping: dict) -> list:
    msgs = []
    for _id, node in mapping.items():
        m = node.get("message")
        if not m: continue
        role = (m.get("author", {}) or {}).get("role") or "unknown"
        created = m.get("create_time")
        try: created_iso = datetime.utcfromtimestamp(created).isoformat() if created else None
        except Exception: created_iso = None
        content = m.get("content") or {}; text = ""
        if isinstance(content, dict):
            parts = content.get("parts")
            text = "\n\n".join(str(p) for p in parts if p) if isinstance(parts, list) else str(content)
        elif isinstance(content, list):
            text = "\n\n".join(str(p) for p in content if p)
        else:
            text = str(content)
        msgs.append({"id": _id, "role": role, "created": created_iso, "text": text.strip()})
    msgs.sort(key=lambda x: (x["created"] or "", x["id"])); return msgs

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="in_path", required=True)
    ap.add_argument("--out", dest="out_dir", required=True)
    ap.add_argument("--jsonl", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    html = Path(args.in_path).read_text(encoding="utf-8", errors="ignore")
    data = find_json_array(html)
    jsonl_f = open(out_dir / "chatgpt_conversations.jsonl", "w", encoding="utf-8") if args.jsonl else None

    for i, convo in enumerate(data, start=1):
        title = (convo.get("title") or f"Conversation {i}").strip()
        created = convo.get("create_time")
        try: created_iso = datetime.utcfromtimestamp(created).isoformat() if created else None
        except Exception: created_iso = None
        messages = flatten_messages(convo.get("mapping") or {})
        slug = slugify(title); md_path = out_dir / f"{str(i).zfill(3)}_{slug}.md"
        fm = {"source":"chatgpt","title":title,"created":created_iso,"updated":messages[-1]["created"] if messages else created_iso,"tags":[]}
        with open(md_path, "w", encoding="utf-8") as f:
            f.write("---\n"); yaml.safe_dump(fm, f, sort_keys=False, allow_unicode=True); f.write("---\n\n")
            for m in messages:
                role, ts, text = m["role"], m["created"] or "", m["text"]
                if text:
                    f.write(f"### {role}  \n")
                    if ts: f.write(f"*{ts}*\n\n")
                    f.write(text + "\n\n")
        if jsonl_f: jsonl_f.write(json.dumps({"title": title, "created": created_iso, "messages": messages}, ensure_ascii=False) + "\n")
        print(f"[OK] {title} → {md_path} ({len(messages)} messages)")

    if jsonl_f: jsonl_f.close()

if __name__ == "__main__":
    main()
