import csv, json, re, time, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

BASE = Path(__file__).parent.parent / "Domain Corpus"
OUT = BASE / "Documents"
OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0"}


def get(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(2 * (attempt + 1))
    raise err


rows = []

# CDC MMWR reports (public domain), via the PMC open full text
MMWR = {
    "PMC10495181": "pneumococcal-vaccine-adults-2023",
    "PMC7041302": "latent-tb-treatment-2020",
    "PMC7392523": "tb-program-components-2020",
    "PMC11501009": "seasonal-influenza-vaccines-2024",
    "PMC5919600": "pertussis-tetanus-diphtheria-vaccines-2018",
}
for pmc, topic in MMWR.items():
    xml = get(f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id={pmc}&retmode=xml")
    root = ET.fromstring(xml)
    title = "".join(root.find(".//article-title").itertext()).strip()
    parts = [title]
    for tag in (".//abstract", ".//body"):
        for el in root.findall(tag):
            for p in el.iter():
                if p.tag in ("title", "p"):
                    t = " ".join("".join(p.itertext()).split())
                    if t:
                        parts.append(t)
    text = "\n".join(dict.fromkeys(parts))
    name = f"CDC_MMWR_{pmc}_{topic}.txt"
    (OUT / name).write_text(text, encoding="utf8")
    rows.append([name, "CDC MMWR (via PMC)", topic, f"https://pmc.ncbi.nlm.nih.gov/articles/{pmc}/", len(text)])
    print("OK", name, len(text))
    time.sleep(0.5)

# PubChem drug monographs
DRUGS = ["vancomycin", "amlodipine", "lisinopril", "atorvastatin", "metoprolol", "warfarin",
         "furosemide", "albuterol", "amoxicillin", "azithromycin", "apixaban", "digoxin",
         "losartan", "tiotropium", "budesonide", "clopidogrel", "isoniazid", "rifampin"]
SECTIONS = ("Drug and Medication Information", "Pharmacology and Biochemistry", "Toxicity")


def flatten(sec, depth=0, out=None):
    out = [] if out is None else out
    head = sec.get("TOCHeading")
    if head:
        out.append(f"{'#' * (depth + 2)} {head}")
    for info in sec.get("Information", []):
        for sm in info.get("Value", {}).get("StringWithMarkup", []):
            s = " ".join(sm.get("String", "").split())
            if s:
                out.append(s)
    for sub in sec.get("Section", []):
        flatten(sub, depth + 1, out)
    return out


for d in DRUGS:
    try:
        cid = json.loads(get(f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{d}/cids/JSON"))["IdentifierList"]["CID"][0]
        rec = json.loads(get(f"https://pubchem.ncbi.nlm.nih.gov/rest/pug_view/data/compound/{cid}/JSON"))["Record"]
    except Exception as e:
        print("FAIL", d, e)
        continue
    lines = [f"# {rec.get('RecordTitle', d)} (PubChem CID {cid})"]
    for sec in rec["Section"]:
        if sec.get("TOCHeading") in SECTIONS:
            flatten(sec, 0, lines)
    text = "\n".join(lines)
    name = f"PubChem_CID{cid}_{d}.txt"
    (OUT / name).write_text(text, encoding="utf8")
    rows.append([name, "PubChem", d, f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}", len(text)])
    print("OK", name, len(text))
    time.sleep(0.4)

path = BASE / "sources.csv"
with open(path, "a", newline="", encoding="utf8") as f:
    csv.writer(f).writerows(rows)
print(len(rows), "added")
