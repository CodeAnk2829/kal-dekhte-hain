import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App, isNewer } from "../src/App";
import type { State } from "../src/api-types";
import { clock, day, tone } from "../src/format";
import { done, folder, images, roadmap, stateOf, topics, working } from "./samples";

class Updates {
  static open: Updates[] = [];
  onmessage?: (event: { data: string }) => void;
  onerror?: () => void;
  closed = false;
  constructor(readonly url: string) { Updates.open.push(this); }
  close() { this.closed = true; }
  bring(state: State) { act(() => this.onmessage!({ data: JSON.stringify(state) })); }
}

const sent: Array<{ path: string; body: any }> = [];
let answer: (path: string) => State | Promise<State>;

beforeEach(() => {
  sent.length = 0;
  Updates.open = [];
  vi.stubGlobal("EventSource", Updates);
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("fetch", async (path: string, options?: RequestInit) => {
    if (options) sent.push({ path, body: JSON.parse(String(options.body)) });
    return new Response(JSON.stringify(await answer(path)));
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

/** Opens the app on one page. Every action is answered with `next`. */
async function open(page: State["page"], more: Partial<State> = {}, next: State = stateOf(folder, { version: 2 })) {
  answer = (path) => (path === "/api/state" ? stateOf(page, more) : next);
  render(<App />);
  await screen.findByRole("heading", { level: 1 });
  return userEvent.setup();
}
const heading = () => screen.getByRole("heading", { level: 1 }).textContent;
const click = (user: ReturnType<typeof userEvent.setup>, name: string) => user.click(screen.getByRole("button", { name }));

// Formats

test("dates, times and categories read as before", () => {
  expect(day("2027-01-04T19:00:00")).toBe("Mon 4 Jan");
  expect(day("2027-01-31")).toBe("Sun 31 Jan");
  expect(["00:05", "09:00", "12:30", "19:00"].map((t) => clock(`2027-01-04T${t}:00`)))
    .toEqual(["12:05 am", "9:00 am", "12:30 pm", "7:00 pm"]);
  expect(["AI/ML", "Not study"].map(tone)).toEqual(["tone-ai-ml", "tone-not-study"]);
});

// Folder

test("the first page shows tomorrow, and undo only when there is something to undo", async () => {
  const user = await open(folder);
  expect(screen.getByText("January")).toBeTruthy();
  expect(screen.queryByRole("list", { name: "Steps" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
  expect(screen.queryByText(/last roadmap/)).toBeNull();
  await click(user, "Pick a folder");
  expect(sent).toEqual([{ path: "/api/folder", body: { run: "r1" } }]);
});

test("the last roadmap can be undone", async () => {
  const user = await open({ ...folder, undoable: 1 });
  expect(screen.getByText(/added 1 item to/)).toBeTruthy();
  await click(user, "Undo last roadmap");
  expect(sent[0]!.path).toBe("/api/undo");
});

// Images

test("images read before cost nothing and aren't sent again", async () => {
  const plain = images.plain.map((image) => ({ ...image, known: true }));
  const user = await open({ ...images, plain });
  expect(screen.getAllByText("Read before, not sent again")).toHaveLength(2);
  expect(screen.getByRole("button", { name: "Use ticked images" })).toBeTruthy();
  await user.click(screen.getByLabelText("bank.png"));
  expect(screen.getByRole("button", { name: "Send ticked images" })).toBeTruthy();
});

test("only ticked images are sent, and private ones start unticked", async () => {
  const user = await open(images);
  const boxes = screen.getAllByRole<HTMLInputElement>("checkbox");
  expect(boxes.map((box) => box.checked)).toEqual([false, true, true]);
  expect(screen.getByText("Found: bank details")).toBeTruthy();
  expect(screen.getByText(/at most ₹0.30/)).toBeTruthy();
  await user.click(screen.getByLabelText("one.png"));
  expect(screen.getByText("1 of 3 ticked")).toBeTruthy();
  await click(user, "Send ticked images");
  expect(sent).toEqual([{ path: "/api/images", body: { run: "r1", images: ["b"] } }]);
});

test("a double click sends once", async () => {
  await open(images);
  const button = screen.getByRole("button", { name: "Send ticked images" });
  fireEvent.click(button);
  fireEvent.click(button);
  await waitFor(() => expect(heading()).toMatch(/Tomorrow/));
  expect(sent).toHaveLength(1);
});

// Topics

test("the form sends corrected titles, ticks and times", async () => {
  const user = await open(topics);
  const title = screen.getAllByRole("textbox", { name: "Title" })[0]!;
  await user.clear(title);
  await user.type(title, "My title");
  await user.click(screen.getByLabelText("Keep SQL"));
  await user.click(screen.getByLabelText("Mon"));
  await user.click(screen.getByLabelText("Sun"));
  fireEvent.change(screen.getByLabelText("Hours a week"), { target: { value: "5.5" } });
  expect(screen.getByText("1 of 2 topics ticked")).toBeTruthy();
  await click(user, "Plan my roadmap");
  expect(sent[0]!.body.form).toEqual({
    keep: ["t1"], titles: { t1: "My title", t2: "SQL" }, move: false,
    categories: { a: "System Design", b: "Data", c: "Data", d: "Not study" },
    when: { ...topics.form.when, days: [2, 6], hours_per_week: "5.5" },
  });
});

test("moving a screenshot sends its new category without planning", async () => {
  const user = await open({ ...topics, sorting_open: true });
  expect(screen.getByText("Data (2)")).toBeTruthy();
  await user.selectOptions(screen.getAllByRole("combobox")[3]!, "AI/ML");
  await click(user, "Move screenshots");
  expect(sent[0]!.body.form).toMatchObject({ move: true, categories: { d: "AI/ML" } });
});

test("after a mistake, what was typed is still there", async () => {
  const kept = { ...topics.form, keep: ["t2"], titles: { t1: "", t2: "My SQL" } };
  await open({ ...topics, form: kept }, { notice: "Every topic you keep needs a title." });
  expect(screen.getByRole("status").textContent).toMatch(/needs a title/);
  expect(screen.getAllByRole<HTMLInputElement>("textbox", { name: "Title" }).map((box) => box.value)).toEqual(["", "My SQL"]);
  expect(screen.getByLabelText<HTMLInputElement>("Keep Hash rings").checked).toBe(false);
});

test("with no topics there is nothing to plan, but a category can still be fixed", async () => {
  const user = await open({ ...topics, topics: [], sorting_open: true, screenshots: topics.screenshots.slice(3) });
  expect(heading()).toBe("No study material found");
  expect(screen.queryByRole("button", { name: "Plan my roadmap" })).toBeNull();
  expect(screen.getByRole("button", { name: "Move screenshots" })).toBeTruthy();
  await click(user, "Start again with other screenshots");
  expect(sent[0]!.path).toBe("/api/restart");
});

// Roadmap

test("only items still ticked are added, in closed topics too", async () => {
  const user = await open(roadmap);
  expect(screen.getAllByText("Mon 4 Jan, 1.5 hours")).toHaveLength(1);
  expect(screen.getByText("Calendar event, Mon 4 Jan, 7:00 pm to 8:30 pm")).toBeTruthy();
  const link = screen.getAllByRole("link", { name: "A guide" })[0]!;
  expect(link.getAttribute("rel")).toBe("noopener noreferrer");
  const boxes = screen.getAllByRole("checkbox", { hidden: true });
  await user.click(boxes[0]!);
  expect(screen.queryByText(", nothing ticked")).toBeNull();
  await user.click(boxes[1]!);
  expect(screen.getByText(", nothing ticked")).toBeTruthy();
  await click(user, "Add ticked items");
  expect(sent[0]!.body).toEqual({ run: "r1", items: ["e6", "r6"] });
});

test("topics over the limit are named", async () => {
  await open({ ...roadmap, over_limit: ["SQL"], item_count: 243 });
  expect(screen.getByText("1 topic starts unticked")).toBeTruthy();
  expect(screen.getByText(/At most 150 items.*has 243.*first: SQL\./)).toBeTruthy();
});

test("topics that don't fit are listed, with nothing to add", async () => {
  await open({ ...roadmap, fits: [], months: [], left_out: roadmap.fits.slice(0, 1) });
  expect(heading()).toBe("Nothing fits before your deadline");
  expect(screen.getByText("What does not fit before Sun 31 Jan")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Add ticked items" })).toBeNull();
});

// Screenshots and their details

const fact = (name: string) => screen.getByText(name, { selector: "dt" }).nextElementSibling!.textContent;
const titles = () => [...document.querySelectorAll(".shots b")].map((title) => title.textContent);
const shotTitle = () => screen.getByRole("heading", { level: 2 });

test("each screenshot opens to its details, and closes to where it was", async () => {
  const user = await open(roadmap);
  await user.click(screen.getByRole("tab", { name: "Screenshots (4)" }));
  expect(titles()).toEqual(["Hash rings", "SQL", "SQL", "A joke"]);
  await user.click(screen.getByRole("button", { name: /^Hash rings/ }));
  expect(document.activeElement).toBe(shotTitle());
  expect(screen.getByText("About Hash rings.")).toBeTruthy();
  expect(["Saved", "Posted by", "Study", "Goal"].map(fact)).toEqual(
    ["Thu 24 December 2026", "Author a", "Mon 4 Jan, 1.5 hours", "Explain Hash rings."]);
  expect(screen.getByRole("link", { name: "A guide" }).getAttribute("href")).toBe("https://site.example/guide");
  expect(screen.queryByText("Also saved on this topic")).toBeNull();
  await click(user, "All screenshots");
  expect(document.activeElement?.getAttribute("data-shot")).toBe("a");
});

test("arrow keys and Escape move through the screenshots of one category", async () => {
  const user = await open(roadmap);
  await user.click(screen.getByRole("tab", { name: /Screenshots/ }));
  await click(user, "Data 3");
  expect(titles()).toEqual(["Hash rings", "SQL", "SQL"]);
  await user.click(screen.getByRole("button", { name: /^Hash rings/ }));
  await user.keyboard("{ArrowLeft}{ArrowRight}");
  expect(screen.getByText("2 of 3")).toBeTruthy();
  await click(user, "Saved Fri 25 Dec"); // the other one on the same topic
  expect(screen.getByText("3 of 3")).toBeTruthy();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Next" }).disabled).toBe(true);
  await user.keyboard("{Alt>}{ArrowLeft}{/Alt}");
  expect(screen.getByText("3 of 3")).toBeTruthy();
  await user.keyboard("{Escape}");
  expect(titles()).toHaveLength(3);
});

test("a screenshot outside the plan says so, and a link in it can't be clicked", async () => {
  const user = await open(roadmap);
  await user.click(screen.getByRole("tab", { name: /Screenshots/ }));
  await user.click(screen.getByRole("button", { name: /^A joke.*Check this one$/ }));
  expect(screen.getByText(/wasn't fully sure it belongs in Not study/)).toBeTruthy();
  expect([fact("Study"), fact("Link in post")]).toEqual(["Not in your roadmap", "https://evil.example/x"]);
  expect(screen.queryByText("Resources")).toBeNull();
  expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual(["/image/d"]);
});

test("the plan opens its screenshots, and ticks survive changing tabs", async () => {
  const user = await open(roadmap);
  await user.click(screen.getAllByRole("checkbox", { hidden: true })[0]!);
  await click(user, "Author a, Thu 24 Dec");
  expect(shotTitle().textContent).toBe("Hash rings");
  screen.getByRole("tab", { name: /Screenshots/ }).focus();
  await user.keyboard("{ArrowLeft}");
  expect(document.activeElement).toBe(screen.getByRole("tab", { name: "Plan" }));
  await click(user, "Add ticked items");
  expect(sent[0]!.body.items).toEqual(["r4", "e6", "r6"]);
});

test("a topic without dates still shows its resources", async () => {
  const step = { ...roadmap.fits[0]!, first: null, last: null, items: [] };
  const user = await open({ ...roadmap, fits: [], months: [], left_out: [step] });
  await user.click(screen.getByRole("tab", { name: /Screenshots/ }));
  await user.click(screen.getByRole("button", { name: /^Hash rings/ }));
  expect(fact("Study")).toBe("No dates yet, 1.5 hours");
  expect(screen.getByRole("link", { name: "A guide" })).toBeTruthy();
});

test("the last page shows what is really in the calendar", async () => {
  const user = await open(done);
  await user.click(screen.getByRole("button", { name: /^Hash rings/ }));
  expect(fact("Study")).toBe("Mon 4 Jan, 1 session");
  await user.keyboard("{ArrowRight}");
  expect(fact("Study")).toBe("Not in your calendar");
  cleanup();
  const again = await open({ ...done, added: 0 });
  await again.click(screen.getByRole("button", { name: /^Hash rings/ }));
  expect(fact("Study")).toBe("Not in your calendar");
});

// Done and stopped

test("done says what was added and what wasn't", async () => {
  await open(done);
  expect(heading()).toBe("Added 3 items to your Study Roadmap");
  expect(screen.getByText("2 study sessions")).toBeTruthy();
  expect(screen.getByText("1 topic to finish")).toBeTruthy();
  expect(screen.getByText("Mon 4 Jan, 7:00 pm to 8:00 pm", { exact: false })).toBeTruthy();
  const steps = within(screen.getByRole("list", { name: "Steps" })).getAllByRole("listitem");
  expect(steps.every((step) => step.className === "passed")).toBe(true);
});

test("after undo, done offers a fresh start", async () => {
  await open({ ...done, added: 0 });
  expect(heading()).toMatch(/Nothing from this run is left/);
  expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
});

test("a stopped run with items added can undo them", async () => {
  await open({ kind: "stopped", added: 2 });
  expect(screen.getByRole("button", { name: "Undo 2 added" })).toBeTruthy();
});

// Live updates

test("progress arrives by itself, then the next page opens", async () => {
  await open(working);
  const [updates] = Updates.open;
  expect(updates!.url).toBe("/api/events");
  expect(screen.getByText(/1 of 3 images done/)).toBeTruthy();
  expect(screen.getAllByText(/^(Read|Reading|Waiting)$/).map((e) => e.textContent)).toEqual(["Read", "Reading", "Waiting"]);
  updates!.bring(stateOf({ ...working, done: 2 }, { version: 2 }));
  expect(screen.getByText(/2 of 3 images done/)).toBeTruthy();
  updates!.bring(stateOf(topics, { version: 3 }));
  expect(heading()).toBe("Is this what you want to study?");
  expect(updates!.closed && Updates.open.length === 1).toBe(true);
  expect(document.activeElement?.tagName).toBe("H1");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("an older update can't replace a newer page", () => {
  const now = stateOf(topics, { version: 5 });
  expect(isNewer(now, stateOf(working, { version: 4 }))).toBe(false);
  expect(isNewer(now, stateOf(working, { version: 5 }))).toBe(true);
  expect(isNewer(now, stateOf(folder, { run: "r2", version: 0 }))).toBe(true);
});

test("a lost connection is explained until it is back", async () => {
  await open(working);
  act(() => Updates.open[0]!.onerror!());
  expect(screen.getByRole("alert").textContent).toMatch(/isn't answering/);
  Updates.open[0]!.bring(stateOf(working, { version: 2 }));
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a failed action keeps the page and explains", async () => {
  const user = await open(images);
  answer = () => Promise.reject(new Error("closed"));
  await click(user, "Send ticked images");
  expect((await screen.findByRole("alert")).textContent).toMatch(/isn't answering/);
  expect(heading()).toMatch(/Which images/);
});

// Text from outside

test("text from images and websites is shown, never run", async () => {
  const bad = "<img src=x onerror=alert(1)>";
  await open({ ...roadmap, fits: [{ ...roadmap.fits[0]!, title: bad, outcome: bad }] }, { notice: bad });
  expect(document.querySelector("main img")).toBeNull();
  expect(screen.getAllByText(bad).length).toBeGreaterThanOrEqual(3);
});
