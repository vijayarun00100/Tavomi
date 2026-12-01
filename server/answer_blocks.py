"""The AI writes the words of an answer. Tavomi checks them and fills in every number, date and name.

A text block carries slots such as {f2.total}. A digit, amount, date, payee or file name written
outside a slot is rejected, so a figure on screen always comes from a verified fact.
"""

import re

from .finance import inr, local_text, short_date
from .services import mask
from .terminal import stats

MAX_BLOCKS = 6
MAX_FOLLOW_UPS = 3
DONUT_PARTS = 5
SLOT = re.compile(r"\{(\w+)\.(\w+)\}")
DIGITS = re.compile(r"\d|[०-९௦-௯]")
YEAR = re.compile(r"\b(?:19|20)\d\d\b")
DAY_NUMBER = re.compile(r"(?<![\d,.₹])\b(?:[12]?\d|3[01])\b(?![\d,.]\d)")
MONEY = re.compile(r"₹|\brs\.?\b|\brupees?\b|ரூபாய்|रुपये|रुपया", re.I)
CERTAINTY = re.compile(
    r"\b(?:confirmed|proves?|proved|eligible|entitled|owns|owned by|current balance is)\b"
    r"|உறுதி செய்யப்பட்ட|தகுதி உள்ள|சொந்தக்காரர்|पुष्टि हो चुकी|पात्र हैं|हकदार|मालिक हैं",
    re.I,
)
NEGATION = re.compile(r"\b(?:not|no|none|nothing|never|yet|without)\b|n't|இல்லை|नहीं", re.I)
MONTH_NAME = re.compile(
    r"\b(?:january|february|march|april|june|july|august|september|october|november|december|"
    r"jan|feb|apr|jun|jul|aug|sept?|oct|nov|dec)\b|\b(?:in|of|during|for|since|until) may\b"
    r"|ஜனவரி|பிப்ரவரி|மார்ச்|ஏப்ரல்|ஜூன்|ஜூலை|ஆகஸ்ட்|செப்டம்பர்|அக்டோபர்|நவம்பர்|டிசம்பர்"
    r"|जनवरी|फरवरी|मार्च|अप्रैल|जून|जुलाई|अगस्त|सितंबर|अक्टूबर|नवंबर|दिसंबर",
    re.I,
)
WANTS_VISUAL =re.compile(r"chart|graph|plot|visual|diagram|வரைபடம்|चार्ट|ग्राफ", re.I)
TEXT_LIMIT = 700
QUOTE_LIMIT = 240
MIN_WORDS = 3  # words around the slots in a text block


class BlockProblems(ValueError):
    """What to fix, in words the AI can act on."""

    def __init__(self, problems, used):
        super().__init__("; ".join(problems))
        self.problems = problems
        self.used = used  # facts the rejected blocks pointed at, still worth showing


def figures(fact, rows):
    """The numbers a fact may supply to a slot, or None when it has none Tavomi can stand behind."""
    found = fact.get("stats")
    if found is None:
        cited = [rows[key] for key in fact.get("transactionIds", ()) if key in rows]
        found = stats(cited) if 0 < len(cited) < 30 else None
    return found


def slot_values(fact, rows):
    values = {"title": fact.get("title", ""), "text": quote(fact.get("text", ""))}  # the record's own words, never the AI's
    found = figures(fact, rows)
    if found:
        amounts = {"paid": found["paidPaise"], "received": found["receivedPaise"], "total": found["paidPaise"] or found["receivedPaise"],
                   "average": found["averagePaise"], "smallest": found["smallestPaise"], "largest": found["largestPaise"]}
        values["count"] = str(found["count"])
        values |= {name: inr(paise) for name, paise in amounts.items() if paise}
        values |= {name: short_date(found[name]) for name in ("first", "last") if found[name]}
    return values


def quote(text):
    """A passage as a person would read it: each sentence once, cut at a sentence end."""
    sentences = list(dict.fromkeys(part.strip() for part in re.split(r"(?<=[.।])\s+", text) if part.strip()))
    kept = ""
    for sentence in sentences:
        if len(kept) + len(sentence) > QUOTE_LIMIT:
            break
        kept += sentence + " "
    return kept.strip() or text[:QUOTE_LIMIT]


