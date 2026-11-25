# Commit convention: staggered commits

Don't commit a batch of work as one lump. Look at the features and changes that were made, and give each key change or feature its own commit. One commit can group several files that belong to the same change.

| Prefix | Use for |
| --- | --- |
| `fix:` | a bug in the codebase is patched |
| `feat:` | a new feature is introduced |
| `docs:` | docs are written or updated |
| `build:` | scaffolding, boilerplate, tooling, config |
| `test:` | test files and fixtures |

If a change genuinely fits none of these, use the clearest conventional term (for example `ci:`, `refactor:`, `chore:`, `perf:`). Most changes fit the five above.

## Guidelines

- Order commits so each one builds on the last: scaffolding first, then features, then their tests, then docs.
- Write the subject in the imperative mood, in lower case after the prefix, with no trailing period: `feat: add raw .pb recorder loop`.
- Never commit secrets, `.env` files, or the raw `.pb` archive.
