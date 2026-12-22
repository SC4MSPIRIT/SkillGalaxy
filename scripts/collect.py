#!/usr/bin/env python3
"""SkillGalaxy collector: finds GitHub repos with agent skills, extracts SKILL.md metadata.

Usage: python3 -I collect.py <new_skills_to_add> <max_per_repo>  (resumes: skips already scanned repos, appends)
Output: ../data/skills_raw.jsonl (one skill per line), ../data/repos.json
"""
import collections
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
WORK = "/tmp/skillweb_clones"
TARGET = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
PER_REPO = int(sys.argv[2]) if len(sys.argv) > 2 else 30
FULL = "full" in sys.argv[3:]  # every licensed repo with MIN_STARS+, not only keyword matches
MIN_STARS = 0  # licence is the only requirement
MAX_REPO_KB = 3_000_000  # sparse checkout keeps big repos cheap

QUERIES = [
    "topic:agent-skills",
    "topic:claude-skills",
    "topic:claude-code-skills",
    "topic:skills topic:claude",
    "topic:agent-skill",
    "topic:skill-md",
    "topic:codex-skills",
    "awesome claude skills in:name,description",
    "SKILL.md in:readme claude skills",
    "topic:claude-code topic:skills",
    "topic:mcp topic:skills",
    "topic:ai-agents topic:skills",
    "agent skills in:name,description",
    "claude code skills in:name,description",
    "claude skills collection in:readme",
    "path:skills filename:SKILL.md",
    "topic:openclaw-skills",
    "topic:anthropic-skills",
    "topic:cursor-skills",
    "topic:gemini-cli-skills",
    f"skills in:name,description,readme stars:>={MIN_STARS}",
    f"claude stars:>={MIN_STARS}",
    f"agent stars:>={MIN_STARS}",
    f"mcp stars:>={MIN_STARS}",
    f"llm stars:>={MIN_STARS}",
    f"codex stars:>={MIN_STARS}",
]
# GitHub returns at most 1000 results per query, so slice broad terms by star ranges to reach more popular repos
QUERIES += [f"{t} in:name,description,readme stars:{r}"
            for r in ("1000..1500", "1500..2500", "2500..5000", "5000..15000", ">15000")
            for t in ("ai", "agent", "cli", "sdk", "framework", "developer")]
# smaller repos: the same skill searches, sliced by stars to get past the 1000-result cap
QUERIES += [f"{q} stars:{r}"
            for r in ("201..999", "51..200", "11..50", "4..10", "0..3")
            for q in ("topic:agent-skills", "topic:claude-skills", "topic:claude-code-skills", "topic:codex-skills",
                      "claude skills in:name,description", "agent skills in:name,description")]


def _token():
    try:
        return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


TOKEN = _token()  # authenticated search: 30 req/min instead of 10


def api(url):
    h = {"Accept": "application/vnd.github+json", "User-Agent": "skillgalaxy"}
    if TOKEN:
        h["Authorization"] = "Bearer " + TOKEN
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def record(r):
    return {
        "repo": r["full_name"],
        "stars": r["stargazers_count"],
        "branch": r["default_branch"],
        "license": (r.get("license") or {}).get("spdx_id"),
        "pushed": r.get("pushed_at"),
        "size_kb": r["size"],
        "desc": r.get("description"),
    }


def search(q, page):
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": q, "sort": "stars", "order": "desc", "per_page": 100, "page": page})
    for attempt in range(8):
        try:
            d = api(url)
            time.sleep(2.2)  # search limit: 30/min
            return d
        except Exception as e:  # noqa: BLE001
            print("search retry", q, page, e, flush=True)
            time.sleep(30 * (attempt + 1))
    raise RuntimeError(f"search keeps failing: {q} page {page}")


