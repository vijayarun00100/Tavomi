"""The terminal the AI works in: a few commands over one case, and nothing else.

There is no operating-system shell, Python, network, file path, secret or real database behind it.
`sql` reads a throwaway in-memory copy of the case that was already scoped and masked.
Amounts, dates and counts only ever come out of `cite`, which computes them from the records.
"""

import json
import re
import shlex
import sqlite3
import time
import weakref
from datetime import date
from itertools import groupby

from . import money_map
from .catalog import GUIDES, LABELS
from .finance import inr, local_text
from .ingest import cents
from .services import mask

MAX_COMMANDS = 6  # per model reply
MAX_PATTERN = 100  # a grep pattern, kept short so it cannot run away
MAX_ROWS = 50  # shown to the model by sql or a pipeline
MAX_CITED = 5000  # payments or rows one cite can add up
MAX_LINES = 20_000  # rows the lines table holds
MAX_CITATIONS = 8  # source links shown for a set of rows
CELL_CHARACTERS = 300  # of one sql cell shown to the AI
SQL_SECONDS = 1
TABLES = {
    "payments": ("id", "date", "month", "payee", "holder", "direction", "amount_paise", "status", "category", "document"),
    "documents": ("id", "title", "kind", "coverage"),
    "lines": ("id", "document", "row", "locator", "text"),  # every indexed row or passage of every file, even ones with no payment layout
}
FUNCTIONS = {"count", "sum", "total", "avg", "min", "max", "group_concat", "round", "abs", "lower", "upper", "length",
             "substr", "instr", "like", "glob", "replace", "trim", "ltrim", "rtrim", "printf", "typeof", "coalesce",
             "ifnull", "nullif", "iif", "date", "strftime", "julianday", "row_number", "rank", "lag", "lead", "amount_at"}
GROUPS = ("month", "payee", "category", "holder")
COMMANDS = ("estate", "help", "ls", "sql", "cite", "grep", "cat", "match", "recurring", "assets", "links", "guide", "diff", "look")
MAX_GROUPS = 12
USAGE = {
    "estate": "estate [words, e.g. loan person insurance bank] — every account, deposit, policy, fund, scheme, locker, property, loan, transfer to a person and large unexplained "
              "payment the records point to, each with its source and next step. Use it first for where the money is or what can be claimed",
    "ls": "ls — the tables, columns, documents and which pages could not be read",
    "sql": "sql SELECT … — look at payments(id,date,month,payee,holder,direction,amount_paise,status,category,document) "
           "and documents(id,title,kind,coverage). One SELECT, 50 rows. Only to think with: never quote its numbers",
    "cite": "cite SELECT id FROM payments WHERE … [--by month|payee|category|holder] — the verified count, total, "
            "average, smallest, largest and sources of those payments. Answer with these facts. For rows of any file: cite SELECT id FROM lines WHERE … --amount N",
    "lines": "sql SELECT ... FROM lines — any file's rows, even with no payment layout, are in lines(id,document,row,locator,text), row 1 first, so ORDER BY row DESC reads the latest. "
            "Preview with amount_at(text, N), the Nth amount on the row (-1 is the last). Then cite SELECT id FROM lines WHERE ... --amount N adds those amounts up with row sources",
    "grep": "grep <words> [--in <document>] [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--debit|--credit] — search payments and document text",
    "cat": "cat <document|payment id> [words] — read a document, a payment or a search hit",
    "match": "match <payment id> — receipts that fit or nearly fit a payment",
    "recurring": "recurring [--from …] [--to …] [--category …] — payments that repeat across months",
    "assets": "assets — items the records point to",
    "links": "links — identifiers shared between documents",
    "guide": "guide <category> — whom to contact about " + ", ".join(sorted(GUIDES)),
    "diff": "diff <fact> <fact> --debit|--credit — the difference between two cited totals",
    "look": "look <document> \"Page N\" — read one page or image of a document",
    "pipe": "Any command can feed filters with |, as in a shell: cat <document> | grep -iE 'a|b' | head -n 5. "
            "Filters: grep [-i -v -c -n -w -F] pattern, head [-n N], tail [-n N], sort [-r -n -u], uniq [-c], wc [-l], cut -d, -f1. "
            "A pipeline is for finding things. Only cite gives numbers to answer with",
}


