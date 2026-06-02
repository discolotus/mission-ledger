# Behavior Artifact System Specification

## Purpose

Behavior artifacts are the media and structured outputs produced by behavior validation: screenshots, videos, browser traces, logs, and reports. They make app-level behavior inspectable by humans, validators, repair workers, and external tracker surfaces.

The behavior artifact system owns how those files are normalized, recorded, previewed, retained, and delivered. Local run artifacts remain canonical; uploads or tracker attachments are mirrors.

## Current implementation status

Behavior checks can copy declared artifact paths into the run directory and include behavior results in `run.json`, `evidence.md`, and validator task packets. Artifacts now have first-class models, manifests, checksums, typed media/kind metadata, local canonical paths, and delivery records rendered in evidence and tracker comments. Configurable delivery targets, a delivery orchestrator, retry/status CLI surfaces, and a Telegram adapter boundary exist. Richer previews, durable hosted URLs, production transport wiring, and retention/redaction policy are tracked by [TD-024](../docs/TECHNICAL_DEBT.md#td-024-hosted-behavior-artifact-storage-and-retention).

## Artifact model

Each captured behavior artifact should be represented by a `BehaviorArtifact` record:

- `schema_version`: artifact manifest schema version;
- `artifact_id`: stable unique ID within the run;
- `run_id`: owning run;
- `behavior_check_id`: behavior check that produced the artifact, when known;
- `kind`: `screenshot`, `video`, `trace`, `log`, `json_report`, or `other`;
- `media_type`: `image`, `video`, `archive`, `text`, `json`, or `binary`;
- `mime_type`: detected or declared MIME type;
- `original_path`: workspace-relative path where the check produced the file;
- `canonical_path`: run-directory-relative path under `_runs/<run_id>/behavior/artifacts/`;
- `size_bytes`: file size at capture time;
- `sha256`: checksum of the canonical file;
- `created_at`: capture/import timestamp;
- `label`: short user-facing name;
- `description`: optional explanation from the behavior check or validator;
- `preview_path`: optional thumbnail/contact-sheet/preview file under the run directory;
- `redaction_status`: `not_required`, `redacted`, `skipped_sensitive`, or `failed`;
- `delivery`: array of delivery records.

Each `ArtifactDelivery` record should contain:

- `target`: destination adapter, e.g. `telegram`, `github`, `linear`, `local`, or `artifact_store`;
- `status`: `pending`, `uploaded`, `linked`, `skipped`, or `failed`;
- `url`: durable URL when available;
- `message_id` or `attachment_id`: adapter-specific handle when available;
- `error`: failure reason when status is `failed`;
- `delivered_at`: timestamp when completed.

## Canonical storage layout

Behavior artifacts should live under the run evidence packet:

```text
_runs/<run_id>/
  behavior/
    behavior.log
    behavior-results.json
    behavior-artifacts.json
    artifacts/
      <artifact_id>-<safe-label>.<ext>
    previews/
      <artifact_id>-preview.<ext>
```

Rules:

- Artifact filenames must be stable, collision-safe, and safe to publish in markdown.
- Original workspace paths may be recorded but canonical run paths are authoritative.
- Missing declared artifacts must produce explicit manifest entries with failure status rather than disappearing silently.
- Large artifacts may be retained locally while external delivery is skipped with a clear reason.

## Capture behavior

Behavior validators and behavior commands may produce artifacts directly or declare artifact glob/path outputs. The orchestrator should import files after each check, classify them, and append them to the manifest.

Capture requirements:

- Image formats should include PNG, JPEG, and WebP when available.
- Video formats should include MP4/WebM when available.
- Trace archives such as Playwright `.zip` files should be classified as `trace`/`archive`.
- Structured reports should be classified as `json_report` when valid JSON, otherwise `log` or `text`.
- The capture step must not require publisher credentials.
- Capture failure should fail or warn according to the validation contract and repo policy.

## Evidence rendering

`evidence.md` should render behavior artifacts in a compact, human-oriented section:

- group artifacts by behavior check;
- show kind, label, status, size, checksum prefix, and canonical local path;
- embed markdown image previews for screenshots when the evidence consumer supports local files;
- link videos/traces/logs when a durable URL exists;
- show delivery status for each configured publisher;
- call out missing, redacted, oversized, or failed artifacts explicitly.

The evidence renderer should avoid dumping huge manifests inline. The full source of truth is `behavior-artifacts.json`.

## User delivery

External delivery is adapter-specific and best-effort, but it must be explicit and observable. Configured targets declare name, adapter type, required/optional status, size/media limits, and redaction globs. Delivery is run after capture, can be retried from the manifest without rerunning behavior checks, and records one delivery status per artifact/target.

- Telegram/home-channel: send supported screenshots and videos as native media when file size and format allow; fall back to a message with evidence links/local canonical paths when not. The core adapter boundary must require an injected transport so tests and local runs do not send external messages by default.
- GitHub: prefer durable artifact links in comments; if direct upload support is added later, record attachment IDs in delivery records.
- Linear: prefer comments with durable links or attachment handles if the API supports them.
- Local-only mode: skip uploads and render canonical paths only.

Delivery must not mutate validation status by itself. A behavior check can pass while optional delivery fails, but evidence must show that the user could not receive the artifact through that channel. Required delivery failures may block publication/completion policy while still preserving the local artifact manifest.

## Safety and retention

Behavior artifacts can contain secrets, private user data, or production screenshots. The system should provide policy hooks for:

- allowed MIME types and maximum upload sizes;
- redaction or upload-skip rules for sensitive paths/screens;
- retention windows for large videos/traces;
- local-only mode for private repos;
- checksum verification after upload when the adapter supports it.

Publishers must never upload artifacts marked `skipped_sensitive` or `failed` redaction.

## Behavioral requirements

- Local capture is canonical and should work without network access.
- Every declared artifact should have a manifest entry, even if missing or skipped.
- User-facing evidence should make screenshots and videos easy to find.
- Delivery status should be recorded per target.
- Validators and repair workers should receive artifact manifest paths in their task packets.
- External publishing should be retryable without rerunning the behavior check.

## Failure behavior

- If artifact capture fails for a required validation assertion, the behavior validation result should fail.
- If artifact capture fails for optional diagnostics, the behavior validation result may pass with warnings.
- If external artifact delivery fails, the run should not be marked invalid solely because of delivery failure, but tracker/user evidence must show the failure.
- If an artifact is oversized or unsupported for a target, delivery should be `skipped` with the adapter limit recorded.
