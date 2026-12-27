// Kal's chat: a question in any language, and the saved screenshots that fit it.
import { type CSSProperties, type FormEvent, type KeyboardEvent, type RefObject, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { askKal, clearChat, forgetSaved, getChat, getSaved, hear, imageUrl, LOST, speech } from "../api";
import type { ChatState, SavedDetails, ShotDetails } from "../api-types";
import { count, day } from "../format";
import body from "../images/kal-body.webp";
import curious from "../images/kal-curious.webp";
import head from "../images/kal-head.webp";
import { play, record, type Recording, wake } from "../voice";
import { Genre } from "./parts";
import { Details, range } from "./Shots";

const EXAMPLES = ["What did I save this week?", "woh AI wala post dikhao", "इंटरव्यू की तैयारी वाला पोस्ट दिखाओ"];
const languageOf = (text: string) => (/[\u0900-\u097f]/.test(text) ? "hi" : undefined);

interface ButtonProps {
  open: boolean;
  onToggle: () => void;
  button: RefObject<HTMLButtonElement | null>;
}

export const KalButton = ({ open, onToggle, button }: ButtonProps) => (
  <button ref={button} className="ask" aria-label="Ask Kal" aria-expanded={open} aria-controls="chat" onClick={onToggle}>
    <img src={head} alt="" /><span>Ask Kal</span>
  </button>
);

interface KalProps {
  open: boolean;
  onClose: () => void;
  /** Changes when there may be new screenshots to find */
  page: string;
  /** Called after a question, because it costs a little */
  onSpent: () => void;
}

export function Kal({ open, onClose, page, onSpent }: KalProps) {
  const [chat, setChat] = useState<ChatState | null>(null);
  const [problem, setProblem] = useState("");
  const [asked, setAsked] = useState(""); // the question being answered, or the one that failed
  const [asking, setAsking] = useState(false);
  const [text, setText] = useState("");
  const [voice, setVoice] = useState<"" | "waiting" | "listening" | "reading">(""); // waiting is for the microphone
  const [level, setLevel] = useState(0);
  const [aloud, setAloud] = useState(true);
  const [speaking, setSpeaking] = useState(-1); // the answer being read out
  const [shown, setShown] = useState<SavedDetails | null>(null);
  const busy = useRef(false);
  const stillOpen = useRef(open);
  const readsAloud = useRef(aloud);
  stillOpen.current = open;
  readsAloud.current = aloud;
  const recording = useRef<Recording>(null);
  const silence = useRef<() => void>(null); // stops the answer being read out
  const wanted = useRef(-1); // the answer that should be read out, which may still be on its way
  const talk = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const before = useRef({ scroll: 0, id: "" }); // where the chat was when a screenshot was opened

  const take = useCallback((next: ChatState) => {
    setChat(next);
    setProblem(next.problem);
  }, []);

  useEffect(() => {
    if (!open || busy.current) return;
    getChat().then((next) => {
      if (busy.current) return;
      setChat(next);
      if (next.problem) setProblem(next.problem); // otherwise the reason why a question failed stays
    }, () => setProblem(LOST));
  }, [open, page]);

  useEffect(() => {
    if (open && !shown) input.current?.focus({ preventScroll: true });
  }, [open]);

  // A new question or answer comes to the top. Going back returns to the screenshot that was opened.
  const turns = chat?.turns.length ?? 0;
  useLayoutEffect(() => {
    const last = [...(talk.current?.querySelectorAll<HTMLElement>(".asked") ?? [])].at(-1);
    if (last) talk.current!.scrollTop = last.offsetTop - 16;
  }, [turns, asked, asking]);
  useLayoutEffect(() => {
    if (shown) {
      talk.current!.scrollTop = 0;
      talk.current!.querySelector("h2")?.focus({ preventScroll: true });
    } else if (before.current.id) {
      talk.current!.scrollTop = before.current.scroll;
      const opened = talk.current!.querySelector<HTMLElement>(`[data-find="${before.current.id}"]`);
      (opened ?? input.current)?.focus({ preventScroll: true });
      before.current.id = "";
    }
  }, [shown]);

  const hush = useCallback(() => {
    wanted.current = -1;
    silence.current?.();
    silence.current = null;
    setSpeaking(-1);
  }, []);
  const stopListening = useCallback(() => {
    recording.current?.cancel();
    recording.current = null;
    setVoice((now) => (now === "reading" ? now : ""));
  }, []);
  useEffect(() => {
    if (open) return;
    stopListening(); // never listen or talk while the chat is closed
    hush();
  }, [open, stopListening, hush]);
  useEffect(() => () => { recording.current?.cancel(); silence.current?.(); }, []);

  const readOut = (turn: number) => {
    hush();
    wake();
    wanted.current = turn;
    setSpeaking(turn);
    const isWanted = () => wanted.current === turn;
    speech(turn).then(async (sound) => {
      if (!isWanted()) return;
      if (typeof sound === "string") throw new Error(sound);
      const stop = await play(sound, () => { if (isWanted()) hush(); });
      if (isWanted()) silence.current = stop;
      else stop();
    }).catch((error: unknown) => {
      if (!isWanted()) return;
      hush();
      setProblem(`The answer couldn't be read out. ${error instanceof Error ? error.message : ""}`.trim());
    }).finally(onSpent);
  };

  const listen = () => {
    if (busy.current || voice) return;
    hush();
    setProblem("");
    setAsked("");
    setLevel(0);
    setVoice("waiting");
    const end = (reason = "") => {
      recording.current = null;
      setVoice("");
      setProblem(reason);
    };
    recording.current = record({
      onStart: () => setVoice("listening"),
      onLevel: setLevel,
      onProblem: end,
      onDone: (wav) => {
        recording.current = null;
        setVoice("reading");
        hear(wav).then((heard) => {
          end(heard.problem);
          if (heard.question) ask(heard.question, heard.language, true);
          else onSpent();
        }, () => end(LOST));
      },
    });
  };

  const ask = (question: string, heard = "", spoken = false) => {
    if (busy.current || !question.trim()) return;
    hush();
    busy.current = true;
    setAsking(true);
    setAsked(question);
    setProblem("");
    askKal(question.trim(), heard)
      .then((next) => {
        take(next);
        if (!next.problem) setAsked("");
        onSpent();
        const last = next.turns.length - 1;
        if (spoken && !next.problem && stillOpen.current && readsAloud.current && next.turns[last]?.can_speak) readOut(last);
      }, () => setProblem(LOST))
      .finally(() => {
        busy.current = false;
        setAsking(false);
      });
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (busy.current || voice) return;
    ask(text);
    setText("");
  };
  const clear = () => {
    hush();
    setAsked("");
    clearChat().then(take, () => setProblem(LOST));
    input.current?.focus();
  };
  const show = (id: string) => {
    if (!shown) before.current = { scroll: talk.current?.scrollTop ?? 0, id };
    getSaved(id).then(setShown, () => setProblem("That screenshot can't be opened. It may have been removed."));
  };
  const remove = (id: string) =>
    forgetSaved(id).then((next) => {
      take(next);
      setShown(null);
    }, () => setProblem(LOST));

  const press = (event: KeyboardEvent) => {
    event.stopPropagation(); // the arrow keys and Escape also work on the page behind
    if (event.key !== "Escape") return;
    if (voice === "waiting" || voice === "listening") stopListening();
    else if (shown) setShown(null);
    else onClose();
  };

  const empty = chat?.saved === 0;
  const talking = turns > 0 || asked !== "" || voice === "reading";
  return (
    <aside className="chat" id="chat" aria-label="Ask Kal" hidden={!open} onKeyDown={press}>
      <header>
        <img src={head} alt="" />
        <div><h2>Kal</h2><p>Finds your screenshots</p></div>
        {talking && !shown && !asking && !voice && <button className="quiet" onClick={clear}>Clear chat</button>}
        <button className="quiet icon" aria-label="Close" onClick={onClose}>
          <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13" /></svg>
        </button>
      </header>
      <div className="talk" ref={talk}>
        {shown ? (
          <Saved key={shown.shot.id} saved={shown} problem={problem} onBack={() => setShown(null)} onOpen={show}
            onRemove={() => remove(shown.shot.id)} />
        ) : (
          <div role="log" aria-label="Chat">
            {chat && !talking && !problem && (empty ? <NothingSaved /> : <Hello saved={chat.saved} onAsk={(question) => { stopListening(); ask(question); }} />)}
            {chat?.turns.map((turn, n) => (
              <section key={n}>
                <Asked question={turn.question} />
                <div className="said">
                  <p lang={languageOf(turn.message)}>{turn.message}</p>
                  {turn.can_speak && (
                    <button className="aloud" onClick={() => (speaking === n ? hush() : readOut(n))}>
                      <svg viewBox="0 0 16 16" aria-hidden="true">
                        {speaking === n ? <rect x="4" y="4" width="8" height="8" rx="1" />
                          : <path d="M2.5 6v4H5l3.5 3V3L5 6zM11 5.8a3.2 3.2 0 0 1 0 4.4M12.8 3.8a6 6 0 0 1 0 8.4" />}
                      </svg>
                      {speaking === n ? "Stop" : "Read aloud"}
                    </button>
                  )}
                  {turn.words_only && (
                    <p className="small">Searching by meaning didn't work this time, so I only looked for the words.</p>
                  )}
                  {turn.shots.length > 0 && <Finds shots={turn.shots} onOpen={show} />}
                </div>
              </section>
            ))}
            {asked && <Asked question={asked} />}
            {voice === "reading" && <p className="looking"><img src={curious} alt="" /> Working out what you said</p>}
            {asking && <p className="looking"><img src={curious} alt="" /> Looking through your screenshots</p>}
            {problem && (
              <div className="notice" role="alert">
                <p>{problem}</p>
                {asked && !asking && <button onClick={() => ask(asked)}>Ask again</button>}
              </div>
            )}
          </div>
        )}
      </div>
      {!shown && !empty && (
        <form onSubmit={submit}>
          {(voice === "waiting" || voice === "listening") && (
            <Listening level={level} ready={voice === "listening"} onFinish={() => recording.current?.finish()}
              onCancel={() => { stopListening(); requestAnimationFrame(() => input.current?.focus()); }} />
          )}
          <div hidden={voice === "waiting" || voice === "listening"}>
            <input ref={input} type="text" aria-label="Describe a screenshot" placeholder="Describe a screenshot"
              autoComplete="off" maxLength={chat?.longest_question} value={text}
              onChange={(event) => setText(event.target.value)} />
            <button className="icon mic" type="button" aria-label="Speak your question" disabled={asking || voice !== ""} onClick={listen}>
              <svg viewBox="0 0 16 16" aria-hidden="true">
                <rect x="5.75" y="1.5" width="4.5" height="8" rx="2.25" /><path d="M3 7.5a5 5 0 0 0 10 0M8 12.5v2" />
              </svg>
            </button>
            <button className="main" type="submit" disabled={asking || voice !== ""}>Ask</button>
          </div>
          <label className="replies">
            <input type="checkbox" checked={aloud} onChange={(event) => { setAloud(event.target.checked); if (!event.target.checked) hush(); }} />
            Read out answers when I speak
          </label>
          <p>Your question, or the recording of it, and short descriptions go to Sarvam. Your images aren't sent again.</p>
        </form>
      )}
    </aside>
  );
}

const Asked = ({ question }: { question: string }) => <p className="asked" lang={languageOf(question)}>{question}</p>;

interface ListeningProps {
  level: number;
  ready: boolean;
  onFinish: () => void;
  onCancel: () => void;
}

function Listening({ level, ready, onFinish, onCancel }: ListeningProps) {
  const done = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (ready) done.current?.focus({ preventScroll: true });
  }, [ready]);
  return (
    <div className="listening">
      <span className="ear" style={{ "--level": level } as CSSProperties}><img src={head} alt="" /></span>
      <p role="status">{ready ? <><b>Listening</b> Ask in any language</> : <><b>Waiting for the microphone</b> Allow it if your browser asks</>}</p>
      <button type="button" onClick={onCancel}>Cancel</button>
      <button ref={done} className="main" type="button" disabled={!ready} onClick={onFinish}>Done</button>
    </div>
  );
}

