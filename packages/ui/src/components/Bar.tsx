import type { Spent } from "../api-types";
import { rupees } from "../format";

export function Bar({ spent, onStop }: { spent: Spent; onStop?: () => void }) {
  return (
    <header className="bar">
      <p className="name">
        <span lang="hi">कल देखते हैं</span> Kal Dekhte Hain
      </p>
      <p className={spent.warning || spent.problem ? "spent warn" : "spent"}>
        {spent.problem || (
          <>
            <b>{rupees(spent.run)}</b> this run
            <br />
            {rupees(spent.total)} of ₹{spent.cap} in all
          </>
        )}
      </p>
      {onStop && (
        <button className="stop" onClick={onStop}>
          Stop
        </button>
      )}
    </header>
  );
}
