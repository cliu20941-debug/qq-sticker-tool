#!/usr/bin/env python3
"""QQ 表情包搜集 + 回复工具（本地，零依赖）

配合 NapCat / OneBot 11 使用：
- collect：从 OneBot 消息事件 JSON 里搜集表情包
  * image 段（图片表情包）→ 下载入库，按 sha256 去重
  * mface 段（商城表情）→ 存 emoji_id/package_id，可原样回发为原生表情
  * face 段（系统/超级表情）→ 存 id，可原样回发
  * image 段若带 emoji_id（商城表情伪装）→ 还原为 mface 记录，不当普通图片
- import-dir：把已有图片目录导入图库
- list：列图库（可按标签过滤）
- pick：按心情/关键词挑一张，输出可直接塞进 send_private_msg 的 message 段 JSON
- echo：把一条事件里的表情原样合成回复段 JSON

不持有任何 token/密码；发送动作由调用方（浏览器 NapCat WebUI / OneBot API）完成。
"""
import argparse, hashlib, json, os, random, re, shutil, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LIB = ROOT / "library"
INDEX = ROOT / "index.json"
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
MAX_BYTES = 8 * 1024 * 1024

MOODS = {
    "开心": ["开心", "哈哈", "笑", "happy", "可爱", "cute"],
    "安慰": ["安慰", "抱抱", "难过", "哭", "hug", "sad"],
    "喜欢": ["喜欢", "爱", "心", "love", "heart"],
    "惊讶": ["惊讶", "哇", "surprise", "wow"],
    "晚安": ["晚安", "睡", "night", "sleep"],
    "加油": ["加油", "努力", "fight"],
}

def load_index():
    if INDEX.exists():
        return json.loads(INDEX.read_text(encoding="utf-8"))
    return {"stickers": []}

def save_index(idx):
    INDEX.write_text(json.dumps(idx, ensure_ascii=False, indent=2), encoding="utf-8")

def sha256_bytes(b): return hashlib.sha256(b).hexdigest()

def add_record(idx, rec):
    key = rec.get("sha256") or rec.get("emoji_id") or f"face:{rec.get('face_id')}"
    for old in idx["stickers"]:
        oldkey = old.get("sha256") or old.get("emoji_id") or f"face:{old.get('face_id')}"
        if oldkey == key:
            for t in rec.get("tags", []):
                if t not in old.setdefault("tags", []): old["tags"].append(t)
            return old, False
    idx["stickers"].append(rec)
    return rec, True

def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": "qq-sticker-tool/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES: raise ValueError("图片超过 8MB，跳过")
    return data

def ext_from(url, data):
    m = re.search(r"\.(png|jpe?g|gif|webp)(?:\?|$)", url, re.I)
    if m: return "." + m.group(1).lower().replace("jpeg", "jpg")
    if data[:8] == b"\x89PNG\r\n\x1a\n": return ".png"
    if data[:3] == b"\xff\xd8\xff": return ".jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"): return ".gif"
    if data[:4] == b"RIFF": return ".webp"
    return None

def segments_of(event):
    msg = event.get("message") or event.get("raw_message") or []
    if isinstance(msg, str): return []  # CQ 码字符串不解析，避免误收
    return [s for s in msg if isinstance(s, dict)]

def collect(event, tags, download_images=True):
    idx = load_index(); LIB.mkdir(exist_ok=True)
    added, skipped = [], []
    for seg in segments_of(event):
        t, d = seg.get("type"), seg.get("data") or {}
        # 商城表情伪装成 image 段：带 emoji_id → 还原 mface
        if t == "mface" or (t == "image" and d.get("emoji_id")):
            rec = {"kind": "mface", "emoji_id": str(d.get("emoji_id", "")),
                   "emoji_package_id": str(d.get("emoji_package_id", "")),
                   "key": d.get("key", ""), "summary": d.get("summary", ""), "tags": tags}
            if rec["emoji_id"]:
                r, new = add_record(idx, rec); (added if new else skipped).append(r)
        elif t == "face":
            rec = {"kind": "face", "face_id": str(d.get("id", "")), "tags": tags}
            if rec["face_id"]:
                r, new = add_record(idx, rec); (added if new else skipped).append(r)
        elif t == "image" and download_images:
            url = d.get("url") or ""
            if not url.startswith("http"): skipped.append({"kind": "image", "reason": "无直链"}); continue
            try:
                data = download(url); ext = ext_from(url, data)
                if not ext: skipped.append({"kind": "image", "reason": "不是图片"}); continue
                h = sha256_bytes(data); name = h[:16] + ext
                (LIB / name).write_bytes(data)
                rec = {"kind": "image", "file": f"library/{name}", "sha256": h,
                       "summary": d.get("summary", ""), "tags": tags}
                r, new = add_record(idx, rec); (added if new else skipped).append(r)
            except Exception as e:
                skipped.append({"kind": "image", "reason": str(e)})
    save_index(idx)
    return {"added": len(added), "skipped": len(skipped), "total": len(idx["stickers"])}

