# Kal Dekhte Hain

Everyone takes a screenshot and says *kal dekhte hain*. This agent makes sure that *kal* actually comes: it reads the screenshots you choose, groups what you meant to study, and turns it into a dated roadmap in Reminders and Calendar.

**Status:** the folder limit, privacy check, Sarvam client, screenshot reader, scheduler, web search, planner, and Reminders and Calendar parts are built. The reader and planner have not been tested with the real models yet, and adding items has only been tested with stand-ins. The approval pages are not built yet.

- [Design](docs/2026-12-25-kal-dekhte-hain-design.md)
- [Build plan](docs/2026-12-25-kal-dekhte-hain-plan.md)

## Models

Both run through one Sarvam API key: `gemma4` reads the screenshots and `sarvam-105b` plans the roadmap.

## Setup

Needs macOS and [uv](https://docs.astral.sh/uv/).

1. Store your API keys in the Mac's Keychain. Each command asks for the key without showing it.

   ```bash
   security add-generic-password -U -a "$USER" -s kal-agent-sarvam -w
   security add-generic-password -U -a "$USER" -s kal-agent-tavily -w
   ```

2. In Sarvam's dashboard, open Settings → Workspace → Data policy and set Model APIs to "No retention". Without this, Sarvam keeps your data indefinitely.

3. Run the tests. They use no API credits.

   ```bash
   cd kal-agent
   uv run pytest
   ```

## Platform checks, 25 December 2026

Run on macOS 27.2.1 with Python 3.13, before building anything.

| Check | Result |
|---|---|
| Read text in an image on the Mac | Passed |
| Add and remove a reminder | Passed |
| Add and remove a calendar event | Passed |
| `gemma4` classifies one diagram in a fixed format | Passed, ₹0.016 |
| `sarvam-105b` calls a tool and uses its result | Passed, ₹0.016 |

Start the agent from the Terminal app, because macOS ties Calendar and Reminders permission to the app that launches it.

## Test the screenshot reader

Run these from `kal-agent/`.

1. Put about 30 screenshots with nothing private in them into `evals/cases/private/reader/`. Git ignores this folder.
2. Mark them on a page that stays on your Mac: `uv run python evals/label.py`
3. See the highest possible cost, sending nothing: `uv run python evals/run_reader.py --split dev`
4. Send them to Sarvam and score the answers, using credits: add `--yes`

A random third is kept aside as `held` and should be run only once, at the end. Results are saved in `runs/reader/`, which Git also ignores.

## Test the planner

Needs a Tavily key, see the setup section. Run from `kal-agent/`: `uv run python evals/run_planner.py` shows the highest possible cost and sends nothing. Add `--yes` to run it, or `--case 1-one-topic --yes` for a single roadmap. The topics are made up. Results are saved in `runs/planner/`.

## Try Reminders and Calendar

Run this from the Terminal app, in `kal-agent/`: `uv run python evals/try_calendar.py`. It adds one test event and one test reminder to "Study Roadmap", waits for you to look, then removes them.
