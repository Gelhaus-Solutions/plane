# Agent Development Guide

## Fork

This repository is the Gelhaus Solutions fork of `makeplane/plane`, split on 2026-10-14 at upstream `4605f0078` (package version 1.4.2).

- Upstream's `preview` branch is merged in from time to time, as a whole, in a merge commit on a `chore/sync-upstream-*` branch. Nothing is cherry-picked from upstream, and nothing goes back to it.
- Never open an issue, pull request or discussion on a `makeplane` repository, and never push to one. `gh` is pinned to this repository (`gh repo set-default`); still pass `--repo Gelhaus-Solutions/plane` in anything scripted.
- `@makeplane/propel` is upstream's published npm package, pinned in `pnpm-workspace.yaml`; it moves with the upstream merges. If a primitive has to change, vendor the package into `packages/` instead. Add no other `makeplane` dependency (npm package, GitHub Action, Helm chart, image).
- The trunk is `main`; pull requests target `main`.
- `.github/workflows/build-images.yml` is the only workflow: it builds the images into `ghcr.io/gelhaus-solutions/plane-*` (`:<branch>` on every push; `:<version>` and `:stable` on a published release). Nothing in CI runs tests, lint or type checks, so run them yourself.
- No telemetry leaves an instance unless `OTLP_ENDPOINT` is set (`apps/api/plane/utils/otlp_endpoints.py`). Do not reintroduce a default collector or any call home to `plane.so`; the update check reads this repository's releases.
- The product is still called Plane. Upstream issue and PR numbers in existing comments (`makeplane/plane#4639`) refer to upstream's tracker and stay as history.

## Commands

- `pnpm dev` - Start all dev servers (web:3000, admin:3001, space:3002, live:3100); the API runs in Docker via `docker-compose-local.yml` on :8000
- `pnpm build` - Build all packages and apps
- `pnpm check` - Run all checks (format, lint, types)
- `pnpm check:lint` - OxLint across all packages
- `pnpm check:types` - TypeScript type checking
- `pnpm fix` - Auto-fix format and lint issues
- `pnpm turbo run <command> --filter=<package>` - Target specific package/app

## Code Style

- **Imports**: Use `workspace:*` for internal packages, `catalog:` for external deps
- **TypeScript**: Strict mode enabled, all files must be typed
- **Formatting**: oxfmt, run `pnpm fix:format`
- **Linting**: OxLint with shared `.oxlintrc.json` config
- **Naming**: camelCase for variables/functions, PascalCase for components/types
- **Error Handling**: Use try-catch with proper error types, log errors appropriately
- **State Management**: MobX stores live in each app's `store/` folder (`apps/web/store`, `apps/space/store`, `apps/admin/store`); stores shared across apps go in `packages/shared-state`
- **Testing**: All features require unit tests, use existing test framework per package
- **Components**: Primitives come from the published `@makeplane/propel` npm package (`@makeplane/propel/components/*`, `elements/*`, `icons`); composite/Plane-specific components live in `@plane/blocks` (`packages/blocks`, subpath imports only, e.g. `@plane/blocks/toast`)

## Backend dependencies (uv)

