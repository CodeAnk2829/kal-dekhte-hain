import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { type Act, getState, listen, LOST, send } from "./api";
import type { State } from "./api-types";
import { Bar } from "./components/Bar";
import { Kal, KalButton } from "./components/Kal";
import { Metro, type Step } from "./components/Metro";
import { Done } from "./pages/Done";
import { Folder } from "./pages/Folder";
import { Images } from "./pages/Images";
import { Roadmap } from "./pages/Roadmap";
import { Stopped } from "./pages/Stopped";
import { Topics } from "./pages/Topics";
import { Working } from "./pages/Working";

type Page = State["page"];

const NAMES: Record<Page["kind"], string> = {
  folder: "Pick a folder", working: "Working", images: "Choose images", topics: "Check topics",
  roadmap: "Your roadmap", done: "Done", stopped: "Stopped",
};

/** Where the page is on the metro line, or null when the line isn't shown. */
function stepOf(page: Page): Step | null {
  if (page.kind === "working") {
    return { choosing: null, checking: "Folder", reading: "Images", planning: "Topics" }[page.stage] as Step | null;
  }
  return { folder: null, images: "Images", topics: "Topics", roadmap: "Roadmap", done: "Done", stopped: null }[
    page.kind] as Step | null;
}

function isWide(page: Page): boolean {
  return page.kind === "images" || (page.kind === "topics" && page.topics.length > 0)
    || (page.kind === "roadmap" && page.fits.length > 0);
}

/** An answer can arrive after a newer update, and must not replace it. */
export const isNewer = (old: State | null, next: State) =>
  !old || old.run !== next.run || next.version >= old.version;

export function App() {
  const [state, setState] = useState<State | null>(null);
  const [answers, setAnswers] = useState(0); // a page starts afresh with each answer, from what the app kept
  const [lost, setLost] = useState(false);
  const [asking, setAsking] = useState(false); // whether Kal's chat is open
  const waiting = useRef(false);
  const kalButton = useRef<HTMLButtonElement>(null);

  const show = useCallback((next: State) => {
    setLost(false);
    setState((old) => (isNewer(old, next) ? next : old));
  }, []);

  useEffect(() => {
    getState().then(show, () => setLost(true));
  }, [show]);

  const kind = state?.page.kind;
  const working = kind === "working";
  useEffect(() => (working ? listen(show, () => setLost(true)) : undefined), [working, show]);

  useEffect(() => {
    if (!kind) return;
    document.title = `${NAMES[kind]} – Kal Dekhte Hain`;
    window.scrollTo(0, 0);
    if (document.activeElement?.closest(".chat")) return; // someone may be typing to Kal while a run goes on
    document.querySelector<HTMLElement>("main h1")?.focus({ preventScroll: true });
  }, [kind, answers]);

  const run = state?.run;
  const act: Act = useCallback((name, sent) => {
    if (waiting.current || !run) return; // so a double click sends once
    waiting.current = true;
    send(name, run, sent)
      .then((next) => {
        show(next);
        setAnswers((n) => n + 1);
      }, () => setLost(true))
      .finally(() => {
        waiting.current = false;
      });
  }, [run, show]);

  const closeChat = useCallback(() => {
    setAsking(false);
    kalButton.current?.focus();
  }, []);
  const refresh = useCallback(() => void getState().then(show, () => setLost(true)), [show]);

  if (!state) return lost ? <main><p className="notice" role="alert">{LOST}</p></main> : null;

  const { page } = state;
  const step = stepOf(page);
  const stoppable = page.kind !== "folder" && page.kind !== "done" && page.kind !== "stopped";
  return (
    <>
      <Bar spent={state.spent} onStop={stoppable ? () => act("stop", {}) : undefined}>
        <KalButton button={kalButton} open={asking} onToggle={() => (asking ? closeChat() : setAsking(true))} />
      </Bar>
      <main className={isWide(page) ? "wide" : undefined}>
        {step && <Metro step={step} moving={working} />}
        {lost && <p className="notice" role="alert">{LOST}</p>}
        {state.notice && <p className="notice" role="status">{state.notice}</p>}
        <PageOf key={working ? "working" : `${state.run} ${page.kind} ${answers}`} page={page} act={act} />
      </main>
      <Kal open={asking} onClose={closeChat} page={page.kind} onSpent={refresh} />
    </>
  );
}

function PageOf({ page, act }: { page: Page; act: Act }): ReactNode {
  switch (page.kind) {
    case "folder": return <Folder page={page} act={act} />;
    case "working": return <Working page={page} />;
    case "images": return <Images page={page} act={act} />;
    case "topics": return <Topics page={page} act={act} />;
    case "roadmap": return <Roadmap page={page} act={act} />;
    case "done": return <Done page={page} act={act} />;
    case "stopped": return <Stopped page={page} act={act} />;
  }
}
