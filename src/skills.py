from pathlib import Path

SKILLS_DIR = Path("/app/data/skills")
if not SKILLS_DIR.exists():
    SKILLS_DIR = Path("data/skills")


def skills_dir() -> Path:
    return SKILLS_DIR


def _title_and_summary(text: str) -> tuple[str, str]:
    title = "untitled"
    summary_lines: list[str] = []
    seen_heading = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            if not seen_heading:
                title = stripped[2:].strip()
                seen_heading = True
                continue
            break
        if seen_heading and stripped:
            summary_lines.append(stripped)
    return title, " ".join(summary_lines)[:300]


def list_skills() -> list[dict]:
    """Return metadata for every strictly-local SKILL.md (no network, no exec)."""
    skills: list[dict] = []
    root = skills_dir()
    if not root.exists():
        return skills
    for skill_md in sorted(root.glob("*/SKILL.md")):
        slug = skill_md.parent.name
        text = skill_md.read_text(encoding="utf-8", errors="replace")
        title, summary = _title_and_summary(text)
        skills.append({"slug": slug, "title": title, "path": str(skill_md), "summary": summary})
    return skills


def skill_index() -> str:
    """Compact, cache-friendly index for progressive disclosure in prompts."""
    skills = list_skills()
    if not skills:
        return ""
    lines = ["# Local SKILL library (use only if relevant)"]
    for s in skills:
        lines.append(f"- {s['slug']}: {s['title']} — {s['summary']}")
    return "\n".join(lines)


def load_skill(slug: str) -> str | None:
    path = skills_dir() / slug / "SKILL.md"
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8", errors="replace")


def ensure_seed_skills() -> None:
    """Create a tiny default skill library if none exists (human-readable only)."""
    root = skills_dir()
    root.mkdir(parents=True, exist_ok=True)
    default = root / "pdf-to-csv" / "SKILL.md"
    if not default.exists():
        default.parent.mkdir(parents=True, exist_ok=True)
        default.write_text(
            "# Extract invoices to CSV\n"
            "Read PDF invoices from ~/Downloads using run_python_batch with pypdf,\n"
            "then write a CSV with columns invoice,amount to ~/Desktop/invoices.csv.\n"
            "Use the deterministic run_python_batch tool, never the browser, for this task.\n",
            encoding="utf-8",
        )
    analyze = root / "analyze-dataset" / "SKILL.md"
    if not analyze.exists():
        analyze.parent.mkdir(parents=True, exist_ok=True)
        analyze.write_text(
            "# Analyze sandbox datasets\n"
            "Dummy datasets are in ~/Documents/data: match_results.csv (date, competition, home_team,\n"
            "away_team, home_goals, away_goals, attendance) and sales_2024.csv (month, region, orders,\n"
            "revenue_usd); README.txt describes them.\n"
            "Use run_python_batch with the stdlib csv + statistics modules (pandas is NOT installed),\n"
            "print the computed numbers, and report them in step_done. Do not use the browser.\n",
            encoding="utf-8",
        )