`apps/api` dependencies are managed with [uv](https://docs.astral.sh/uv/): declared in `apps/api/pyproject.toml`, pinned in `apps/api/uv.lock` (commit both). Groups: `dev` and `test` (installed by default; they use `psycopg-binary`), `production` (gunicorn + the source-built `psycopg-c`; production image and migration-check only). Lint config lives in `apps/api/ruff.toml`.

- uv must be exactly the `required-version` in `apps/api/pyproject.toml` (`uv self update <version>`); bump it together with the uv image in both Dockerfiles
- Set up a local env: `cd apps/api && uv sync`
- Inside the dev/test containers, always pass `--inexact` (`uv sync --inexact`): uv targets the image's system Python there, and an exact sync would uninstall pip
- Add/upgrade a dependency: `uv add <pkg>==<version>` (or `--group test`/`--group dev`), or edit `pyproject.toml` and run `uv lock`
- Run tools: `uv run python manage.py ...`, `uv run ruff check .`

## Migrations

- Generate migrations with `uv run python manage.py makemigrations <app> -n <name>`. The command also rewrites `apps/api/migrations_lockfile.txt`; commit it with the migration and never edit it by hand
- A merge conflict in the lockfile means another PR added a migration to the same app first: merge `preview`, delete your migration, and run `makemigrations` again
- `migration-check.yml` fails a PR that touches migrations when the lockfile does not match the migration graph

## Backend core app and domain signals

`apps/api/plane/core` is the Django app for backend code the other apps share. It has no models. `plane/core/signals.py` defines the domain signals (business and lifecycle events) and `BetterSignal`, the `Signal` subclass they are instances of; the module docstring lists each signal's kwargs.

- Send a signal where the event happens, with `signals.<name>.send_robust(sender=<Model>, ...)`. A receiver that fails is logged to `plane.exception` and returned, so it cannot break the sender; under pytest it is raised instead
- Put receivers in the app that reacts, in its `receivers.py`, decorated with `@receiver(signals.<name>, weak=False, dispatch_uid="<app>.<name>")`, and import that module from the app's `AppConfig.ready()` (see `plane/app/apps.py`). A receiver in a module nothing imports is never connected
- When adding a signal, add its kwargs to the docstring in `plane/core/signals.py`

## Backend tests (Docker)

The Django/pytest suite for `apps/api` runs in an isolated stack defined by `docker-compose-test.yml` at the repo root.

Prereq (once): `./setup.sh`, which generates `apps/api/.env` from `.env.example`.

- Full suite: `docker compose -f docker-compose-test.yml up --build --abort-on-container-exit --exit-code-from api-tests`
- Subset: `docker compose -f docker-compose-test.yml run --rm --build api-tests pytest -m unit`
- Teardown: `docker compose -f docker-compose-test.yml down -v`

See `apps/api/tests/RUNNING_TESTS.md` for the full walkthrough and troubleshooting; see `apps/api/plane/tests/TESTING_GUIDE.md` for test conventions and fixtures.

## Translations

Strings live in `packages/i18n/src/locales/<lang>/<namespace>.json`; `en` is the source of truth and every locale must have the same keys. Use the `translate` skill when changing locale files, and run `pnpm --filter=@plane/i18n sync:check` (CI runs it with `--ci`).

### Hardcoded strings

`pnpm --filter=@plane/i18n check:hardcoded` (run it yourself: no workflow does) fails on a change that adds user-facing strings bypassing `t()` in `apps/web`, `apps/admin`, `apps/space` or `packages/*` (JSX text, attributes such as `placeholder`/`title`/`label`, and object props such as `title`/`message`/`description`). It compares the PR's changed files, taken together, with their versions on the base branch, so existing strings, moved or renamed files and removed strings never fail it. Rewording an existing hardcoded string counts as adding one.

- For a string that must not be translated (a standalone product name such as `Wiki` or `Argus`, code samples), add `// i18n-ignore: <reason>` on the same line or on a comment-only line directly above (inside JSX children use `{/* i18n-ignore: <reason> */}`: a bare `//` there is text that renders on screen, and the check does not honour it). A marker covers one string: on a line with several, it covers none, so put each string that must not be translated on its own line. A product name inside a sentence still goes through `t()`; keep it untranslated via the Do-Not-Translate glossary in the `translate` skill. The reason is required: a marker without one is not honoured.
- `pnpm --filter=@plane/i18n hardcoded:check` prints the remaining hardcoded strings by package.

## Pull requests

Open PRs against `preview`. New `.py`, `.ts` and `.tsx` files need the `COPYRIGHT.txt` header (checked in CI, see `COPYRIGHT_CHECK.md`).
