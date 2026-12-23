# Running Frappe without bench: report

Branch: https://github.com/iamejaaz/frappe/tree/feat/run-without-bench (based on upstream develop commit https://github.com/frappe/frappe/commit/9526bdd678b16867668e4ed3e0d6b088348d6648). Date: 2026-12-23.

## Result

One command, run in an empty folder, ends with a running desk where Administrator can log in:

```
uvx --from frappe-17.0.0.dev0-py3-none-any.whl frappe new demo --port 18000 --start
```

- No bench, no node, no yarn, no database server. The site uses SQLite.
- It needs `uv` and a `redis-server` binary on the PATH. Nothing else has to be set up by hand.
- `frappe-17.0.0.dev0-py3-none-any.whl` is a wheel built from this branch that includes the prebuilt desk assets. It is not on PyPI, so the command points at the wheel file.
- `--port 18000` is only there because 8000 is taken on the test server. The default is 8000.

Measured on a shared server (4 CPUs, 15 GB RAM, Python 3.14.10, uv 0.13.6):

| Run | Time until the server answers | Time for the browser to get through login |
|---|---|---|
| Cold: empty folder, empty package cache | 101.4 s | 41.0 s (first page loads on a new install are slow) |
| Warm: packages already cached by uv | 29.7 s | 5.8 s |
| `frappe start` on a project that already exists | 1.5 s | 5 to 6 s |

Proof run: headless Chromium (Playwright) opened the login page, logged in as Administrator, completed the setup wizard with example.com data, created a ToDo and opened the ToDo list. The save call returned 200, Socket.IO was connected, and there were 0 console errors and 0 failed requests. The scheduler was active and the worker completed scheduled jobs.

## Why bench is needed today

