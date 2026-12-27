import { useState } from "react";
import { type Act, imageUrl } from "../api";
import type { ImageToSend, ImagesPage } from "../api-types";
import { Skipped, Title } from "../components/parts";
import { rupees } from "../format";
import { toggled } from "../ticks";

export function Images({ page, act }: { page: ImagesPage; act: Act }) {
  const [ticked, setTicked] = useState(() => new Set(page.ticked));
  const all = [...page.flagged, ...page.plain];
  const known = all.filter((image) => image.known);
  const sends = !ticked.size || all.some((image) => ticked.has(image.id) && !image.known);

  const tiles = (images: ImageToSend[]) => (
    <ul className="tiles">
      {images.map(({ id, name, reasons, known }) => (
        <li key={id}>
          <a href={imageUrl(id)} target="_blank" rel="noopener">
            <img src={imageUrl(id)} alt={`Open ${name} full size`} loading="lazy" />
          </a>
          <label>
            <input type="checkbox" checked={ticked.has(id)} onChange={() => setTicked(toggled(ticked, id))} />{" "}
            <span>{name}</span>
          </label>
          {reasons.length > 0 && <p className="why">Found: {reasons.join(", ")}</p>}
          {known && <p className="small">Read before, not sent again</p>}
        </li>
      ))}
    </ul>
  );

  return (
    <>
      <Title>Which images can be sent to Sarvam?</Title>
      <p>
        Untick anything private. The check on this Mac can miss things, and it can't recognise private chats, so look
        through them yourself. A copy of each image you send is kept on this Mac, so Kal can find it for you later.
      </p>
      {page.flagged.length > 0 && (
        <section className="flagged">
          <h2>These look private</h2>
          <p>They stay on this Mac unless you tick them.</p>
          {tiles(page.flagged)}
        </section>
      )}
      {page.plain.length > 0 && (
        <section>
          <h2>Nothing private found</h2>
          {tiles(page.plain)}
        </section>
      )}
      <Skipped images={page.skipped} />
      <div className="decide">
        <p>
          <b>{ticked.size} of {all.length} ticked</b>
          {known.length === all.length
            ? "All were read before, so nothing is sent."
            : `All ${all.length} should cost at most ${rupees(page.most)} before GST. Fewer cost less.`}
        </p>
        <button className="main" onClick={() => act("images", { images: [...ticked] })}>
          {sends ? "Send ticked images" : "Use ticked images"}
        </button>
      </div>
    </>
  );
}
