#!/usr/bin/env python3
"""Assign each skill one category by weighted keyword match on name + description.
Input: ../data/skills_raw.jsonl  Output: ../data/skills.json (array) + categories summary printed.
"""
import collections
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")

CATS = {
    "Design & UI": ["design", "ui ", "ux", "figma", "css", "tailwind", "layout", "typography", "brand", "landing page",
                    "frontend", "front-end", "component", "illustration", "canvas", "mockup", "wireframe"],
    "Marketing & Sales": ["marketing", "seo", "sales", "campaign", "ads", "advertis", "copywriting", "social media",
                          "email sequence", "growth", "conversion", "lead", "crm", "brand voice", "newsletter", "pricing"],
    "Data & Analytics": ["data", "analytics", "sql", "pandas", "dashboard", "chart", "visualization", "dataset",
                         "statistic", "spreadsheet", "excel", "csv", "bigquery", "finance", "financial", "stock", "trading"],
    "Research & Writing": ["research", "writing", "write ", "article", "blog", "essay", "summar", "paper", "citation",
                           "literature", "report", "editor", "translate", "translation", "content"],
    "Documents & Office": ["pdf", "docx", "word document", "powerpoint", "pptx", "slides", "presentation", "xlsx",
                           "document", "notion", "obsidian", "notes", "meeting", "minutes", "calendar"],
    "DevOps & Cloud": ["docker", "kubernetes", "k8s", "terraform", "aws", "azure", "gcp", "cloud", "deploy", "ci/cd",
                       "pipeline", "devops", "infrastructure", "serverless", "cloudflare", "vercel", "nginx", "linux"],
    "Security": ["security", "vulnerab", "pentest", "exploit", "malware", "threat", "forensic", "audit", "owasp",
                 "secret", "encryption", "reverse engineer", "ctf", "cve", "c2 ", "command and control", "incident response", "siem", "phishing", "ransomware", "red team", "detection"],
    "AI & Agents": ["agent", "llm", "prompt", "claude", "codex", "mcp", "rag", "embedding", "model", "hook", "subagent",
                    "memory", "orchestrat", "workflow", "skill", "plugin", "openai", "gemini", "claude code", "nanoclaw"],
    "Media & Creative": ["video", "audio", "image", "music", "podcast", "animation", "photo", "voice", "speech",
                         "3d", "game", "remotion", "ffmpeg", "youtube", "film", "subtitle", "motion", "animat", "creative", "art "],
    "Business & Productivity": ["business", "startup", "strategy", "product manage", "roadmap", "okr", "hiring",
                                "recruit", "legal", "contract", "compliance", "project manage", "productivity",
                                "team", "board", "investor", "operations", "customer support", "hr ", "gmail", "email", "inbox", "organize", "file organizer", "interview", "planning"],
    "Development": ["code", "coding", "test", "debug", "refactor", "api", "git", "python", "typescript", "javascript",
                    "react", "node", "rust", "golang", "java", "backend", "database", "postgres", "review", "lint",
                    "build", "framework", "developer", "software", "programming", "bug", "pull request", "commit"],
}
# tie-break priority: specific domains first, broad ones (AI, Development) last
ORDER = ["Security", "Marketing & Sales", "Design & UI", "Data & Analytics", "Documents & Office", "Media & Creative",
         "DevOps & Cloud", "Research & Writing", "Business & Productivity", "AI & Agents", "Development"]


WEIGHT = {"Development": 0.5, "AI & Agents": 0.6, "Research & Writing": 0.8}


def score(text, kws, cat=None):
    return sum(1 for k in kws if k in text) * WEIGHT.get(cat, 1.5)


def categorize(s):
    name = s["name"].lower().replace("-", " ").replace("_", " ")
    text = (name + " " + name + " " + s["description"].lower())  # name counts double
    best, best_sc = "Other", 0
    for c in ORDER:
        sc = score(text, CATS[c], c)
        if sc > best_sc:
            best, best_sc = c, sc
    return best


def main():
    skills = [json.loads(l) for l in open(os.path.join(DATA, "skills_raw.jsonl"), encoding="utf-8")]
    # the site shows licensed skills from popular repos; skills_raw.jsonl keeps everything collected
    skills = [s for s in skills if s["license"] not in (None, "NOASSERTION")]
    skills = sorted(skills, key=lambda s: -s["stars"])[:100_000]  # the site shows the 100k most popular; skills.js must stay under GitHub's 100 MB
    for s in skills:
        s["category"] = categorize(s)
    cnt = collections.Counter(s["category"] for s in skills)
    for c, n in cnt.most_common():
        print(f"{c:26s} {n}")
    json.dump(skills, open(os.path.join(DATA, "skills.json"), "w", encoding="utf-8"), ensure_ascii=False)
    # same data as a plain script, so site/index.html also works when opened straight from disk (file://)
    with open(os.path.join(DATA, "skills.js"), "w", encoding="utf-8") as fh:
        fh.write("window.SKILLS_DATA=" + json.dumps([{**s, "description": s["description"][:200]} for s in skills],  # shorter text: the page loads ~20% less
                                                  ensure_ascii=False, separators=(",", ":")) + ";\n")


if __name__ == "__main__":
    main()
