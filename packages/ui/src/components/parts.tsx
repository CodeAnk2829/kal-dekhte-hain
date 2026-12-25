// Small pieces that several pages use.
import type { ReactNode } from "react";
import type { Skipped as SkippedImage } from "../api-types";
import { tone } from "../format";

/** The page's heading. It can take focus, so a screen reader starts here when the page changes. */
export const Title = ({ children }: { children: ReactNode }) => <h1 tabIndex={-1}>{children}</h1>;

export const Genre = ({ name, children }: { name: string; children?: ReactNode }) => (
  <span className={`genre ${tone(name)}`}>{children ?? name}</span>
);

export const Tick = () => (
  <svg className="tick" viewBox="0 0 16 16" aria-hidden="true">
    <path d="M3 8.5l3.4 3.4L13 4.8" />
  </svg>
);

export function Skipped({ images }: { images: SkippedImage[] }) {
  if (!images.length) return null;
  return (
    <details className="skipped">
      <summary>{images.length} skipped</summary>
      <ul>
        {images.map((image, n) => (
          <li key={n}>
            Skipped: {image.name} <span>{image.why}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
