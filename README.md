# SkillGalaxy

Agent skills (`SKILL.md`) from public GitHub repositories, shown as an interactive 3D galaxy.

**Open it:** https://sc4mspirit.github.io/SkillGalaxy/

Only skills from repositories with a recognised licence are listed. Each entry links to its source;
names and descriptions belong to their authors and stay under the licence of that repository.
Stars are counted per repository, not per skill.

## Layout

- `site/index.html` - the whole app (WebGL galaxy, search and filters, panels)
- `data/skills.js` - the data the site loads, written by `scripts/categorize.py`
- `data/skills_raw.jsonl` - everything collected so far
- `scripts/collect.py` - collector: `python3 -I collect.py <new_skills> <max_per_repo>`
- `scripts/categorize.py` - keyword-based categories

## Updating the data

Run the **Collect skills** workflow in the Actions tab. It collects in the cloud, commits the data and rebuilds the site.
