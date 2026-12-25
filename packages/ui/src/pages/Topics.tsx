import { type FormEvent, useState } from "react";
import { type Act, imageUrl, thumbUrl } from "../api";
import type { TopicRow, TopicsPage, When } from "../api-types";
import { Genre, Skipped, Title } from "../components/parts";
import { count, tone } from "../format";
import { toggled } from "../ticks";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export function Topics({ page, act }: { page: TopicsPage; act: Act }) {
  const { topics, screenshots, form } = page;
  const [keep, setKeep] = useState(() => new Set(form.keep));
  const [titles, setTitles] = useState(() => Object.fromEntries(topics.map((t) => [t.id, form.titles[t.id] ?? t.title])));
  const [categories, setCategories] = useState(() => Object.fromEntries(screenshots.map((s) => {
    const typed = form.categories[s.id];
    return [s.id, typed && page.genres.includes(typed) ? typed : s.genre];
  })));
  const [when, setWhen] = useState(form.when);

  const send = (move: boolean) => act("topics", { form: { keep: [...keep], titles, categories, when, move } });
  const plan = (event: FormEvent) => {
    event.preventDefault();
    send(false);
  };

  const again = topics.length === 0 && (
    <div className="aside">
      <button onClick={() => act("restart", {})}>Start again with other screenshots</button>
    </div>
  );
  if (screenshots.length === 0) {
    return (
      <>
        <Title>No study material found</Title>
        <p>None of the images could be read. Try again, or pick other screenshots.</p>
        <Skipped images={page.skipped} />
        {again}
      </>
    );
  }

  const sorting = (
    <Sorting page={page} categories={categories} onMove={() => send(true)}
      onChange={(id, genre) => setCategories({ ...categories, [id]: genre })} />
  );
  if (topics.length === 0) {
    return (
      <>
        <Title>No study material found</Title>
        <p>Everything was sorted as Not study. If that's wrong for one, change its category below, then move it.</p>
        {sorting}
        <Skipped images={page.skipped} />
        {again}
      </>
    );
  }
  return (
    <>
      <Title>Is this what you want to study?</Title>
      <form onSubmit={plan}>
        <p>
          Fix any title, and untick what you don't want. Only the titles, categories and summaries below go to the
          planner.
        </p>
        <div className="split">
          <div>
            <ul className="list topics">
              {topics.map((topic) => (
                <Topic key={topic.id} topic={topic} title={titles[topic.id] ?? ""} kept={keep.has(topic.id)}
                  longest={page.longest_title} onKeep={() => setKeep(toggled(keep, topic.id))}
                  onTitle={(title) => setTitles({ ...titles, [topic.id]: title })} />
              ))}
            </ul>
            {sorting}
            <Skipped images={page.skipped} />
          </div>
          <Times when={when} onChange={setWhen} />
        </div>
        <div className="decide">
          <p>
            <b>{keep.size} of {topics.length} topics ticked</b>
            This searches the web and uses Sarvam credits. A run can never pass ₹25.
          </p>
          <button className="main">Plan my roadmap</button>
        </div>
      </form>
    </>
  );
}

interface TopicProps {
  topic: TopicRow;
  title: string;
  kept: boolean;
  longest: number;
  onKeep: () => void;
  onTitle: (title: string) => void;
}

function Topic({ topic, title, kept, longest, onKeep, onTitle }: TopicProps) {
  return (
    <li>
      <input type="checkbox" name="keep" aria-label={`Keep ${topic.title}`} checked={kept} onChange={onKeep} />
      <div className="edit">
        <input value={title} maxLength={longest} aria-label="Title" onChange={(event) => onTitle(event.target.value)} />
        <p>{topic.summary}</p>
        <p className="from">
          <Genre name={topic.genre} /> from {count(topic.image_ids.length, "screenshot")}
        </p>
      </div>
      <div className="sources">
        {topic.image_ids.slice(0, 3).map((id) => <img key={id} src={thumbUrl(id)} alt="" width="44" height="44" />)}
      </div>
    </li>
  );
}

interface SortingProps {
  page: TopicsPage;
  categories: Record<string, string>;
  onChange: (id: string, genre: string) => void;
  onMove: () => void;
}

function Sorting({ page, categories, onChange, onMove }: SortingProps) {
  const [open, setOpen] = useState(page.sorting_open);
  const tally = page.genres
    .map((genre) => ({ genre, n: page.screenshots.filter((s) => s.genre === genre).length }))
    .filter(({ n }) => n > 0);
  return (
    <details className="sorting" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>
        <b>How your screenshots were sorted</b>{" "}
        <span className="tally">
          {tally.map(({ genre, n }) => <Genre key={genre} name={genre}>{genre} ({n})</Genre>)}
        </span>
      </summary>
      <p>
        If one is in the wrong place, change its category, then move it. Screenshots in Not study are left out of your
        roadmap.
      </p>
      <ul>
        {page.screenshots.map((shot) => (
          <li key={shot.id}>
            <a href={imageUrl(shot.id)} target="_blank" rel="noopener">
              <img src={thumbUrl(shot.id)} alt={`Open ${shot.name} full size`} width="44" height="44" />
            </a>
            <span>{shot.label}</span>
            <label className={tone(shot.genre)}>
              <span className="hidden">Category</span>{" "}
              <select value={categories[shot.id]} onChange={(event) => onChange(shot.id, event.target.value)}>
                {page.genres.map((genre) => <option key={genre}>{genre}</option>)}
              </select>
            </label>
          </li>
        ))}
      </ul>
      <button type="button" onClick={onMove}>Move screenshots</button>
    </details>
  );
}

function Times({ when, onChange }: { when: When; onChange: (when: When) => void }) {
  const field = (name: Exclude<keyof When, "days">) => ({
    name,
    value: when[name],
    onChange: (event: { target: { value: string } }) => onChange({ ...when, [name]: event.target.value }),
  });
  const flip = (day: number) =>
    onChange({ ...when, days: when.days.includes(day) ? when.days.filter((d) => d !== day) : [...when.days, day].sort() });
  return (
    <section className="when">
      <h2>When can you study?</h2>
      <fieldset>
        <legend>Days</legend>
        {WEEKDAYS.map((name, n) => (
          <label key={name} className="weekday">
            <input type="checkbox" checked={when.days.includes(n)} onChange={() => flip(n)} />
            <span>{name}</span>
          </label>
        ))}
      </fieldset>
      <div className="fields">
        <label>Start date <input type="date" {...field("start")} /></label>
        <label>Deadline <input type="date" {...field("deadline")} /></label>
        <label>Start time <input type="time" {...field("start_time")} /></label>
        <label>Minutes in a session <input type="number" min="15" max="480" {...field("session_minutes")} /></label>
        <label>Hours a week <input type="number" min="0.25" max="168" step="0.25" {...field("hours_per_week")} /></label>
      </div>
    </section>
  );
}
