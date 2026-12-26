import { type KeyboardEvent, type ReactNode, useRef } from "react";

interface TabsProps<Name extends string> {
  tabs: Record<Name, string>;
  picked: Name;
  onPick: (name: Name) => void;
  children: ReactNode;
}

/** Arrow keys move between the tabs, as in Mac apps. */
export function Tabs<Name extends string>({ tabs, picked, onPick, children }: TabsProps<Name>) {
  const row = useRef<HTMLDivElement>(null);
  const names = Object.keys(tabs) as Name[];
  const move = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = (names.indexOf(picked) + step + names.length) % names.length;
    onPick(names[next]!);
    row.current?.querySelectorAll("button")[next]?.focus();
  };
  return (
    <>
      <div className="tabs" role="tablist" ref={row} onKeyDown={move}>
        {names.map((name) => (
          <button key={name} id={`tab-${name}`} role="tab" aria-selected={name === picked} aria-controls="tab-panel"
            tabIndex={name === picked ? 0 : -1} onClick={() => onPick(name)}>
            {tabs[name]}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="tab-panel" aria-labelledby={`tab-${picked}`}>{children}</div>
    </>
  );
}
