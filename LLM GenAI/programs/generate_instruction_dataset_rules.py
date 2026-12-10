"""Rule-based (no LLM) instruction dataset generator. Answers are extracted verbatim from the cleaned corpus.

Output: instruction_dataset.jsonl, instruction_train.jsonl, instruction_eval.jsonl (80/20, seed 42).
"""
import json, random, re, sys
from collections import Counter
from pathlib import Path

BASE = Path(__file__).parent.parent
CORPUS = BASE / "Domain Corpus" / "Clean"
OUT = BASE / "instructionset"
SEED = 42
DISCLAIMER = ("This output is for educational/reference purposes only and must not replace "
              "professional clinical judgment.")
CAP_PER_DOC = {"NICE": 30, "WHO": 18, "CDC": 12, "PubChem": 12}

rng = random.Random(SEED)
TAG = re.compile(r"\s*\[(?:\d{4}[^\]]*|new[^\]]*|amended[^\]]*)\]\s*$", re.I)
REC = re.compile(r"^(\d+\.\d+\.\d+)\s+(.+)", re.S)


def clean(t):
    t = " ".join(t.replace("\u2019", "'").split())
    t = re.sub(r"\s*\(\d+(?:[,\u2013\-]\s?\d+)*\)", "", t)
    t = t.replace("**", "")
    t = re.sub(r"(?<!\w)_(.+?)_(?!\w)", r"\1", t)
    t = re.sub(r"\s+([,.;:!?])", r"\1", t)
    t = re.sub(r",\s*([.!?])", r"\1", t)
    return t.strip(" ,;:")


def is_heading(p):
    p = p.strip()
    return 3 < len(p) < 80 and p[0].isupper() and not p.endswith((".", ",", ";", ":", "-", "\u2011", "\u2010", "\u2013")) \
        and not re.match(r"^\d+(\.\d+)*[.)]?\s", p) and not p.startswith(("[", "•", "-", "–")) \
        and 1 <= len(p.split()) <= 9         and not re.search(r"\d+\s*$|\d/\d|\(|\)|\?|recommendation|NICE|guideline|these |see |who is it for", p, re.I) \
        and "..." not in p


def good_answer(t):
    return not re.match(r"^(For recommendations|See |Refer to|This (section|guideline))", t) \
        and not re.search(r"\b\d+\.\d+\.\d+(\.\d+)?\b|Remained valid|Redundant|\bTable \d", t) and not re.search(r"\bsee (also )?(recommendation|section)", t, re.I)


def paragraphs(path):
    return [p.strip() for p in path.read_text(encoding="utf8").split("\n\n") if p.strip()]


def topic_of(stem, kind):
    parts = stem.split("_", 2)
    t = parts[-1].replace("-", " ")
    return re.sub(r"^PMC\d+[_\s]*", "", t)


def nice_pairs(path):
    parts = path.stem.split("_")
    gid, topic = parts[1].upper(), parts[2].replace("-", " ")
    paras, out, heading, i = paragraphs(path), [], None, 0
    q_forms = [
        "According to NICE guideline {gid} on {topic}, what does it say about {h}?",
        "What does NICE guideline {gid} on {topic} say about {h}?",
        "According to NICE {gid} ({topic}), what does the guideline say about {h}?",
    ]
    while i < len(paras):
        p = paras[i]
        m = REC.match(p)
        if not m:
            if is_heading(p):
                heading = p
            i += 1
            continue
        text = m.group(2)
        # a recommendation may be split over several blocks and ends with a [year] tag
        while not TAG.search(text) and i + 1 < len(paras) and not REC.match(paras[i + 1]) and len(text) < 900:
            i += 1
            text += " " + paras[i]
        i += 1
        text = clean(TAG.sub("", clean(text)))
        if heading and 60 <= len(text) <= 700 and good_answer(text):
            q = rng.choice(q_forms).format(gid=gid, topic=topic, h=heading.lower())
            out.append((q, f"NICE guideline {gid} ({topic}) states: {text}"))
    return out


