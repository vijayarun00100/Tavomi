## Backend acceptance tests

From the Tavomi directory, use Python 3.11 or newer in a virtual environment.

```sh
python -m pip install -r tests/requirements.txt
python -m unittest discover -s tests -v
```

Each case uses generated documents, a temporary SQLite database and a temporary upload directory. Signed identity fixtures use a local test certificate. No external provider keys are needed.

## PostgreSQL and Redis integration check

Start a dedicated local review stack and run the storage suite inside its restricted API container.

```sh
TAVOMI_PORT=8775 docker compose -p tavomi-review up --build -d
docker compose -p tavomi-review exec -T -e TAVOMI_POSTGRES_TEST_API=http://api:8765 api python - < tests/test_storage.py
```

The test creates synthetic case members and one fictional upload. It checks row-level security, the extracted paise amount, source links, private answers, Redis memory and revoked access to the original. Synthetic users, cases and documents persist in the review stack volumes.

## Phone and desktop Chromium voice checks

Start the local web preview and API. With Playwright installed and its Chromium browser available, run the following from Tavomi.

```sh
node tests/voice-browser.cjs http://127.0.0.1:5173
```

Each viewport uses a fresh fictional workspace. The configured fixture sends a generated tone through the actual audio worklet, checks silence, quiet and loud levels, and inspects the mono WAV and selected language at the local Wispr request boundary. The test supplies the transcript there. It covers pointer and keyboard cancellation, permission denial, reduced motion, the compact follow-up editor and review before sending. An empty workspace checks that the spoken “Add a bank statement” command opens the fictional-file chooser only after review.

Missing and stale configuration fixtures, in a browser without speech recognition or with an unsupported provider, check that the overview and follow-up editors receive focus and that microphone capture, browser recognition and audio uploads stay unused. User-agent fixtures exercise the iPhone keyboard, Android floating bubble and desktop shortcut guidance. The test also checks a configuration change immediately before recording and a rejected upload after recording. Set `CHROME_EXECUTABLE` to use an installed Chromium browser. Set `TAVOMI_VOICE_SCREENSHOTS` to a directory to capture idle, listening and transcript review at both sizes.

## Guided case tour in Chromium

With the same local preview and Playwright setup, run `node tests/tour-browser.cjs http://127.0.0.1:5173`. The desktop run creates an isolated fictional case with a chat and visit note. The phone run simulates the Google credential callback and opens an empty workspace backed by a real local guest session. It verifies that signing out returns to Welcome and revokes that session. Both check all five page targets, replay, exit destinations, responsive resizing, and whether the tour changes any case records. Set `TAVOMI_TOUR_SCREENSHOTS` to a directory to capture each step at both screen sizes.


## Sample story, demo receipts and reset

Run `node tests/sample-story-browser.cjs http://127.0.0.1:5173` against a local preview with its API running. At 1366 and 390 pixels with reduced motion, it follows the fictional sample as a first visitor would: the overview shortcuts and payment to check, the answer asking for a receipt, a receipt with another reference that stays unconfirmed, the July receipt with its change note in its chat, a follow-up and a new chat, and Reset sample. When the server has no speech key it also checks browser dictation with a stand-in recognizer (review before sending, cancel, and the audio notice) and the Dictate hint in a browser without recognition. It fails on any browser console error. Set `TAVOMI_DEMO_SCREENSHOTS` to a directory to capture each step.

## Welcome, workspaces and document reader

Run `node tests/workspaces-browser.cjs http://127.0.0.1:5173` against a local preview with its API and import worker running. The check uses the same Playwright setup as the voice and tour scripts.

At desktop and phone widths, the check verifies that Welcome waits for an explicit guest choice, the picker opens the fictional sample, and a newly created workspace starts empty. It uploads a generated fictional CSV into one folder, reads the original rows in the app, moves the file to a second folder, reloads, and checks workspace isolation. Both sizes use reduced motion. The phone run also checks horizontal fit at 320 pixels. Both runs open the uploaded document in a second tab and sign out in the first tab. They verify both tabs return to Welcome and stay there after reload. The phone run simulates an offline logout request.

Set `TAVOMI_WORKSPACE_SCREENSHOTS` to an output directory to capture Welcome, the picker, the reader, the empty phone workspace, the populated desktop overview and the question field.

## Browser history and deep links

Run `node tests/navigation-browser.cjs http://127.0.0.1:8765` against Docker Compose to check browser Back and Forward, saved chat and evidence URLs, direct links and reloads, and case access after sign-out or a change of account.

## Question scope and retry

Run `node tests/question-reliability-browser.cjs http://127.0.0.1:8765` to check selected follow-ups, explicitly widening scope, draft isolation after navigation and reload, Retry, coverage, and the pinned composer while an answer is pending. The test uses a fictional workspace and simulates answer responses at desktop and phone widths. Set `TAVOMI_QUESTION_SCREENSHOTS` to save screenshots.

## Account avatar in Chromium

Run `node tests/avatar-browser.cjs http://127.0.0.1:5173` with the local preview and API running. A simulated signed-in account keeps the same name while its photo URL changes. The test checks image replacement and initials for a missing or failed photo. It reopens the fictional family workspace and verifies that cancelling a refresh leaves it alone, a rejected Google account can retry, and a successful refresh preserves the open Settings draft and current session. It also checks that guests see initials and cannot start a Google photo refresh. Chromium simulates Google’s credential callback, the refresh API response, and profile images.

## Statements, the AI's terminal and checked answers

`tests/test_statement_reading.py` covers newest-first statements, day-first dates, spreadsheet floats, `Dr` balances, merged two-row headings, Tamil headings, receipts that only say `INR` and `Ref`, and crisis phrases in three languages with harmless near-misses. `tests/test_terminal.py` covers the lock on `sql`, scope, masking, `cite` arithmetic, pipes and errors. `tests/test_answer_blocks.py` covers each rejection rule, the rewrite loop and the fallback to Tavomi's own sentences.

## Large messy sample

`python samples/complex/generate.py` writes about eighty fictional documents (CSV, merged-cell spreadsheets, a multi-page PDF statement, simulated photocopies and photographs, image-only PDFs, Word files and identity cards) and `expected.json` with the totals a reader should find. It needs ReportLab, Pillow, openpyxl and python-docx. Upload the folder to a non-guest workspace to try it.
