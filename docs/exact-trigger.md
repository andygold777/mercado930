# Exact-minute Shorts trigger

GitHub `schedule:` can sit in queue for hours. Fire the same post-live 1/day guard from a VPS or a free cron service with `workflow_dispatch` and `scheduled_mode: true`.

Manual **Run workflow** stays immediate: leave `scheduled_mode` unchecked (`false`) and the engine posts without waiting for the live-class gate.

## One-line curl

Replace `YOUR_GITHUB_PAT` with a fine-scoped token that can run Actions on `andygold777/mercado930`.

```bash
curl -sS -X POST -H "Accept: application/vnd.github+json" -H "Authorization: Bearer YOUR_GITHUB_PAT" -H "X-GitHub-Api-Version: 2022-11-28" https://api.github.com/repos/andygold777/mercado930/actions/workflows/shorts-autopost.yml/dispatches -d '{"ref":"main","inputs":{"mode":"auto","lang":"es","scheduled_mode":true}}'
```

## Cron example (America/Puerto_Rico)

Weekdays at 9:41 AM AST, matching the first post-live poll:

```cron
41 9 * * 1-5 curl -sS -X POST -H "Accept: application/vnd.github+json" -H "Authorization: Bearer YOUR_GITHUB_PAT" -H "X-GitHub-Api-Version: 2022-11-28" https://api.github.com/repos/andygold777/mercado930/actions/workflows/shorts-autopost.yml/dispatches -d '{"ref":"main","inputs":{"mode":"auto","lang":"es","scheduled_mode":true}}'
```

`scheduled_mode: true` passes `--scheduled`, so the run uses the same wait / post-today / 1:30 PM AST fallback / 1-per-day guard as the GitHub cron ticks.
