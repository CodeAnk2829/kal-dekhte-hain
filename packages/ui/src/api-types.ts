// Made from apps/local/src/local_app/web/state.py. Don't edit it here.
// To make it again: uv run python -m local_app.web.types

export interface Action {
  run: string;
}

export interface ChatState {
  turns: Array<ChatTurn>;
  saved: number;
  longest_question: number;
  problem: string;
}

export interface ChatTurn {
  question: string;
  message: string;
  words_only: boolean;
  can_speak: boolean;
  shots: Array<ShotDetails>;
  facts: Array<TopicFacts>;
}

export interface Day {
  day: number;
  title: string;
  genre: string;
}

export interface DonePage {
  kind: "done";
  added: number;
  first: FirstSession | null;
  events: number;
  reminders: number;
  not_added: Array<string>;
  steps: Array<PlanStep>;
  shots: Array<ShotDetails>;
}

export interface FirstSession {
  title: string;
  start: string;
  end: string;
}

export interface FolderPage {
  kind: "folder";
  tomorrow: string;
  undoable: number;
}

export interface Forget {
  id: string;
}

export interface Heard {
  question: string;
  language: string;
  problem: string;
}

export interface ImageRow {
  id: string;
  title: string;
  genre: string;
  state: "Waiting" | "Checking" | "Checked" | "Reading" | "Read" | "Skipped";
  shown: boolean;
}

export interface ImageToSend {
  id: string;
  name: string;
  reasons: Array<string>;
  known: boolean;
}

export interface ImagesChosen {
  run: string;
  images: Array<string>;
}

export interface ImagesPage {
  kind: "images";
  flagged: Array<ImageToSend>;
  plain: Array<ImageToSend>;
  ticked: Array<string>;
  most: number;
  skipped: Array<Skipped>;
}

export interface ItemsChosen {
  run: string;
  items: Array<string>;
}

export interface Link {
  title: string;
  url: string;
  why: string;
}

export interface Month {
  name: string;
  weeks: Array<Array<Day | null>>;
}

export interface PlanItem {
  key: string;
  kind: "event" | "reminder";
  start: string;
  end: string | null;
  ticked: boolean;
}

export interface PlanStep {
  title: string;
  genre: string;
  outcome: string;
  hours: number;
  links: Array<Link>;
  first: string | null;
  last: string | null;
  items: Array<PlanItem>;
}

export interface Question {
  question: string;
  heard: string;
}

export interface RoadmapPage {
  kind: "roadmap";
  fits: Array<PlanStep>;
  left_out: Array<PlanStep>;
  months: Array<Month>;
  deadline: string;
  shots: Array<ShotDetails>;
  over_limit: Array<string>;
  max_items: number;
  item_count: number;
  added: number;
}

export interface SavedDetails {
  shot: ShotDetails;
  goal: string;
  links: Array<Link>;
  study: Array<StudySlot>;
  others: Array<ShotDetails>;
}

export interface Screenshot {
  id: string;
  name: string;
  label: string;
  genre: string;
}

export interface SearchRow {
  query: string;
  now: boolean;
}

export interface ShotDetails {
  id: string;
  title: string;
  genre: string;
  summary: string;
  author: string;
  link: string;
  saved: string;
  unsure: boolean;
  topic: string;
}

export interface Skipped {
  name: string;
  why: string;
}

export interface Speak {
  turn: number;
}

export interface Spent {
  run: number;
  total: number;
  cap: number;
  warning: boolean;
  problem: string;
}

export interface State {
  run: string;
  version: number;
  notice: string;
  spent: Spent;
  page: FolderPage | WorkingPage | ImagesPage | TopicsPage | RoadmapPage | DonePage | StoppedPage;
}

export interface StoppedPage {
  kind: "stopped";
  added: number;
}

export interface StudySlot {
  start: string;
  end: string | null;
}

export interface TopicFacts {
  title: string;
  planned: boolean;
  links: Array<Link> | null;
  study: Array<StudySlot> | null;
  finish: string | null;
}

export interface TopicRow {
  id: string;
  title: string;
  genre: string;
  summary: string;
  image_ids: Array<string>;
}

export interface TopicsChosen {
  run: string;
  form: TopicsForm;
}

export interface TopicsForm {
  keep: Array<string>;
  titles: Record<string, string>;
  categories: Record<string, string>;
  when: When;
  move: boolean;
}

export interface TopicsPage {
  kind: "topics";
  topics: Array<TopicRow>;
  screenshots: Array<Screenshot>;
  sorting_open: boolean;
  genres: Array<string>;
  longest_title: number;
  form: TopicsForm;
  skipped: Array<Skipped>;
}

export interface When {
  days: Array<number>;
  start: string;
  deadline: string;
  start_time: string;
  session_minutes: string;
  hours_per_week: string;
}

export interface WorkingPage {
  kind: "working";
  stage: "choosing" | "checking" | "reading" | "planning";
  what: string;
  done: number;
  total: number;
  rows: Array<ImageRow>;
  searches: Array<SearchRow>;
}
