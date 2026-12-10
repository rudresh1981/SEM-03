import csv, re, sys, urllib.request, urllib.error
from pathlib import Path

OUT = Path(__file__).parent.parent / "Domain Corpus" / "Documents"
OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0"}

NICE = {  # id: topic
    "ng136": "hypertension", "ng106": "heart-failure", "ng115": "copd",
    "ng138": "pneumonia", "ng185": "acute-coronary-syndromes",
    "ng128": "stroke", "ng245": "asthma", "ng33": "tuberculosis",
    "ng238": "cardiovascular-risk-lipids",
    "ng196": "atrial-fibrillation", "ng158": "venous-thromboembolism",
    "ng122": "lung-cancer", "ng114": "copd-exacerbation-antimicrobials",
    "ng51": "sepsis", "ng203": "chronic-kidney-disease",
    "ng208": "heart-valve-disease", "ng209": "tobacco-smoking-cessation",
    "ng133": "hypertension-in-pregnancy", "ng28": "type2-diabetes",
    "ng148": "acute-kidney-injury", "cg95": "chest-pain",
    "ng185": "acute-coronary-syndromes",
}
WHO = {  # ISBN: topic
    "9789240033986": "hypertension-drug-treatment",
    "9789240081062": "global-hypertension-report-2023",
    "9789241511377": "hearts-technical-package",
    "9789241548373": "pocket-book-hospital-care-children-pneumonia",
    "9789240048126": "tb-module4-treatment",
    "9789240062382": "aware-antibiotic-book",
    "9789240080775": "essential-medicines-list-2023",
    "9789240030589": "tb-module3-diagnosis",
    "9789240096196": "tb-module1-prevention",
    "9789240001299": "hearts-d-diabetes-cvd",
    "9789241549417": "cvd-risk-pocket-guidelines",
}


def get(url, binary=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=90) as r:
        data = r.read()
        return data, r.headers.get("Content-Type", ""), r.geturl()


def save(name, url, issuer, topic, rows):
    try:
        data, ctype, _ = get(url)
    except Exception as e:
        print("FAIL", name, e)
        return
    if not data.startswith(b"%PDF"):
        print("NOT PDF", name, url)
        return
    (OUT / name).write_bytes(data)
    rows.append([name, issuer, topic, url, len(data)])
    print("OK", name, len(data))


rows = []
for gid, topic in NICE.items():
    try:
        html = get(f"https://www.nice.org.uk/guidance/{gid}")[0].decode("utf8", "ignore")
        html += get(f"https://www.nice.org.uk/guidance/{gid}/resources")[0].decode("utf8", "ignore")
    except Exception as e:
        print("FAIL page", gid, e)
        continue
    links = re.findall(rf'/guidance/{gid}/resources/[a-z0-9\-]+-pdf-\d+', html)
    links = [l for l in dict.fromkeys(links) if "evidence" not in l and "visual" not in l]
    if not links:
        print("NO PDF LINK", gid)
        continue
    save(f"NICE_{gid}_{topic}.pdf", "https://www.nice.org.uk" + links[0], "NICE", topic, rows)

for isbn, topic in WHO.items():
    try:
        html = get(f"https://www.who.int/publications/i/item/{isbn}")[0].decode("utf8", "ignore")
    except Exception as e:
        print("FAIL page", isbn, e)
        continue
    ids = list(dict.fromkeys(re.findall(r"bitstreams/([0-9a-f\-]{36})/content", html)))
    done = False
    for i in ids:
        url = f"https://iris.who.int/server/api/core/bitstreams/{i}/content"
        n = len(rows)
        save(f"WHO_{isbn}_{topic}.pdf", url, "WHO", topic, rows)
        if len(rows) > n:
            done = True
            break
    if not done:
        print("NO WHO PDF", isbn)

with open(OUT.parent / "sources.csv", "w", newline="", encoding="utf8") as f:
    w = csv.writer(f)
    w.writerow(["file", "issuer", "topic", "url", "bytes"])
    w.writerows(rows)
print(len(rows), "files downloaded")