def pubchem_pairs(path):
    name = path.stem.split("_")[-1]
    lines = path.read_text(encoding="utf8").split("\n")
    wanted = {
        "drug indication": "What is {n} indicated for?",
        "mechanism of action": "What is the mechanism of action of {n}?",
        "absorption, distribution and excretion": "How is {n} absorbed, distributed and excreted?",
        "metabolism/metabolites": "How is {n} metabolized?",
        "biological half-life": "What is the biological half-life of {n}?",
        "drug classes": "Which drug classes does {n} belong to?",
        "contraindications": "What are the contraindications of {n}?",
        "adverse effects": "What are the adverse effects of {n}?",
        "toxicity summary": "What is known about the toxicity of {n}?",
        "protein binding": "How strongly is {n} bound to plasma protein?",
        "pharmacodynamics": "What are the pharmacodynamics of {n}?",
    }
    out, cur, buf = [], None, []

    def flush():
        if cur in wanted and buf:
            ans = clean(" ".join(buf))
            ans = re.sub(r"\bFDA Label\b", "", ans).strip()
            if 40 <= len(ans):
                ans = ans[:600].rsplit(". ", 1)[0] + "." if len(ans) > 600 and ". " in ans[:600] else ans[:600]
                out.append((wanted[cur].format(n=name), f"PubChem drug data for {name}: {ans}"))

    for ln in lines:
        if ln.startswith("#"):
            flush()
            cur, buf = ln.lstrip("# ").strip().lower(), []
        elif cur:
            buf.append(ln)
    flush()
    return out


def recommend_pairs(path, org, topic_label):
    """WHO / CDC: pick paragraphs that state a recommendation and pair them with their section heading."""
    paras, out, heading = paragraphs(path), [], None
    q_forms = [
        "According to {org} guidance on {topic}, what does it say about {h}?",
        "What does {org} guidance on {topic} say about {h}?",
    ]
    for p in paras:
        if is_heading(p):
            heading = p
            continue
        t = clean(p)
        if heading and 120 <= len(t) <= 650 and re.search(r"\b(recommend(s|ed)?|should be|is recommended)\b", t, re.I) \
                and not re.search(r"\.{4,}|\d+\s+\d+\s+\d+", t) and t[0].isupper() and t.endswith(".") and good_answer(t):
            q = rng.choice(q_forms).format(org=org, topic=topic_label, h=heading.lower())
            out.append((q, f"{org} guidance on {topic_label} states: {t}"))
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rows, per = [], Counter()
    for f in sorted(CORPUS.glob("*.txt")):
        kind = f.stem.split("_")[0]
        if kind == "NICE":
            pairs = nice_pairs(f)
        elif kind == "PubChem":
            pairs = pubchem_pairs(f)
        elif kind == "WHO":
            pairs = recommend_pairs(f, "WHO", topic_of(f.stem, kind))
        elif kind == "CDC":
            pairs = recommend_pairs(f, "CDC", topic_of(f.stem, kind).split("_")[-1])
        else:
            continue
        rng.shuffle(pairs)
        seen = set()
        for q, a in pairs[:CAP_PER_DOC[kind] * 2]:
            if q.lower() in seen or per[f.stem] >= CAP_PER_DOC[kind]:
                continue
            seen.add(q.lower())
            per[f.stem] += 1
            rows.append({"instruction": q, "response": f"{a} {DISCLAIMER}", "source": f.stem})
    assert rows and all(r["response"].endswith(DISCLAIMER) for r in rows)
    rng.shuffle(rows)
    with open(OUT / "instruction_dataset.jsonl", "w", encoding="utf8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    cut = int(0.8 * len(rows))
    for name, part in (("train", rows[:cut]), ("eval", rows[cut:])):
        with open(OUT / f"instruction_{name}.jsonl", "w", encoding="utf8") as fh:
            for r in part:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    by_kind = Counter(r["source"].split("_")[0] for r in rows)
    print(f"pairs={len(rows)} train={cut} eval={len(rows) - cut} by_source={dict(by_kind)}")


if __name__ == "__main__":
    main()
