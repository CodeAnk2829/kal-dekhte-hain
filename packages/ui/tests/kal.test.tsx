import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/App";
import type { ChatState, State } from "../src/api-types";
import { chat, folder, found, roadmap, saved, stateOf, topics } from "./samples";

const sent: Array<{ path: string; body: any }> = [];
let replies: Record<string, () => unknown>;

beforeEach(() => {
  sent.length = 0;
  replies = { "/api/state": () => stateOf(folder), "/api/chat": () => chat, "/api/chat/ask": () => found,
    "/api/chat/clear": () => chat, "/api/saved/b": () => saved,
    "/api/saved/c": () => ({ ...saved, shot: saved.others[0], others: [saved.shot], sessions: 0, first: null, last: null, goal: "", links: [] }),
    "/api/saved/forget": () => ({ ...found, saved: 3, turns: [{ ...found.turns[0]!, shots: [found.turns[0]!.shots[1]!] }] }) };
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("fetch", async (path: string, options?: RequestInit) => {
    if (options) sent.push({ path, body: JSON.parse(String(options.body)) });
    if (!replies[path]) return new Response("", { status: 404 });
    return new Response(JSON.stringify(await replies[path]()));
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

async function open(page: State["page"] = folder) {
  replies["/api/state"] = () => stateOf(page);
  render(<App />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Ask Kal" }));
  return user;
}
const box = () => screen.getByRole<HTMLInputElement>("textbox", { name: "Describe a screenshot" });
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const later = <Kind,>() => {
  let give!: (value: Kind) => void;
  return { promise: new Promise<Kind>((resolve) => { give = resolve; }), give };
};

test("the chat opens ready to type, and closes back to its button", async () => {
  const user = await open();
  expect(await screen.findByText(/through the 4 screenshots/)).toBeTruthy();
  expect(document.activeElement).toBe(box());
  expect(button("Ask Kal").getAttribute("aria-expanded")).toBe("true");
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(document.activeElement).toBe(button("Ask Kal"));
});

test("with nothing saved, it says what to do first and takes no question", async () => {
  replies["/api/chat"] = () => ({ ...chat, saved: 0 });
  await open();
  expect(await screen.findByText("Nothing to find yet")).toBeTruthy();
  expect(screen.queryByRole("textbox")).toBeNull();
});

test("a question is shown at once, sent once, and answered with screenshots", async () => {
  const reply = later<ChatState>();
  replies["/api/chat/ask"] = () => reply.promise;
  const user = await open();
  await screen.findByText(/4 screenshots/);
  await user.type(box(), "  SQL wala post {Enter}");
  expect(screen.getByText("Looking through your screenshots")).toBeTruthy();
  expect(box().value).toBe("");
  await user.type(box(), "another{Enter}");
  expect(box().value).toBe("another"); // kept, because the first is still being answered
  expect(sent).toEqual([{ path: "/api/chat/ask", body: { question: "SQL wala post", heard: "" } }]);
  await act(async () => reply.give(found));
  expect(screen.getByText("2 screenshots mile.")).toBeTruthy();
  expect(screen.getAllByText("SQL wala post")).toHaveLength(1);
  expect(document.querySelectorAll(".finds li")).toHaveLength(2);
});

test("an example can be asked with one click, and Hindi is marked as Hindi", async () => {
  const user = await open();
  const hindi = await screen.findByRole("button", { name: /इंटरव्यू/ });
  expect(hindi.getAttribute("lang")).toBe("hi");
  await user.click(hindi);
  expect(sent[0]!.body.question).toBe(hindi.textContent);
});

test("the money spent is updated after a question", async () => {
  const user = await open();
  await screen.findByText(/4 screenshots/);
  replies["/api/state"] = () => stateOf(folder, { spent: { run: 0, total: 12.34, cap: 900, warning: false, problem: "" } });
  await user.type(box(), "SQL{Enter}");
  expect(await screen.findByText(/₹12.34 of ₹900/)).toBeTruthy();
});

test("a result opens its details, and going back returns to it", async () => {
  replies["/api/chat"] = () => found;
  const user = await open();
  await screen.findByText("2 screenshots mile.");
  await user.click(document.querySelector('[data-find="b"]')!);
  const panel = within(await screen.findByRole("complementary", { name: "Ask Kal" }));
  expect(await panel.findByText("Mon 4 Jan to Wed 6 Jan, 2 sessions")).toBeTruthy();
  expect(panel.getByText("Explain SQL.")).toBeTruthy();
  expect(panel.getByRole("link", { name: "A guide" })).toBeTruthy();
  expect(document.activeElement).toBe(panel.getByRole("heading", { name: "SQL" }));
  await user.click(document.querySelector(".chat .siblings button")!);
  expect(await panel.findByText("Not in your calendar")).toBeTruthy();
  expect(panel.queryByText("Resources")).toBeNull();
  await user.keyboard("{Escape}");
  expect((document.activeElement as HTMLElement).dataset.find).toBe("b");
});

test("removing a screenshot asks first", async () => {
  replies["/api/chat"] = () => found;
  const user = await open();
  await screen.findByText("2 screenshots mile.");
  await user.click(document.querySelector('[data-find="b"]')!);
  await user.click(await screen.findByRole("button", { name: "Remove from Kal" }));
  expect(screen.getByText(/Your own file stays/)).toBeTruthy();
  expect(sent).toEqual([]);
  await user.click(button("Remove"));
  expect(sent).toEqual([{ path: "/api/saved/forget", body: { id: "b" } }]);
  await waitFor(() => expect(document.querySelectorAll(".finds li")).toHaveLength(1));
  expect(document.activeElement).toBe(box());
});

test("a question that fails is explained and can be asked again", async () => {
  replies["/api/chat/ask"] = () => ({ ...chat, problem: "The model is busy. Try again shortly." });
  const user = await open();
  await screen.findByText(/4 screenshots/);
  await user.type(box(), "SQL wala post{Enter}");
  expect((await screen.findByRole("alert")).textContent).toContain("The model is busy");
  replies["/api/chat/ask"] = () => found;
  await user.click(button("Ask again"));
  expect(await screen.findByText("2 screenshots mile.")).toBeTruthy();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(sent.map(({ body }) => body.question)).toEqual(["SQL wala post", "SQL wala post"]);
});

test("a closed app is explained", async () => {
  delete replies["/api/chat/ask"];
  const user = await open();
  await screen.findByText(/4 screenshots/);
  await user.type(box(), "SQL{Enter}");
  expect((await screen.findByRole("alert")).textContent).toContain("isn't answering");
});

test("a search by words only says so", async () => {
  replies["/api/chat"] = () => ({ ...found, turns: [{ ...found.turns[0]!, words_only: true }] });
  await open();
  expect(await screen.findByText(/only looked for the words/)).toBeTruthy();
});

test("the chat can be cleared", async () => {
  replies["/api/chat"] = () => found;
  const user = await open();
  await user.click(await screen.findByRole("button", { name: "Clear chat" }));
  expect(await screen.findByText("Which screenshot are you looking for?")).toBeTruthy();
  expect(sent[0]!.path).toBe("/api/chat/clear");
});

test("arrow keys and Escape in the chat leave an open screenshot alone", async () => {
  const user = await open(roadmap);
  await user.click(screen.getByRole("tab", { name: "Screenshots (4)" }));
  await user.click(document.querySelector('main [data-shot="a"]')!);
  expect(screen.getByText("1 of 4")).toBeTruthy();
  await user.click(box());
  await user.keyboard("hash{ArrowLeft}{ArrowRight}{Escape}");
  expect(screen.getByText("1 of 4")).toBeTruthy();
});

test("someone typing keeps the keyboard when the page moves on", async () => {
  const user = await open(topics);
  await screen.findByText(/4 screenshots/);
  await user.type(box(), "SQL");
  replies["/api/state"] = () => stateOf(roadmap, { version: 5 });
  await user.keyboard("{Enter}");
  await screen.findByRole("heading", { level: 1, name: /day by day/ });
  expect(document.activeElement).toBe(box());
});

test("text from a model or an image is shown, never run", async () => {
  const bad = "<img src=x onerror=alert(1)>";
  replies["/api/chat"] = () => ({ ...found, turns: [{ ...found.turns[0]!, question: bad, message: bad, shots: [{ ...saved.shot, title: bad }] }] });
  await open();
  expect(await screen.findAllByText(bad)).toHaveLength(3);
  expect(document.querySelector("[onerror]")).toBeNull();
});
