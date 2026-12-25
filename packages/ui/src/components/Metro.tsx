const STEPS = ["Folder", "Images", "Topics", "Roadmap", "Done"] as const;
export type Step = (typeof STEPS)[number];

/** The five steps as a metro line. A train runs to the next station while work is going on. */
export function Metro({ step, moving }: { step: Step; moving: boolean }) {
  const at = STEPS.indexOf(step);
  return (
    <ol className={moving ? "metro moving" : "metro"} aria-label="Steps">
      {STEPS.map((name, n) => (
        <li key={name} className={n < at || step === "Done" ? "passed" : undefined}
          aria-current={n === at ? "step" : undefined}>
          {name}
          {n < at && <span className="hidden">, done</span>}
        </li>
      ))}
    </ol>
  );
}
