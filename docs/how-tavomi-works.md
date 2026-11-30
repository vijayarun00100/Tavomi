# How Tavomi works

This page explains Tavomi for someone who has never seen the code. All names, amounts and files in the examples are fictional.

## 1. Tavomi on one page

A family member asks about money after a death, by voice or by typing, in Tamil, Hindi, English or a mix. Tavomi looks only at the records that family uploaded, answers in a few plain words, and shows the source behind every figure.

```mermaid
flowchart LR
  F["Family member<br/>speaks or types"] --> A["Tavomi app<br/>web and phone"]
  A --> S["Tavomi server<br/>checks who is asking and which case"]
  S --> D[("Case records<br/>statements, receipts, photos")]
  S --> W["Worker<br/>reads uploads, runs questions"]
  W --> T["The AI's terminal<br/>one case only"]
  W <--> P["AI service<br/>writes commands and wording"]
  T --> D
  W --> V["Answer checker<br/>fills every figure from code"]
  V --> A
```

Three rules hold everywhere:

- **Code supplies the facts.** Amounts, dates, counts and names on screen come from the records, never from the AI.
- **Every finding has a source.** One tap opens the statement row, receipt or page.
- **One case at a time.** Nothing from another family's case can reach a question.

## 2. A question, from microphone to answer

```mermaid
sequenceDiagram
  participant P as Person
  participant App as App
  participant API as Server
  participant Wk as Worker
  participant AI as AI service
  P->>App: speaks or types
  App->>App: shows the words to review
  App->>API: send question
  API-->>App: accepted (saved, returns at once)
  API->>Wk: question waits in the queue
  loop until an answer, a question to the family, or Stop
    Wk->>AI: the question and what was found so far
    AI-->>Wk: up to six terminal commands
    Wk->>Wk: run them on this case
  end
  AI-->>Wk: answer blocks with slots
  Wk->>Wk: check the blocks, fill the slots
  Wk-->>API: save the answer
  App->>API: short progress checks
  API-->>App: answer, chart, next steps, sources
```

Why the question is saved first: a hosted page may cut any single web request after about two minutes. Tavomi returns at once, works in the background, and the app asks for progress in short requests. Closing the browser does not lose the question.

A follow-up such as "which of those months?" works because the last four questions and answers of the same chat go to the AI with the new one.

If the words describe the person's own distress, Tavomi stops and opens **Take a Moment** (private support contacts) instead of treating it as a records question. Typed and spoken questions go through the same check, in English, Tamil, Hindi and everyday mixed spelling. It ignores apostrophes, so "dont" and "don't" are the same.

## 3. Inside the AI's terminal

The AI works by typing commands, the way a person would on a computer, but the terminal is a small program inside Tavomi. It has **no operating-system shell, no Python, no network, no file paths, no secrets and no real database**.

```mermaid
flowchart TD
  C["AI writes up to 6 commands"] --> R{"Known command?"}
  R -->|No| E["Error that names the valid commands and tables"]
  R -->|Yes| K{"Which kind?"}
  K -->|"sql"| Q["Throwaway in-memory copy of this case<br/>one SELECT, listed columns and functions only<br/>1 second, 50 rows"]
  K -->|"cite"| M["Add up the chosen payments in code<br/>count, total, average, smallest, largest, sources"]
  K -->|"grep, cat, match, recurring, assets, links, guide, diff, look"| X["Existing checked tools over the indexed records"]
  Q --> O["Output for the AI to think with"]
  M --> F["Verified fact with an id such as f2"]
  X --> F
  O --> P["Optional pipe: grep, head, tail, sort, uniq, wc, cut"]
  P --> O
  F --> N["Next step or answer"]
```

| Command | What it gives |
| --- | --- |
| `estate [words]` | Where the money is: every account, deposit, policy, fund, scheme, locker, property, loan, transfer to a person and large unexplained payment the records point to, each with its source and next step. `estate loan person` narrows it |
| `ls`, `help` | Tables, columns, documents, which pages could not be read |
| `sql SELECT …` | Rows to think with over `payments`, `documents` and `lines`. **Never quoted**: its numbers cannot reach the person |
| `cite SELECT id … [--by month\|payee\|category\|holder]` | A verified fact. Code looks the ids up and computes every figure |
| `cite SELECT id FROM lines … --amount N` | For any file: adds up the Nth amount on each chosen row, with the rows as sources. `amount_at(text, N)` previews it in `sql` |
| `grep words`, `cat document`, `match payment` | Search, read, compare with receipts |
| `recurring`, `assets`, `links`, `guide category`, `diff`, `look` | Repeating payments, leads, shared identifiers, whom to contact, a difference, a page |
| `… \| grep -iE 'a\|b' \| head -n 5` | Pipes for filtering text that is already in memory |

