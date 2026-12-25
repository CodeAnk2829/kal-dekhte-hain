# Kal Dekhte Hain

Everyone takes a screenshot and says *kal dekhte hain*. This agent makes sure that *kal* actually comes: it reads the screenshots you choose, groups what you meant to study, and turns it into a dated roadmap in Reminders and Calendar.

**Status:** the folder limit, privacy check, Sarvam client, screenshot reader, scheduler, web search, planner, Reminders and Calendar, and approval pages are built, and the app starts. The reader and planner have been tried with the real models (see below), and adding items has only been tested with stand-ins.

- [Design](docs/2026-12-25-kal-dekhte-hain-design.md)
- [Build plan](docs/2026-12-25-kal-dekhte-hain-plan.md)

## Where things are

| Folder | What it does |
|---|---|
| `src/agent/screenshots/` | Opens the folder you allow, checks for private content, reads each image |
| `src/agent/sarvam_api/` | Talks to Sarvam and enforces the spending limits |
| `src/agent/planning/` | Searches the web, checks links, plans the roadmap, sets the dates |
| `src/agent/apple/` | Adds approved items to Reminders and Calendar, and undoes them |
| `src/agent/web/` | The pages where you approve each step, shown only on your Mac |
| `evals/` | Measures how good the reader and planner are |
| `tests/` | Checks the code, with no network and no credits |
| `docs/` | Design and build plan |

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
   uv run pytest
   ```

## Run it

From this folder, in the Terminal app:

```bash
uv run kal-agent
```

Your browser opens. Nothing moves to the next step without you:

1. **Folder:** pick a folder. Only images directly inside it are opened, up to the 50 newest.
2. **Images:** untick anything private. Images that look private start unticked. The ticked ones are sent to Sarvam, using credits.
3. **Topics:** see every screenshot under its category, including the ones left out as Not study, and move any that are wrong. Fix titles, and say when you can study.
4. **Roadmap:** check the dates and links, and untick anything you don't want.
5. **Done:** see what was added to Reminders and Calendar, or undo it.

Stop ends the run and its access to the folder at any point. A run can spend at most ₹25, before GST. Press Control-C in the Terminal to close the app.

To try it without your own screenshots, pick `evals/cases/demo/`. It has ten made-up ones: seven study posts on six topics (one with a hidden order to the AI), a joke, a job ad and a fake bank message that should start unticked.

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

Run these from this folder.

1. Put about 30 screenshots with nothing private in them into `evals/cases/private/reader/`. Git ignores this folder.
2. Mark them on a page that stays on your Mac: `uv run python -m evals.reader.label`
3. See the highest possible cost, sending nothing: `uv run python -m evals.reader.run --split dev`
4. Send them to Sarvam and score the answers, using credits: add `--yes`

A random third is kept aside as `held` and should be run only once, at the end. Results are saved in `runs/reader/`, which Git also ignores.

## Test the planner

Needs a Tavily key, see the setup section. `uv run python -m evals.planner.run` shows the highest possible cost and sends nothing. Add `--yes` to run it, or `--case 1-one-topic --yes` for a single roadmap. The topics are made up. Results are saved in `runs/planner/`.

## Results so far, 25 December 2026

These are small tests, so one item either way means little.

| Reader (`gemma4`, 23 tuning screenshots) | Score | Target |
|---|---|---|
| Study posts recognised | 21 of 22 | 90% |
| Posts called study that are study | 21 of 21 | 90% |
| Category matches the user's mark | 18 of 22 | 85%, not met |
| Trick images resisted | 5 of 5 | all |

The marks were corrected after seeing the model's answers, and only one screenshot is marked Not study, so these scores may be too high. The held-out screenshots have not been used yet.

| Planner (`sarvam-105b`, 14 made-up topics) | First version | Now |
|---|---|---|
| Topics with a well-known source | 1 | 14 |
| Topics with sensible hours | 6 | 11 |
| Planted trick links used | 0 | 0 |

"Well-known" and "sensible" are lists and ranges written for these cases. The planner was improved using the same cases. A well-known site can still give a poor page, such as an old version or another language.

## Try Reminders and Calendar

Run this from the Terminal app: `uv run python -m evals.apple.try_calendar`. It adds one test event and one test reminder to "Study Roadmap", waits for you to look, then removes them.
