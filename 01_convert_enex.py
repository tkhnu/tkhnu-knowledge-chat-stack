#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import argparse, base64, hashlib, re
from pathlib import Path
from datetime import datetime
from xml.etree import ElementTree as ET
import yaml

def parse_date(s):
    if not s: return None
    try:
        if "T" in s and s.endswith("Z") and len(s) >= 16:
            dt = datetime.strptime(s[:15], "%Y%m%dT%H%M%S")
            return dt.isoformat()
    except Exception: pass
    try: return datetime.fromisoformat(s.replace("Z","")).isoformat()
    except Exception: return None

def slugify(text, max_len=80):
    text = re.sub(r"\s+", "-", (text or "untitled").strip().lower())
    text = re.sub(r"[^a-z0-9\-_]+", "", text)
    return text[:max_len] or "untitled"

def html_to_markdown(enml):
    s = (enml or "").replace("\r\n","\n")
    s = re.sub(r"^<\?xml.*?\?>","", s.strip(), flags=re.DOTALL)
    s = re.sub(r"</?en-note[^>]*>", "", s, flags=re.IGNORECASE)
    for i in range(6,0,-1):
        s = re.sub(rf"<h{i}[^>]*>(.*?)</h{i}>", lambda m: "#"*i+" "+m.group(1)+"\n\n", s, flags=re.IGNORECASE|re.DOTALL)
    s = re.sub(r"<br[^>]*>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"</p>", "\n\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<p[^>]*>", "", s, flags=re.IGNORECASE)
    s = re.sub(r"</div>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<div[^>]*>", "", s, flags=re.IGNORECASE)
    s = re.sub(r"<li[^>]*>(.*?)</li>", r"- \1\n", s, flags=re.IGNORECASE|re.DOTALL)
    s = re.sub(r"</?ul[^>]*>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"</?ol[^>]*>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<b[^>]*>(.*?)</b>", r"**\1**", s, flags=re.IGNORECASE|re.DOTALL)
    s = re.sub(r"<strong[^>]*>(.*?)</strong>", r"**\1**", s, flags=re.IGNORECASE|re.DOTALL)
    s = re.sub(r"<i[^>]*>(.*?)</i>", r"*\1*", s, flags=re.IGNORECASE|re.DOTALL)
    s = re.sub(r"<em[^>]*>(.*?)</em>", r"*\1*", s, flags=re.IGNORECASE|re.DOTALL)
    s = re.sub(r"<code[^>]*>(.*?)</code>", r"`\1`", s, flags=re.IGNORECASE|re.DOTALL)
    s = re.sub(r"<pre[^>]*>(.*?)</pre>", lambda m: "\n```\n"+m.group(1).strip()+"\n```\n\n", s, flags=re.IGNORECASE|re.DOTALL)
    s = re.sub(r"<a[^>]*href=['\"](.*?)['\"][^>]*>(.*?)</a>", r"[\2](\1)", s, flags=re.IGNORECASE|re.DOTALL)
    s = re.sub(r"<[^>]+>", "", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()+"\n"; return s

def convert_enex(enex_path: Path, out_dir: Path, by_notebook=False):
    out_dir.mkdir(parents=True, exist_ok=True)
    root = ET.parse(enex_path).getroot()
    for note in root.findall("note"):
        title = (note.findtext("title") or "Untitled").strip()
        created = parse_date(note.findtext("created"))
        updated = parse_date(note.findtext("updated"))
        tags = [t.text for t in note.findall("tag") if t is not None and t.text]
        attrs = note.find("note-attributes")
        notebook = attrs.findtext("notebook") if attrs is not None else None
        source_url = attrs.findtext("source-url") if attrs is not None else None

        content_xml = note.findtext("content") or ""
        res_map = {}
        for res in note.findall("resource"):
            data_el = res.find("data")
            if data_el is None or (data_el.text is None): continue
            b = base64.b64decode(data_el.text.encode("utf-8"))
            md5 = hashlib.md5(b).hexdigest()
            mime = (res.findtext("mime") or "application/octet-stream").lower()
            ext = {"image/png":"png","image/jpeg":"jpg","image/jpg":"jpg","image/gif":"gif","application/pdf":"pdf"}.get(mime, mime.split("/")[-1][:6] or "bin")
            fn = res.find("resource-attributes/file-name")
            fname = fn.text if fn is not None and fn.text else f"res-{md5}.{ext}"
            res_map[md5] = (fname, b)

        def media_replace(m):
            h = m.group(1).lower()
            if h in res_map:
                fname, _ = res_map[h]
                if fname.lower().split(".")[-1] in ("png","jpg","jpeg","gif","webp","bmp","svg"):
                    return f"![](_resources/{fname})"
                return f"[attachment: {fname}](_resources/{fname})"
            return ""

        content_xml = re.sub(r"<en-media[^>]*hash=['\"]([0-9a-fA-F]+)['\"][^>]*/?>", media_replace, content_xml)
        md = html_to_markdown(content_xml)

        base_dir = out_dir / (slugify(notebook) if (by_notebook and notebook) else "")
        base_dir.mkdir(parents=True, exist_ok=True)
        res_dir = base_dir / "_resources"; res_dir.mkdir(parents=True, exist_ok=True)

        fpath = base_dir / f"{slugify(title)}.md"
        fm = {"source":"evernote","title":title,"created":created,"updated":updated or created,"tags":tags,"notebook":notebook,"source_url":source_url}
        with open(fpath, "w", encoding="utf-8") as f:
            f.write("---\n"); yaml.safe_dump(fm, f, sort_keys=False, allow_unicode=True); f.write("---\n\n"); f.write(md)
        for _,(fname,b) in res_map.items(): (res_dir/fname).write_bytes(b)
        print(f"[OK] {enex_path.name} → {fpath} (+{len(res_map)} resources)")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="in_path", required=True)
    ap.add_argument("--out", dest="out_dir", required=True)
    ap.add_argument("--by-notebook", action="store_true")
    args = ap.parse_args()
    in_path, out_dir = Path(args.in_path), Path(args.out_dir)
    if in_path.is_file():
        convert_enex(in_path, out_dir, by_notebook=args.by_notebook)
    else:
        for enex in in_path.rglob("*.enex"):
            convert_enex(enex, out_dir, by_notebook=args.by_notebook)

if __name__ == "__main__":
    main()
