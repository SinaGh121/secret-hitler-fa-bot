# PROJECT_CONTEXT.md

Living overview of the project for continuity across chats.

## Purpose
- Telegram bot implementation of the Secret Hitler card game.
- This repo is a Persian/Farsi-oriented fork with RTL text and localized strings.

## Runtime entry point
- `MainController.py` is the bot entry point and runs a polling loop using `python-telegram-bot` 12.8.

## Configuration
- `Constants/Config.py` loads `BOT_TOKEN`, `ADMIN_ID`, and `STATS_PATH` from env or `.env` (via `python-dotenv`).
- `BOT_TOKEN` is required; startup raises if missing.
- `STATS_PATH` defaults to `stats.json` at the repo root; `Constants/Config.py` resolves relative paths and exposes `load_stats`/`save_stats` helpers.
- `Commands.py` configures logging to `logs/logging.log` and now creates the `logs/` directory on startup.
- Optional runtime version env vars used by `/version`: `GIT_SHA` (preferred), `SOURCE_VERSION`, `GITHUB_SHA` (short SHA output).

## Architecture overview
- `Commands.py`: Telegram command handlers (help, start, join, board, votes, etc).
- `MainController.py`: game flow and callback query handlers (nomination, voting, policy enactment, executive actions).
- `GamesController.py`: owns the game registry and JSON snapshots. Tests use init() without recovery.
- `Boardgamebox/`: core game data structures (`Board`, `Game`, `Player`, `State`).
- `Constants/Cards.py`: role sets, policy deck definitions, and canonical constants for roles, policies, and track actions.
- `MainController.py` uses Unicode LTR isolates for Latin names in RTL messages and maps Ja/Nein to Persian labels for vote display.
- `Commands.py` resolves the bot username at runtime for the join fallback message.
- `Boardgamebox/Board.py` renders board tracks with blue (liberal), red (fascist), and white (empty) emoji squares.
- Temporary `/testboard` command is currently disabled (implementation remains for later use).

## State and data
- GamesController.games is snapshotted as JSON beside STATS_PATH (default stats.games.json). Startup restores lobbies, active turns, scheduled steps, pending deliveries and one-use choices. Keep snapshots private. They contain roles, ballots and cards.
- Stats are read/written as JSON via `STATS_PATH`; file is not tracked in the repo.

- GameMessages.py queues game actions before delivery. Only the addressed private user can use a current button. A dispatcher tick handles delays and retries. /resume retries failed messages for the requesting chat.
- Use one polling process and one writer per data directory. A crash during delivery may repeat messages. Previously consumed buttons remain invalid after a saved transition.
- Boardgamebox/Player.py isolates mixed names. Preserve ALM, LRM, RLM, LRI/PDI and emoji variation selectors when editing Persian strings.

## Tests

- tests/test_GameFlow.py covers 5-10 players, callbacks, elections, powers, victory, retries, restarts and Persian formatting. Run python -m unittest discover -s tests with Python 3.10, installed requirements and a placeholder BOT_TOKEN.
- `tests/test_Commands.py` uses `ptbtest` with a `Mockbot`.
- Tests assert localized Persian output via Unicode-escape substrings.
- Test setup injects a minimal `request` stub into `Mockbot` for `Updater` compatibility.
- Test setup patches `Mockbot.getMe` to pass the required `is_bot` argument to `telegram.User`.
- Test setup stubs `Mockbot.delete_webhook` and patches `UserGenerator.get_user` at the class level for the updated `telegram.User` signature.
- Tests call `dispatcher.process_update` directly (no polling threads).
- Tests pass `parse_mode="Markdown"` to generate `bot_command` entities.

## Deployment

- The deployment workflow serializes runs and provisions one 1 GB bot_data volume in iad only when the app has zero volumes. Existing volumes are never replaced by this step.

- Fly mounts bot_data at /data for stats.json and stats.games.json. Verify volume availability and copy any existing stats before switching paths. Do not run multiple replicas against separate snapshots.
- `Dockerfile` uses `python:3.10-slim`, installs build tools for `cryptography`, and runs `MainController.py`.
- `Dockerfile` accepts `GIT_SHA` as a build arg and sets it as a runtime env var for `/version`.
- `fly.toml` builds from the Dockerfile and defines a `bot` process.
- GitHub Actions workflow `.github/workflows/fly-deploy.yml` deploys on pushes to `master` and injects `GIT_SHA` (requires `FLY_API_TOKEN`).

## Repo map
- `README.md`: user-facing overview and commands.
- `requirements.txt`: pinned dependencies including `python-telegram-bot==12.8` and `ptbtest`.
- `Commands.py`, `MainController.py`, `GamesController.py`: core bot logic.
- `Constants/`: config and card definitions.
- `Boardgamebox/`: game state classes.
- `Rules/Secret_Hitler_Rules.pdf`: official rulebook source.
- `Rules/Secret_Hitler_Rules_Detailed.md`: detailed internal rules reference derived from the rulebook.
- `tests/test_Commands.py`: command tests with mock Telegram bot.
- `Dockerfile`, `fly.toml`: deployment configuration.
- `.gitignore`: ignores `.env`, `logs/`, `stats.json`, `__pycache__/`, `*.pyc`, and `Rules/Secret-Hitler-Online-development/`.
- `logs/`, `stats.json`: generated at runtime and ignored by `.gitignore`.