def discover_all(lo=max(MIN_STARS, 1000), hi=1_000_000):
    """GitHub returns at most 1000 results per query, so split the star range until each slice fits."""
    repos, ranges, expected = {}, [(lo, hi)], None
    while ranges:
        a, b = ranges.pop()
        q = f"stars:{a}..{b}"
        d = search(q, 1)
        total = d["total_count"]
        expected = total if expected is None else expected
        if total > 1000 and a < b:
            mid = min(max(int((a * b) ** 0.5), a), b - 1)
            ranges += [(a, mid), (mid + 1, b)]
            continue
        for page in range(1, 11):
            if page > 1:
                d = search(q, page)
            for r in d["items"]:
                if not (r.get("fork") or r.get("archived") or r["size"] > MAX_REPO_KB):
                    repos[r["full_name"]] = record(r)
            if page * 100 >= total:
                break
        print("range", q, total, "-> repos", len(repos), "of", expected, flush=True)
    return sorted(repos.values(), key=lambda x: -x["stars"])


def discover_repos():
    repos = {}
    for q in QUERIES:
        for page in range(1, 11):
            url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
                {"q": q, "sort": "stars", "order": "desc", "per_page": 100, "page": page})
            try:
                d = api(url)
            except Exception as e:  # noqa: BLE001
                print("search fail", q, page, e, flush=True)
                time.sleep(5)
                continue
            if not d.get("items"):
                break
            for r in d.get("items", []):
                if r.get("fork") or r.get("archived") or r["size"] > MAX_REPO_KB:
                    continue
                repos[r["full_name"]] = record(r)
            time.sleep(2.2)  # search limit: 30/min
        print("queried", q, "-> repos", len(repos), flush=True)
    return sorted(repos.values(), key=lambda x: -x["stars"])


FM = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)


def parse_frontmatter(text):
    m = FM.match(text)
    if not m:
        return {}
    out, key = {}, None
    for line in m.group(1).splitlines():
        km = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if km:
            key, val = km.group(1).lower(), km.group(2).strip()
            if val in (">", "|", ">-", "|-"):
                val = ""
            out[key] = val.strip("\"'")
        elif key and line.startswith((" ", "\t")):
            out[key] = (out.get(key, "") + " " + line.strip()).strip()
    return out


GIT_ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}


def clone_and_scan(repo, retry=True):
    name = repo["repo"]
    dest = os.path.join(WORK, name.replace("/", "__"))
    shutil.rmtree(dest, ignore_errors=True)
    try:
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout",
                        f"https://github.com/{name}.git", dest], check=True, timeout=120,
                       capture_output=True, env=GIT_ENV)
        subprocess.run(["git", "-C", dest, "sparse-checkout", "set", "--no-cone", "**/SKILL.md", "**/skill.md"],
                       check=True, timeout=60, capture_output=True)
        subprocess.run(["git", "-C", dest, "checkout", "-q"], check=True, timeout=180, capture_output=True)
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(dest, ignore_errors=True)
        if retry:
            time.sleep(5)
            return clone_and_scan(repo, retry=False)
        why = (getattr(e, "stderr", b"") or b"").decode("utf-8", "ignore").strip().splitlines()[-1:]
        return name, [], f"clone fail: {type(e).__name__} {why}"
    skills = []
    for root, _, files in os.walk(dest):
        if ".git" in root.split(os.sep):
            continue
        for f in files:
            if f.lower() != "skill.md":
                continue
            p = os.path.join(root, f)
            if os.path.islink(p):  # a cloned repo must not point us at local files
                continue
            try:
                text = open(p, encoding="utf-8", errors="ignore").read(6000)
            except OSError:
                continue
            fm = parse_frontmatter(text)
            sname, sdesc = fm.get("name"), fm.get("description")
            if not sname or not sdesc or len(sdesc) < 20:
                continue
            rel = os.path.relpath(root, dest).replace(os.sep, "/")
            rel = "" if rel == "." else rel
            url = f"https://github.com/{name}/tree/{repo['branch']}/{rel}" if rel else f"https://github.com/{name}"
            skills.append({
                "id": f"{name}/{rel}" if rel else name,
                "name": sname[:80],
                "description": re.sub(r"\s+", " ", sdesc)[:400],
                "repo": name,
                "author": name.split("/")[0],
                "stars": repo["stars"],
                "license": repo["license"],
                "updated": repo["pushed"],
                "url": url,
            })
    shutil.rmtree(dest, ignore_errors=True)

    def non_ascii_ratio(t):
        return sum(ord(ch) > 127 for ch in t) / max(len(t), 1)

    # drop localized variants: same skill name inside one repo -> keep the most English description
    best = {}
    for sk in skills:
        k = sk["name"].lower()
        if k not in best or non_ascii_ratio(sk["description"]) < non_ascii_ratio(best[k]["description"]):
            best[k] = sk
    skills = sorted(best.values(), key=lambda s: s["id"])
    return name, skills[:PER_REPO], None


