import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLOSSARY_DIR = os.path.join(ROOT, "assets", "glossary")


def load_domains(domains=None):
    """Return {domain: {"domain": str, "terms": [[en, cn], ...]}} for the requested domains (all if None)."""
    out = {}
    for path in sorted(glob.glob(os.path.join(GLOSSARY_DIR, "*.json"))):
        name = os.path.splitext(os.path.basename(path))[0]
        if domains and name not in domains:
            continue
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        out[name] = {"domain": data.get("domain", name), "terms": data.get("terms", [])}
    return out


def build_hotword_prompt(glossaries, max_terms=90, topic="stable homotopy theory and higher category theory"):
    """Whisper initial_prompt: topic line + the EN side of glossary terms + mathematician names.

    Whisper prompts cap around 224 tokens, so terms are truncated to the budget.
    """
    names = [
        "Quillen", "Serre", "Grothendieck", "Adams", "Atiyah", "Bousfield", "Lazard",
        "Morava", "Landweber", "Lubin", "Tate", "Conner", "Floyd", "Johnson", "Wilson",
        "Brown", "Peterson", "Steenrod", "Eilenberg", "Mac Lane", "Balmer", "Devinatz",
        "Hopkins", "Smith", "Ravenel", "Segal", "Lurie", "Joyal", "Rezk", "Schwede",
        "Shipley", "Beck", "Barr", "Quillen", "Honda", "Hovey", "May",
    ]
    seen, terms = set(), []
    for g in glossaries.values():
        for en, _cn in g["terms"]:
            key = en.lower()
            if key not in seen and re.fullmatch(r"[A-Za-z][A-Za-z0-9 \-/']*", en):
                seen.add(key)
                terms.append(en)
    words = 0
    kept = []
    for t in terms:
        w = len(t.split())
        if words + w > max_terms:
            break
        kept.append(t)
        words += w
    return (
        f"A graduate mathematics lecture on {topic}. "
        f"Technical terms: {', '.join(kept)}. Names: {', '.join(dict.fromkeys(names))}."
    )


def load_confusions():
    with open(os.path.join(ROOT, "assets", "known_confusions.json"), encoding="utf-8") as f:
        return json.load(f)["rules"]


def apply_confusion_rules(text, rules):
    """Deterministic mishear repair; returns (corrected, list_of_applied_rules)."""
    applied = []
    for bad, good in rules:
        pattern = re.compile(re.escape(bad), re.IGNORECASE)
        if pattern.search(text):
            text = pattern.sub(good, text)
            applied.append((bad, good))
    return text, applied


def glossary_block(glossaries, per_domain=40, per_line=6):
    """Compact EN->CN glossary block for LLM prompts (correction + translation)."""
    lines = []
    for name, g in glossaries.items():
        pairs = [f"{en}={cn}" for en, cn in g["terms"][:per_domain]]
        for i in range(0, len(pairs), per_line):
            lines.append(", ".join(pairs[i : i + per_line]))
    return "\n".join(lines)
