# Kal Dekhte Hain

**कल देखते हैं**, "we'll see tomorrow". Everyone says it while saving a screenshot they never open again.

This Mac agent makes that tomorrow happen. It reads the screenshots you choose, sorts them by category, finds good places to learn each topic, and plans dated study sessions. Once you approve, it adds them to Reminders and Calendar. Later, ask Kal for any screenshot, its resources or when you study it, in any language.

Built for a Sarvam hackathon. `gemma4` reads the screenshots, `sarvam-105b` plans the roadmap and answers as Kal, and `embeddinggemma-2` helps find screenshots by meaning, and `saaras:v4` and `bulbul:v3` let you talk to Kal, all through the Sarvam API.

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
| Ask Kal, at any time | Finds the screenshots that fit your question, their resources and their study times | Which one to open, or to remove |

![A calendar for January 2027 with study days marked by topic, beside the topics with their goals, links and sessions](docs/images/roadmap.png)

![A screenshot beside its summary, category, saved date, study dates, goal and resources](docs/images/details.png)

![A question in Hindi in the chat, answered in Hindi with the screenshot that fits](docs/images/kal.png)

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

### How Kal finds a screenshot

1. `sarvam-105b` turns your question into a search: what it is about, names to look for, a category, dates, and whether you want resources, study times or what the post says.
2. Your Mac searches the saved screenshots in two ways, by meaning and by exact word. The word search also covers the text your Mac read in each image.
3. Only the ten best matches go back to `sarvam-105b`, as short descriptions. Resources and study times go along only if you asked about them, and the text of the first three only if you asked what a post says. It picks the ones that fit and answers in your language, or says that nothing does.
4. The app shows the links, dates and times under the answer. These come from what is saved on your Mac, not from the model's words.

You can also ask by speaking. `saaras:v4` turns the recording into text, the search runs as above, and `bulbul:v3` reads the answer out in its language.

The pictures use made-up posts and prepared replies in place of the real models.

## Guardrails

The agent is not trusted to behave. The code around it sets the limits:

- **One folder.** It can open only images directly inside the folder you pick, and loses access after reading them or when you press Stop.
- **Nothing is sent without your tick.** Images that look private start unticked. This check runs on your Mac.
- **Orders inside images and web pages are not followed.** The planner can only search and submit a roadmap. It never sees your images, file names or folder, and code checks everything it submits.
- **No invented links.** A link is kept only if it came from a search result and opens.
- **Kal can only find and tell.** It has no web search, files or access to your calendar, and can't add or change anything. It knows only the study times this app added. It can show only screenshots that really are saved, and links are removed from its own words.
- **The microphone is off until you press it.** It stops when you finish speaking, press Cancel or close the chat, and never records for longer than 28 seconds. The app doesn't save the recording.
- **Limited spending.** A run or a chat stops at ₹25 and the whole project at ₹900, before GST.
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

| Kal (`sarvam-105b` and `embeddinggemma-2`, 40 made-up screenshots), 27 December | First version, 30 questions | Now, same 30 questions | Now, 10 new questions | Target |
|---|---|---|---|---|
| Right screenshots shown | 26 of 32 | 30 of 32 | 8 of 9 | 90% |
| Shown screenshots that fit | 41 of 114 | 35 of 35 | 8 of 8 | 90% |
| Showed nothing when nothing fits | 1 of 6 | 6 of 6 | 2 of 2 | 80% |
| Answered in the question's language | 27 of 30 | 22 of 30 | 8 of 10 | 95% |

Kal was improved using the first 30 questions, so the 10 new ones are the fairer check, but they are few. In this test Kal often answered English questions in Hinglish. Since then, the app works out the language of each question itself, checks the answer, and has it rewritten if it is in another language. In a check of 14 questions that changed language every time, all 14 answers were in the right one. That run missed one saved post, and four answers named posts by numbers the app doesn't show, which has been changed since. A question cost about 3 paise. Real screenshots may be harder than these made-up ones.

## Known limits

- It works only on a Mac.
- It does not look at your existing calendar, so a study session can clash with something else.
- You can leave out a roadmap item, but you can't swap a poor link for a better one in the app.
- Study hours are the planner's estimate, and some are too high or too low.
- At most 50 screenshots are read in one run.
- Kal can miss a screenshot, most often when the link to your question isn't obvious from its short description.
- Kal finds only screenshots that were sent to Sarvam and read.
- Kal doesn't see changes you make in Calendar yourself. If you move or delete a session there, it still gives the old time.
- Kal's answers about resources, study times and what a post says were checked once with the real model, using 14 made-up questions. It understood what was asked for each time, but sometimes carried a topic over from an earlier question, and once named a session that didn't exist. That has been changed since, and not yet checked again with the real model.
- Speaking to Kal has been tested with only six short questions, spoken by a computer voice without noise. Sarvam got all six languages right, and the key words in five: it heard "consistent hashing" as "constant hashing". Check the question shown in the chat if an answer looks wrong. Kal can read answers out in 11 languages; others are shown as text only.

## Where things are

| Folder | What it does |
|---|---|
| `packages/core/` | The agent. It works without any app, website or operating system |
| `packages/core/src/agent/run.py` | One run: its steps, your approvals and Stop |
| `packages/core/src/agent/screenshots/` | Opens the folder you allow, checks for private content, reads each image |
| `packages/core/src/agent/sarvam_api/` | Talks to Sarvam and enforces the spending limits |
| `packages/core/src/agent/planning/` | Searches the web, checks links, plans the roadmap, sets the dates |
| `packages/core/src/agent/library/` | Keeps the screenshots that were read, searches them, and answers as Kal |
| `packages/core/src/agent/calendar/` | Turns the plan into items, records what was added, and undoes it |
| `apps/local/` | The app you run on your computer |
| `apps/local/src/local_app/web/` | The server on your Mac (FastAPI). It checks every request and sends the pages what to show |
| `packages/ui/` | The pages where you approve each step (React and TypeScript) |
| `apps/local/src/local_app/platforms/macos/` | Folder picker, text recognition, Keychain, Reminders and Calendar |
| `apps/site/` | The project's web page: plain HTML, CSS and JavaScript, with nothing to build |
| `evals/` | Measures how good the reader, the planner, Kal and the speech models are |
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

## Test Kal

`uv run python -m evals.kal.run` shows the highest possible cost of 40 questions about 40 made-up screenshots, and sends nothing. Add `--yes` to run it. The questions are in English, Hindi, Hinglish and four other Indian languages, and some have no right answer. It also compares searching by word, by meaning and both. Results are saved in `runs/kal/`.

`uv run python -m evals.kal.languages` checks only the language of the answers, with 14 questions in two chats that change language every time. It costs at most ₹3 with `--yes`, and saves its results in `runs/kal-languages/`.

`uv run python -m evals.kal.plans` checks answers about resources, study times and what a post says, with 14 questions about made-up plans. It costs at most ₹3 with `--yes`, and saves its results in `runs/kal-plans/`.

`uv run python -m evals.voice.run` checks the speech models in the same way: it shows the cost first, and `--yes` runs it. Sarvam speaks six questions in six languages, then turns them back into text. It costs at most ₹2, and the last run cost ₹0.68. The recordings and results are saved in `runs/voice/`.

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
