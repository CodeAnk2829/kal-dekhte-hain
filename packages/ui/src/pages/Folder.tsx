import type { Act } from "../api";
import type { FolderPage } from "../api-types";
import { Title } from "../components/parts";
import { count, dayOfMonth, month, weekday } from "../format";

export function Folder({ page, act }: { page: FolderPage; act: Act }) {
  return (
    <>
      <div className="opening">
        <div>
          <Title>Tomorrow starts with what you already saved</Title>
          <p>Pick a folder of screenshots. The study posts in it become a dated plan in Calendar and Reminders.</p>
          <div className="pick">
            <button className="main large" onClick={() => act("folder", {})}>Pick a folder</button>
          </div>
          <p className="small">
            Only images directly inside that folder are opened, up to the 50 newest. Nothing leaves this Mac until you
            approve it.
          </p>
        </div>
        <div className="leaf" aria-hidden="true">
          <p>{month(page.tomorrow)}</p>
          <strong>{dayOfMonth(page.tomorrow)}</strong>
          <p>
            <span lang="hi">कल</span> {weekday(page.tomorrow)}
          </p>
        </div>
      </div>
      <h2>You decide at every step</h2>
      <ol className="list approvals">
        <li><div><b>Which images are sent</b> <span>Ones that look private start unticked.</span></div></li>
        <li><div><b>What you study, and when</b> <span>Fix any topic and choose your days.</span></div></li>
        <li><div><b>What gets added</b> <span>Approve each session and reminder. Undo takes them all back.</span></div></li>
      </ol>
      {page.undoable > 0 && (
        <div className="aside">
          <p>Your last roadmap added {count(page.undoable, "item")} to Reminders and Calendar.</p>
          <button onClick={() => act("undo", {})}>Undo last roadmap</button>
        </div>
      )}
    </>
  );
}
