// The calendar in the opening. It starts from the visitor's real tomorrow.
const TOPICS = {
  limit: ["Rate limiting", "design"], star: ["STAR answers", "career"], sql: ["SQL windows", "data"],
  evals: ["Agent evals", "ai"], rag: ["RAG pipeline", "ai"], hash: ["Hash rings", "design"],
};
const PLAN = ["limit", "limit", "star", "sql", "sql", "evals", "rag", "rag", "hash"];
const STUDY_DAYS = [1, 3, 5]; // Monday, Wednesday, Friday

const stage = document.querySelector(".stage");
const again = document.querySelector("#again");
const posts = [...document.querySelectorAll(".posts img")];
const still = matchMedia("(prefers-reduced-motion: reduce)");
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

function drawCalendar() {
  const now = new Date();
  const tomorrow = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
  document.querySelector("#tomorrow").textContent =
    tomorrow.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  const plan = [...PLAN];
  for (let n = 0; n < 28; n++) {
    const day = new Date(tomorrow);
    day.setDate(tomorrow.getDate() - ((tomorrow.getDay() + 6) % 7) + n);
    if (n % 7 === 0) document.querySelector("#days").insertRow();
    const cell = document.querySelector("#days").lastElementChild.insertCell();
    const date = document.createElement("time");
    date.textContent = day.getDate() === 1 ? day.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : day.getDate();
    cell.append(date);
    if (day < tomorrow) cell.className = "gone";
    if (+day === +tomorrow) cell.className = "next";
    if (day >= tomorrow && STUDY_DAYS.includes(day.getDay()) && plan.length) {
      const id = plan.shift();
      const session = document.createElement("span");
      session.className = `session ${TOPICS[id][1]}`;
      session.textContent = TOPICS[id][0];
      session.dataset.topic = id;
      cell.append(session);
    }
  }
}

/** Moves one post between the pile and its first study day. */
function fly(post, toCalendar, order) {
  const id = post.src.match(/post-(\w+)/)[1];
  const cell = stage.querySelector(`[data-topic=${id}]`).parentElement.getBoundingClientRect();
  const box = stage.getBoundingClientRect();
  const x = cell.left - box.left + cell.width / 2 - post.offsetLeft - post.offsetWidth / 2;
  const y = cell.top - box.top + cell.height / 2 - post.offsetTop - post.offsetHeight / 2;
  const pile = { transform: "none", opacity: 1 };
  const day = { transform: `translate(${x}px, ${y}px) scale(${cell.width / post.offsetWidth * 0.8})`, opacity: 1, offset: 0.9 };
  const landed = { ...day, opacity: 0, offset: 1 };
  return post.animate(toCalendar ? [pile, day, landed] : [{ ...landed, offset: 0 }, { ...day, offset: 0.1 }, pile], {
    duration: 900, delay: order * 110, easing: "cubic-bezier(.3, 0, .1, 1)", fill: "both",
  });
}

async function move(toCalendar) {
  again.disabled = true;
  if (!still.matches) {
    const flights = posts.map((post, n) => fly(post, toCalendar, toCalendar ? posts.length - 1 - n : n));
    if (toCalendar) setTimeout(() => stage.classList.remove("off"), 1050);
    else stage.classList.add("off");
    await Promise.all(flights.map((flight) => flight.finished));
    flights.forEach((flight) => flight.cancel());
  }
  stage.classList.toggle("off", !toCalendar);
  again.textContent = toCalendar ? "Put it off again" : "Give them a date";
  again.disabled = false;
}

drawCalendar();
again.hidden = false;
again.addEventListener("click", () => move(stage.classList.contains("off")));
if (!still.matches) {
  stage.classList.add("off");
  Promise.all(posts.map((post) => post.decode().catch(() => {}))).then(() => wait(1100)).then(() => move(true));
}

// Copy buttons
for (const block of document.querySelectorAll("pre")) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = "Copy";
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(block.querySelector("code").textContent);
      button.textContent = "Copied";
    } catch {
      getSelection().selectAllChildren(block.querySelector("code"));
      button.textContent = "Press ⌘C";
    }
    document.querySelector("#status").textContent = button.textContent;
    setTimeout(() => (button.textContent = "Copy"), 2000);
  });
  block.append(button);
}

// The robot is an extra, so it loads last, and not at all when the visitor is saving data
if (!navigator.connection?.saveData) {
  const load = () => import("./robot.js").catch(() => {});
  if (document.readyState === "complete") load();
  else addEventListener("load", load);
}
