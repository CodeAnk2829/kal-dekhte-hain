import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/App";
import { play, record, speechDetector, wavOf } from "../src/voice";
import { chat, folder, found, stateOf } from "./samples";

vi.mock("../src/voice", async (original) => ({ ...(await original<object>()), record: vi.fn(), play: vi.fn(), wake: vi.fn() }));

const wav = new ArrayBuffer(8);
const cancel = vi.fn(), finish = vi.fn(), silence = vi.fn();
let mic: Parameters<typeof record>[0];
let sent: Array<{ path: string; body: any }>;
let replies: Record<string, () => Response>;
let endSound: () => void;
const json = (value: unknown, status = 200) => new Response(JSON.stringify(value), { status });

beforeEach(() => {
  vi.clearAllMocks();
  sent = [];
  replies = {
    "/api/state": () => json(stateOf(folder)), "/api/chat": () => json(chat), "/api/chat/ask": () => json(found),
    "/api/chat/hear": () => json({ question: "SQL वाला post", language: "hi-IN", problem: "" }),
    "/api/chat/speak": () => new Response(wav),
  };
  vi.mocked(record).mockImplementation((handlers) => { mic = handlers; return { cancel, finish }; });
  vi.mocked(play).mockImplementation(async (_, onEnd) => { endSound = onEnd; return silence; });
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("fetch", async (path: string, options?: RequestInit) => {
    if (options) sent.push({ path, body: typeof options.body === "string" ? JSON.parse(options.body) : options.body });
    return replies[path]!();
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const button = (name: string | RegExp) => screen.getByRole("button", { name });
async function open() {
  render(<App />);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: "Ask Kal" }));
  await screen.findByText(/4 screenshots/);
  return user;
}
async function talk() {
  const user = await open();
  await user.click(button("Speak your question"));
  act(() => mic.onStart());
  return user;
}

test("nothing listens until the microphone is pressed", async () => {
  await open();
  expect(record).not.toHaveBeenCalled();
});

test("a spoken question is written out, answered and read aloud", async () => {
  const user = await open();
  await user.click(button("Speak your question"));
  expect(screen.getByRole("status").textContent).toContain("Waiting for the microphone");
  act(() => mic.onStart());
  expect(screen.getByRole("status").textContent).toContain("Listening");
  expect(document.activeElement).toBe(button("Done"));
  await user.click(button("Done"));
  expect(finish).toHaveBeenCalledOnce();
  await act(async () => mic.onDone(wav));
  await screen.findByText("2 screenshots mile.");
  expect(sent.map(({ path }) => path)).toEqual(["/api/chat/hear", "/api/chat/ask", "/api/chat/speak"]);
  expect(sent[0]!.body).toBe(wav);
  expect(sent[1]!.body).toEqual({ question: "SQL वाला post", heard: "hi-IN" });
  expect(sent[2]!.body).toEqual({ turn: 0 });
  await waitFor(() => expect(play).toHaveBeenCalledOnce());
  expect(button("Stop")).toBeTruthy();
  act(() => endSound());
  expect(button("Read aloud")).toBeTruthy();
});

test("typed questions are not read aloud by themselves", async () => {
  const user = await open();
  await user.type(screen.getByRole("textbox"), "SQL{Enter}");
  await screen.findByText("2 screenshots mile.");
  expect(play).not.toHaveBeenCalled();
  await user.click(button("Read aloud"));
  await waitFor(() => expect(play).toHaveBeenCalledOnce());
  await user.click(button("Stop"));
  expect(silence).toHaveBeenCalledOnce();
});

test("reading aloud can be turned off", async () => {
  const user = await open();
  await user.click(screen.getByRole("checkbox", { name: "Read out answers when I speak" }));
  await user.click(button("Speak your question"));
  await act(async () => mic.onDone(wav));
  await screen.findByText("2 screenshots mile.");
  expect(sent.map(({ path }) => path)).not.toContain("/api/chat/speak");
});

test.each(["Cancel", "{Escape}"])("%s throws the recording away and keeps the chat open", async (way) => {
  const user = await talk();
  await (way === "Cancel" ? user.click(button("Cancel")) : user.keyboard(way));
  expect(cancel).toHaveBeenCalled();
  expect(sent).toEqual([]);
  expect(screen.getByRole("textbox")).toBeTruthy();
});

test("choosing a suggested question while listening stops the microphone", async () => {
  const user = await talk();
  await user.click(button("What am I studying this week?"));
  expect(cancel).toHaveBeenCalled();
  await screen.findByText("2 screenshots mile.");
  expect(sent.map(({ path }) => path)).toEqual(["/api/chat/ask"]);
});

test("closing the chat stops the microphone and the voice", async () => {
  const user = await talk();
  await user.click(button("Close"));
  expect(cancel).toHaveBeenCalled();
  await user.click(button("Ask Kal"));
  await user.click(button("Speak your question"));
  await act(async () => mic.onDone(wav));
  await waitFor(() => expect(play).toHaveBeenCalledOnce());
  await user.click(button("Close"));
  expect(silence).toHaveBeenCalled();
});

test("problems with the microphone or with hearing are explained", async () => {
  const user = await talk();
  act(() => mic.onProblem("No microphone was found."));
  expect(screen.getByRole("alert").textContent).toBe("No microphone was found.");
  replies["/api/chat/hear"] = () => json({ question: "", language: "", problem: "I couldn't make out any words." });
  await user.click(button("Speak your question"));
  expect(screen.queryByRole("alert")).toBeNull();
  await act(async () => mic.onDone(wav));
  expect((await screen.findByRole("alert")).textContent).toBe("I couldn't make out any words.");
  expect(sent.map(({ path }) => path)).toEqual(["/api/chat/hear"]);
});

test("an answer that can't be read out is still shown", async () => {
  replies["/api/chat/speak"] = () => json({ problem: "Sarvam had a problem." }, 503);
  await talk();
  await act(async () => mic.onDone(wav));
  expect((await screen.findByRole("alert")).textContent).toBe("The answer couldn't be read out. Sarvam had a problem.");
  expect(screen.getByText("2 screenshots mile.")).toBeTruthy();
});

test("an answer in a language without a voice has no button", async () => {
  replies["/api/chat"] = () => json({ ...found, turns: [{ ...found.turns[0]!, can_speak: false }] });
  render(<App />);
  await userEvent.click(await screen.findByRole("button", { name: "Ask Kal" }));
  await screen.findByText("2 screenshots mile.");
  expect(screen.queryByRole("button", { name: "Read aloud" })).toBeNull();
});

// Recording

const listen = (levels: number[]) => {
  const hears = speechDetector();
  return levels.map((level, n) => hears(level, (n + 1) * 100));
};
const times = (n: number, level: number) => Array<number>(n).fill(level);

test("a pause after speech ends the question, but one between words doesn't", () => {
  const heard = listen([0, 0, ...times(5, 0.002), ...times(10, 0.1), ...times(10, 0.002), ...times(5, 0.1), ...times(18, 0.002)]);
  expect(heard.indexOf("finished")).toBe(48);
  expect(heard[6]).toBe("nothing");
});

test("steady noise is not speech, and speech over it still ends", () => {
  expect(listen([0, 0, ...times(60, 0.03)])).not.toContain("speaking");
  const heard = listen([0, ...times(5, 0.03), ...times(10, 0.2), ...times(20, 0.03)]);
  expect(heard).toContain("speaking");
  expect(heard.at(-1)).toBe("finished");
});

test("a recording becomes a WAV file with 16-bit samples", () => {
  const file = new DataView(wavOf(new Float32Array([0, 1, -1, 2])));
  expect(file.byteLength).toBe(44 + 8);
  expect(file.getUint32(24, true)).toBe(16_000);
  expect([0, 1, 2, 3].map((n) => file.getInt16(44 + n * 2, true))).toEqual([0, 32767, -32767, 32767]);
});