class Composer:
    def __init__(self, investigation, question):
        self.facts = investigation.facts
        self.rows = investigation.rows
        self.language = investigation.language
        self.wants_visual = bool(WANTS_VISUAL.search(question))
        # The person's own months and years may be repeated. Amounts may not.
        self.asked = {word.casefold() for word in (*MONTH_NAME.findall(question), *YEAR.findall(question))}
        self.asked_days = set(DAY_NUMBER.findall(question))
        self.names = {name.casefold() for name in (
            *(mask(row["name"]) for row in self.rows.values()),
            *(doc["name"] for doc in investigation.documents.values())) if len(name) >= 4}
        self.problems = []
        self.used = []

    def fact(self, key):
        if key not in self.facts:
            self.problems.append(f"{key or 'a block'} is not a fact from this question. Use ids from cite or the tools")
            return None
        self.used.append(key)
        return self.facts[key]

    def text(self, text, fact_key, first):
        """Check one sentence. The first one must carry a slot. Later ones may instead name the fact they rest on."""
        slots = SLOT.findall(text)
        if not slots and (first or fact_key not in self.facts):
            self.problems.append("Every text block needs a slot such as {f1.total}, or after the first block a fact id. Do not write sentences without a fact")
        for key, name in slots:
            fact = self.fact(key)
            if fact is not None and name not in slot_values(fact, self.rows):
                self.problems.append(f"{{{key}.{name}}} is not available. Use one of: {', '.join(slot_values(fact, self.rows))}")
        if slots and all(name == "title" for _, name in slots) and any(
                figures(self.facts[key], self.rows) for key, _ in slots if key in self.facts):
            self.problems.append("State the figure the person asked for, such as {f1.total}, {f1.largest} or {f1.count}, not only the title")
        outside = SLOT.sub(" ", text)
        if first and len(outside.split()) < MIN_WORDS and not any(name == "text" for _, name in slots):
            self.problems.append("Write a short sentence around the slots. A slot on its own is not an answer")
        unasked = YEAR.sub(lambda found: " " if found[0] in self.asked else found[0], outside)
        names, counts = self.backed_by([key for key, _ in slots] or [fact_key])
        unasked = DAY_NUMBER.sub(lambda found: " " if found[0] in self.asked_days | counts else found[0], unasked)
        if DIGITS.search(unasked) or MONEY.search(outside) or any(
                month.casefold() not in self.asked for month in MONTH_NAME.findall(outside)):
            self.problems.append("Never write a number, amount, month or date yourself. Use a slot such as {f1.total} or {f1.first}")
        if any(name in outside.casefold() for name in self.names - names):
            self.problems.append("Never type a payee or file name. Use {f1.title}")
        if CERTAINTY.search(outside) and not NEGATION.search(outside) and not self.documented([key for key, _ in slots] or [fact_key]):
            self.problems.append("Do not say confirmed, eligible, entitled or owns: these records do not show it. Say what the records show")
        filled = SLOT.sub(lambda found: self.slot(*found.groups()), text).strip()
        return re.sub(r"(?<!\.)\.\.(?!\.)", ".", filled)[:TEXT_LIMIT]  # a slot that ends a sentence brings its own full stop

    def backed_by(self, keys):
        """Names and payment counts the cited facts themselves show, which a sentence resting on them may repeat."""
        facts = [self.facts[key] for key in keys if key in self.facts]
        rows = [self.rows[i] for fact in facts for i in fact.get("transactionIds", ()) if i in self.rows]
        names = {mask(row["name"]).casefold() for row in rows}
        counts = {str(figures(fact, self.rows)["count"]) for fact in facts if figures(fact, self.rows)}
        return names, counts

    def slot(self, key, name):
        fact = self.facts.get(key)
        return slot_values(fact, self.rows).get(name, "") if fact else ""

    def documented(self, keys):
        rows = [self.rows[i] for key in keys for i in self.facts.get(key, {}).get("transactionIds", ()) if i in self.rows]
        return bool(rows) and all(row.get("status") == "documented" for row in rows)

    def stat_tiles(self, fact):
        found = figures(fact, self.rows) if fact else None
        if not found:
            self.problems.append("A stats block needs a fact from cite")
            return []
        side = ("Paid", found["paidPaise"]) if found["paidPaise"] else ("Received", found["receivedPaise"])
        tiles = [side, ("Average", found["averagePaise"]), ("Largest", found["largestPaise"])]
        return [{"label": "Payments", "value": str(found["count"])}, *({"label": label, "value": inr(paise)} for label, paise in tiles if paise)]

    def chart(self, fact, kind):
        groups = fact.get("groups") if fact else None
        if not groups or len(groups) < 2:
            self.problems.append("A chart needs a cite fact with --by month, payee, category or holder and at least two groups")
            return None
        if kind == "bars" and fact["groupBy"] != "month" or kind == "donut" and (fact["groupBy"] == "month" or len(groups) > DONUT_PARTS):
            self.problems.append(f"Use bars for months and donut for at most {DONUT_PARTS} shares that are not months")
        if not (self.wants_visual or len(groups) >= 3):
            self.problems.append("The person did not ask for a chart and there are fewer than three groups: use text")
        side = "paidPaise" if any(group["paidPaise"] for group in groups) else "receivedPaise"
        points = [{"label": group["label"], "value": group[side], "display": inr(group[side])} for group in groups if group[side]]
        top = max(points, key=lambda point: point["value"])
        spoken = local_text(self.language, f"The most was {top['label']}, {top['display']}.",
                            f"அதிகமாக {top['label']}, {top['display']}.", f"सबसे ज़्यादा {top['label']}, {top['display']}।")
        return {"kind": kind, "title": fact["title"], "points": points, "spoken": spoken}

    def steps(self, fact):
        if not fact or not fact.get("sourceUrl"):
            self.problems.append("A steps block needs a guide fact")
            return None
        items = [sentence.strip() for sentence in re.split(r"(?<=[.।])\s+", fact["text"]) if sentence.strip()]
        return {"items": items, "title": fact["title"], "url": fact.get("sourceUrl", "")}