def authorize(action, first, second, *_):
    """Allow a plain SELECT over the two tables and a short list of functions. Everything else is refused."""
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ:
        return sqlite3.SQLITE_OK if second in (*TABLES.get(first, ()), "") and first in TABLES else sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION:
        return sqlite3.SQLITE_OK if (second or "").lower() in FUNCTIONS else sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_DENY


class CaseDatabase:
    """The case as small tables. Payment ids are t1, t2… in date order, so they never need saving."""

    def __init__(self, investigation):
        self.payments, self.lines = {}, {}
        self.connection = sqlite3.connect(":memory:", check_same_thread=False)  # closed from the garbage collector
        self.connection.create_function("amount_at", 2, amount_at, deterministic=True)
        for table, columns in TABLES.items():
            self.connection.execute(f"CREATE TABLE {table} ({','.join(columns)})")
        rows = sorted(investigation.rows.values(), key=lambda row: (row["date"], row["id"]))
        for number, row in enumerate(rows, 1):
            self.payments[f"t{number}"] = row
            self.connection.execute("INSERT INTO payments VALUES (?,?,?,?,?,?,?,?,?,?)", (
                f"t{number}", row["date"], row["date"][:7], investigation.protected(row["name"])[:100],
                investigation.holders.get(row.get("holder"), ""), row["direction"], row["amountPaise"],
                row["status"], row["category"], investigation.documents[row["documentId"]]["name"][:100]
                if row["documentId"] in investigation.documents else ""))
        for key, doc in investigation.documents.items():
            self.connection.execute("INSERT INTO documents VALUES (?,?,?,?)", (
                investigation.handle("document", key), investigation.protected(doc["name"])[:100],
                doc.get("kind", ""), doc.get("searchCoverage", "unknown")))
        names = {key: investigation.protected(doc["name"])[:100] for key, doc in investigation.documents.items()}
        everything = investigation.read_lines()
        self.partial = len(everything) > MAX_LINES
        order = {}
        for number, line in enumerate(everything[:MAX_LINES], 1):
            order[line["document_id"]] = order.get(line["document_id"], 0) + 1
            # One masked text per row, so the preview the AI sees and the sum cite computes read the same numbers.
            self.lines[f"l{number}"] = line = {**line, "text": investigation.protected(line["text"])}
            self.connection.execute("INSERT INTO lines VALUES (?,?,?,?,?)", (
                f"l{number}", names.get(line["document_id"], ""), order[line["document_id"]], line["locator"], line["text"]))
        self.connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100_000)
        self.connection.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 2000)
        self.connection.setlimit(sqlite3.SQLITE_LIMIT_COMPOUND_SELECT, 3)
        self.connection.set_authorizer(authorize)
        weakref.finalize(self, self.connection.close)

    def query(self, sql, limit):
        deadline = time.monotonic() + SQL_SECONDS
        self.connection.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
        cursor = self.connection.execute(sql)
        rows = cursor.fetchmany(limit + 1)
        return [column[0] for column in cursor.description], rows[:limit], len(rows) > limit


AMOUNT = re.compile(r"(?<![\w.,/:-])\d[\d,]*(?:\.\d{1,2})?(?![\w/:]|-\d)")


def amount_at(text, position):
    """The Nth amount on a row in paise, or None. Numbers inside dates, times and references do not count."""
    tokens = AMOUNT.findall(str(text or "").replace("/-", ""))
    try:
        return cents(tokens[position - 1 if position > 0 else position])
    except (ValueError, IndexError):
        return None


