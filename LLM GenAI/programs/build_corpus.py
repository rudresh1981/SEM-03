"""Extract, clean and filter the clinical corpus. Writes domain_corpus/*.txt and corpus_stats.csv."""
import csv, hashlib, re, sys
from collections import Counter
from pathlib import Path
import pymupdf
from langdetect import DetectorFactory, detect

DetectorFactory.seed = 42
BASE = Path(__file__).parent.parent / "Domain Corpus"
PDFS, OTHER, RAW = BASE / "Documents", BASE / "Documents", BASE / "raw_txt"
CLEAN = BASE / "Clean"
RAW.mkdir(exist_ok=True)

MIN_CHARS = 5000        # length threshold: under ~2 pages of text is not useful for CPT or QA generation
NEAR_DUP_OVERLAP = 0.5  # drop a document if over half its paragraphs already appear in an earlier one
MIN_PARA = 40           # paragraphs shorter than this are ignored by the dedup hash
ENGLISH_MIN = 0.9


def norm(s):
    return re.sub(r"\W+", " ", s.lower()).strip()


def extract_pdf(path):
    pages = []
    with pymupdf.open(path) as doc:
        for page in doc:
            blocks = page.get_text("blocks", sort=True)
            paras = []
            for b in blocks:
                if b[6] != 0:
                    continue
                t = re.sub(r"-\n(?=[a-z])", "", b[4])
                t = " ".join(t.split())
                if t:
                    paras.append(t)
            pages.append(paras)
    return pages


def strip_boilerplate(pages):
    """Remove page numbers and short lines repeated across many pages (running headers/footers)."""
    n = len(pages)
    cnt = Counter()
    for paras in pages:
        cnt.update({norm(re.sub(r"\d+", "#", p)) for p in paras if len(p) < 120})
    limit = max(4, int(0.25 * n))
    out = []
    for paras in pages:
        keep = []
        for p in paras:
            if re.fullmatch(r"(page\s*)?\d+(\s*(of|/)\s*\d+)?", p.strip().lower()):
                continue
            if len(p) < 120 and cnt[norm(re.sub(r"\d+", "#", p))] >= limit:
                continue
            keep.append(p)
        out.append(keep)
    return out


docs = {}  # name -> dict(paras, pages)
for pdf in sorted(PDFS.glob("*.pdf")):
    pages = extract_pdf(pdf)
    raw = "\n\n".join(p for pg in pages for p in pg)
    (RAW / (pdf.stem + ".txt")).write_text(raw, encoding="utf8")
    docs[pdf.stem] = {"paras": [p for pg in strip_boilerplate(pages) for p in pg], "pages": len(pages),
                      "raw_chars": len(raw), "raw_words": len(raw.split())}
for txt in sorted(OTHER.glob("*.txt")):
    if txt.name.lower() == "readme.txt":
        continue
    t = txt.read_text(encoding="utf8")
    docs[txt.stem] = {"paras": [p for p in t.split("\n") if p.strip()], "pages": 0,
                      "raw_chars": len(t), "raw_words": len(t.split())}

stats = []


def snap(step):
    chars = sum(len(" ".join(d["paras"])) for d in docs.values())
    row = [step, len(docs), sum(d["pages"] for d in docs.values()), chars,
           sum(len(" ".join(d["paras"]).split()) for d in docs.values())]
    stats.append(row)
    print(f"{step:<38} docs={row[1]:>3} pages={row[2]:>5} chars={row[3]:>10,} words={row[4]:>9,}")


stats.append(["1. Raw extraction", len(docs), sum(d["pages"] for d in docs.values()),
              sum(d["raw_chars"] for d in docs.values()), sum(d["raw_words"] for d in docs.values())])
print("1. Raw extraction", stats[0][1:])


snap("2. After boilerplate removal")

dropped = {"length": [], "language": [], "near_dup": []}
for k in list(docs):
    if len(" ".join(docs[k]["paras"])) < MIN_CHARS:
        dropped["length"].append(k)
        del docs[k]
snap("3. After length filter")


def english_fraction(paras):
    long = [p for p in paras if len(p) > 80]
    step = max(1, len(long) // 60)
    sample = long[::step][:60]
    if not sample:
        return 0.0
    ok = 0
    for s in sample:
        try:
            ok += detect(s) == "en"
        except Exception:
            pass
    return ok / len(sample)


for k in list(docs):
    if english_fraction(docs[k]["paras"]) < ENGLISH_MIN:
        dropped["language"].append(k)
        del docs[k]
snap("4. After language filter (langdetect)")

seen = {}
for k in list(docs):
    d = docs[k]
    hs = [hashlib.md5(norm(p).encode()).hexdigest() for p in d["paras"]]
    big = [h for h, p in zip(hs, d["paras"]) if len(p) >= MIN_PARA]
    if big and sum(h in seen for h in big) / len(big) > NEAR_DUP_OVERLAP:
        dropped["near_dup"].append(k)
        del docs[k]
        continue
    keep = []
    for h, p in zip(hs, d["paras"]):
        if len(p) >= MIN_PARA:
            if h in seen:
                continue
            seen[h] = k
        keep.append(p)
    d["paras"] = keep
snap("5. After deduplication (para+doc)")

for old in CLEAN.glob("*.txt"):
    if old.name.lower() != "readme.txt":
        old.unlink()
for k, d in docs.items():
    (CLEAN / f"{k}.txt").write_text("\n\n".join(d["paras"]), encoding="utf8")

with open(BASE.parent / "corpus_stats.csv", "w", newline="", encoding="utf8") as f:
    w = csv.writer(f)
    w.writerow(["step", "docs", "pages", "chars", "words"])
    w.writerows(stats)
print("dropped:", {k: v for k, v in dropped.items()})
print("final docs:", len(docs))
