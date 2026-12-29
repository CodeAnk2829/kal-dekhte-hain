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

Images marked **Read before** were read in an earlier run. They cost nothing and aren't sent again, but they are used only if you tick them.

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

The same screenshots and details are below. Kal can find them again later.

Press **Start another** for a new roadmap. To close the app, press Control-C in Terminal. Items you added stay.

## Ask Kal

**Ask Kal** is at the top of every page. It finds screenshots that were read in this run or an earlier one, and tells you what they say, which resources were found and when you study them.

1. Ask in any language. You can ask for:
   - a screenshot: "What did I save this week?" or "woh AI wala post dikhao"
   - its resources: "What should I read for consistent hashing?"
   - its study times: "Is SQL scheduled? When?", "What am I studying tomorrow?" or "What isn't scheduled yet?"
   - what it says: "Which tools does the RAG post name?"
2. Links, dates and times appear under the answer. Click a screenshot to see all its details.
3. Ask a follow-up, such as "only the ones from Friday" or "and when is it?".

The links, dates and times come from what the app saved, so trust them if Kal's sentence says something else. Kal knows only the sessions this app added. It can't see your calendar, so if you move or delete a session there, Kal still gives the old time. It can't add or move sessions either: do that on the Roadmap page or in Calendar.

For a roadmap added with an older version of the app, only the first and last session are known, without the time they end.

Kal answers in the language of each question, and you can change language at any time. Hindi typed in English letters gets an answer in English letters. If your question is only a name, such as "Pinecone", Kal may have to guess the language.

![A question in Hindi about what to read, answered in Hindi with the resource and the screenshot](images/kal.png)

### Ask by speaking

1. Press the microphone next to **Ask**. The first time, your browser asks whether this page may use it.
2. Ask your question in your own language. Kal stops listening when you pause, or press **Done**. **Cancel** throws the recording away.
3. Your words appear in the chat, and Kal answers in the language you spoke and reads the answer out.

To have a typed question's answer read out, press **Read aloud** under it. To keep Kal quiet, untick **Read out answers when I speak**. Kal can read out English, Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil and Telugu.

Reading out costs the most: about ₹0.30 for 100 letters. A 5-second question costs about ₹0.04. Hearing the same answer again is free until you clear the chat.

### What to expect

Kal can miss a screenshot or show one that doesn't fit. Try a name or a word from the post if it does. The first question after new screenshots takes a little longer, because Kal has to prepare them for searching.

The chat is forgotten when you press **Clear chat** or close the app. Your screenshots stay. To remove one, open it in the chat and press **Remove from Kal**. Your own file isn't touched.

## Stop, undo and spending

- **Stop** is at the top right while a run is going. It ends access to your folder, and nothing more is sent. A request already on its way may still be charged.
- **Undo** on the last page removes everything that run added. If you closed the app, open it again and press **Undo last roadmap** on the first page. Items you moved out of Study Roadmap are left alone.
- **Spending** is shown at the top right. A run or a chat stops at ₹25, and everything together at ₹900, before GST. The ten demo posts cost about ₹1. Planning 25 topics cost about ₹3, plus the reading.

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
| "This page may not use the microphone" | Allow the microphone in your browser, next to the address. Then press the microphone again. |
| "The microphone sent no sound" | Open System Settings > Privacy & Security > Microphone and turn on your browser. Also check that the right microphone is chosen. |
| "Skipped" next to an image | That image was left out, for the reason shown. The rest carry on. |
| "No good resource found" | The planner found nothing it could use for that topic. Search for it yourself, or try again with a clearer title. |
| "Nothing fits before your deadline" | Press **Start again**, then choose a later deadline or more hours a week. |
| "The planner did not finish a roadmap in time" | Press **Plan my roadmap** again. If it happens twice, keep fewer topics. |
| "Not planned, so not in this roadmap" | The rest of the roadmap is fine. Make another one later for the topics named. |
| "This run or chat has reached its limit" | Start again with fewer images or topics. In the chat, press **Clear chat**. |
| "Kal couldn't work out an answer" | Ask in another way, with a name or word from the post. |

## Your data

| What | Where it goes |
|---|---|
| Screenshots you tick | Sarvam, to be read |
| Screenshots you don't tick | Nowhere. They stay on your Mac. |
| Topic titles, categories and summaries | Sarvam, to plan the roadmap and to find screenshots by meaning |
| Your questions to Kal, and short descriptions of the ten best matches, with their resources and study times if you ask about those | Sarvam, to answer you |
| The text of up to three posts, only when you ask what a post says | Sarvam, to answer you |
| The recording when you speak to Kal | Sarvam, to turn it into text. The app doesn't save it. |
| Kal's answer, when it is read out | Sarvam, to turn it into speech. The app keeps the sound only until you clear the chat or close the app. |
| A copy of each screenshot that was read, its details and the text your Mac read in it | `runs/library.db` in the project |
| Search words based on your topics | Tavily |
| API keys | Your Mac's Keychain, and each service gets only its own key |
| Your spending total and a list of what was added | The `runs` folder in the project |
| Search results | The `.cache` folder in the project |

Git ignores `runs` and `.cache`, so they aren't published with the code.

To make Kal forget everything, close the app and delete `runs/library.db`. Don't delete the rest of `runs`: it holds your spending total and what **Undo last roadmap** needs.
