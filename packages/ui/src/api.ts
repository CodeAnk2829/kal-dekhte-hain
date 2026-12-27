// The only file that talks to the app.
import type { ChatState, Heard, SavedDetails, State, TopicsForm } from "./api-types";

export const LOST = "The app isn't answering. Check that it is still running in Terminal.";

export interface Sent {
  folder: object;
  images: { images: string[] };
  topics: { form: TopicsForm };
  items: { items: string[] };
  undo: object;
  stop: object;
  restart: object;
}
export type ActionName = keyof Sent;
export type Act = <Name extends ActionName>(name: Name, sent: Sent[Name]) => void;

function okay(reply: Response): Response {
  if (!reply.ok) throw new Error(`The app answered ${reply.status}`);
  return reply;
}
const answer = async <Kind = State>(reply: Response): Promise<Kind> => okay(reply).json();

export const getState = async () => answer(await fetch("/api/state"));

const post = (path: string, sent: object) =>
  fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sent) });

export const send = async (name: ActionName, run: string, sent: object) =>
  answer(await post(`/api/${name}`, { run, ...sent }));

// Kal and the saved screenshots
export const getChat = async () => answer<ChatState>(await fetch("/api/chat"));
export const askKal = async (question: string, heard = "") =>
  answer<ChatState>(await post("/api/chat/ask", { question, heard }));
/** What was said in a recording */
export const hear = async (wav: ArrayBuffer) =>
  answer<Heard>(await fetch("/api/chat/hear", { method: "POST", headers: { "Content-Type": "audio/wav" }, body: wav }));
/** The sound of one of Kal's answers, or the reason why there is none */
export async function speech(turn: number): Promise<ArrayBuffer | string> {
  const reply = await post("/api/chat/speak", { turn });
  return reply.status === 503 ? ((await reply.json()) as { problem: string }).problem : (await okay(reply)).arrayBuffer();
}
export const clearChat = async () => answer<ChatState>(await post("/api/chat/clear", {}));
export const getSaved = async (id: string) =>
  answer<SavedDetails>(await fetch(`/api/saved/${encodeURIComponent(id)}`));
export const forgetSaved = async (id: string) => answer<ChatState>(await post("/api/saved/forget", { id }));

/** Calls `show` with each change until `stop` is called. Reconnects by itself if the connection drops. */
export function listen(show: (state: State) => void, lost: () => void): () => void {
  const updates = new EventSource("/api/events");
  updates.onmessage = (event) => {
    const state: State = JSON.parse(event.data);
    if (state.page.kind !== "working") updates.close(); // or the app closing it would look like a lost connection
    show(state);
  };
  updates.onerror = lost;
  return () => updates.close();
}

export const imageUrl = (id: string) => `/image/${encodeURIComponent(id)}`;
export const thumbUrl = (id: string) => `/thumb/${encodeURIComponent(id)}`;