def main():
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    raw = os.path.join(DATA, "skills_raw.jsonl")
    old = [json.loads(l) for l in open(raw, encoding="utf-8")] if os.path.exists(raw) else []
    counts = collections.Counter(s["repo"] for s in old)
    done_repos = {r for r, n in counts.items() if n < 30 or n >= PER_REPO}  # rescan repos cut off by the old cap of 30
    prev = os.path.join(DATA, "repos.json")
    seen_file = os.path.join(DATA, "scanned.json")  # repos checked by earlier runs, including those without skills
    if os.path.exists(seen_file):
        done_repos |= set(json.load(open(seen_file)))
    known = {r["repo"]: r for r in json.load(open(prev))} if os.path.exists(prev) else {}
    known.update({r["repo"]: r for r in (discover_all() if FULL else discover_repos())})
    all_repos = sorted(known.values(), key=lambda x: -x["stars"])
    json.dump(all_repos, open(prev, "w"), ensure_ascii=False, indent=1)
    repos = [r for r in all_repos if r["repo"] not in done_repos
             and r["stars"] >= MIN_STARS and r["license"] not in (None, "NOASSERTION")]
    print("repos to scan:", len(repos), flush=True)

    seen, out, per_repo_counts = set(), [], {}
    for s in old:
        seen.add(hashlib.md5((s["name"].lower() + "|" + s["description"][:80].lower()).encode()).hexdigest())
    def save():
        everything = sorted(old + out[:TARGET], key=lambda s: -s["stars"])  # TARGET = number of NEW skills to add
        with open(raw + ".tmp", "w", encoding="utf-8") as fh:
            for s in everything:
                fh.write(json.dumps(s, ensure_ascii=False) + "\n")
        os.replace(raw + ".tmp", raw)
        with open(seen_file, "w") as fh:  # so an interrupted run resumes where it stopped
            json.dump(sorted(done_repos), fh)

    batch = 0
    i = 0
    while len(out) < TARGET and i < len(repos):
        chunk = repos[i:i + 24]
        i += 24
        with ThreadPoolExecutor(max_workers=20) as ex:
            futs = [ex.submit(clone_and_scan, r) for r in chunk]
            results = []
            for f in as_completed(futs):
                results.append(f.result())
        done_repos.update(name for name, _, err in results if not err)
        results.sort(key=lambda x: -next(r["stars"] for r in chunk if r["repo"] == x[0]))
        for name, skills, err in results:
            if err:
                print("  skip", name, err, flush=True)
            for s in skills:
                key = hashlib.md5((s["name"].lower() + "|" + s["description"][:80].lower()).encode()).hexdigest()
                if key in seen:
                    continue
                seen.add(key)
                out.append(s)
                per_repo_counts[name] = per_repo_counts.get(name, 0) + 1
        batch += 1
        if batch % 10 == 0:
            save()
        print(f"batch {batch}: repos scanned {min(i, len(repos))}/{len(repos)}, skills {len(out)}", flush=True)

    save()
    print("DONE skills:", len(old) + len(out[:TARGET]), "new:", len(out[:TARGET]), flush=True)


if __name__ == "__main__":
    main()
