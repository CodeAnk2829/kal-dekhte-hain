import type { ChatState, DonePage, FolderPage, ImagesPage, PlanStep, RoadmapPage, SavedDetails, ShotDetails, State, TopicsPage, WorkingPage } from "../src/api-types";

export const stateOf = (page: State["page"], more: Partial<State> = {}): State => ({
  run: "r1", version: 1, notice: "",
  spent: { run: 0.02, total: 12, cap: 900, warning: false, problem: "" }, page, ...more,
});

export const folder: FolderPage = { kind: "folder", tomorrow: "2027-01-02", undoable: 0 };

export const working: WorkingPage = {
  kind: "working", stage: "reading", what: "Reading images with gemma4", done: 1, total: 3, searches: [],
  rows: [
    { id: "a", title: "Hash rings", genre: "Data", state: "Read", shown: true },
    { id: "b", title: "two.png", genre: "", state: "Reading", shown: true },
    { id: "c", title: "three.png", genre: "", state: "Waiting", shown: false },
  ],
};

export const images: ImagesPage = {
  kind: "images", most: 0.3, ticked: ["a", "b"], skipped: [{ name: "bad.png", why: "too big" }],
  flagged: [{ id: "p", name: "bank.png", reasons: ["bank details"], known: false }],
  plain: [{ id: "a", name: "one.png", reasons: [], known: false }, { id: "b", name: "two.png", reasons: [], known: false }],
};

export const topics: TopicsPage = {
  kind: "topics", sorting_open: false, longest_title: 80, skipped: [],
  genres: ["AI/ML", "System Design", "Data", "Not study"],
  topics: [
    { id: "t1", title: "Hash rings", genre: "System Design", summary: "How they work.", image_ids: ["a"] },
    { id: "t2", title: "SQL", genre: "Data", summary: "Ranking rows.", image_ids: ["b", "c"] },
  ],
  screenshots: [
    { id: "a", name: "one.png", label: "Hash rings", genre: "System Design" },
    { id: "b", name: "two.png", label: "SQL", genre: "Data" },
    { id: "c", name: "three.png", label: "SQL", genre: "Data" },
    { id: "d", name: "joke.png", label: "A joke", genre: "Not study" },
  ],
  form: {
    keep: ["t1", "t2"], titles: {}, categories: {}, move: false,
    when: { days: [0, 2], start: "2027-01-04", deadline: "2027-01-31", start_time: "19:00", session_minutes: "60",
      hours_per_week: "3" },
  },
};

const step = (title: string, n: number): PlanStep => ({
  title, genre: "Data", outcome: `Explain ${title}.`, hours: 1.5,
  links: [{ title: "A guide", url: "https://site.example/guide", why: "Clear." }],
  first: `2027-01-0${n}T19:00:00`, last: `2027-01-0${n}T19:00:00`,
  items: [
    { key: `e${n}`, kind: "event", start: `2027-01-0${n}T19:00:00`, end: `2027-01-0${n}T20:30:00`, ticked: true },
    { key: `r${n}`, kind: "reminder", start: `2027-01-0${n}T20:30:00`, end: null, ticked: true },
  ],
});

const shot = (id: string, title: string, more: Partial<ShotDetails> = {}): ShotDetails => ({
  id, title, genre: "Data", summary: `About ${title}.`, author: `Author ${id}`, link: "", saved: "2026-12-24T10:00:00",
  unsure: false, topic: title, ...more,
});
const shots = [
  shot("a", "Hash rings"), shot("b", "SQL"), shot("c", "SQL", { author: "", saved: "2026-12-25T23:30:00" }),
  shot("d", "A joke", { genre: "Not study", topic: "", unsure: true, link: "https://evil.example/x" }),
];

export const roadmap: RoadmapPage = {
  kind: "roadmap", fits: [step("Hash rings", 4), step("SQL", 6)], left_out: [], deadline: "2027-01-31",
  shots, over_limit: [], max_items: 150, item_count: 4, added: 0,
  months: [{ name: "January 2027", weeks: [[null, null, null, null, { day: 1, title: "", genre: "" },
    { day: 2, title: "", genre: "" }, { day: 3, title: "", genre: "" }], [{ day: 4, title: "Hash rings", genre: "Data" }]] }],
};

export const done: DonePage = {
  kind: "done", added: 3, events: 2, reminders: 1, not_added: ["SQL"], shots,
  steps: roadmap.fits.map((step, n) => ({ ...step, items: step.items.map((item) => ({ ...item, ticked: n === 0 })) })),
  first: { title: "Hash rings", start: "2027-01-04T19:00:00", end: "2027-01-04T20:00:00" },
};

export const chat: ChatState = { turns: [], saved: 4, longest_question: 300, problem: "" };
export const found: ChatState = {
  ...chat, turns: [{ question: "SQL wala post", message: "2 screenshots mile.", words_only: false, can_speak: true, shots: [shots[1]!, shots[2]!], facts: [] }],
};
export const saved: SavedDetails = {
  shot: { ...shots[1]!, topic: "" }, goal: "Explain SQL.", links: [{ title: "A guide", url: "https://site.example/guide", why: "Clear." }],
  study: [4, 6].map((n) => ({ start: `2027-01-0${n}T19:00:00`, end: `2027-01-0${n}T20:00:00` })), others: [{ ...shots[2]!, topic: "" }],
};