**Files with no known layout.** Every indexed row or passage of every readable file is in a third table, `lines`. The AI looks at a file's rows, previews which number on a row it wants with `amount_at(text, N)` (dates, times and references do not count as amounts), tries again if it picked the wrong one, and then asks `cite` to add them up. The AI chooses the position, code reads and adds the amounts, and the answer links to the rows. This is how a loan schedule, a passbook or an unfamiliar export gets a checked total without anyone writing a parser for it.

**The lock.** The `sql` command reads three tables, `payments`, `documents` and `lines`, built from the selected case after identity documents are removed. Text is masked and holders have aliases. A SQLite authorizer allows a plain `SELECT` and a short list of functions. A write, `ATTACH`, `PRAGMA`, schema read, second statement, recursion or runaway join is refused. Tests cover each of these. A query that runs past one second is stopped.

**What it does not do tonight.** Real Linux tools in a sandboxed container were considered. They need their own isolation work, so the terminal reimplements the useful filters in a few lines of code that only touch text already in memory.

The AI has no step limit and no total time limit. A question ends when the AI answers, asks the family one detail, the person presses **Stop**, the daily quota is used, the same call repeats three times, or the AI service keeps failing. Retry clears the repeat counters.

## 4. How a document is read, and when AI or OCR is used

```mermaid
flowchart TD
  U["Upload"] --> X{"Real text or table inside?"}
  X -->|Yes| T["Read it directly. No OCR, no AI"]
  X -->|"Photo or scan"| O["Local text recognition on the server"]
  O --> I{"Identity document?"}
  I -->|Yes| L["Stays on the server. Never sent to the AI"]
  I -->|No| V{"Operator allows AI reading and the workspace owner has not switched it off?"}
  V -->|No| L2["Local reading only"]
  V -->|Yes| A["AI also reads the picture"]
  A --> K["Use the AI's reading. Local reading stays as a check"]
  T --> R["Rows checked: running balance, dates, columns"]
  K --> R
  L2 --> R
  R --> D{"Row clear?"}
  D -->|Yes| OK["Becomes a payment with its source row"]
  D -->|No| RV["Kept and listed for review with its location and reason"]
```

What the statement reader does, and what the tests cover:

- Statements run **oldest first or newest first**. The balance column is checked against each row in either order, so neither loses rows.
- Dates such as `05/06/2026` are read **day first**, and the document says so. A row with a day past 12 settles the order for the whole sheet.
- A balance of `500 Dr` is negative. In an amount or balance column, `2 Cr` is a ₹2 credit, the way Indian statements print it. In free text `Cr` is never a payment amount.
- Spreadsheet floating-point balances such as `1234.5600000000001` are rounded to paise.
- Headings split over two rows by merged cells are joined. Tamil and Hindi column names are recognised.
- A row with an odd balance is **kept** and listed with its row number and reason, up to 200 per document.
- A receipt that only says `Rs. 5,000/-` and `Ref MJ-2504` is read. Two different amounts need a person.

A same amount alone never confirms a match. A receipt with the right amount and a different reference stays **Not confirmed yet**.

## 5. How an answer is checked before anyone sees it

The AI writes the words. Tavomi writes every number.

When the AI runs `estate`, its list is always shown under the answer, gathered by code, even if the AI's wording is rejected. If the AI loops, the service stops replying or the wording keeps failing, the facts already checked are shown instead of an error. A later sentence that fails the checks is left out.

```mermaid
flowchart TD
  W["AI returns blocks: text, stats, chart, steps, follow-ups"] --> C{"Checks"}
  C -->|"digit, amount, date, payee, file name or a month the person did not say, typed outside a slot"| X["Rejected with the exact fix"]
  C -->|"first sentence without a slot or only a slot, or a later sentence with no fact"| X
  C -->|"slot from another question or an unknown field"| X
  C -->|"confirmed, eligible, owns, current balance is... without documented rows"| X
  C -->|"chart without a grouped fact, wrong kind, or none asked for"| X
  C -->|All pass| F["Slots filled from the facts"]
  X --> R{"Rewritten twice already?"}
  R -->|No| W
  R -->|Yes| S["Tavomi's own sentences for the chosen facts"]
  F --> OUT["Answer: one line, one visual at most, next steps, sources"]
  S --> OUT
```

