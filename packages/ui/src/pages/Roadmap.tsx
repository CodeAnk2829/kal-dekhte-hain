import { useState } from "react";
import type { Act } from "../api";
import type { Month, PlanItem, PlanStep, RoadmapPage, ShotDetails } from "../api-types";
import { Genre, Links, Title } from "../components/parts";
import { planned, ShotButtons, Shots } from "../components/Shots";
import { Tabs } from "../components/Tabs";
import { clock, day, tone } from "../format";
import { toggled } from "../ticks";

export function Roadmap({ page, act }: { page: RoadmapPage; act: Act }) {
  const { fits, over_limit: over } = page;
  const [ticked, setTicked] = useState(
    () => new Set(fits.flatMap((step) => step.items).filter((item) => item.ticked).map((item) => item.key)));
  const [tab, setTab] = useState<"plan" | "shots">("plan");
  const [start, setStart] = useState(""); // the screenshot opened from the plan
  const pick = (next: typeof tab, shot = "") => {
    setTab(next);
    setStart(shot);
  };
  return (
    <>
      <Title>{fits.length ? "Your roadmap, day by day" : "Nothing fits before your deadline"}</Title>
      {over.length > 0 && (
        <div className="notice over">
          <b>{over.length === 1 ? "1 topic starts" : `${over.length} topics start`} unticked</b>
          <p>
            At most {page.max_items} items can be added in one run, and this plan has {page.item_count}. To add one of
            these, untick another topic first: {over.join(", ")}.
          </p>
        </div>
      )}
      {fits.length > 0 && (
        <p>
          Check the plan, or look through the screenshots it came from. Your existing calendar isn't checked, so a
          session can clash with something else.
        </p>
      )}
      <Tabs picked={tab} onPick={pick} tabs={{ plan: "Plan", shots: `Screenshots (${page.shots.length})` }}>
        {tab === "shots"
          ? <Shots shots={page.shots} steps={[...fits, ...page.left_out]} start={start} studied={planned} />
          : <Plan page={page} ticked={ticked} onToggle={(key) => setTicked(toggled(ticked, key))}
              onOpen={(id) => pick("shots", id)} />}
      </Tabs>
      {fits.length > 0 && (
        <div className="decide">
          <p>
            <b>Everything still ticked in your plan will be added, in closed topics too</b>
            They go to the “Study Roadmap” calendar and list, with the goal and links in the notes.
          </p>
          <button className="main" onClick={() => act("items", { items: [...ticked] })}>Add ticked items</button>
        </div>
      )}
      {page.added > 0 && (
        <div className="aside">
          <p>{page.added} already added.</p>
          <button onClick={() => act("undo", {})}>Undo</button>
        </div>
      )}
      {fits.length === 0 && <button className="main" onClick={() => act("restart", {})}>Start again</button>}
    </>
  );
}

interface PlanProps {
  page: RoadmapPage;
  ticked: ReadonlySet<string>;
  onToggle: (key: string) => void;
  onOpen: (shot: string) => void;
}

function Plan({ page, ticked, onToggle, onOpen }: PlanProps) {
  const { fits, left_out: leftOut } = page;
  const from = (step: PlanStep) => page.shots.filter((shot) => shot.topic === step.title);
  return (
    <>
      {fits.length > 0 && (
        <div className="split months-first">
          <div className="calendar">
            {page.months.map((month) => <MonthTable key={month.name} month={month} />)}
          </div>
          <ol className="list plan">
            {fits.map((step, n) => (
              <Step key={step.title} step={step} shots={from(step)} first={n === 0} ticked={ticked} onToggle={onToggle}
                onOpen={onOpen} />
            ))}
          </ol>
        </div>
      )}
      {leftOut.length > 0 && (
        <section className="unfit">
          <h2>What does not fit before {day(page.deadline)}</h2>
          <p>These won't be added. To include them, start again with a later deadline or more hours.</p>
          <ul className="unplaced">
            {leftOut.map((step) => (
              <li key={step.title}>
                <h3>{step.title}, {step.hours} hours</h3>
                <p>{step.outcome}</p>
                <Links links={step.links} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function MonthTable({ month }: { month: Month }) {
  return (
    <table>
      <caption>{month.name}</caption>
      <thead>
        <tr>{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((name) => <th key={name} scope="col">{name}</th>)}</tr>
      </thead>
      <tbody>
        {month.weeks.map((week, n) => (
          <tr key={n}>
            {week.map((on, d) => on?.title
              ? <td key={d} className={`study ${tone(on.genre)}`}>{on.day}<b title={on.title}>{on.title}</b></td>
              : <td key={d}>{on?.day}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const about = (item: PlanItem) =>
  item.kind === "event"
    ? `Calendar event, ${day(item.start)}, ${clock(item.start)} to ${clock(item.end!)}`
    : `Reminder to finish, ${day(item.start)}, ${clock(item.start)}`;

interface StepProps {
  step: PlanStep;
  shots: ShotDetails[];
  first: boolean;
  ticked: ReadonlySet<string>;
  onToggle: (key: string) => void;
  onOpen: (shot: string) => void;
}

function Step({ step, shots, first, ticked, onToggle, onOpen }: StepProps) {
  const [open, setOpen] = useState(first);
  const last = step.last !== step.first ? ` to ${day(step.last!)}` : "";
  return (
    <li>
      <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
        <summary>
          <b>{step.title}</b>{" "}
          <span>
            {day(step.first!)}{last}, {step.hours} hours
            {!step.items.some((item) => ticked.has(item.key)) && <em>, nothing ticked</em>}
          </span>{" "}
          <Genre name={step.genre} />
        </summary>
        <p>{step.outcome}</p>
        <Links links={step.links} />
        {shots.length > 0 && <ShotButtons shots={shots} onOpen={onOpen} />}
        <ul className="items">
          {step.items.map((item) => (
            <li key={item.key}>
              <label>
                <input type="checkbox" checked={ticked.has(item.key)} onChange={() => onToggle(item.key)} />
                <span>{about(item)}</span>
              </label>
            </li>
          ))}
        </ul>
      </details>
    </li>
  );
}