Bench does two jobs. It builds a folder layout that frappe assumes, and it starts the processes frappe needs. Frappe has no command of its own, so bench is also the only way to type a frappe command. Bench forwards every command it does not own like this: `cd sites && ../env/bin/python -m frappe.utils.bench_helper frappe <args>` ([bench bench/cli.py:198-201](https://github.com/frappe/bench/blob/8b7bd1de9292446bec35b712bd72d3de2dcb4ca1/bench/cli.py#L198-L201)).

| # | What frappe assumes | Where |
|---|---|---|
| 1 | The working directory must be `sites/` | `frappe.init` defaults `sites_path` to `.` ([frappe/__init__.py:287](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/__init__.py#L287)). Bench always does `chdir sites` before it runs frappe ([bench bench/cli.py:198-201](https://github.com/frappe/bench/blob/8b7bd1de9292446bec35b712bd72d3de2dcb4ca1/bench/cli.py#L198-L201)). |
| 2 | `sites/apps.txt` must exist | The command loader reads `./apps.txt` and raises if it is missing ([frappe/utils/bench_helper.py:179](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/utils/bench_helper.py#L179), [frappe/apps.py:167](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/apps.py#L167)). Bench writes this file by listing the `apps/` folder. |
| 3 | A `logs/` folder one level above `sites/` | The logger opens `../logs/<name>.log` ([frappe/utils/logger.py:66](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/utils/logger.py#L66)). Without it, `new-site` crashes with FileNotFoundError. |
| 4 | The bench root is guessed from where the frappe package sits | `get_bench_path()` is three folders above `frappe/__init__.py` unless `FRAPPE_BENCH_ROOT` is set ([frappe/utils/__init__.py:671](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/utils/__init__.py#L671)). In a pip install this resolves to `<venv>/lib`. Flow uses it for its log, socket and state folders ([frappe/flow/daemon/lifecycle.py:421-438](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/flow/daemon/lifecycle.py#L421-L438)), translations use it ([frappe/translate.py:623](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/translate.py#L623)), archived sites use it ([frappe/commands/site.py:1206](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/commands/site.py#L1206)). |
| 5 | `apps/<app>/<app>` layout for the asset build | esbuild derives `apps/`, `sites/` and `sites/assets/` from the bench root ([esbuild/utils.js:5-15](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/esbuild/utils.js#L5-L15)). So the JS build only works when every app is a source checkout inside `apps/`. |
| 6 | node and yarn at build time | `bench build` runs `yarn run build` or `yarn run production` in the frappe checkout ([frappe/bundler.py:94](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/bundler.py#L94), [frappe/bundler.py:120](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/bundler.py#L120)). Even `--using-cached`, which skips the build, still starts node to write `assets.json`. |
| 7 | `sites/assets/` with symlinks and `assets.json` | Each app's `public/` folder is linked to `sites/assets/<app>` ([frappe/bundler.py:299-304](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/bundler.py#L299-L304)). Every page reads `assets/assets.json` relative to the working directory ([frappe/utils/__init__.py:1103](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/utils/__init__.py#L1103)). The dev server serves `/assets` from `sites/assets` ([frappe/app.py:665](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/app.py#L665)). |
| 8 | `sites/common_site_config.json` | Holds the redis URLs and ports. Without it frappe falls back to ports nobody listens on: 11311 and 13311 ([frappe/config.py:125-128](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/config.py#L125-L128)). |
| 9 | redis for cache | `setup_cache()` has no fallback ([frappe/utils/redis_wrapper.py:415](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/utils/redis_wrapper.py#L415)). Measured: login works without redis, but `/desk` fails with SessionBootFailed ([frappe/www/desk.py:62](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/www/desk.py#L62)). |
| 10 | redis for the queue | `enqueue` only runs the job directly when redis is down during migrate ([frappe/utils/background_jobs.py:277](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/utils/background_jobs.py#L277)). Otherwise it raises. |
| 11 | redis 6 or newer features | The client cache sends `CLIENT TRACKING` on every connection ([frappe/utils/redis_wrapper.py:452](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/utils/redis_wrapper.py#L452)). This is why fakeredis cannot replace redis today. |
| 12 | Several processes | Bench writes a Procfile and starts it with honcho ([bench bench/utils/system.py:150-169](https://github.com/frappe/bench/blob/8b7bd1de9292446bec35b712bd72d3de2dcb4ca1/bench/utils/system.py#L150-L169), [bench bench/config/templates/Procfile:1-20](https://github.com/frappe/bench/blob/8b7bd1de9292446bec35b712bd72d3de2dcb4ca1/bench/config/templates/Procfile#L1-L20)): two redis servers, web, socketio, watch, schedule, worker. |
| 13 | Site chosen by host name | The web app picks the site from the Host header ([frappe/app.py:206](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/app.py#L206)). `bench serve` passes the default site; a plain WSGI or ASGI server does not, so `127.0.0.1` gives a 404. |
| 14 | Paths that assume `../env` and `../apps` | [frappe/commands/utils.py:611](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/commands/utils.py#L611) looks for `../env/bin`. [frappe/commands/site.py:1663](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/commands/site.py#L1663) reads `../apps/frappe/frappe/database/...`. |
| 15 | No `frappe` command | `pyproject.toml` has no `[project.scripts]`. The only entry is `python -m frappe.utils.bench_helper`, which prints `bench` as its program name. |
| 16 | Not installable from PyPI | Two dependencies are git URLs ([pyproject.toml:28](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/pyproject.toml#L28), [pyproject.toml:44](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/pyproject.toml#L44)), which PyPI rejects. `mysqlclient` ([pyproject.toml:29](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/pyproject.toml#L29)) compiles against MariaDB headers. Python must be 3.14 exactly ([pyproject.toml:7](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/pyproject.toml#L7)). `pip install frappe` today installs an empty 0.0.1 placeholder: https://pypi.org/project/frappe/ |

These are only conveniences, frappe runs without them: the Procfile and honcho, `config/redis_*.conf`, `sites/apps.json`, the root `patches.txt`, `logs/bench.log`, the backup cron line, port picking, the git clone wrapper, supervisor and nginx config.

## Research summary

**Already in frappe, and enough to build on**

- SQLite sites are merged (https://github.com/frappe/frappe/pull/31156). They are still marked experimental and ERPNext does not support them. SQLite allows one writer at a time (https://github.com/frappe/frappe/issues/48808). A SQLite site can move to MariaDB later (https://github.com/frappe/frappe/pull/47523).
- `frappe/asgi.py` serves the web app, `/assets` and Socket.IO from one process ([frappe/asgi.py:1-29](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/asgi.py#L1-L29)). Realtime is Python now, so node is not needed at run time.
- Upstream CI publishes a 16 MB archive of built assets for every develop commit: `https://github.com/frappe/frappe/releases/download/assets-develop/frappe-<sha>.tar.gz` ([.github/actions/setup/action.yml:284-294](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/.github/actions/setup/action.yml#L284-L294)). An open issue asks for frappe to use these itself: https://github.com/frappe/frappe/issues/49062

**Tried before**

- `pip install frappe` installs an empty 0.0.1 placeholder: https://pypi.org/project/frappe/ . The blocker named by a maintainer is the bench folder layout and editable installs: https://github.com/frappe/frappe/issues/16825
- Running without redis was built and closed unmerged. It passed CI but was judged too large and risky in one piece: https://github.com/frappe/frappe/pull/39505 . The open umbrella issue asks for SQLite by default, no redis and in process queues: https://github.com/frappe/frappe/issues/39459
- Pilot is the new bench (https://github.com/frappe/pilot). It installs with one line but is still a bench: same folder layout, needs node and redis.
- frappe_docker gives one command (`docker compose -f pwd.yml up -d`) but pulls a 1.5 GB image and runs about 10 containers: https://github.com/frappe/frappe_docker/blob/main/pwd.yml
- A 2020 forum guide ran frappe without bench with a small wrapper around `bench_helper.py`. Its repo is dead: https://discuss.frappe.io/t/steps-to-install-erpnext-without-bench/64757

**Other frameworks**

- Laravel, Django, Rails 8, Wagtail and Strapi all default to SQLite and need no extra service to start.
- Rails 8 replaced redis with database backed queue, cache and websockets: https://rubyonrails.org/2024/11/7/rails-8-no-paas-required
- Laravel starts server, queue worker and asset watcher with one command (`composer run dev`): https://laravel.com/docs/installation
- Django ships its admin assets inside the wheel. That is the model used here for the desk assets.

**Packaging**

- flit copies every file in the package folder into the wheel, so assets unpacked into `frappe/public/dist` before the build are shipped. flit has no build hooks: https://flit.pypa.io/en/stable/pyproject_toml.html
- `uvx --from <wheel or git url> <command>` creates the environment and runs a console script in one step: https://docs.astral.sh/uv/guides/tools/

The full research with all links is in RESEARCH.md in the work folder (not committed).

## Approaches tried

| # | Approach | Result | Numbers |
|---|---|---|---|
| 1 | A `frappe` console command that creates the folder layout itself (`frappe new`, `frappe start`) | **Works. Built on this branch** | `frappe new` 27 s with packages installed |
| 2 | Find the project from the installed package and the working directory | **Works. Built.** The command walks up to the folder that has `sites/apps.txt`, changes into `sites/` and sets `FRAPPE_BENCH_ROOT` | no measurable cost |
| 3 | Ship prebuilt assets inside the wheel, so node and yarn are not needed | **Works. Built.** `assets.json` is written in Python and equals the official manifest (85 and 16 keys) | wheel 49 MB, built in 8.8 s |
| 4 | Download the prebuilt assets archive at run time | Works by hand (1.0 s for 16 MB). Not built in: an installed package does not know its commit, and fork commits have no archive | 1.0 s |
| 5 | SQLite as the database | **Works. Used as the default** | new site 19.5 s |
| 6 | Auto started private MariaDB (system `mariadbd`, own data folder, own port) | Works, but needs the MariaDB server binary on the machine | 1.6 s to initialise, new site 30.3 s |
| 7 | pip installable Postgres (`pixeltable-pgserver` 0.7.2, PostgreSQL 16.15) | Fails as root (Postgres refuses to run as root). Works as a normal user | new site 39.5 s |
| 8 | pip installable MariaDB server | Does not exist on PyPI | |
| 9 | No redis at all | Fails. Login works, `/desk` returns Server Error (SessionBootFailed, [frappe/www/desk.py:62](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/www/desk.py#L62)) | |
| 10 | fakeredis TCP server instead of redis | Fails. Cache, enqueue and a worker work, but the client cache needs `CLIENT TRACKING` ([frappe/utils/redis_wrapper.py:452](https://github.com/frappe/frappe/blob/9526bdd678b16867668e4ed3e0d6b088348d6648/frappe/utils/redis_wrapper.py#L452)) | |
| 11 | pip installable redis (`redislite`, compiles redis 6.2.14) | Works for cache, client cache, queue and worker. Not used: it needs a C compiler and adds 46 s | 46 s to install |
| 12 | Private `redis-server` started by `frappe start` | **Works. Built.** One redis on the port after the web port, no persistence | starts in under 1 s |
| 13 | One process for web, assets and Socket.IO | **Works. Built** on the existing `frappe.asgi` app | answers in 1.5 s |
| 14 | Background jobs and scheduler inside the same process | Not tried. RQ needs its own process, so `frappe start` starts a worker and the scheduler as children and stops them on exit | |
| 15 | `uvx` one liner from a wheel | **Works. This is the final command** | 101.4 s cold, 29.7 s warm |
| 16 | `uvx --from git+https://github.com/iamejaaz/frappe@feat/run-without-bench` | Installs, then stops with "This install of frappe has no built assets", because a git checkout has no built assets | 3 min 24 s (mostly the clone) |
| 17 | Docker one liner (`pwd.yml`, port moved to 18080) | Stopped. After 381 s the image pull had not finished and the server load was at 15. Containers and the pulled image were removed | over 381 s |

## What was built

Two commits on the branch:

1. https://github.com/iamejaaz/frappe/commit/4cc80f0447aac5dedf001216d9721aa795b59455 `feat: write assets.json from built bundles without node`. Adds `frappe.bundler.write_assets_json()`, which writes `sites/assets/assets.json` from the bundles in each app's `public/dist`. It produces the same keys as `esbuild --using-cached`.
2. https://github.com/iamejaaz/frappe/commit/5a1b8b112c39dafa47a28cfbbde3bdc0963606cf `feat: add frappe command to create and run a project without bench`. Adds `frappe/cli.py` and the `frappe` console script in `pyproject.toml`.

How the command works:

- `frappe new <name>` creates `<name>/sites/apps.txt`, `<name>/sites/common_site_config.json` and `<name>/logs/`, creates the site `<name>.localhost` with the existing `new-site` command (SQLite by default), sets it as the default site, links `sites/assets` with the existing `make_asset_dirs()` and writes `assets.json`.
- `frappe start` starts redis if nothing is listening on the configured port, starts `worker` and `schedule` as child processes, and serves the existing `frappe.asgi` app (web, assets, Socket.IO) with uvicorn. Ctrl+C stops everything, including the Flow server that frappe starts on its own.
- Every other command is the bench command of that name: `frappe migrate`, `frappe console`, `frappe new-site`, `frappe run-tests` and so on. They run through the same `bench_helper` code that bench uses.
- Nothing that bench uses was changed. The diff only adds code.

Tests run on a MariaDB site of my own, through `frappe --site <site> run-tests`: `test_bundler` 4 passed, `test_background_jobs` 15 passed, `test_caching` 17 passed, `test_todo` 7 passed, `test_db` 185 passed (100 skipped), `test_redis` 3 passed. `pre-commit` passes on the changed files.

How the wheel is built (three steps, no node): download the assets archive of the base commit, unpack it into the checkout, run `uv build --wheel`.

## What still needs bench or is not supported

- **redis.** A `redis-server` (or `valkey-server`) binary must be on the PATH. Without it `frappe start` stops with a clear message.
- **A compiler and MariaDB headers at install time.** `mysqlclient` is a hard dependency and is compiled during install, even for a SQLite site.
- **PyPI.** The wheel cannot be uploaded while two dependencies are git URLs. So the command needs a wheel file or URL, not just a package name.
- **Building assets.** `frappe build` and `frappe watch` still assume `apps/<app>` and need node and yarn. Changing desk JS or CSS still needs a bench.
- **Auto reload.** `frappe start` does not restart when Python files change. `frappe serve` still reloads, but it has no realtime.
- **Other apps.** `get-app` is a bench command. An app would have to be installed with pip from a wheel that includes its assets, and added to `sites/apps.txt` by hand. Not tested.
- **ERPNext.** It does not support SQLite. `frappe new --db-type mariadb` passes through to `new-site`, which then asks for the root password. Only the `new-site` path was tested with MariaDB.
- **Production.** No nginx, supervisor, gunicorn workers, TLS, backups cron or `bench update`. This is a development setup.
- **Several sites by host name.** `frappe start` serves the default site on every host name. Not tested with more than one site.
- **Windows and macOS.** Not tested.
- **A failed `frappe new`** leaves the half made folder behind.
- **No tests were added** for the new command.

## What a real upstream PR would need

1. Agreement first. The repo asks for an issue before a new command. The umbrella issue is https://github.com/frappe/frappe/issues/39459
2. A release step that builds the wheel with assets. CI already builds the assets for every commit, so it is one more job that unpacks them and runs the wheel build.
3. PyPI blockers removed: publish the PyPika and gunicorn forks (or move off them), and make `mysqlclient` an optional extra so a SQLite install needs no compiler.
4. One source of truth for `assets.json`. Today the rules exist in `esbuild/esbuild.js` and now also in Python. The build should write a manifest into `public/dist` that Python only copies.
5. Tests for `frappe new`, `frappe start` and `write_assets_json()`.
6. Optional redis, in small steps as the review of https://github.com/frappe/frappe/pull/39505 asked: first make the client cache tolerate a server without `CLIENT TRACKING`, then an in process queue for development.
7. A reload option for `frappe start`, and `frappe build` working from an installed package.
8. A decision on the default site: the command sets `frappe.app._site` in process, the same thing `bench serve` does. An environment variable read by `frappe.asgi` would be cleaner.
9. Documentation, and a decision on how this sits next to Pilot.
