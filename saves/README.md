<!-- Path: saves/README.md | Purpose: Identify the tracked Forge playground and protect its contents. -->
# Forge playground

`mod_playground.zip` is the pinned input for disposable games. Preserve the original. Its SHA-256 at archival is

```text
347eba65065014f82261330d84d5ca2fa3e3427cad3ab18dcfdf496dd9c442b0
```

Verify with `sha256sum saves/mod_playground.zip` from the repository root. The former deterministic server could overwrite this file on startup. Its [refresh procedure](../old-workflows/deterministic-rl-laya/saves/README.md) is historical. Never run it against the Forge playground.
