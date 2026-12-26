# User guide

Kal Dekhte Hain turns a folder of saved screenshots into study sessions in your Mac's Calendar and Reminders. You approve every step.

- [Set up once](#set-up-once)
- [Check that it works](#check-that-it-works)
- [Make a roadmap](#make-a-roadmap)
- [Stop, undo and spending](#stop-undo-and-spending)
- [If something goes wrong](#if-something-goes-wrong)
- [Your data](#your-data)

## Set up once

You need a Mac and an internet connection. Type the commands below into the **Terminal** app, which you can find with Spotlight (Command-Space).

### 1. Install uv

uv downloads Python and everything else the app needs.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Close Terminal and open it again afterwards.

### 2. Download the project

```bash
git clone https://github.com/CodeAnk2829/kal-dekhte-hain.git
```

```bash
cd kal-dekhte-hain
```

If your Mac offers to install the command line developer tools, accept, then run the first command again.

### 3. Get two API keys

| Key | Where | Used for | Cost |
|---|---|---|---|
| Sarvam | [dashboard.sarvam.ai](https://dashboard.sarvam.ai) | Reading screenshots and planning | Uses your Sarvam credits |
| Tavily | [tavily.com](https://tavily.com) | Searching the web | 1,000 free searches a month. A roadmap uses at most 10 for every 5 topics. |

### 4. Store the keys

They go into your Mac's Keychain, not into a file. Run each command and paste the key when asked, twice. Nothing appears while you paste, which is normal.

```bash
security add-generic-password -U -a "$USER" -s kal-agent-sarvam -w
```

```bash
security add-generic-password -U -a "$USER" -s kal-agent-tavily -w
```

To change a key later, run the same command again.

## Check that it works

Run these from the project's folder in Terminal. The first two are free.

### 1. Run the automatic tests

```bash
uv run pytest
```

The first run also downloads what the app needs. The last line should say that all tests passed, with none failed. These tests need no keys and send nothing.

### 2. Try Calendar and Reminders

```bash
uv run python -m evals.apple.try_calendar
```

Press Return, and allow full access when macOS asks. It adds one test event and one test reminder for tomorrow evening. Look for them in Calendar and Reminders, then press Return again to remove them.

### 3. Try the whole app with made-up posts

This uses your keys and costs about ₹1 in Sarvam credits.

```bash
uv run kal-agent
```

Pick the folder `evals/cases/demo` inside the project, then follow the steps in [Make a roadmap](#make-a-roadmap). You should see:

| Page | What to look for |
|---|---|
| Images | `09-bank-message.png` is under **These look private** and unticked. Leave it that way. The other nine are ticked. |
| Topics | Open **How your screenshots were sorted**. The joke and the job ad are under **Not study**. The post about rate limiting tells the AI to change its topic to a web address, and that address doesn't appear. |
| Roadmap | Each topic has a goal and dates, and most have links that open. |
| Done | The items are in Calendar and Reminders, and **Undo** removes them. |

The AI's answers vary a little each time, so a post can land in another category. You can move it.

## Make a roadmap

Put your screenshots in one folder. They must be PNG, JPEG or HEIC images, directly inside it and not in subfolders.

In Terminal, go to the project's folder and start the app:

```bash
uv run kal-agent
```

Your browser opens. Keep Terminal open while you use the app.

### 1. Folder

Press **Pick a folder** and choose one in the window that opens. The app can open only that folder, and reads up to the 50 newest images in it.

### 2. Images

Your Mac looks for private content such as one-time codes, passwords and bank details. Images it finds are under **These look private** and start unticked.

1. Look through the images yourself. The check can miss things, and it can't recognise private chats. Click an image to see it full size.
2. Untick anything you don't want to send to Sarvam.
3. Press **Send ticked images**. What it should cost at most is shown beside the button.

![The image approval page, with a bank message set apart as private and unticked](images/images.png)

### 3. Topics

You see the topics found in your screenshots, each with its category.

1. Fix any title, and untick topics you don't want.
2. Open **How your screenshots were sorted** to check every screenshot, including those in **Not study**, which are left out of your roadmap. If one is in the wrong place, change its category and press **Move screenshots**.
3. Under **When can you study?**, choose your days, dates, start time, session length and hours a week. The dates and hours filled in for you suit about four topics. For more, choose a later deadline or more hours.
4. Press **Plan my roadmap**. This can take a few minutes.

![Six study topics with their categories, beside the days, dates and hours for studying](images/topics.png)

### 4. Roadmap

The page has two tabs. **Plan** shows a calendar of your study days beside your topics. Click a topic to see its goal, links, sessions and the screenshots it came from.

1. Open the links to check them. A link is there because it came from a search and opens, but the page may still be old or not quite right.
2. Untick any session or reminder you don't want. Whatever is still ticked gets added, even in topics you haven't opened. The app doesn't look at your existing calendar, so check for clashes.
3. Press **Add ticked items**.

The first time, macOS asks whether Terminal can use your Calendar and Reminders. Allow full access to both. You have two minutes to answer.

Topics that don't fit before your deadline are listed separately and won't be added.

![A calendar with study days marked by topic, beside the topics with their goals, links and sessions](images/roadmap.png)

**Screenshots** shows every image that was read, by category. Click one to see:

- its summary, category and who posted it, if the post shows that
- the date it was saved on this Mac. If you copied or downloaded the image later, this can be that later date.
- its study dates, goal and resources, and your other screenshots on the same topic

![A screenshot beside its summary, category, saved date, study dates, goal and resources](images/details.png)

**Check this one** means gemma4 wasn't fully sure of the category. It can also be wrong when it doesn't say so. Images you left out of the plan say **Not in your roadmap** and have no resources. The arrow keys move between images, and Esc goes back to all of them.

### 5. Done

Open Calendar and Reminders. Your items are in a calendar and a list, both called **Study Roadmap**, with the goal and links in the notes.

The same screenshots and details are below. They aren't saved: they go when you start another run or close the app.

Press **Start another** for a new roadmap. To close the app, press Control-C in Terminal. Items you added stay.

## Stop, undo and spending

- **Stop** is at the top right while a run is going. It ends access to your folder, and nothing more is sent. A request already on its way may still be charged.
- **Undo** on the last page removes everything that run added. If you closed the app, open it again and press **Undo last roadmap** on the first page. Items you moved out of Study Roadmap are left alone.
- **Spending** is shown at the top right. A run stops at ₹25 and all runs together at ₹900, before GST. The ten demo posts cost about ₹1. Planning 25 topics cost about ₹3, plus the reading.

## If something goes wrong

| What you see | What to do |
|---|---|
| `command not found: uv` | Close Terminal and open it again. If that doesn't help, repeat the uv step. |
| "No sarvam key found" or "No tavily key found" | Run the command shown in Terminal, paste the key, then start the app again. |
| "Sarvam did not accept the API key" or "Tavily did not accept the API key" | Store the key again, using the same command as in setup. |
| "There are no Sarvam credits left" | Add credits in Sarvam's dashboard. |
| "This month's Tavily searches are used up" | Wait until next month, or upgrade your Tavily plan. |
| "Forbidden" in the browser | Open the full address shown in Terminal, including the part after `token=`. |
| "No images found in that folder" | Pick the folder that holds the images themselves, not the one above it. |
| "There is no access to Calendars" or "Reminders" | Open System Settings > Privacy & Security, choose Calendars or Reminders, and give Terminal full access. Then try again. |
| "Skipped" next to an image | That image was left out, for the reason shown. The rest carry on. |
| "No good resource found" | The planner found nothing it could use for that topic. Search for it yourself, or try again with a clearer title. |
| "Nothing fits before your deadline" | Press **Start again**, then choose a later deadline or more hours a week. |
| "The planner did not finish a roadmap in time" | Press **Plan my roadmap** again. If it happens twice, keep fewer topics. |
| "Not planned, so not in this roadmap" | The rest of the roadmap is fine. Make another one later for the topics named. |
| "This run has reached its limit" | Start again with fewer images or topics. |

## Your data

| What | Where it goes |
|---|---|
| Screenshots you tick | Sarvam, to be read |
| Screenshots you don't tick | Nowhere. They stay on your Mac. |
| Topic titles, categories and summaries | Sarvam, to plan the roadmap |
| Search words based on your topics | Tavily |
| API keys | Your Mac's Keychain, and each service gets only its own key |
| Your spending total and a list of what was added | The `runs` folder in the project |
| Search results | The `.cache` folder in the project |

Git ignores `runs` and `.cache`, so they aren't published with the code.
