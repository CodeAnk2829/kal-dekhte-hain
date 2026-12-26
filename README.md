# Kal Dekhte Hain

**कल देखते हैं**, "we'll see tomorrow". Everyone says it while saving a screenshot they never open again.

This Mac agent makes that tomorrow happen. It reads the screenshots you choose, sorts them by category, finds good places to learn each topic, and plans dated study sessions. Once you approve, it adds them to Reminders and Calendar.

Built for a Sarvam hackathon. `gemma4` reads the screenshots and `sarvam-105b` plans the roadmap, both through the Sarvam API.

https://github.com/user-attachments/assets/8200b18e-0893-4a9f-b107-423d1dd387d6

**[See the project page](https://codeank2829.github.io/kal-dekhte-hain/)**

## How it works

| Step | What the agent does | What you decide |
|---|---|---|
| Folder | Opens only the folder you pick | Which folder |
| Images | Checks for private content on your Mac | Which images are sent to Sarvam |
| Topics | Sorts each screenshot into a category and names its topic | What to fix or leave out, and when you can study |
| Roadmap | Searches the web, checks that links open, sets the dates | Which sessions and reminders to add, after checking each screenshot's summary, saved date and resources |
| Done | Adds them to a separate "Study Roadmap" calendar and list | Whether to undo it all |

![A calendar for January 2027 with study days marked by topic, beside the topics with their goals, links and sessions](docs/images/roadmap.png)

![A screenshot beside its summary, category, saved date, study dates, goal and resources](docs/images/details.png)

<table>
<tr>
<td width="50%"><img src="docs/images/images.png" alt="The image approval page, with a bank message set apart as private and unticked"></td>
<td width="50%"><img src="docs/images/topics.png" alt="Six study topics with their categories, beside the days, dates and hours for studying"></td>
</tr>
<tr>
<td>A bank message is held back before anything is sent</td>
<td>You correct the topics and choose when to study</td>
</tr>
</table>

The pictures use made-up posts and prepared replies in place of the real models.

## Guardrails

The agent is not trusted to behave. The code around it sets the limits:

- **One folder.** It can open only images directly inside the folder you pick, and loses access after reading them or when you press Stop.
- **Nothing is sent without your tick.** Images that look private start unticked. This check runs on your Mac.
- **Orders inside images and web pages are not followed.** The planner can only search and submit a roadmap. It never sees your images, file names or folder, and code checks everything it submits.
- **No invented links.** A link is kept only if it came from a search result and opens.
- **Limited spending.** A run stops at ₹25 and the whole project at ₹900, before GST.
- **Undo.** It records each item it adds, so it removes only those.

The privacy check can miss things, and it can't recognise private chats, so look through the images yourself.

## Setup

**Starting from scratch?** The [user guide](docs/user-guide.md) covers installing, [checking that it works](docs/user-guide.md#check-that-it-works) and using each page. The short version:

You need a Mac, [uv](https://docs.astral.sh/uv/), a [Sarvam](https://dashboard.sarvam.ai) API key with credits, and a free [Tavily](https://tavily.com) API key for web search. It was built and tried on macOS 27.2.1.

1. Download the project.

   ```bash
   git clone https://github.com/CodeAnk2829/kal-dekhte-hain.git
   cd kal-dekhte-hain
   ```

2. Store your API keys in the Mac's Keychain. Each command asks for the key without showing it.

   ```bash
   security add-generic-password -U -a "$USER" -s kal-agent-sarvam -w
   security add-generic-password -U -a "$USER" -s kal-agent-tavily -w
   ```

3. In Sarvam's dashboard, open Settings → Workspace → Data policy and set Model APIs to "No retention". Without this, Sarvam keeps your data indefinitely.

4. Run the tests. They use no API credits.

   ```bash
   uv run pytest
   ```

## Run it

From this folder, in the Terminal app:

```bash
uv run kal-agent
```

Your browser opens on a page that only your Mac can reach. Use the Terminal app because macOS ties Reminders and Calendar permission to the app that starts the agent. Press Control-C there to close it.

To try it without your own screenshots, pick `evals/cases/demo/`. It has ten made-up ones: seven study posts on six topics (one with a hidden order to the AI), a joke, a job ad and a fake bank message that should start unticked. One full run with the real services cost ₹0.98 before GST.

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

"Well-known" and "sensible" are lists and ranges written for these cases. The planner was improved using the same cases. A well-known site can still give a poor page, such as an old version.

A later run planned 25 made-up topics at once: 23 had a well-known source, all 25 had sensible hours, and it cost ₹2.86 before GST. Three of its links were not in English, so the app now skips such pages.

## Known limits

- It works only on a Mac.
- It does not look at your existing calendar, so a study session can clash with something else.
- You can leave out a roadmap item, but you can't swap a poor link for a better one in the app.
- Study hours are the planner's estimate, and some are too high or too low.
- At most 50 screenshots are read in one run.

## Where things are

| Folder | What it does |
|---|---|
| `packages/core/` | The agent. It works without any app, website or operating system |
| `packages/core/src/agent/run.py` | One run: its steps, your approvals and Stop |
| `packages/core/src/agent/screenshots/` | Opens the folder you allow, checks for private content, reads each image |
| `packages/core/src/agent/sarvam_api/` | Talks to Sarvam and enforces the spending limits |
| `packages/core/src/agent/planning/` | Searches the web, checks links, plans the roadmap, sets the dates |
| `packages/core/src/agent/calendar/` | Turns the plan into items, records what was added, and undoes it |
| `apps/local/` | The app you run on your computer |
| `apps/local/src/local_app/web/` | The server on your Mac (FastAPI). It checks every request and sends the pages what to show |
| `packages/ui/` | The pages where you approve each step (React and TypeScript) |
| `apps/local/src/local_app/platforms/macos/` | Folder picker, text recognition, Keychain, Reminders and Calendar |
| `apps/site/` | The project's web page: plain HTML, CSS and JavaScript, with nothing to build |
| `evals/` | Measures how good the reader and planner are |
| `tests/` | Checks the code, with no network and no credits |
| `docs/` | [User guide](docs/user-guide.md), [design](docs/2026-12-25-kal-dekhte-hain-design.md) and [build plan](docs/2026-12-25-kal-dekhte-hain-plan.md) |

Apps can use `packages/core`, but it never uses an app, a web framework or anything that works only on a Mac. A test checks this.

## Change the pages

You need [Node](https://nodejs.org) 26 or newer only for this. The built pages are kept in Git, so running the app doesn't need it.

```bash
cd packages/ui
npm install
npm test
npm run build
```

`npm run build` puts the pages where the app finds them, so commit those files too. While you work, `npm run watch` builds after each change; reload the page to see it.

If you change what the server sends, in `apps/local/src/local_app/web/state.py`, run `uv run python -m local_app.web.types` to update the types the pages use.

## Change the project page

It's in `apps/site/`. To see it, run this and open http://localhost:8000:

```bash
python3 -m http.server --directory apps/site
```

Kal, the robot, is in `robot.js`: where it sits and what it says is the `SPOTS` list. Its 3D library is `vendor/three.js`; if you use a new part of it, bundle that file again as its first lines show.

GitHub publishes it again whenever a change to that folder reaches `main`.

## Test the screenshot reader

Run these from this folder.

1. Put about 30 screenshots with nothing private in them into `evals/cases/private/reader/`. Git ignores this folder.
2. Mark them on a page that stays on your Mac: `uv run python -m evals.reader.label`
3. See the highest possible cost, sending nothing: `uv run python -m evals.reader.run --split dev`
4. Send them to Sarvam and score the answers, using credits: add `--yes`
5. To see whether sending 4 images in a call changes the scores, run it again with `--alone --yes`, which sends one at a time

A random third is kept aside as `held` and should be run only once, at the end. Results are saved in `runs/reader/`, which Git also ignores.

## Test the planner

Needs a Tavily key, see the setup section. `uv run python -m evals.planner.run` shows the highest possible cost and sends nothing. Add `--yes` to run it, or `--case 1-one-topic --yes` for a single roadmap. The topics are made up. Results are saved in `runs/planner/`.

## Try Reminders and Calendar

Run this from the Terminal app: `uv run python -m evals.apple.try_calendar`. It adds one test event and one test reminder to "Study Roadmap", waits for you to look, then removes them.

## Platform checks, 25 December 2026

Run on macOS 27.2.1 with Python 3.13, before building anything.

| Check | Result |
|---|---|
| Read text in an image on the Mac | Passed |
| Add and remove a reminder | Passed |
| Add and remove a calendar event | Passed |
| `gemma4` classifies one diagram in a fixed format | Passed, ₹0.016 |
| `sarvam-105b` calls a tool and uses its result | Passed, ₹0.016 |

## License

[MIT](LICENSE)