def import_dir(path, tags):
    idx = load_index(); LIB.mkdir(exist_ok=True); n = 0
    for p in sorted(Path(path).iterdir()):
        if p.suffix.lower() not in IMG_EXT or not p.is_file(): continue
        data = p.read_bytes(); h = sha256_bytes(data)
        name = h[:16] + p.suffix.lower()
        if not (LIB / name).exists(): shutil.copyfile(p, LIB / name)
        _, new = add_record(idx, {"kind": "image", "file": f"library/{name}",
                                  "sha256": h, "summary": p.stem, "tags": tags})
        n += bool(new)
    save_index(idx)
    return {"imported": n, "total": len(idx["stickers"])}

def segment_for(rec):
    if rec["kind"] == "mface":
        return {"type": "mface", "data": {"emoji_id": rec["emoji_id"],
                "emoji_package_id": rec.get("emoji_package_id", ""), "key": rec.get("key", "")}}
    if rec["kind"] == "face":
        return {"type": "face", "data": {"id": rec["face_id"]}}
    return {"type": "image", "data": {"file": str((ROOT / rec["file"]).resolve())}}

def pick(query="", mood=""):
    idx = load_index(); pool = idx["stickers"]
    if not pool: return None
    words = list(MOODS.get(mood, [])) + ([query] if query else [])
    if words:
        matched = [r for r in pool if any(w.lower() in " ".join(r.get("tags", []) + [r.get("summary", "")]).lower() for w in words)]
        if matched: pool = matched
    rec = random.choice(pool)
    return {"sticker": rec, "message_segment": segment_for(rec)}

def echo(event):
    segs = []
    for seg in segments_of(event):
        t, d = seg.get("type"), seg.get("data") or {}
        if t == "mface" or (t == "image" and d.get("emoji_id")):
            segs.append({"type": "mface", "data": {"emoji_id": str(d.get("emoji_id", "")),
                         "emoji_package_id": str(d.get("emoji_package_id", "")), "key": d.get("key", "")}})
        elif t == "face":
            segs.append({"type": "face", "data": {"id": str(d.get("id", ""))}})
        elif t == "image" and (d.get("url") or "").startswith("http"):
            segs.append({"type": "image", "data": {"file": d["url"]}})
    return segs[:30]

def main():
    ap = argparse.ArgumentParser(description="QQ 表情包搜集+回复工具")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect"); c.add_argument("event_json"); c.add_argument("--tags", default="")
    i = sub.add_parser("import-dir"); i.add_argument("path"); i.add_argument("--tags", default="可爱,cute")
    l = sub.add_parser("list"); l.add_argument("--tag", default="")
    p = sub.add_parser("pick"); p.add_argument("--mood", default=""); p.add_argument("--query", default="")
    e = sub.add_parser("echo"); e.add_argument("event_json")
    a = ap.parse_args()
    tags = [t for t in a.tags.split(",") if t] if hasattr(a, "tags") else []
    if a.cmd == "collect":
        ev = json.loads(Path(a.event_json).read_text(encoding="utf-8")) if a.event_json != "-" else json.load(sys.stdin)
        print(json.dumps(collect(ev, tags), ensure_ascii=False))
    elif a.cmd == "import-dir":
        print(json.dumps(import_dir(a.path, tags), ensure_ascii=False))
    elif a.cmd == "list":
        idx = load_index()
        rows = [r for r in idx["stickers"] if not a.tag or a.tag in r.get("tags", [])]
        print(json.dumps({"count": len(rows), "stickers": rows}, ensure_ascii=False, indent=2))
    elif a.cmd == "pick":
        print(json.dumps(pick(a.query, a.mood), ensure_ascii=False, indent=2))
    elif a.cmd == "echo":
        ev = json.loads(Path(a.event_json).read_text(encoding="utf-8"))
        print(json.dumps(echo(ev), ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
