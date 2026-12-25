import { useState } from "react";
import type { Act } from "../api";
import type { Month, PlanItem, PlanStep, RoadmapPage } from "../api-types";
import { Genre, Title } from "../components/parts";
import { clock, day, tone } from "../format";
import { toggled } from "../ticks";

export function Roadmap({ page, act }: { page: RoadmapPage; act: Act }) {
  const { fits, over_limit: over } = page;
  const [ticked, setTicked] = useState(
    () => new Set(fits.flatMap((step) => step.items).filter((item) => item.ticked).map((item) => item.key)));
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
        <>
          <p>
            Open a topic to see its resources, or to untick anything you don't want added. Your existing calendar isn't
            checked, so a session can clash with something else.
          </p>
          <div className="split months-first">
            <div className="calendar">
              {page.months.map((month) => <MonthTable key={month.name} month={month} />)}
            </div>
            <ol className="list plan">
              {fits.map((step, n) => (
                <Step key={step.title} step={step} first={n === 0} ticked={ticked}
                  onToggle={(key) => setTicked(toggled(ticked, key))} />
              ))}
            </ol>
          </div>
        </>
      )}
      {page.left_out.length > 0 && (
        <section className="unfit">
          <h2>What does not fit before {day(page.deadline)}</h2>
          <p>These won't be added. To include them, start again with a later deadline or more hours.</p>
          <ul className="unplaced">
            {page.left_out.map((step) => (
              <li key={step.title}>
                <h3>{step.title}, {step.hours} hours</h3>
                <Goal step={step} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {fits.length > 0 && (
        <div className="decide">
          <p>
            <b>Everything still ticked will be added, in closed topics too</b>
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

function Goal({ step }: { step: PlanStep }) {
  return (
    <>
      <p>{step.outcome}</p>
      {step.links.length > 0 ? (
        <ul className="links">
          {step.links.map((link) => (
            <li key={link.url}>
              <a href={link.url} target="_blank" rel="noopener noreferrer">{link.title}</a> {link.why}
              <br />
              <span>{link.url}</span>
            </li>
          ))}
        </ul>
      ) : <p className="why">No good resource found. Search for this one yourself.</p>}
    </>
  );
}

const about = (item: PlanItem) =>
  item.kind === "event"
    ? `Calendar event, ${day(item.start)}, ${clock(item.start)} to ${clock(item.end!)}`
    : `Reminder to finish, ${day(item.start)}, ${clock(item.start)}`;

interface StepProps {
  step: PlanStep;
  first: boolean;
  ticked: ReadonlySet<string>;
  onToggle: (key: string) => void;
}

function Step({ step, first, ticked, onToggle }: StepProps) {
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
        <Goal step={step} />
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