function Hello({ saved, onAsk }: { saved: number; onAsk: (question: string) => void }) {
  return (
    <div className="hello">
      <img src={body} alt="" />
      <h3>Which screenshot are you looking for?</h3>
      <p>Type or say it in any language. I'll look through the {count(saved, "screenshot")} saved on this Mac.</p>
      <div className="try">
        {EXAMPLES.map((example) => (
          <button key={example} lang={languageOf(example)} onClick={() => onAsk(example)}>{example}</button>
        ))}
      </div>
    </div>
  );
}

const NothingSaved = () => (
  <div className="hello">
    <img src={body} alt="" />
    <h3>Nothing to find yet</h3>
    <p>Pick a folder and send some images first. Once they have been read, you can ask me for them any time.</p>
  </div>
);

function Finds({ shots, onOpen }: { shots: ShotDetails[]; onOpen: (id: string) => void }) {
  return (
    <ul className="finds">
      {shots.map((shot) => (
        <li key={shot.id}>
          <button data-find={shot.id} onClick={() => onOpen(shot.id)}>
            <span className="pic"><img src={imageUrl(shot.id)} alt="" loading="lazy" /></span>
            <span className="words">
              <b>{shot.title}</b>
              <Genre name={shot.genre} />
              <span className="saved">Saved {day(shot.saved)}</span>
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

interface SavedProps {
  saved: SavedDetails;
  problem: string;
  onBack: () => void;
  onOpen: (id: string) => void;
  onRemove: () => void;
}

function Saved({ saved, problem, onBack, onOpen, onRemove }: SavedProps) {
  const [sure, setSure] = useState(false);
  return (
    <>
      <div className="through">
        <button onClick={onBack}>
          <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M8 1.5L3.5 6 8 10.5" /></svg>
          Back to chat
        </button>
      </div>
      {problem && <p className="notice" role="alert">{problem}</p>}
      <Details shot={saved.shot} goal={saved.goal} links={saved.goal ? saved.links : undefined}
        study={saved.sessions ? `${range(saved.first!, saved.last!)}, ${count(saved.sessions, "session")}` : "Not in your calendar"}
        others={saved.others} onOpen={onOpen} />
      <div className="forget">
        {sure ? (
          <>
            <p>Kal's copy and these details will be deleted. Your own file stays where it is.</p>
            <button className="stop" onClick={onRemove}>Remove</button>
            <button onClick={() => setSure(false)}>Keep</button>
          </>
        ) : <button onClick={() => setSure(true)}>Remove from Kal</button>}
      </div>
    </>
  );
}
