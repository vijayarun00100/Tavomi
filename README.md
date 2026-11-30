# Tavomi

Tavomi is a voice-first financial records workspace for families in India. Speak or type in Tamil, Hindi or English, trace a finding to the underlying statement or receipt, and prepare a visit note. The Android and iOS apps use bare React Native and JavaScript. The browser client shares their screens with React Native Web.

## Run the full app

From this directory, with Docker Desktop or Docker Engine and Compose running:

```sh
docker compose up --build -d
```

Open [the case workspace](http://localhost:8765). The first build downloads dependencies. The web interface, FastAPI, extraction worker, PostgreSQL and Redis start with no external developer credentials. Set `TAVOMI_PORT` to choose a different host port. Start with **Continue with Google** for a family account, or **Explore demo** for a guest session with fictional files. The workspace picker lets you choose an existing workspace or create a named, empty one. Open the labelled fictional sample to follow the walkthrough below.

With a speech key (`WISPR_API_KEY`), Tavomi records in the app and transcribes with Wispr Flow. Without one, browsers with built-in speech recognition, such as Chrome and Edge, take dictation with **Speak**; the audio goes to the browser’s speech service. In other browsers, type your question, or choose **Dictate** and use an installed Wispr Flow app: its desktop shortcut, the iPhone keyboard or the Android bubble. Either way, review the words before you choose **Send**. [Wispr Flow setup and controls](https://docs.wisprflow.ai/articles/6409258247-flow-bubble-requirements)

The [demo walkthrough](DEMO.md) goes through the fictional case step by step.

Try **“Which jeweller payment still needs a receipt?”** Tavomi points to the ₹2,000 July payment. Go to **Documents → Add July demo receipt**, then open the chat to see the answer update. Ask **“Show the jeweller payments breakdown”**. The three payments total ₹6,000. The receipts establish ₹4,000 in scheme instalments and ₹2,000 for a repair. The scheme's current balance remains open. To see several topics at once, ask **“Show gold chit, debt and recurring payments”**. Change language from the question field, or play an answer aloud. Choose **Tour** on the phone or **Take a tour** on desktop. The walkthrough opens Overview, Documents, Transactions, Chats and Visit notes and highlights one working control per page. Skip returns to the page where you started.

**Reset sample**, in Documents after adding a sample receipt or in Case settings, starts a fresh guest copy of the fictional case. To try uploads in a new workspace, use the fictional statement and receipts in [samples/](samples/).

## Run the bare native apps

Install Node and the native toolchain required by the versions in `package.json`, plus Xcode/CocoaPods for iOS or the Android SDK for Android. Keep the API running. From this directory:

```sh
npm ci
npm start
```

In a second terminal:

```sh
# iOS, after installing the project's Ruby bundle
cd ios
bundle exec pod install
cd ..
npm run ios

# Android, with an emulator running or a device connected
npm run android
```

Both Debug and Release builds on the iOS Simulator use the Mac’s local API at `http://127.0.0.1:8765` by default. Set `TAVOMI_API_URL` in Xcode to use another server. Android debug builds use `http://10.0.2.2:8765` on the emulator. Use `adb reverse tcp:8765 tcp:8765` and a localhost build configuration for a USB-connected Android phone. For an iPhone or an Android release build, configure `TAVOMI_API_URL` with a reachable HTTPS API. Chrome can open the same workspace directly. No Expo services are required.

### Google client setup for these builds

Fresh Android clones use a local debug signing key. Run `./gradlew signingReport` from `android/` to find your build’s SHA-1 for Google sign-in.

Register the web client’s authorized JavaScript origins for your deployment and local preview. The local Docker URL is `http://localhost:8765`; Vite uses `http://localhost:5173`. Add the origins you actually use in Google Cloud. Configure `GOOGLE_WEB_CLIENT_ID` in the server environment. Web sign-in verifies Google ID tokens using the public client ID. [Google web setup](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid)

The Android OAuth client for the demo is `1023254695845-dclqb2mchp3jck32svrcak3vtf3v84u3.apps.googleusercontent.com`. Google identifies the app by its package `com.tavomi` and signing certificate. The demo APK’s SHA-1 is `5E:8F:16:06:2E:A3:CD:2C:4A:0D:54:78:76:BA:A6:F3:8C:AB:F6:25`. The native SDK uses the web client ID to request an ID token for Tavomi’s API. When distributing with another certificate, register that certificate’s SHA-1 as well. [Google Android client authentication](https://developers.google.com/android/guides/client-auth)

The iOS Debug and Release configurations use `1023254695845-m9akht1d5ukb0nbeg4dc26u0qbdu4so3.apps.googleusercontent.com` for bundle ID `com.tavomi`. Xcode puts this client ID and its reversed callback scheme in the built app. To use a different Google project, update both `TAVOMI_GOOGLE_IOS_CLIENT_ID` and `TAVOMI_GOOGLE_REVERSED_CLIENT_ID`. [Google iOS setup](https://developers.google.com/identity/sign-in/ios/start-integrating)

## Work on the browser and API locally

With a current Python installation and the OCR system packages available, a local development run can use SQLite and in-process conversation context. The Compose configuration exercises PostgreSQL, Redis and the dedicated worker.

```sh
python3 -m venv .venv
.venv/bin/pip install -r server/requirements.txt
.venv/bin/uvicorn server.app:app --host 127.0.0.1 --port 8765
```

Run `npm ci` and `npm run dev` in a second terminal. Vite proxies API traffic to port 8765. Docker includes local OCR for English, Hindi and Tamil. Tavomi can index statements, text and scanned PDFs, common spreadsheet and office formats, photos and supported members of ZIP uploads. Ambiguous amounts, dates and unsupported layouts stay visible for review. Locked PDFs can be unlocked into a separate local copy without storing the password.

## Workspaces and documents

Use **Switch workspace** in the case header or the mobile More menu to return to the chooser. In Documents, choose **New folder**, or use **Select files → Move files** to move existing records. Uploading while a folder is open adds the file there. Selecting a document opens its reader inside Tavomi. PDFs and photos have a visual preview, spreadsheets have numbered rows, and Word documents have readable text. Finding references can open the relevant part of the document.

## Providers and private materials

| Setting | Purpose |
| --- | --- |
| `GOOGLE_WEB_CLIENT_ID`, `GOOGLE_CLIENT_IDS` | Google web/server client and allowed audiences. Register native clients for the package/bundle identifier, and configure the iOS client ID and reversed client ID build settings. The backend verifies the token and maps it to a permanent Tavomi UUID. |
| `WISPR_API_KEY` | Server-side key for Wispr Flow, Tavomi’s only server speech-to-text provider. Add an approved key to the local `.env` and run `docker compose up -d api` to enable the in-app recorder. Without it, the browser’s own speech recognition is used where available. [Wispr API access](https://api-docs.wisprflow.ai/quickstart) |
| `AI_PROVIDER` | Optional model provider. Use `gloo`, `groq`, or `local`. When blank, Tavomi selects an available key and prefers Groq if both keys are set. With a key the model answers every question. Without one, or with `local`, Tavomi's own rules answer. |
| `SPEECH_PROVIDER` | Optional service for **Read aloud**. Use `TheVoice` or `device`. When blank, Tavomi uses a configured key. Without one, or with `device`, the browser's own voice reads. If the service fails or takes too long, the browser's voice reads instead. The answer's text is sent to the service. |
| `THEVOICE_API_KEY` | Key for TheVoice, a speech service running [OmniVoice](https://github.com/k2-fsa/OmniVoice). `THEVOICE_VOICE` sets the default saved voice. Use `THEVOICE_VOICE_EN`, `THEVOICE_VOICE_TA` and `THEVOICE_VOICE_HI` to override it for English, Tamil and Hindi. The model weights are for non-commercial use only. |
| `GLOO_API_KEY`, `GLOO_MODEL` | Gloo AI Studio key and optional model ID. [Gloo API keys](https://studio.ai.gloo.com/api-keys) · [Model catalog](https://docs.gloo.com/api-guides/supported-models) |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq key and optional model ID. [Groq API keys](https://console.groq.com/keys) |
| `DATABASE_URL`, `REDIS_URL`, `TAVOMI_FILES_DIR` | Persistent database, short-term case memory and private file root. Compose connects them automatically. The request API and worker require the same upload volume. |
| `TAVOMI_DB_PASSWORD`, `TAVOMI_API_DB_PASSWORD`, `TAVOMI_WORKER_DB_PASSWORD` | Separate PostgreSQL credentials for the migration owner, case API and extraction worker. The one-time migration service sets up role permissions and row-level security. Use deployment-specific values outside the local demo. |
| `TAVOMI_RECORDINGS_MANIFEST` | Permissioned clinician recordings. With Compose, place the file at `private/resources/recordings.json`. Each entry needs `name`, `clinician`, `language` (en, ta or hi), `seconds`, an HTTPS audio `url`, `transcript` and a `permission` record. Obtain permission for the specific audio. The player shows availability per language. |
| `TAVOMI_DIRECTORY` | Optional sourced bank/merchant payment identifiers. With Compose, use `private/resources/directory.json`. An entry includes `identifier`, `name`, `source` (official HTTPS URL) and `reviewed` (ISO date). A verified account requires `verified: true`, a current `validUntil` date and a source that explicitly ties the exact identifier to its holder. |
 
Tavomi indexes readable uploads for source-backed questions. Identity documents never leave the server. With `TAVOMI_HOSTED_VISION=1` and an AI key, an AI service also reads photos and scans, with local text recognition as the check. Each workspace owner can switch this off in **Case guide → Family access**, and guests use it only for uploads marked fictional. It is off by default. Workspace owners can also opt into analysis of selected redacted excerpts from the same place. Answers and visit notes link back to the original statement row, receipt or document passage.

With a configured answer provider (`TAVOMI_AGENT_RUNS=1`, the default) questions run in the worker. Chats show progress, Stop, Retry and any requested clarification or approval. The default synchronous and no-key entry points remain available. `TAVOMI_LOG_LEVEL=DEBUG` also logs the commands the AI runs. See [How Tavomi works](docs/how-tavomi-works.md) for the question flow, the AI's terminal, document reading, answer checks and worked examples.

Keep keys in environment configuration and private material in the ignored private folder. For a hosted deployment use HTTPS, managed secrets, private backed-up volumes and a separate database password. The default Compose port binds to loopback. Do not publish uploaded files, demo session tokens, signing credentials or native signing keys.

Spoken answers use the configured speech service. Without one, or if it fails, the browser’s own voice reads them.

Copy `.env.example` to `.env` to configure a provider, then run `docker compose up -d` to apply the settings. With a key, Tavomi sends the masked question and the masked findings and excerpts needed to answer it, including payee and file names. Evidence, amounts and badges come from the case records.

When a CSV or Excel statement has an explicit opening balance, closing balance and a clear set of transactions, Tavomi checks the arithmetic. A mismatch appears in Documents with the expected amount, the reported amount and their source rows.

## Project map

- `src/` contains shared screens, platform adapters and the state hook. `SafeAreaProvider` wraps the navigation tree. Voice indicators are driven by listening events and honour reduced motion.
- `ios/` and `android/` contain the native projects.
- `server/` contains the protected API, ingestion worker, evidence engine, family case storage and provider adapters.
- `shared/` contains the support directory used when the language model is unavailable.
- [Product brief](docs/product-brief.md) and [architecture](docs/architecture.md) describe the family flow and implementation decisions. [How Tavomi works](docs/how-tavomi-works.md) explains the whole system with diagrams.
- [Acceptance tests](tests/README.md) cover the fictional case, document imports and account isolation. Use `npm run build` to build the browser bundle.
- The [phone overview](docs/screenshots/phone.png) shows a new family workspace. The [desktop overview](docs/screenshots/desktop.png) shows fictional statements, payments and receipts. The [guided tour](docs/screenshots/case-tour.png) highlights the document upload control.
- The [Tavomi app icon](brand/tavomi-icon.png) pairs a white T and a dot on violet. The [vector master](brand/tavomi-icon.svg) defines the mark for the app header, launcher and browser tab.
- With embedded Wispr dictation enabled, tap the microphone to record. The bars follow your voice. Choose **×** to discard or **✓** to transcribe with Wispr Flow, then review the text before sending. [Question editor](docs/screenshots/question-input.png) · [Recording meter in motion](docs/screenshots/recording-meter.gif)

## External guidance

The app links to [CDSL](https://www.cdslindia.com/DP/Services.html) for inherited demat securities, [LIC](https://licindia.in/web/guest/help-us-to-serve-you-better) for policy servicing and [Bima Bharosa](https://bimabharosa.irdai.gov.in/Home/FAQ) for insurance grievances. Legal assistance links to [NALSA](https://nalsa.gov.in/legal-aid/). Users can review the source and the relevant provider's requirements before filing. Tavomi prepares a note for the family to review and share.

For an SBI account or a deceased taxpayer, the app can open the institution’s own instructions. [SBI deceased settlement](https://sbi.bank.in/web/personal-banking/information-services/deceased-settlement) · [Income Tax Department legal-heir registration](https://www.incometax.gov.in/iec/foportal/help/all-topics/e-filing-services/register-legal-heir/legal-heir-UM)
