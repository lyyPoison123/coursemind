# Security notes

coursemind is a **local-first single-user prototype**. It is not a hardened
multi-user service and should not be exposed to the internet.

## Reporting

Please use GitHub's private **Security → Report a vulnerability / Security
advisory** flow for the repository rather than a public issue. Never paste
API keys, real lecture recordings/transcripts, or other personal data into a
public issue.

## Trust boundary

- The native app starts a Python HTTP service that listens only on
  `127.0.0.1:8765`. `cm web` refuses any non-loopback `--host`.
- `/api/*` rejects requests whose `Host` header is not `127.0.0.1` /
  `localhost` / `[::1]`, rejects cross-site `Origin` headers, and requires
  `Content-Type: application/json` for JSON endpoints. This blocks
  DNS-rebinding and simple cross-site form/fetch writes from a browser.
- CORS is not enabled. There is no login because the service is loopback-only;
  **do not port-forward it or put it behind a public reverse proxy** without
  adding authentication and TLS yourself.
- The app stores data locally under the project directory (`demo/`): SQLite,
  Markdown views, attachments, and generated audio (when integrated). No
  telemetry or analytics are sent anywhere. If you configure a remote
  OpenAI-compatible model, transcript/courseware text goes to that endpoint
  you configured; that is explicit user configuration.

## Files and input

- Uploaded attachment names are reduced to a basename, stored under
  `attachments/<attachment-id>/`, and raw-file downloads are checked to stay
  inside that directory.
- `/api/attach` accepts only the supported text-extractable formats and caps
  request bodies at 100 MB. `/api/import` accepts only `.md` / `.markdown`.
- Uploaded files are parsed, **not executed**. Parsing relies on pypdf,
  python-pptx and python-docx; a malicious/malformed document could still
  crash the app or consume resources, so only open files you trust and keep
  dependencies up to date.
- Images and scanned PDFs are not OCRed.
- Generated/local state (`.cm/`, `demo/.cm/`, `demo/notes/`, `demo/sources/`,
  `demo/attachments/`, `.venv/`, `models/`, `.build/`, `*.app/`, `.env`) is
  git-ignored. The built app's Info.plist contains a machine-specific project
  path — do not commit the compiled `.app`.

## LLM output is untrusted

- The Curator can only submit the fixed set of JSON operations
  (`create_note`, `update_note`, `link`, `flag_conflict`, `add_question`,
  `merge_notes`). An Executor validates evidence quotes against the
  immutable transcripts/attachment text, checks versions, and records a
  snapshot for undo. There is no shell/file execution from model output.
- Note text and chat answers are rendered as **text**, not as HTML/JS.
  The web fallback escapes all text before its small Markdown parser; the
  native math sheet escapes text, loads only bundled files, uses a strict
  CSP and KaTeX `trust: false`. The WKWebView navigation delegate only
  permits the bundled `math_page.html`.
- Prompt injection is still possible in content: a malicious transcript or
  slide could instruct the model to write wrong/biased notes. Review the
  diff before applying, keep backups, and don't record secrets in class.

## Not included / not protected

- API keys are never stored by coursemind; `CM_API_KEY` (or the name set in
  `api_key_env`) is read from the environment only. Never commit `.env`,
  keys, certificates, or real student data.
- Recording classes may require consent and may be regulated; you are
  responsible for complying with your school's rules and local law.
- This is an early prototype: no independent security audit has been done.
  Back up the knowledge folder and use `--review` for important material.
