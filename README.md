# market-data-integrity

Use when data gaps, stale pipelines, or suspect ML labels.

One of the individually installable skills in the [vladchatware Hermes skills collection](https://github.com/vladchatware/hermes-skills) — see the index repo for the full catalog.

## Install (Hermes Agent)

One command — no tap needed (auto-discovered via [skills.sh](https://skills.sh)):

```bash
hermes skills install vladchatware/market-data-integrity/skills/market-data-integrity
```

Installed files are security-scanned automatically. Requires [Hermes Agent](https://hermes-agent.nousresearch.com/docs).

<details>
<summary>Alternative: register as a tap first (adds this repo to <code>hermes skills search</code>)</summary>

```bash
hermes skills tap add vladchatware/market-data-integrity
hermes skills install vladchatware/market-data-integrity/skills/market-data-integrity
```

Note: tap-based <em>search</em> can be slow on a fresh install (it enumerates the default
skill registries first); the direct-install command above is instant either way.
</details>
