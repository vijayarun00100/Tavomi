# Tavomi architecture decisions

## Mobile and web

Build the Android and iOS apps with bare React Native, JavaScript and the React Native Community CLI. Write app code in `.js` and `.jsx` files. Use React Navigation for navigation. Keep the native Android and iOS projects in the Tavomi project so the team controls microphone permissions, audio capture, playback, file selection, Google sign-in and builds. [React Native setup](https://reactnative.dev/docs/getting-started-without-a-framework)

For the web link, use a JavaScript entry point with Vite and React Native Web. Share the case screens, evidence views and JavaScript API client. Give the browser its own Google sign-in, microphone, playback and file-picker integrations. Both clients send requests to the same FastAPI backend.

Wrap the navigation tree in `SafeAreaProvider` from `react-native-safe-area-context` at the app root on mobile and web. Custom layouts use `useSafeAreaInsets()` on the edges they own, including the bottom edge of the chat input and voice controls. React Navigation handles the insets for its built-in headers and tab bars. [React Navigation safe-area guide](https://reactnavigation.org/docs/handling-safe-area/)

## User identity

Every Tavomi user has a stable, database-generated UUIDv4. Define the PostgreSQL primary key as `users.id UUID PRIMARY KEY DEFAULT gen_random_uuid()`. On Google sign-in, the API verifies the ID token and resolves the canonical Google issuer and subject (`sub`) to that user through a unique identity mapping. Create the user and mapping together in a transaction so concurrent first sign-ins resolve to one account. Use the UUID for ownership, case membership, messages and ratings. An email change, reinstall or sign-in from the web preserves the same UUID. PAN remains optional and is used only to match family records. [Google token verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token) · [PostgreSQL UUID functions](https://www.postgresql.org/docs/current/functions-uuid.html)

## Private uploaded files

Keep application material in `Tavomi/`. For local development, keep original family files under `Tavomi/private/uploads/`, which Git ignores. Configure the deployed upload root with `TAVOMI_FILES_DIR` and mount a private, backed-up persistent volume at that path for the API and extraction worker. Keep public demo fixtures separate and fictional.

The backend allocates each document a UUID and stores the original at `<upload-root>/<case_uuid>/<document_uuid>/original.<validated-extension>`. PostgreSQL stores the relative storage key, the uploading user’s UUID, the case, checksum, document metadata and source references. The original filename can be retained as private metadata. The API checks the signed-in user’s current case and document permissions before serving a file. Revocation takes effect on subsequent downloads. A separate file directory lets a family keep its documents across app restarts and backend redeployments when the volume is mounted persistently.

## How a request connects

1. A family member signs in and uploads a document to a case. The API checks their session and case permissions, saves the original and schedules extraction. The worker reads from the same private folder and writes transactions and page, row or paragraph references to PostgreSQL.
2. The user dictates with Wispr Flow or types into the same editable field. Embedded recording depends on approved Wispr API access. Installed Flow can also dictate into a focused field. Use platform speech synthesis for spoken answers. [Wispr API access](https://api-docs.wisprflow.ai/quickstart)
3. FastAPI validates the user's requested topics and filters. The configured Groq or Gloo provider receives redacted context for topic interpretation, with local interpretation available as a fallback. PostgreSQL supplies the authorised evidence and exact amounts in paise for the answer, badges and charts.
4. Masked financial answers and feedback persist in PostgreSQL. Redis holds working context scoped to the user and case. Ten completed exchanges form one summary and ten summaries form a higher-level summary. The original evidence stays accessible. Private support activity stays outside the financial history.

## Questions, the AI's terminal and checked answers

A question is saved and answered in the background by the worker, so no web request waits for the AI. Earlier turns of the chat go with each question. `server/money_map.py` gathers where the money is by code, so completeness does not depend on the AI's searching. The AI works through a small terminal inside Tavomi (`server/terminal.py`): `sql` over a throwaway in-memory copy of the selected case, `cite` to compute verified figures, text filters and pipes, and wrappers for the existing evidence tools. It has no shell, Python, network, file paths, secrets or real database. The AI then writes answer blocks with slots that `server/answer_blocks.py` checks and fills, so every number on screen comes from code. See [How Tavomi works](how-tavomi-works.md).

Schema changes stay additive on version 7, so the previous build can start on the same database and a release can be rolled back. Photos and scans are read by an AI service only when the operator enables it, the workspace owner has not switched it off and the page is not an identity document.

## Acceptance checks for these decisions

- Sign in on a phone and the web with the same Google identity, including concurrent first sign-ins. Both sessions should resolve to exactly one user UUID. A different identity receives a different UUID.
- Upload a fictional receipt, restart the API and worker with their persistent volume, and reopen the source from its transaction. Revoke a case member’s access and confirm their existing document link no longer opens the file.
