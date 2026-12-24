#!/usr/bin/env python3
"""List open (non-archived) Claude Desktop code sessions with their sidebar section.

Usage: python3 -I claude_sessions.py [--prs] [--all]
  --prs  also look up the live state of every PR a session touched (needs `gh`)
  --all  include archived sessions

Reads Claude Desktop's own files, read-only. Sections are not in the session files:
they live in the app's Local Storage (leveldb, snappy-compressed), key `dframe-store`.
We decode a temporary copy and delete it afterwards.
"""
import datetime, glob, json, os, shutil, struct, subprocess, sys, tempfile

APP = os.path.expanduser("~/Library/Application Support/Claude")


def varint(b, i):
    r = s = 0
    while True:
        c = b[i]; i += 1
        r |= (c & 0x7F) << s
        if c < 0x80:
            return r, i
        s += 7


def snappy(b):
    _, i = varint(b, 0)
    out = bytearray()
    while i < len(b):
        t = b[i]; i += 1
        k = t & 3
        if k == 0:
            n = t >> 2
            if n >= 60:
                nb = n - 59
                n = int.from_bytes(b[i:i + nb], "little"); i += nb
            n += 1
            out += b[i:i + n]; i += n
        else:
            if k == 1:
                n = ((t >> 2) & 7) + 4; off = ((t >> 5) << 8) | b[i]; i += 1
            elif k == 2:
                n = (t >> 2) + 1; off = int.from_bytes(b[i:i + 2], "little"); i += 2
            else:
                n = (t >> 2) + 1; off = int.from_bytes(b[i:i + 4], "little"); i += 4
            for _ in range(n):
                out.append(out[-off])
    return bytes(out)


def block(data, off, size):
    blk = data[off:off + size]
    return snappy(blk) if data[off + size] == 1 else blk


def entries(blk):
    nrest = struct.unpack("<I", blk[-4:])[0]
    end = len(blk) - 4 - 4 * nrest
    i, key = 0, b""
    while i < end:
        sh, i = varint(blk, i); ns, i = varint(blk, i); vl, i = varint(blk, i)
        key = key[:sh] + blk[i:i + ns]; i += ns
        yield key, blk[i:i + vl]; i += vl


def read_ldb(path):
    data = open(path, "rb").read()
    foot = data[-48:]
    _, i = varint(foot, 0); _, i = varint(foot, i)
    ioff, i = varint(foot, i); isz, i = varint(foot, i)
    for _, h in entries(block(data, ioff, isz)):
        off, j = varint(h, 0); sz, j = varint(h, j)
        yield from entries(block(data, off, sz))


def read_log(path):
    data, pos, cur, recs = open(path, "rb").read(), 0, b"", []
    while pos + 7 <= len(data):
        left = 32768 - pos % 32768
        if left < 7:
            pos += left; continue
        ln = struct.unpack("<H", data[pos + 4:pos + 6])[0]; t = data[pos + 6]
        payload = data[pos + 7:pos + 7 + ln]; pos += 7 + ln
        if t == 1: recs.append(payload)
        elif t == 2: cur = payload
        elif t == 3: cur += payload
        elif t == 4: recs.append(cur + payload); cur = b""
    for r in recs:
        seq = struct.unpack("<Q", r[:8])[0]; cnt = struct.unpack("<I", r[8:12])[0]; i = 12
        for n in range(cnt):
            if i >= len(r): break
            typ = r[i]; i += 1
            kl, i = varint(r, i); k = r[i:i + kl]; i += kl
            if typ == 1:
                vl, i = varint(r, i); v = r[i:i + vl]; i += vl
                yield k + struct.pack("<Q", ((seq + n) << 8) | 1), v
            else:
                yield k + struct.pack("<Q", ((seq + n) << 8)), None


def sidebar_groups():
    """Return ({group_id: name}, {session_id: group_id}) from the app's dframe-store."""
    tmp = tempfile.mkdtemp()
    try:
        src = os.path.join(APP, "Local Storage", "leveldb")
        for f in os.listdir(src):
            shutil.copy(os.path.join(src, f), tmp)
        latest = {}
        for f in sorted(glob.glob(tmp + "/*.ldb")) + sorted(glob.glob(tmp + "/*.log")):
            it = read_ldb(f) if f.endswith(".ldb") else read_log(f)
            for ik, v in it:
                uk, tag = ik[:-8], struct.unpack("<Q", ik[-8:])[0]
                if uk not in latest or latest[uk][0] < tag >> 8:
                    latest[uk] = (tag >> 8, tag & 0xFF, v)
        for uk, (_, typ, v) in latest.items():
            if typ == 1 and v and uk.endswith(b"dframe-store"):
                txt = v[1:].decode("latin1") if v[:1] == b"\x01" else v[1:].decode("utf-16le", "replace")
                scope = next(iter(json.loads(txt)["state"]["customGroupsByScope"].values()))
                names = {g["id"]: g["name"] for g in scope["groups"]}
                assign = {k.split(":", 1)[-1]: g for k, g in scope["assignments"].items()}
                return names, assign
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {}, {}


def main():
    want_prs, show_all = "--prs" in sys.argv, "--all" in sys.argv
    names, assign = sidebar_groups()
    sessions = []
    for f in glob.glob(APP + "/claude-code-sessions/*/*/local_*.json"):
        j = json.load(open(f))
        if show_all or not j.get("isArchived"):
            sessions.append(j)
    sessions.sort(key=lambda j: -j.get("lastActivityAt", 0))
    pr_state = {}
    if want_prs:
        for j in sessions:
            for p in j.get("prs") or []:
                key = (p["repo"], p["prNumber"])
                if key not in pr_state:
                    r = subprocess.run(["gh", "pr", "view", str(key[1]), "-R", key[0], "--json", "state,isDraft",
                                        "--jq", '.state + (if .isDraft then "/draft" else "" end)'],
                                       capture_output=True, text=True)
                    pr_state[key] = r.stdout.strip() or "?"
    for j in sessions:
        s = j.get("postTurnSummary") or {}
        when = datetime.datetime.fromtimestamp(j["lastActivityAt"] / 1000).strftime("%m-%d %H:%M")
        prs = " ".join(f"#{p['prNumber']}:{pr_state.get((p['repo'], p['prNumber']), '')}".rstrip(":")
                       for p in j.get("prs") or [])
        link = f"claude://code/continue?session={j['sessionId']}"
        print(" | ".join([
            names.get(assign.get(j["sessionId"]), "(no section)"), when, j["title"], j["sessionId"][-8:],
            s.get("status_category", "-"), (s.get("status_detail") or "")[:120],
            ("NEEDS: " + s["needs_action"][:100]) if s.get("needs_action") else "",
            prs, "ARCHIVED" if j.get("isArchived") else "", link]))


if __name__ == "__main__":
    main()