def list_block(fact):
    return {"type": "list", "title": fact["title"], "items": fact["items"]}


def fullest_list(facts):
    """The key of the gathered list with the most in it, so a later narrower look never hides what was found."""
    gathered = [key for key, fact in facts.items() if fact.get("items")]
    return max(gathered, key=lambda key: len(facts[key]["items"]), default=None)


def with_lists(rendered, investigation):
    """A gathered list is always shown in full, whether or not the AI remembered to add it."""
    key = fullest_list(investigation.facts)
    if not key:
        return rendered
    return [block for block in rendered if block["type"] != "list"] + [list_block(investigation.facts[key])]


def compose(blocks, follow_ups, investigation, question):
    """Rendered blocks, follow-up questions, the spoken text and the facts used. Raises BlockProblems to fix."""
    composer = Composer(investigation, question)
    rendered, spoken = [], []
    blocks = [part for block in blocks for part in (
        [{**block, "type": "text", "chart": ""}, {**block, "text": ""}]
        if block["type"] in ("stats", "chart", "steps") and block["text"].strip() and SLOT.search(block["text"]) else [block])]
    visuals = [block for block in blocks if block["type"] in ("chart", "stats")]
    blocks = [block for block in blocks if block["type"] not in ("chart", "stats") or block is visuals[0]][:MAX_BLOCKS]
    lead = next((block for block in blocks if block["type"] == "text"), None)
    if lead:
        blocks = [lead, *(block for block in blocks if block is not lead)]
    if not blocks or blocks[0]["type"] != "text":
        composer.problems.append("Start with a short text block that answers the question")
    for position, block in enumerate(blocks):
        kind, fact = block["type"], composer.fact(block["fact"]) if block["fact"] else None
        if kind == "text":
            before = len(composer.problems)
            text = composer.text(block["text"], block["fact"], position == 0)
            if position and len(composer.problems) > before:
                del composer.problems[before:]  # never shown, so nothing unchecked reaches the person
                continue
            rendered.append({"type": "text", "text": text})
            spoken.append(text)
        elif kind == "stats":
            rendered.append({"type": "stats", "tiles": composer.stat_tiles(fact)})
        elif kind == "chart":
            chart = composer.chart(fact, block["chart"])
            rendered.append({"type": "chart", **(chart or {})})
            spoken.append(chart["spoken"] if chart else "")
        elif kind == "list":
            if not fact or not fact.get("items"):
                composer.problems.append("A list block needs the fact from estate")
            else:
                rendered.append(list_block(fact))
        elif kind == "steps":
            steps = composer.steps(fact)
            rendered.append({"type": "steps", **(steps or {})})
            spoken.extend(steps["items"] if steps else [])
    asked = [mask(item).strip()[:80] for item in follow_ups if item.strip() and not DIGITS.search(item) and not MONEY.search(item)]
    asked = asked[:MAX_FOLLOW_UPS]
    if composer.problems:
        raise BlockProblems(list(dict.fromkeys(composer.problems)), list(dict.fromkeys(composer.used)))
    rendered = with_lists(rendered, investigation)
    spoken += [f"{block['title']}: {', '.join(dict.fromkeys(item['group'] for item in block['items']))}." for block in rendered if block["type"] == "list"]
    shown = fullest_list(investigation.facts)
    used = [key for key in composer.used if not investigation.facts[key].get("items")] + ([shown] if shown else [])
    return rendered, asked, " ".join(filter(None, spoken)), list(dict.fromkeys(used))
