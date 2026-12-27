import type { ReactNode } from "react";
import type { Spent } from "../api-types";
import { rupees } from "../format";

export function Bar({ spent, onStop, children }: { spent: Spent; onStop?: () => void; children?: ReactNode }) {
  return (
    <header className="bar">
      <p className="name">
        <span lang="hi">कल देखते हैं</span> Kal Dekhte Hain
      </p>
      {children}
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
