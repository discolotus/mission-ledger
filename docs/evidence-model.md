# Evidence model

Every run writes canonical local evidence under:

```text
<workspace-root>/_runs/<run_id>/
  TASK.md
  agent.log
  validation.log
  status.txt
  diff.patch
  evidence.md
  run.json
  artifacts.json
```

Optional feature evidence should be saved under the same run directory:

```text
screenshots/
  feature.png
videos/
  demo.mp4
traces/
  playwright.zip
```

## Artifact manifest

`artifacts.json` is a list of:

```json
{
  "type": "screenshot",
  "label": "Strategy comparison page",
  "path": "/absolute/local/path.png",
  "url": "https://optional-hosted-url",
  "mime_type": "image/png"
}
```

## Publishing

- Linear/GitHub comments should link to URLs when available.
- Telegram can receive local media paths directly from Hermes, but repo-level publishers should not assume Telegram is always present.
- Binary hosting is separate from evidence generation. Future artifact stores can use GitHub release assets, workflow artifacts, S3/R2, or a local artifact server.

## Screenshots and videos

Use repo-specific evidence scripts where possible. For web apps, prefer Playwright with deterministic routes and explicit screenshot/video output paths passed by the orchestrator.
