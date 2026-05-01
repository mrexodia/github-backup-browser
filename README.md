# ghbb - GitHub Backup Browser

MVP planning docs are in [`docs/`](docs/README.md).

Important test backup path:

```text
C:\CodeBlocks\ggml-org-backup\backup
```

Planned smoke test once implemented:

```bash
uv run ghbb import C:\CodeBlocks\ggml-org-backup\backup
uv run ghbb stats
uv run ghbb search "Fabrice Bellard"
uv run ghbb show ggml issue 1
uv run ghbb serve
```
