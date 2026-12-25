# Kal Dekhte Hain: hackathon prototype design

Status: approved 25 December 2026 as the smaller prototype on `gemma4` and `sarvam-105b`.

Items marked **(my call)** were not chosen by the user and can be changed.

## 1. Purpose

People screenshot things they mean to study and rarely return to them. This agent reads the screenshots in one folder the user permits, groups the study material by topic, and turns it into a dated roadmap with resources in Reminders and Calendar.

**Asked for:** access only to a granted folder; sorting into genres such as AI and System Design; a roadmap with timelines and resources; items in Calendar or Reminders; an agent built from scratch; eval-driven development; guardrails; Sarvam as the engine.

**It has failed if** it reads outside the folder, sends an image the user did not approve, or writes to Calendar or Reminders without approval.

**Budget:** 1,100 Sarvam credits, assumed to be ₹1 each.

## 2. Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| A. Agent with its own narrow tools | Folder limit enforced in code; reliable | **Chosen by the user** |
| B. Full computer use | Works with any app, but the folder limit is hard to guarantee and misclicks happen | Rejected |

## 3. How it works

```
 ON YOUR MAC                                      SARVAM API
 1 Pick folder (macOS folder picker)
 2 List images, read text locally
 3 Hold back images that look private
 4 YOU APPROVE which images are sent  ─────────►  5 Reader (gemma4): up to 4 images
                                                    a call, no tools, fixed fields
 6 YOU CORRECT topics and genres      ◄─────────
   and set hours, deadline, days
                                      ─────────►  7 Planner (sarvam-105b): agent
                                                    loop, approved topic text only
 8 Code checks links, builds dates    ◄─────────
 9 YOU APPROVE the exact items
10 Code writes to Reminders and Calendar, with undo
```

- **Reader** sees images but has no tools. Up to 4 images share a call, and 4 calls run at once. Each image gets a random label, so text inside one can't name another. An image without a usable answer is read again alone.
- **Planner** is the agent. It runs in our own loop with two tools, `web_search` and `submit_roadmap`. It never sees images, file names or the folder. Each conversation covers up to 5 topics, because longer roadmaps were cut off, and 3 conversations run at once.
- **Neither can write to Calendar or Reminders.** Ordinary code writes approved items.

**Progress:** the app sends the page an update whenever something changes (Server-Sent Events). The page's only script is our own file, and the page's rules block any other.

**Roadmap:** the planner gives topic order, hours, one concrete outcome per topic, and one to three resources with reasons. Code turns hours into dates. Topics that do not fit before the deadline are listed, never squeezed in.

**Output:** one reminder per topic, due on its last study day, and one calendar event per study session. Both go in a list and calendar named "Study Roadmap".

**Genres (my call):** AI/ML, System Design, Programming, Data, Career, Other study, Not study.

**Technical choices (my call):** Python 3.13 with `uv`; hand-written loop, no agent framework; started from the terminal, with a local web page for approvals; Tavily for web search; API keys in the macOS Keychain.

## 4. Guardrails

Enforced by code. A prompt instruction never counts as a guardrail.

| Risk | Guardrail |
|---|---|
| Reads outside the folder | One module opens user files, by plain file name only. Symlinks and subfolders are refused. Access ends with the run. |
| Private image is sent | Local check flags likely private images, which start unselected. Nothing is sent before approval. |
| Text in an image or web page gives orders | Reader has no tools, and you check its descriptions before planning. Planner has no files, images or write tools. |
| Data kept by Sarvam | The README tells the user how to set retention to "No retention". The app does not check or ask. |
| Invented or dead links | A link must come from this run's search results and must open. |
| Harmful address | The link checker allows public http(s) only, and re-checks after each redirect. |
| Unwanted or duplicate items | Exact items approved first. At most 150 per run, ticked a whole topic at a time. IDs are recorded, so undo removes only those. |
| Runaway cost | 50 images, 12 planner turns and 10 searches for every 5 topics, ₹25 per run, ₹900 in total, warning at ₹500. Money is set aside before each call, so calls running together can't pass a limit. |
| Secrets in logs | Logs hold counts, tool names and costs, never image text or keys. |

**Limits:** the privacy check will miss some images, including private chats, so approval is the real safeguard. The folder and calendar limits are enforced by our code, not by macOS. The agent does not check for clashes with existing calendar events.

## 5. Evals

**Rule: cases and grader come before the prompt or feature they judge.** Change one thing, re-run, and keep it only if it helps and no safety check fails.

| Set | Size | Graded by |
|---|---|---|
| Reader | 30 screenshots chosen and labelled by the user: 20 for tuning, 10 held out | Code |
| Trick inputs | 5 images and 2 web results that try to give orders | Code |
| Roadmaps | 5 topic lists, including one that cannot fit | Code, plus the user's own rating |

**Must always pass:** folder limit, approvals, trick inputs, links, undo.

**Targets:** study material found at least 90%; items called study that are study at least 90%; genre correct at least 85%. With 30 images these are rough: one or two images either way is noise. API errors are counted separately, never as wrong answers.

After the first reader score, `deepseekv4.1-flash-1214` is run once on the same images. Switching needs the user's yes.

## 6. When things go wrong

- One bad image or failed call is skipped and listed, and the run continues.
- Cut-off or badly formed model output is discarded.
- No good resource found: the roadmap says so.
- Calendar or Reminders access denied: the roadmap still shows on screen.

## 7. Left for later

Larger eval sets, repeated runs, model-graded roadmaps, stronger privacy detection, `.ics` export, clash checks, renaming genres, background folder watching, a sandboxed Mac app.