def split_flags(words):
    """Words and --options. A --name takes the next word unless it is --debit or --credit."""
    positional, options = [], {}
    index = 0
    while index < len(words):
        word = words[index]
        if word in ("--debit", "--credit"):
            options["direction"] = word[2:]
        elif word.startswith("--") and index + 1 < len(words):
            options[word[2:]] = words[index + 1]
            index += 1
        else:
            positional.append(word)
        index += 1
    return positional, options


def month_label(month):
    return date.fromisoformat(month + "-01").strftime("%b %Y")


class Terminal:
    def __init__(self, investigation):
        from .evidence_agent import FIELDS  # the terminal sits on top of the investigation

        self.investigation = investigation
        self.fields = FIELDS
        self.database = CaseDatabase(investigation)

    def run(self, line):
        """Run one command. A mistake comes back as an error that names what is valid."""
        try:
            first, *filters = split_pipeline(line)
            result = self.command(first)
            return pipe(result, filters) if filters else result
        except (ValueError, KeyError, TypeError, IndexError, sqlite3.Error) as error:
            tables = "; ".join(f"{name}({','.join(columns)})" for name, columns in TABLES.items())
            return {"error": f"{error}. Commands: {', '.join(COMMANDS)}. Tables: {tables}. Try: help <command>"}

    def command(self, line):
        name, _, rest = line.strip().partition(" ")
        if name not in COMMANDS:
            raise ValueError("Unknown command")
        return getattr(self, "do_" + name)(rest.strip())

    def operate(self, operation, **values):
        """Run one of the investigation's existing tools."""
        ids = values.pop("ids", [])
        return self.investigation.execute({"action": operation, "ids": ids, "offset": 0, **dict.fromkeys(self.fields, ""), **values})

    def handle(self, token):
        """A payment id from sql (t3) becomes the handle other commands use."""
        row = self.database.payments.get(token)
        return self.investigation.handle("payment", row["id"]) if row else token

    def do_estate(self, rest):
        if self.investigation.case.get("_selectionScoped"):
            raise ValueError("estate covers the whole case, but only selected payments are in scope")
        found = money_map.build(self.investigation, rest.split())
        result = self.investigation.fact(found)
        # The AI reads what is in the list, masked like everything else it is sent.
        result["items"] = [self.investigation.protected(f"{item['group']}: {item['title']} | {item['detail']}")[:200] for item in found["items"]]
        result["hint"] = "This list is complete for these records and is shown under your answer. Answer now: one short sentence with {%s.text}, plus only what was asked" % result["fact"]
        return result

    def do_help(self, rest):
        return USAGE.get(rest, "Unknown command") if rest else list(USAGE.values())

    def do_ls(self, _rest):
        documents = [{"id": self.investigation.handle("document", key), "title": self.investigation.protected(doc["name"]),
                      "coverage": doc.get("searchCoverage", "unknown")} for key, doc in self.investigation.documents.items()]
        return {"tables": {name: list(columns) for name, columns in TABLES.items()}, "documents": documents,
                "payments": len(self.database.payments), "categories": list(LABELS)}

    def do_sql(self, rest):
        columns, rows, more = self.database.query(rest, MAX_ROWS)
        return {"columns": columns, "more": more,
                "rows": [[cell[:CELL_CHARACTERS] if isinstance(cell, str) else cell for cell in row] for row in rows]}

    def do_grep(self, rest):
        words, options = split_flags(shlex.split(rest))
        words = [word for word in words if not re.fullmatch(r"-[a-zA-Z]+", word)]  # grep's own flags, such as -iE, mean nothing to a search
        return self.operate("search", query=" ".join(words).replace("|", " "), **filters(options))

    def do_cat(self, rest):
        token, *words = shlex.split(rest)
        return self.operate("read", ids=[self.handle(token)], query=" ".join(words))

    def do_match(self, rest):
        return self.operate("compare", ids=[self.handle(rest)])

    def do_recurring(self, rest):
        return self.operate("recurring", **filters(split_flags(shlex.split(rest))[1]))

    def do_assets(self, _rest):
        return self.operate("assets")

    def do_links(self, _rest):
        return self.operate("connections")

    def do_guide(self, rest):
        return self.operate("guidance", category=rest)

    def do_diff(self, rest):
        facts, options = split_flags(shlex.split(rest))
        return self.operate("calculate", ids=facts, direction=options.get("direction", ""))

    def do_look(self, rest):
        document, *page = shlex.split(rest)
        return self.operate("look", document=document, query=" ".join(page))

    def do_cite(self, rest):
        """Add up the payments a SELECT picks. The ids are looked up here, so the numbers cannot be invented."""
        amount = re.search(r"--amount\s+(-?\d+)", rest)
        sql, _, group = re.sub(r"--amount\s+-?\d+", "", rest).partition("--by")
        group = group.strip()
        if group and group not in GROUPS:
            raise ValueError("--by takes " + ", ".join(GROUPS))
        _, found, _ = self.database.query(sql, MAX_CITED)
        ids = [row[0] for row in found if row]
        if any(key in self.database.lines for key in ids):
            if not amount:
                raise ValueError("Rows of a file need --amount N, the number on each row to add up. Preview it with sql SELECT text, amount_at(text, N) FROM lines LIMIT 5")
            return self.investigation.fact(self.verified_lines([self.database.lines[key] for key in ids if key in self.database.lines], int(amount[1])))
        rows = [self.database.payments[key] for key in ids if key in self.database.payments]
        result = self.investigation.fact(verified(rows, group, self.investigation.language))
        if not rows:
            result["hint"] = ("0 payments matched this filter. That does not show there are none: try other words or spellings "
                              "(grep, payee LIKE, lines) before saying nothing was found")
        return result

    def verified_lines(self, lines, position):
        """Add up one amount on each chosen row. The amounts are read from the row text here, never typed by the AI."""
        values = [amount_at(line["text"], position) for line in lines]
        found = [value for value in values if value is not None]
        documents = self.investigation.documents
        citations = [{"documentId": line["document_id"], "locator": line["locator"], "label": documents[line["document_id"]]["name"]}
                     for line in lines[:MAX_CITATIONS] if line["document_id"] in documents]
        language = self.investigation.language
        total = inr(sum(found))
        text = total if len(lines) == 1 else local_text(language, f"{total}, read from {len(found)} of {len(lines)} chosen rows.",
                          f"{total}. தேர்ந்தெடுத்த {len(lines)} வரிகளில் {len(found)} வரிகளிலிருந்து படிக்கப்பட்டது.",
                          f"{total}, चुनी गई {len(lines)} में से {len(found)} पंक्तियों से पढ़ी गई।")
        if self.database.partial:
            text += " " + local_text(language, "This case has more rows than Tavomi reads at once, so check the sources.",
                                     "இந்த வழக்கில் அதிக வரிகள் உள்ளன. மூலங்களைச் சரிபார்க்கவும்.", "इस केस में बहुत पंक्तियाँ हैं, स्रोत जाँचें।")
        figures = stats([])
        figures.update(count=len(found), paidPaise=sum(found), averagePaise=round(sum(found) / len(found)) if found else 0,
                       smallestPaise=min(found, default=0), largestPaise=max(found, default=0))
        return {"title": ", ".join(dict.fromkeys(c["label"] for c in citations))[:120] or "Matching rows", "text": text,
                "transactionIds": [], "citations": citations, "stats": figures}


