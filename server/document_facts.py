"""Typed identifiers linked to original evidence. Raw identifiers stay out of the model payload."""

import re
from itertools import chain

from . import db
from .services import mask

IDENTIFIERS = {
    "account": ("Bank account", r"(?:bank\s+)?account\s+(?:number|no\.?|id)"),
    "insurance": ("Insurance policy", r"policy\s+(?:number|no\.?|id)"),
    "investment": ("Investment folio", r"folio\s+(?:number|no\.?|id)"),
    "debt": ("Loan account", r"loan (?:account )?(?:number|no\.?|id)"),
    "retirement": ("Retirement account", r"(?:pension account|provident fund account|UAN)\s*(?:number|no\.?|id)?"),
    "deposit": ("Deposit", r"(?:term deposit|fixed deposit|FD)\s+(?:number|no\.?|id)"),
    "locker": ("Locker", r"locker\s+(?:number|no\.?|id)"),
}
LEADS = {"insurance", "deposit", "retirement", "investment", "stocks", "locker", "debt", "gold", "lent"}


def extract(case_id, pieces, tables):
    sources = chain(pieces, ((f"{sheet} · row {i}", " ".join(str(v) for v in row if v is not None))
                            for sheet, rows in tables for i, row in enumerate(rows, 1)))
    results, seen = [], set()
    for locator, text in sources:
        for kind, (label, expression) in IDENTIFIERS.items():
            for match in re.finditer(r"(?im)\b(?:" + expression + r")\s*[:=#]\s*([A-Z0-9/-]{4,60})\b", text):
                value = match[1].upper()
                if not any(char.isdigit() for char in value):
                    continue
                fingerprint = db.pan_fingerprint(f"{case_id}:{kind}:{value}")
                if fingerprint in seen:
                    continue
                seen.add(fingerprint)
                results.append({"kind": kind, "label": label, "locator": locator,
                                "_fingerprint": fingerprint})
                if len(results) == 40:
                    return results
    return results


def case_map(case):
    assets, links, by_id = [], [], {}
    for doc in case.get("documents", []):
        if doc.get("localOnly"):
            continue
        for evidence in doc.get("typedRecords", []):
            item = {"label": evidence["label"], "kind": evidence["kind"], "source": mask(doc["name"]),
                    "documentId": doc["id"], "locator": evidence["locator"], "status": evidence.get("status", "Documented reference")}
            prior = by_id.get(evidence.get("_fingerprint"))
            if prior:
                links.append({"label": evidence["label"], "sources": [prior, item]})
            else:
                assets.append(item)
                if evidence.get("_fingerprint"):
                    by_id[evidence["_fingerprint"]] = item
    seen = set()
    for row in case.get("transactions", []):
        category = row.get("category")
        key = (category, row["name"].casefold())
        if category not in LEADS or key in seen:
            continue
        seen.add(key)
        assets.append({"label": mask(row["name"]), "kind": category, "status": "Payment lead", "transactionId": row["id"],
                       "documentId": row["documentId"], "locator": row["locator"], "date": row["date"]})
    return {"assets": assets[:100], "connections": links[:50]}
