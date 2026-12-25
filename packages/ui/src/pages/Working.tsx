import { thumbUrl } from "../api";
import type { ImageRow, WorkingPage } from "../api-types";
import { Genre, Title } from "../components/parts";

const ABOUT = {
  checking: "These checks happen on this Mac. The first image can take half a minute.",
  reading: "Only the images you ticked are being sent.",
  planning: "This can take a few minutes. Only your topics are sent, never your images.",
};

function Row({ row }: { row: ImageRow }) {
  const now = row.state === "Checking" || row.state === "Reading";
  const ok = row.state === "Checked" || row.state === "Read";
  return (
    <li className={now ? "now" : undefined}>
      {row.shown ? <img src={thumbUrl(row.id)} alt="" width="44" height="44" /> : <i className="blank" />}
      <b>{row.title}</b>
      <span>{row.genre && <Genre name={row.genre} />}</span>
      <em className={`state${now ? " now" : ok ? " ok" : ""}`}>{row.state}</em>
    </li>
  );
}

export function Working({ page }: { page: WorkingPage }) {
  const { stage, what, done, total } = page;
  if (stage === "choosing") return <Title>Pick a folder in the window that opened</Title>;
  return (
    <>
      <Title>{what || "Getting ready"}</Title>
      {total > 0 ? <progress value={done} max={total} aria-label="Progress" /> : <progress aria-label="Working" />}
      <p className="count">
        {total > 0 && <b>{done} of {total} {stage === "planning" ? "topics" : "images"} done.</b>}{" "}
        {ABOUT[stage]}
      </p>
      {page.rows.length > 0 && (
        <ul className="list progress">
          {page.rows.map((row) => <Row key={row.id} row={row} />)}
        </ul>
      )}
      {page.searches.length > 0 && (
        <>
          <h2>Looking for resources</h2>
          <ul className="list searches">
            {page.searches.map((search, n) => (
              <li key={page.searches.length - n}>
                <b>{search.query}</b>
                <em className={`state ${search.now ? "now" : "ok"}`}>{search.now ? "Searching" : "Searched"}</em>
              </li>
            ))}
          </ul>
        </>
      )}
    </>
  );
}
