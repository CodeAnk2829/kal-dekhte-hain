import type { Act } from "../api";
import type { DonePage } from "../api-types";
import { Tick, Title } from "../components/parts";
import { added, Shots } from "../components/Shots";
import { clock, count, day } from "../format";

export function Done({ page, act }: { page: DonePage; act: Act }) {
  const { first } = page;
  const shots = page.shots.length > 0 && (
    <section>
      <h2>Your screenshots</h2>
      <p>Open one for its summary and resources. These details are kept until you start another run or close the app.</p>
      <Shots shots={page.shots} steps={page.steps} studied={page.added ? added : () => "Not in your calendar"} />
    </section>
  );
  if (page.added === 0) {
    return (
      <>
        <Title>Nothing from this run is left in Calendar or Reminders</Title>
        <p>The empty “Study Roadmap” calendar and list stay. You can delete them yourself.</p>
        <button className="main" onClick={() => act("restart", {})}>Start again</button>
        {shots}
      </>
    );
  }
  return (
    <>
      <div className="seal"><Tick /></div>
      <Title>Added {count(page.added, "item")} to your Study Roadmap</Title>
      <p>Open Calendar and Reminders to see them. You can undo now, or the next time you open this app.</p>
      <dl className="list facts">
        {first && (
          <div>
            <dt>First session</dt>
            <dd><b>{first.title}</b>{day(first.start)}, {clock(first.start)} to {clock(first.end)}</dd>
          </div>
        )}
        <div><dt>Calendar</dt><dd>{count(page.events, "study session")}</dd></div>
        <div><dt>Reminders</dt><dd>{count(page.reminders, "topic")} to finish</dd></div>
        {page.not_added.length > 0 && <div><dt>Not added</dt><dd>{page.not_added.join(", ")}</dd></div>}
      </dl>
      <div className="pair">
        <button className="main" onClick={() => act("restart", {})}>Start another</button>
        <button onClick={() => act("undo", {})}>Undo</button>
      </div>
      {shots}
    </>
  );
}
