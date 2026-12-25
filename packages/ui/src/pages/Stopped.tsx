import type { Act } from "../api";
import type { StoppedPage } from "../api-types";
import { Title } from "../components/parts";

export function Stopped({ page, act }: { page: StoppedPage; act: Act }) {
  return (
    <>
      <Title>Stopped</Title>
      <p>
        Access to your folder has ended and nothing more will be sent. Requests already on their way may still be
        charged.
      </p>
      <div className="pair">
        <button className="main" onClick={() => act("restart", {})}>Start again</button>
        {page.added > 0 && <button onClick={() => act("undo", {})}>Undo {page.added} added</button>}
      </div>
    </>
  );
}