def split_pipeline(line):
    """Split on a single | that is outside quotes. || stays, because SQL uses it to join text."""
    stages, current, quote, index = [], "", "", 0
    while index < len(line):
        char = line[index]
        if quote:
            quote = "" if char == quote else quote
        elif char in "'\"":
            quote = char
        elif char == "|" and line[index + 1:index + 2] != "|" and line[index - 1:index] != "|":
            stages.append(current)
            current, index = "", index + 1
            continue
        current += char
        index += 1
    return [*stages, current]


def text_lines(result):
    """What a command printed, as lines a filter can work on."""
    if isinstance(result, dict) and "columns" in result:
        return ["\t".join(result["columns"]), *("\t".join(str(cell) for cell in row) for row in result["rows"])]
    items = result if isinstance(result, list) else [result]
    return [line for item in items for line in printed(item).splitlines()]


def printed(item):
    if isinstance(item, dict) and "text" in item:
        return item["text"]
    return item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)


def pipe(result, stages):
    lines = text_lines(result)
    for stage in stages:
        lines = filter_lines(shlex.split(stage), lines)
    return {"lines": [line[:200] for line in lines[:MAX_ROWS]], "count": len(lines), "more": len(lines) > MAX_ROWS}


def option_number(args, default):
    """The N of -n N or -N."""
    for position, arg in enumerate(args):
        if arg == "-n" and position + 1 < len(args):
            return int(args[position + 1])
        if re.fullmatch(r"-\d+", arg):
            return int(arg[1:])
    return default


