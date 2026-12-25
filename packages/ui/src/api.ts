// The only file that talks to the app.
import type { State, TopicsForm } from "./api-types";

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

async function answer(reply: Response): Promise<State> {
  if (!reply.ok) throw new Error(`The app answered ${reply.status}`);
  return reply.json();
}

export const getState = async () => answer(await fetch("/api/state"));

export const send = async (name: ActionName, run: string, sent: object) =>
  answer(
    await fetch(`/api/${name}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ run, ...sent }),
    }),
  );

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
