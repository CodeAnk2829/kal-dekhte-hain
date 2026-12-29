// The screenshots that were read: a grid, and the details of the one that is open.
import { type ReactNode, useEffect, useRef, useState } from "react";
import { imageUrl } from "../api";
import type { Link, PlanStep, ShotDetails } from "../api-types";
import { count, day, longDay } from "../format";
import { Genre, Links } from "./parts";

interface ShotsProps {
  shots: ShotDetails[];
  steps: PlanStep[];
  /** The one to open first */
  start?: string;
  /** What to say about when a topic is studied */
  studied: (step: PlanStep) => string;
}

export function Shots({ shots, steps, start = "", studied }: ShotsProps) {
  const [only, setOnly] = useState("");
  const [open, setOpen] = useState(start);
  const box = useRef<HTMLDivElement>(null);
  const before = useRef({ open: "", scroll: 0 });

  const listed = shots.filter((shot) => !only || shot.genre === only);
  const at = listed.findIndex((shot) => shot.id === open);
  const shot = listed[at];

  const show = (id: string) => {
    if (!open) before.current.scroll = window.scrollY;
    setOpen(id);
  };

  // The keyboard goes on from what was opened, or from the picture that was closed
  useEffect(() => {
    const was = before.current.open;
    before.current.open = open;
    if (open) {
      box.current?.querySelector<HTMLElement>("h2")?.focus({ preventScroll: true });
      const top = box.current?.getBoundingClientRect().top ?? 0;
      if (top < 0 || top > window.innerHeight / 2) window.scrollTo(0, top + window.scrollY - 88); // below the bar
    } else if (was) {
      window.scrollTo(0, before.current.scroll);
      box.current?.querySelector<HTMLElement>(`[data-shot="${was}"]`)?.focus({ preventScroll: true });
    }
  }, [open]);

  useEffect(() => {
    if (!shot) return;
    const press = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return; // the browser's own shortcuts
      const next = { ArrowLeft: listed[at - 1], ArrowRight: listed[at + 1] }[event.key];
      if (event.key === "Escape") setOpen("");
      else if (next) setOpen(next.id);
    };
    document.addEventListener("keydown", press);
    return () => document.removeEventListener("keydown", press);
  });

  if (!shot) {
    return (
      <div ref={box}>
        <Filters shots={shots} only={only} onPick={setOnly} />
        <ul className="shots">
          {listed.map((shot) => (
            <li key={shot.id}>
              <button data-shot={shot.id} onClick={() => show(shot.id)}>
                <span className="pic"><img src={imageUrl(shot.id)} alt="" loading="lazy" /></span>
                <span className="words">
                  <b>{shot.title}</b>
                  <Genre name={shot.genre} />
                  <span className="saved">Saved {day(shot.saved)}</span>
                  {shot.unsure && <span className="why">Check this one</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  const step = steps.find((step) => step.title === shot.topic);
  return (
    <div ref={box}>
      <div className="through">
        <button onClick={() => setOpen("")}>
          <svg viewBox="0 0 12 12" aria-hidden="true"><path d="M8 1.5L3.5 6 8 10.5" /></svg>
          All screenshots
        </button>
        <span>{at + 1} of {listed.length}</span>
        <button disabled={at === 0} onClick={() => show(listed[at - 1]!.id)}>Previous</button>
        <button disabled={at === listed.length - 1} onClick={() => show(listed[at + 1]!.id)}>Next</button>
      </div>
      <Details shot={shot} study={step ? studied(step) : "Not in your roadmap"} goal={step?.outcome} links={step?.links}
        others={shots.filter((other) => shot.topic && other.topic === shot.topic && other !== shot)} onOpen={show} />
    </div>
  );
}

function Filters({ shots, only, onPick }: { shots: ShotDetails[]; only: string; onPick: (genre: string) => void }) {
  const genres = [...new Set(shots.map((shot) => shot.genre))];
  if (genres.length < 2) return null;
  return (
    <div className="filters" role="group" aria-label="Category">
      <button aria-pressed={!only} onClick={() => onPick("")}>All <small>{shots.length}</small></button>
      {genres.map((genre) => (
        <button key={genre} aria-pressed={only === genre} onClick={() => onPick(genre)}>
          <Genre name={genre}>{genre} <small>{shots.filter((shot) => shot.genre === genre).length}</small></Genre>
        </button>
      ))}
    </div>
  );
}

interface DetailsProps {
  shot: ShotDetails;
  /** When it is studied */
  study: ReactNode;
  goal?: string;
  links?: Link[];
  others: ShotDetails[];
  onOpen: (id: string) => void;
}

export function Details({ shot, study, goal, links, others, onOpen }: DetailsProps) {
  return (
    <article className="one">
      <a href={imageUrl(shot.id)} target="_blank" rel="noopener">
        <img src={imageUrl(shot.id)} alt="Open this screenshot full size" />
      </a>
      <div>
        <h2 tabIndex={-1}>{shot.title}</h2>
        <Genre name={shot.genre} />
        {shot.unsure && (
          <p className="unsure"><b>Check this one.</b> gemma4 wasn't fully sure it belongs in {shot.genre}.</p>
        )}
        {shot.summary && <p className="lead">{shot.summary}</p>}
        <dl className="list facts">
          <div><dt>Saved</dt><dd>{longDay(shot.saved)}</dd></div>
          {shot.author && <div><dt>Posted by</dt><dd>{shot.author}</dd></div>}
          {/* not a link to click: it came from the picture, and nobody has checked it */}
          {shot.link && <div><dt>Link in post</dt><dd>{shot.link}</dd></div>}
          <div><dt>Study</dt><dd>{study}</dd></div>
          {goal && <div><dt>Goal</dt><dd>{goal}</dd></div>}
        </dl>
        {links && <><h3>Resources</h3><Links links={links} /></>}
        {others.length > 0 && <><h3>Also saved on this topic</h3><ShotButtons shots={others} onOpen={onOpen} /></>}
      </div>
    </article>
  );
}

/** Small buttons that open a screenshot. */
export function ShotButtons({ shots, onOpen }: { shots: ShotDetails[]; onOpen: (id: string) => void }) {
  return (
    <div className="siblings">
      {shots.map((shot) => (
        <button key={shot.id} onClick={() => onOpen(shot.id)}>
          <img src={imageUrl(shot.id)} alt="" loading="lazy" />
          {shot.author ? `${shot.author}, ${day(shot.saved)}` : `Saved ${day(shot.saved)}`}
        </button>
      ))}
    </div>
  );
}

const range = (from: string, to: string) => (day(from) === day(to) ? day(from) : `${day(from)} to ${day(to)}`);

/** On the roadmap, before anything is added */
export const planned = (step: PlanStep) =>
  step.first ? `${range(step.first, step.last!)}, ${step.hours} hours` : `No dates yet, ${step.hours} hours`;

/** Once items are in the calendar */
export function added(step: PlanStep): string {
  const sessions = step.items.filter((item) => item.kind === "event" && item.ticked);
  if (!sessions.length) return "Not in your calendar";
  return `${range(sessions[0]!.start, sessions.at(-1)!.start)}, ${count(sessions.length, "session")}`;
}