def pattern_matcher(args):
    flags = "".join(arg[1:] for arg in args if re.fullmatch(r"-[ivcnwFE]+", arg))
    words = [arg for arg in args if not arg.startswith("-")]
    if not words or len(words[0]) > MAX_PATTERN or re.search(r"[+*}]\)?[+*{]", words[0]):
        raise ValueError("grep needs one short pattern without nested repeats")
    pattern = re.escape(words[0]) if "F" in flags else words[0]
    matcher = re.compile(rf"\b(?:{pattern})\b" if "w" in flags else pattern, re.I if "i" in flags else 0)
    return flags, lambda line: bool(matcher.search(line)) != ("v" in flags)


def number_of(line):
    found = re.search(r"-?\d[\d,]*\.?\d*", line)
    return float(found[0].replace(",", "")) if found else 0.0


def filter_lines(args, lines):
    """A small, safe version of grep, head, tail, sort, uniq, wc and cut that works on text already in memory."""
    name, args = args[0], args[1:]
    if name == "grep":
        flags, matches = pattern_matcher(args)
        kept = [(number, line) for number, line in enumerate(lines, 1) if matches(line)]
        return [str(len(kept))] if "c" in flags else [f"{number}:{line}" if "n" in flags else line for number, line in kept]
    if name == "head":
        return lines[:option_number(args, 10)]
    if name == "tail":
        return lines[-option_number(args, 10):]
    if name == "sort":
        ordered = sorted(lines, key=number_of if "-n" in args else str)
        ordered = list(dict.fromkeys(ordered)) if "-u" in args else ordered
        return ordered[::-1] if "-r" in args else ordered
    if name == "uniq":
        counted = [(len(list(group)), key) for key, group in groupby(lines)]
        return [f"{count} {key}" for count, key in counted] if "-c" in args else [key for _, key in counted]
    if name == "wc":
        return [str(len(lines))] if "-l" in args else [f"{len(lines)} {sum(len(line.split()) for line in lines)} {sum(len(line) + 1 for line in lines)}"]
    if name == "cut":
        delimiter = next((arg[2:] for arg in args if arg.startswith("-d")), "\t")
        fields = [int(number) - 1 for arg in args if arg.startswith("-f") for number in arg[2:].split(",")]
        return [delimiter.join(parts[i] for i in fields if i < len(parts)) for parts in (line.split(delimiter) for line in lines)]
    raise ValueError("Filters are grep, head, tail, sort, uniq, wc, cut")


FILTER_OPTIONS = {"from": "start", "to": "end", "in": "document", "category": "category", "direction": "direction", "holder": "holder"}


def filters(options):
    return {FILTER_OPTIONS[key]: value for key, value in options.items() if key in FILTER_OPTIONS}


def group_key(row, group):
    if group == "month":
        return row["date"][:7]
    if group == "payee":
        return mask(row["name"])
    if group == "holder":
        return mask(row.get("holder") or "Unknown")
    return LABELS.get(row["category"], row["category"] or "Unknown")


