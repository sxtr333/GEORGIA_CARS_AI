import re

JUNK_PATTERNS = [
    re.compile(r"\b(rent|rental|lease|/week|/week|per week|weekly)\b", re.I),
    re.compile(r"\b(cash rent|long term rental|car rental)\b", re.I),
    re.compile(r"\b(runs?\s*\+\s*rides?|runs great|runs and drives)\b", re.I),
    re.compile(r"\b(parts only|parting out|for parts|mechanic special)\b", re.I),
    re.compile(r"\b(scrap|salvage title only|no title|bill of sale only)\b", re.I),
    re.compile(r"\b(facebook marketplace|marketplace vehicle)\b", re.I),
    re.compile(r"\b(crypto only|wire only|deposit first)\b", re.I),
]

SUSPICIOUS_PRICE_RE = re.compile(r"^\s*\$?\s*([0-9]{1,3})\s*$")


def is_junk_listing(*, title: str, price: int | None) -> str | None:
    blob = title or ""
    for pattern in JUNK_PATTERNS:
        if pattern.search(blob):
            return f"мусор в заголовке: {pattern.pattern[:40]}"

    if price is not None and price <= 100:
        if not re.search(r"\b(project|parts|roller|shell)\b", blob, re.I):
            return "цена похожа на приманку, а не на машину"

    return None