PAN and Aadhaar questions are answered by code: the numbers stay hidden and the AI is not asked.

Slots look like `{f2.total}`, `{f2.average}`, `{f2.count}`, `{f2.paid}`, `{f2.largest}`, `{f2.first}`, `{f2.title}` and `{f2.text}` (the record's own words). A follow-up button that contains a number is dropped. Charts and stat tiles take their values only from a `cite` fact: bars for months, a donut for up to five shares. Read aloud, Copy and visit notes use the same checked text.

Under a checked answer there is one **Sources** entry. Each payment and file it rests on is listed once, even when several facts used it.

A slot cannot prove a sentence means the right thing, so answers also need a person's read. When the checks reject a draft three times, the person still gets the chosen facts in Tavomi's own wording, with sources.

When new evidence arrives, a saved answer is rebuilt from its facts. Its checked blocks are dropped, because they were written for the old evidence.

## 6. Run states

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: a worker picks it up
  running --> waiting_for_user: the AI needs one detail
  waiting_for_user --> running: the family replies
  running --> waiting_for_approval: a note or label is proposed
  waiting_for_approval --> running: Allow or Not now
  running --> retry_scheduled: the AI service is slow or down
  retry_scheduled --> running: after a short wait
  running --> succeeded: answer saved
  running --> failed: could not finish
  failed --> queued: Retry
  running --> stopped: Stop
  stopped --> queued: Retry
  running --> support: distress detected
  running --> paused: access changed
  succeeded --> [*]
```

Four questions can run at the same time, so one slow question does not block the others. A worker that stops mid-question loses its lease after 90 seconds and another worker continues from the saved checkpoint. A note or a category change is only a preview until the person presses **Allow**. It is applied once.

## 7. Who can see what

```mermaid
flowchart LR
  subgraph Family["This family's case"]
    M["Members"] --- R["Records"]
  end
  subgraph Other["Another family's case"]
    O["Other records"]
  end
  M -->|"signed in, current access"| R
  W["Worker"] -->|"only the run it holds, only that case"| R
  W -.->|"masked text only. Identity documents, PAN and account numbers hidden"| AI["AI service"]
  O x--x R
```

- **Family members** see their case. The owner manages access and the AI-reading switch. Revoking access stops the next request, including a running question.
- **The worker** can read one case while it holds a live lease for that question. Database row-level security enforces it, not just the application.
- **The AI service** receives masked excerpts and, if allowed, a photo of a page that is not an identity document. It never receives another case, a file path or a secret.
- **Guests** use fictional records only.

## 8. Five worked examples

Captured from real runs on the fictional sample case (about 6 records) with the real AI service. `$` lines are commands the AI typed.

### Example 1: "Show how much was paid each month as a chart"

```
$ cite SELECT id FROM payments WHERE direction='debit' --by month
  -> f1: Payments by month: May 2026 ₹2,750 in 2, Jun 2026 ₹2,750 in 2, Jul 2026 ₹2,000 in 1
```

The AI answered with a text block `Here is how much was paid each month. The total across all months is {f1.total}.` and a `bars` chart of `f1`. The person sees one line with ₹7,500, three bars with their values, a **View as table** button and three follow-up questions. The same question before this change showed three text blocks and a chart by purpose at the bottom.

### Example 2: Tanglish, "Appa yaarukku maasam maasam panam anuppinaaru?"

```
$ recurring
$ cite SELECT id FROM payments WHERE direction='debit' --by payee
  -> f3: Malligai Jewellers ₹6,000 in 3, R. Kumar ₹1,500 in 2
```

The terminal instructions list common Tanglish and Hinglish words (maasam = month, panam = money, anuppu = sent, yaarukku = to whom, appa = the family member, not a payee). The answer lists the two payees with checked totals and says the purpose of the R. Kumar payments is unknown.

### Example 3: a receipt with the wrong reference

The AI drafted three answers, each saying roughly "the amount matches but the references differ". The checker rejected all three: the first had no slot at all, the second named a month in its own words, and the third used a slot (`{p1.text}`) that did not exist yet. That slot was added afterwards. After the third rejection Tavomi showed the chosen finding in its own sentence:

> Both show ₹2,000, but the payment references differ. I can't confirm this is the same payment.

The payment stays **Not confirmed yet**. The rejection is the safety net working, and the person never sees the unchecked drafts.

### Example 4: "Explain in simple words what these payments are and what I should do next"

```
$ ls
$ cite SELECT id FROM payments --by category
$ guide                       -> error: name a category. Commands: …
$ help guide
$ guide gold
  -> f3: Jeweller or scheme administrator: Take the dated receipts and matching bank entries. Ask for the current scheme balance…
```

Answer: `Your records show ₹7,500 paid out. The largest group is a gold scheme.` followed by a **What to do next** list taken from the official-guidance fact. The AI's first attempt contained a sentence without any slot, so it was rejected and rewritten.

### Example 5: an approved visit note

Question: "Please prepare a visit note titled Jeweller visit from the July payment finding, and ask me to approve it before saving."

The run stopped at **waiting for approval** and showed the exact note: its title and the verified finding (5 Jul 2026, ₹2,000, receipt TVM-G0705 would confirm it). Pressing **Allow** saved it once. Nothing was saved before.

## 9. Settings and what happens when one is missing

| Setting | Default | Meaning | If missing |
| --- | --- | --- | --- |
| `AI_PROVIDER`, `GLOO_API_KEY`, `GLOO_MODEL` (or `GROQ_*`) | empty | The AI service that writes commands and wording | Questions use Tavomi's built-in rules. The app still opens and answers sample questions |
| `TAVOMI_AGENT_RUNS` | `1` | Questions run in the background and survive closing the page | With no AI key it does nothing. Set `0` to answer in one request |
| `TAVOMI_HOSTED_VISION` | `0` | Operator allows the AI service to read photos and scans. Each workspace owner can switch it off. Identity documents are never sent. Old name `TAVOMI_HOSTED_DEMO_VISION` still works | Photos and scans use local text recognition only |
| `TAVOMI_LOG_LEVEL` | `WARNING` | `DEBUG` also logs the commands the AI runs | Quiet logs |
| `WISPR_API_KEY` | empty | In-app dictation through Wispr Flow | Chrome and Edge use the browser's speech recognition. Typing always works |
| `SPEECH_PROVIDER`, `THEVOICE_*` | empty | Spoken answers from a speech service | The browser's own voice reads answers |
| `GOOGLE_WEB_CLIENT_ID` | empty | Google sign-in | Sign-in shows as unavailable. Guests can use the sample |
| `TAVOMI_DB_PASSWORD`, `TAVOMI_API_DB_PASSWORD`, `TAVOMI_WORKER_DB_PASSWORD` | local demo values | Database role passwords for a hosted demo | Fine for local use. Set three different values when hosting |

The database stays on schema version 7. The new column is added without a version bump, so the previous build can still start on the same data.

## 10. Glossary and known limits

**Glossary.** *Case*: one family's records. *Fact*: a figure or passage that code looked up, with an id such as `f2`. *Slot*: a placeholder such as `{f2.total}` that Tavomi fills from a fact. *Run*: one question being worked on in the background. *Lease*: the time a worker holds a run before another may take it. *Masked*: hidden in ordinary views, speech, copies and exports.

**Known limits.**

- `estate` reads each file's name and opening lines to decide what it is. It only covers uploaded records, and says so. An oddly worded document can be missed.
- The AI is not deterministic. A question can fail on one try and succeed on the next, mostly questions about what a long document says.
- A checked answer can still choose the wrong fact or an unhelpful figure. Slots stop invented numbers, not wrong emphasis. A person should read answers while the pilot is small.
- A slot such as `{f2.title}` can show a heading instead of a payee name in a few answers.
- The same account uploaded twice in different formats (monthly CSVs and a quarterly workbook) is counted twice in totals. Duplicate detection is not built.
- Loan schedules, passbooks with yearly rows and exports with no debit or credit marking are not turned into payments. They are answered through their rows instead, so they do not appear in payment charts or recurring-payment findings.
- Reading photos with the AI is on for new workspaces when the operator allows it. Existing scans are not re-read automatically.
- Scanned pages and photographs depend on picture quality. A blurred page is listed for review rather than guessed.
- Voice recognition quality in Tamil and Hindi on the demo device has been tried, not measured.
- The terminal's text filters cover `grep`, `head`, `tail`, `sort`, `uniq`, `wc` and `cut`. They are not the real Linux programs.