def group_sentence(item, language):
    """One group in words. Money that came in is never described as paid."""
    count, plural = item["count"], "s" if item["count"] != 1 else ""
    came_in = not item["paidPaise"] and item["receivedPaise"]
    amount = inr(item["receivedPaise"] if came_in else item["paidPaise"])
    words = local_text(language, f"{amount} {'received' if came_in else 'paid'} in {count} payment{plural}.",
                       f"{amount} {'பெறப்பட்டது' if came_in else 'செலுத்தப்பட்டது'}, {count} பதிவு.",
                       f"{amount} {'प्राप्त' if came_in else 'का भुगतान'}, {count} प्रविष्टि।")
    both = item["paidPaise"] and item["receivedPaise"]
    extra = " " + local_text(language, f"{inr(item['receivedPaise'])} received.", f"{inr(item['receivedPaise'])} பெறப்பட்டது.",
                             f"{inr(item['receivedPaise'])} प्राप्त।") if both else ""
    return f"{item['label']}: {words}{extra}"


def verified(rows, group, language):
    """A fact built only from these payments. Also used to rebuild a saved answer when the records change."""
    from .evidence_agent import payment_total, section

    if not group:
        total = payment_total(rows, {key: "" for key in ("category", "start", "end")}, language)
        months = {row["date"][:7] for row in rows}
        if len(months) == 1:
            total["title"] = f"{total['title']} · {month_label(months.pop())}"
        return {**total, "text": total["text"] + average_sentence(rows, language), "stats": stats(rows), "_cite": ""}
    buckets = {}
    for row in rows:
        buckets.setdefault(group_key(row, group), []).append(row)
    order = sorted(buckets) if group == "month" else sorted(buckets, key=lambda key: -stats(buckets[key])["paidPaise"])
    groups = [{"label": month_label(key) if group == "month" else key, **stats(buckets[key])} for key in order[:MAX_GROUPS]]
    text = " ".join(group_sentence(item, language) for item in groups)
    return {**section(f"Payments by {group}", text, rows), "groups": groups, "groupBy": group, "stats": stats(rows), "_cite": group}


def stats(rows):
    """Every figure a person or a chart may be shown for these payments, computed from the records."""
    paid = [row["amountPaise"] for row in rows if row["direction"] == "debit"]
    received = [row["amountPaise"] for row in rows if row["direction"] == "credit"]
    amounts = paid or received  # average, smallest and largest describe money paid, or money received when nothing was paid
    return {
        "count": len(rows),
        "paidPaise": sum(paid),
        "receivedPaise": sum(received),
        "averagePaise": round(sum(amounts) / len(amounts)) if amounts else 0,
        "smallestPaise": min(amounts, default=0),
        "largestPaise": max(amounts, default=0),
        "first": min((row["date"] for row in rows), default=""),
        "last": max((row["date"] for row in rows), default=""),
    }


def average_sentence(rows, language):
    figures = stats(rows)
    side = "debit" if figures["paidPaise"] else "credit"
    if sum(row["direction"] == side for row in rows) < 2:
        return ""
    average = inr(figures["averagePaise"])
    return " " + local_text(language, f"Average {average} per payment.", f"சராசரி {average}.", f"औसत {average} प्रति भुगतान।")


def activity(line):
    """One plain line for the person, from the command alone."""
    command = line.split(" ", 1)[0]
    return {
        "sql": "Looking through your payments",
        "cite": "Adding up the matching payments",
        "grep": "Searching your records",
        "cat": "Reading a record",
        "match": "Comparing a payment with your receipts",
        "recurring": "Checking for payments that repeat across months",
        "assets": "Checking what the records point to",
        "links": "Checking which records share an identifier",
        "guide": "Checking whom to contact",
        "diff": "Comparing two totals",
        "estate": "Listing accounts, holdings, loans and leads from your records",
        "look": "Looking at a page",
    }.get(command)
