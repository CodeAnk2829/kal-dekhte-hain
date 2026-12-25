// Kal, the small robot who lives on the page and would rather do it tomorrow.
// It sits on things, watches the pointer and steals a study session until it is caught.
// It only ever moves pictures of the page: links, commands and text stay as they are.
import * as THREE from "./vendor/three.js";

const still = matchMedia("(prefers-reduced-motion: reduce)");
const $ = (selector) => document.querySelector(selector);
const stage = $(".stage");
const again = $("#again");
const video = $(".demo video");
const status = $("#status");

// ---------- The page parts ----------
const root = document.createElement("div");
root.className = "robot";
root.innerHTML = `<div class="robot-shade"></div><canvas aria-hidden="true"></canvas>
  <button class="robot-body" type="button" aria-label="Poke Kal, the robot"></button>
  <span class="robot-loot" aria-hidden="true" hidden></span>
  <div class="robot-talk" hidden><p></p></div>`;
const room = document.createElement("div"); // covers the page, so nothing sticks out past its edges
room.className = "robot-room";
room.append(root);
const [shade, canvas, body, loot, talk] = root.children;

// ---------- The 3D model ----------
const BOX = 200; // the drawing's size in CSS pixels, before scaling
const SEAT = 134; // how far down the drawing the seat is
let renderer;
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(20, 1, 0.1, 50);

/** A soft box: round corners and gently curved sides, like a pebble. */
function pebble(width, height, depth, power = 4) {
  const shape = new THREE.SphereGeometry(1, 48, 32);
  const at = shape.attributes.position, out = shape.attributes.normal, size = [width / 2, height / 2, depth / 2];
  for (let n = 0; n < at.count; n++) {
    const p = [at.getX(n), at.getY(n), at.getZ(n)];
    const r = p.reduce((sum, v) => sum + Math.abs(v) ** power, 0) ** (-1 / power);
    const u = p.map((v) => v * r);
    const facing = u.map((v, i) => (Math.sign(v) * Math.abs(v) ** (power - 1)) / size[i]);
    const length = Math.hypot(...facing);
    at.setXYZ(n, ...u.map((v, i) => v * size[i]));
    out.setXYZ(n, ...facing.map((v) => v / length));
  }
  return shape;
}

const paint = (color, more) => new THREE.MeshPhysicalMaterial({ color, roughness: 0.42, clearcoat: 0.5, clearcoatRoughness: 0.35, ...more });
const shell = paint("#ffffff");
const dark = paint("#232e54");
const silver = paint("#e6ebf7", { metalness: 0.55, roughness: 0.3 });
// The screen gives off the page's own blue, so light and shade don't change it
const screen = paint("#000000", { emissive: "#3056d3", roughness: 0.3, clearcoat: 0.15, clearcoatRoughness: 0.1, specularIntensity: 0.15, toneMapped: false });
const glow = new THREE.MeshBasicMaterial({ color: "#ffffff", toneMapped: false });
const lamp = new THREE.MeshBasicMaterial({ color: "#8fb0ff" });

function add(parent, shape, material, x = 0, y = 0, z = 0) {
  const mesh = new THREE.Mesh(shape, material);
  mesh.position.set(x, y, z);
  parent.add(mesh);
  return mesh;
}
function group(parent, x = 0, y = 0, z = 0) {
  const made = new THREE.Group();
  made.position.set(x, y, z);
  parent.add(made);
  return made;
}

const robot = group(scene);
const head = group(robot, 0, 1.5, 0);
add(head, pebble(1.42, 1.22, 1.16, 4), shell);
add(head, pebble(1.27, 1.07, 0.34, 4.4), silver, 0, 0, 0.47);
add(head, pebble(1.11, 0.91, 0.34, 4.4), screen, 0, 0, 0.5);

// Headphones. The band wears the two rings of a wall calendar
const band = add(head, new THREE.TorusGeometry(1, 0.062, 14, 60, Math.PI), dark, 0, 0.02, -0.04);
band.scale.set(0.83, 0.84, 1.35);
for (const x of [-0.27, 0.27]) {
  const ring = add(head, new THREE.TorusGeometry(0.115, 0.03, 12, 28), silver, x, 0.02 + 0.84 * Math.sqrt(1 - (x / 0.83) ** 2), -0.04);
  ring.rotation.set(0, Math.PI / 2, 0);
}
const labels = [];
for (const side of [-1, 1]) {
  const cup = group(head, side * 0.71, -0.02, -0.04);
  cup.rotation.z = -side * Math.PI / 2; // its top faces outwards
  add(cup, new THREE.CylinderGeometry(0.33, 0.36, 0.09, 40), silver);
  add(cup, pebble(0.64, 0.24, 0.64, 2.8), dark, 0, 0.13, 0);
  const light = add(cup, new THREE.TorusGeometry(0.312, 0.02, 10, 48), lamp, 0, 0.09, 0);
  light.rotation.x = Math.PI / 2;
  add(cup, new THREE.CylinderGeometry(0.25, 0.265, 0.05, 40), dark, 0, 0.245, 0);
  labels.push(group(head, side * 0.985, -0.02, -0.04));
  labels.at(-1).rotation.y = side * Math.PI / 2;
}

// The face is only light on a screen: square eyes, and shapes that replace them
const FACE = 0.672, EYE = 0.225;
const faces = { open: [], happy: [], shut: [], dizzy: [] };
const halo = (() => {
  const print = document.createElement("canvas");
  print.width = print.height = 64;
  const pen = print.getContext("2d"), fade = pen.createRadialGradient(32, 32, 8, 32, 32, 32);
  fade.addColorStop(0, "rgb(190 212 255 / .5)");
  fade.addColorStop(1, "rgb(190 212 255 / 0)");
  pen.fillStyle = fade;
  pen.fillRect(0, 0, 64, 64);
  return new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(print), transparent: true, depthWrite: false });
})();
for (const x of [-EYE, EYE]) {
  const eye = group(head, x, 0, FACE);
  add(eye, pebble(0.29, 0.29, 0.03, 4), glow);
  add(eye, new THREE.PlaneGeometry(0.6, 0.6), halo, 0, 0, 0.018);
  faces.open.push(eye);
  faces.happy.push(add(head, new THREE.TorusGeometry(0.115, 0.04, 10, 24, Math.PI), glow, x, -0.05, FACE));
  faces.shut.push(add(head, pebble(0.29, 0.065, 0.03, 4), glow, x, -0.04, FACE));
  const cross = group(head, x, 0, FACE);
  for (const turn of [0.78, -0.78]) add(cross, pebble(0.33, 0.075, 0.03, 4), glow).rotation.z = turn;
  faces.dizzy.push(cross);
}

// Two bracket legs on block feet. Each leg stretches between the hip and its foot
const limbs = [["footL", -1], ["footR", 1]].map(([name, side]) => {
  const foot = group(robot), leg = group(robot);
  add(foot, pebble(0.27, 0.4, 0.5, 5), shell, 0, 0.17, 0.02);
  add(foot, pebble(0.5, 0.13, 0.74, 5), dark, 0, 0.0, 0.05);
  add(foot, pebble(0.52, 0.07, 0.76, 5), silver, 0, -0.06, 0.05);
  for (const x of [-0.175, 0.175]) add(leg, pebble(0.1, 1.16, 0.31, 5), dark, x);
  add(leg, pebble(0.4, 0.2, 0.26, 5), dark, 0, 0.48);
  for (const x of [-0.222, 0.222]) add(foot, pebble(0.02, 0.1, 0.045, 3), silver, x, 0.2, 0.02);
  return { name, hip: new THREE.Vector3(side * 0.31, 1.02, -0.02), foot, leg };
});

async function print() { // कल, on the ear cups and nowhere else
  await document.fonts.load("100px Rozha", "कल").catch(() => {});
  const word = () => {
    const sheet = document.createElement("canvas");
    sheet.width = sheet.height = 256;
    const pen = sheet.getContext("2d");
    pen.font = "150px Rozha, serif";
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    pen.fillStyle = "#ffffff";
    pen.fillText("कल", 128, 140);
    const map = new THREE.CanvasTexture(sheet);
    map.colorSpace = THREE.SRGBColorSpace;
    map.anisotropy = 4;
    return new THREE.MeshBasicMaterial({ map, transparent: true });
  };
  for (const label of labels) add(label, new THREE.PlaneGeometry(0.5, 0.5), word());
}

function light() { // a small softbox studio, so the paint has something to reflect
  const studio = new THREE.Scene();
  const lamp = (color, power, w, h, x, y, z) => {
    const panel = add(studio, new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(color).multiplyScalar(power), side: THREE.DoubleSide }), x, y, z);
    panel.lookAt(0, 0, 0);
  };
  studio.background = new THREE.Color("#c3c9da");
  lamp("#ffffff", 7, 5, 3, -3, 5, 4);
  lamp("#dfe8ff", 3, 2, 5, 6, 1, 2);
  lamp("#7f98ee", 1.3, 9, 9, 0, -5, 0);
  const maker = new THREE.PMREMGenerator(renderer);
  scene.environment = maker.fromScene(studio, 0.03).texture;
  scene.environmentIntensity = 0.85;
  maker.dispose();
  const sun = new THREE.DirectionalLight("#fff6ea", 1.5);
  sun.position.set(-2, 4, 5);
  scene.add(sun);
}

// ---------- Poses. Every value moves on a spring, so changes of mind look soft ----------
const FEET = { footL: [-0.36, 0.21, 0], footR: [0.36, 0.21, 0] };
const POSES = {
  ride: { ...FEET },
  air: { ...FEET, lift: -0.14 },
  cheer: { tilt: 0.1 },
  carry: { lift: -0.05 },
  giggle: { lift: -0.1, nod: 0.12 },
  wave: { footR: [0.66, 0.62, 0.24], tilt: 0.2 },
  shy: { nod: 0.16, tilt: -0.16 },
  sleep: { lift: -0.24, nod: 0.34, tilt: 0.22 },
  curious: { lift: -0.04, nod: 0.1, tilt: 0.24 },
  hang: { footL: [-0.3, 0.1, 0.05], footR: [0.3, 0.1, 0.05], lift: 0.16 },
};
const springs = {};
const spring = (name, value, stiff = 170, damp = 17) => (springs[name] = { at: value, to: value, speed: 0, stiff, damp });
for (const { name } of limbs) FEET[name].forEach((v, i) => spring(name + i, v));
spring("lift", 0); spring("nod", 0, 90, 14); spring("tilt", 0, 90, 14); spring("look", 0, 90, 14);
spring("turn", -0.55, 120, 16); spring("swing", 0, 90, 7); spring("squash", 0, 320, 13);
spring("lean", 0, 110, 13); spring("near", 1, 70, 12); // near: how close it stands to the visitor

let pose = "ride", base = "ride", face = "open", faceUntil = 0, blinkAt = 2, asleep = false;
const perch = { spot: null, x: 0, y: -400 };
const pointer = { x: innerWidth / 2, y: innerHeight / 2, moved: performance.now() };
let hop = null, slide = null, hiding = false, drag = null, spin = 0, scale = 1, held = null, shown = false;

function setFace(name, seconds = 0) {
  face = name;
  faceUntil = seconds ? performance.now() + seconds * 1000 : 0;
}
function setPose(name, on = base) {
  pose = name;
  base = on;
  const target = { lift: 0, nod: 0, tilt: 0.07, ...POSES[on], ...POSES[name] };
  for (const { name: limb } of limbs) target[limb].forEach((v, i) => (springs[limb + i].to = v));
  for (const key of ["lift", "nod", "tilt"]) springs[key].to = target[key];
  wake();
}

// ---------- Drawing ----------
const v = new THREE.Vector3(), top = new THREE.Vector3(), UP = new THREE.Vector3(0, 1, 0);
let last = 0, frame = 0;

function visible() {
  const y = perch.y - scrollY;
  return shown && !document.hidden && y > -60 && y < innerHeight + 190;
}
function wake() {
  if (!frame && shown) { last = performance.now(); frame = requestAnimationFrame(tick); }
}
function tick(now) {
  frame = 0;
  const dt = Math.min(0.033, (now - last) / 1000);
  last = now;
  const t = now / 1000;
  if (hop) {
    hop.t = Math.min(1, hop.t + dt / hop.time);
    const e = hop.t;
    perch.x = hop.fromX + (hop.x - hop.fromX) * e;
    perch.y = hop.fromY + (hop.y - hop.fromY) * e - hop.high * 4 * e * (1 - e);
    spin = hop.flip ? hop.flip * Math.PI * 2 * (e * e * (3 - 2 * e)) : 0;
    if (e === 1) {
      const { done } = hop;
      hop = null;
      spin = 0;
      springs.squash.speed = -5.5;
      done();
    }
  }
  if (slide) {
    slide.t = Math.min(1, slide.t + dt / slide.time);
    const e = slide.steps ? slide.t : 1 - (1 - slide.t) ** 3;
    perch.x = slide.fromX + (slide.x - slide.fromX) * e;
    if (slide.t === 1) { const { done } = slide; slide = null; done(); }
  }
  if (!still.matches || drag) for (const s of Object.values(springs)) {
    s.speed += ((s.to - s.at) * s.stiff - s.speed * s.damp) * dt;
    s.at += s.speed * dt;
  } else for (const s of Object.values(springs)) s.at = s.to;
  draw(t, now);
  if (!still.matches && (visible() || hop || drag)) frame = requestAnimationFrame(tick);
}

function draw(t, now) {
  const move = still.matches ? 0 : 1;
  if (faceUntil && now > faceUntil) setFace(asleep ? "shut" : "open");

  // Eyes and head follow the pointer, or the video while it plays
  const watching = !video.paused && perch.spot?.id === "video";
  const size = scale * springs.near.at;
  root.style.setProperty("--scale", size);
  const headX = perch.x - scrollX, headY = perch.y - scrollY - 78 * size;
  const dx = pointer.x - headX, dy = pointer.y - headY;
  const awake = !asleep && pose !== "shy" && !hop;
  springs.look.to = watching ? -0.3 : pose === "shy" ? 0.75 : awake ? THREE.MathUtils.clamp(dx / 520, -0.28, 0.6) : 0;
  if (pose !== "sleep" && pose !== "shy") springs.nod.to = watching ? 0.35 : awake ? THREE.MathUtils.clamp(dy / 620, -0.32, 0.36) : 0;

  const breath = Math.sin(t * (asleep ? 1.6 : 2.4)) * 0.012 * move;
  const s = springs.squash.at;
  const pace = slide?.steps ? slide.t * slide.steps * Math.PI : 0; // tiptoeing
  const bounce = move && pose === "cheer" ? Math.abs(Math.sin(t * 9)) * 0.14 : Math.abs(Math.sin(pace)) * 0.05;
  const lift = springs.lift.at + bounce;
  robot.position.y = -0.115; // its soles rest on the seat
  robot.scale.set(1 - s * 0.35, 1 + s, 1 - s * 0.35);
  robot.rotation.set(0, springs.turn.at + springs.look.at * 0.2, springs.lean.at + (hop && !spin ? (hop.x - hop.fromX) * -0.0004 : 0));
  root.style.setProperty("--swing", `${springs.swing.at}rad`);
  head.position.y = 1.5 + lift + breath;
  head.rotation.set(springs.nod.at, springs.look.at - springs.turn.at * 0.35, springs.tilt.at + (move && pose === "giggle" ? Math.sin(t * 26) * 0.07 : 0));

  root.style.setProperty("--spin", `${spin}rad`);
  const tuck = spin ? Math.sin(hop.t * Math.PI) * 0.34 : 0;

  if (now / 1000 > blinkAt) blinkAt = t + 2 + Math.random() * 3.5;
  const lid = blinkAt - t < 0.13 && move ? 0.1 : 1;
  // Not looking, except for a quick peek with one eye
  const seen = pose === "shy" && !hop ? "shut" : face;
  const peek = seen === "shut" && pose === "shy" && move && t % 4 > 3;
  for (const [name, parts] of Object.entries(faces)) parts.forEach((part, i) => (part.visible = peek ? name === (i ? "shut" : "open") : name === seen));
  const wide = drag || (hop && !held) || hiding || pose === "curious" ? 1.18 : 1;
  faces.open.forEach((eye, i) => {
    eye.scale.set(wide, wide * lid, 1);
    eye.position.set((i ? EYE : -EYE) + springs.look.at * 0.05, 0.01 - springs.nod.at * 0.14, FACE);
  });

  for (const { name, hip, foot, leg } of limbs) {
    const side = name.endsWith("L") ? 1 : -1;
    v.set(springs[name + 0].at, springs[name + 1].at + tuck + bounce * 0.5, springs[name + 2].at);
    if (move && drag) { v.x += Math.sin(t * 15 + side) * 0.05; v.z += Math.sin(t * 15) * side * 0.2; }
    if (move && pose === "wave" && side < 0) v.x += Math.sin(t * 10) * 0.12;
    if (pace) { v.y += Math.max(0, Math.sin(pace) * side) * 0.26; v.z += Math.cos(pace) * side * 0.16; }
    foot.position.copy(v);
    foot.rotation.set(tuck * 0.5, side * -0.14, move && pose === "wave" && side < 0 ? 0.35 : 0);
    v.y += 0.16; // the ankle
    top.copy(hip).setY(hip.y + lift);
    leg.position.copy(v).lerp(top, 0.5);
    leg.scale.y = v.distanceTo(top);
    leg.quaternion.setFromUnitVectors(UP, top.sub(v).normalize());
  }
  root.style.transform = `translate(${perch.x}px, ${perch.y}px)`;
  shade.style.opacity = hop || drag || hiding || springs.near.to > 1 ? 0 : 1;
  renderer.render(scene, camera);
}

// ---------- Talking ----------
let hush = 0;
function say(text, seconds = 3.2, aloud = false) {
  clearTimeout(hush);
  talk.firstChild.innerHTML = text; // only the fixed lines in this file
  talk.hidden = false;
  talk.classList.toggle("right", (hop ? hop.x : perch.x) < document.documentElement.clientWidth * 0.45);
  if (aloud) status.textContent = talk.textContent;
  hush = setTimeout(() => (talk.hidden = true), seconds * 1000);
}
const KAL = `<span lang="hi">कल</span>`;

// ---------- Places to sit. Each line is said once, on the first visit ----------
const SPOTS = [
  { id: "calendar", of: ".calendar", try: [0.72, 0.85, 0.55] },
  { id: "video", of: ".demo video", try: [0.88, 0.75, 0.6, 0.45, 0.12], line: "Best seat in the house." },
  { id: "verse", of: ".how", try: [0.84, 0.7, 0.9, 0.5], ledge: "section", pose: "sleep" },
  { id: "images", of: ".line .shown:nth-child(2) img", try: [0.8, 0.5, 0.2], line: "I’d have kept them all. For later." },
  { id: "topics", of: ".line .shown:nth-child(3) img", try: [0.25, 0.5, 0.8], line: "Six topics? I feel sleepy." },
  { id: "roadmap", of: ".line .shown:nth-child(4) img", try: [0.8, 0.5, 0.2], line: "That’s a lot of tomorrows." },
  { id: "data", of: ".two > div + div", try: [0.84, 0.7, 0.92, 0.55], pose: "shy", line: "I’m not looking. Promise." },
  { id: "setup", of: ".steps li:nth-child(1) pre", try: [0.72, 0.82, 0.6, 0.9], line: "You could always do this tomorrow…" },
  { id: "start", of: ".steps li:nth-child(4) pre", try: [0.72, 0.6, 0.45, 0.85], line: "One line, and I’m out of a job." },
  { id: "end", of: ".close", try: [0.82, 0.9, 0.7], ledge: "floor", pose: "wave", line: `See you ${KAL}. I mean, today.` },
].map((spot) => ({ ...spot, el: $(spot.of) })).filter((spot) => spot.el);
const visited = new Set();

/** Every line of text on the page, so the robot never sits on top of words. */
function words() {
  const boxes = [], range = document.createRange();
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) {
    const node = walk.currentNode;
    if (!node.data.trim() || node.parentElement.closest(".robot, .hidden, script, noscript, .skip")) continue;
    range.selectNodeContents(node);
    boxes.push(...range.getClientRects());
  }
  return boxes;
}
function seat(spot, texts) {
  const box = spot.el.getBoundingClientRect();
  const y = spot.ledge === "floor" && !spot.of.endsWith("img") ? box.bottom - 10 * scale : box.top;
  for (const part of spot.try) {
    const x = Math.min(Math.max(box.left + box.width * part, 66 * scale), document.documentElement.clientWidth - 66 * scale);
    const [l, r, t, b] = [x - 58 * scale, x + 58 * scale, y - 118 * scale, y + 6 * scale];
    if (!texts.some((w) => w.right > l && w.left < r && w.bottom > t && w.top < b)) return { x: x + scrollX, y: y + scrollY };
  }
  // No room above a picture: stand on its lower edge instead
  if (spot.of.endsWith("img")) return { x: box.right - 68 * scale + scrollX, y: box.bottom - 10 * scale + scrollY, stand: true };
  return null;
}
const inView = (y) => y - scrollY > 70 * scale && y - scrollY < innerHeight - 4;

// ---------- Doing things. A new action always replaces the one before ----------
let turn = 0;
const GONE = Symbol("replaced");
function act(script) {
  const mine = ++turn;
  settleDown();
  const step = async (promise) => { await promise; if (mine !== turn) throw GONE; };
  return script(step).catch((error) => { if (error !== GONE) throw error; });
}
/** Ends an entrance half way: no more hiding, leaning or standing close. */
function settleDown() {
  hiding = false;
  slide?.done();
  slide = null;
  springs.lean.to = 0;
  springs.near.to = 1;
}
const wait = (seconds) => new Promise((done) => setTimeout(done, seconds * 1000));

function jump(x, y, { flip = 0, high } = {}) {
  hop?.done();
  if (still.matches) { Object.assign(perch, { x, y }); wake(); return Promise.resolve(); }
  // Coming from far off the screen: start just outside it instead
  const top = scrollY - 40, bottom = scrollY + innerHeight + 160;
  if (perch.y < top) { perch.y = top; perch.x = x; }
  if (perch.y > bottom) { perch.y = bottom; perch.x = x; }
  const far = Math.hypot(x - perch.x, y - perch.y);
  springs.turn.to = Math.abs(x - perch.x) > 40 ? Math.sign(x - perch.x) * 0.75 : -0.55;
  springs.squash.speed = 3;
  setPose(held ? "carry" : "air", "air");
  return new Promise((done) => {
    hop = { fromX: perch.x, fromY: perch.y, x, y, t: 0, time: Math.min(0.95, 0.42 + far / 1500), high: high ?? Math.min(130, 45 + far / 7), flip, done };
    wake();
  });
}
function rest() {
  const spot = perch.spot;
  springs.turn.to = -0.55;
  asleep = spot?.pose === "sleep";
  setFace(asleep ? "shut" : "open");
  setPose(held ? "carry" : spot?.pose ?? "ride", "ride");
}
function dip(el) {
  if (!still.matches) el.animate([{ translate: "0 0" }, { translate: "0 5px", offset: 0.3 }, { translate: "0 0" }], { duration: 420, easing: "ease-out" });
}

async function goTo(spot, at, step, how) {
  perch.spot = spot;
  asleep = false;
  await step(jump(at.x, at.y, how));
  if (!spot.ledge) dip(spot.el);
  rest();
}

function glide(x, time, steps = 0) {
  return new Promise((done) => {
    slide = { fromX: perch.x, x, t: 0, time, steps, done };
    wake();
  });
}

/** The first time anyone sees it: it has been hiding past the edge of the page all along. */
async function sneakIn(spot, at, step) {
  const wide = document.documentElement.clientWidth, side = at.x > wide / 2 ? 1 : -1;
  const edge = (px) => (side > 0 ? wide : 0) + side * px * scale; // px past the edge
  perch.spot = spot;
  hiding = true;
  setPose("ride", "ride");
  setFace("open");
  Object.assign(perch, { x: edge(95), y: at.y });
  Object.assign(springs.turn, { at: side * -0.55, to: side * -0.55 });
  springs.lean.to = side * 0.42;
  await step(glide(edge(30), 0.7)); // one eye round the corner
  await step(wait(0.7));
  await step(glide(edge(95), 0.22)); // did they see me?
  await step(wait(0.6));
  await step(glide(edge(4), 0.8)); // a longer look
  springs.tilt.to = side * 0.3;
  await step(wait(0.6));
  say("Psst… is someone here?", 1.6);
  await step(wait(1.4));
  hiding = false;
  springs.lean.to = 0;

  // On to the near corner, then tiptoe along the edge
  const box = spot.el.getBoundingClientRect();
  const corner = spot.ledge ? at.x : side > 0 ? box.right - 40 * scale : box.left + 40 * scale;
  await step(jump(corner, at.y, { high: 34 }));
  setPose("ride", "ride");
  if (Math.abs(corner - at.x) > 12) {
    springs.turn.to = Math.sign(at.x - corner) * 0.8;
    const far = Math.abs(corner - at.x);
    await step(glide(at.x, 0.35 + far / 130, Math.max(2, Math.round(far / (22 * scale)))));
  }
  rest();
}

/** Comes right up to the visitor for a good look, then goes back up. */
async function comeClose(spot, at, step) {
  const box = spot.el.getBoundingClientRect();
  const y = Math.min(box.top + box.height * 0.74, innerHeight - 30);
  if (y < box.top + 120 * scale) return;
  await step(wait(0.35));
  const there = jump(box.left + box.width * 0.62 + scrollX, y + scrollY, { high: 70 });
  springs.near.to = 2.1;
  await step(there);
  springs.turn.to = -0.3;
  setPose("curious", "ride");
  say("Ooh. A visitor!", 2.6);
  await step(wait(1));
  springs.tilt.to = -0.26; // the other side, too
  await step(wait(0.9));
  for (let knock = 0; knock < 2; knock++) { // tap, tap on the glass
    springs.squash.speed = -4;
    await step(wait(0.24));
  }
  await step(wait(0.5));
  setFace("happy");
  await step(wait(0.6));
  springs.near.to = 1;
  await goTo(spot, at, step);
}

/** Moves to a place on screen when the one it was on has scrolled away. */
function follow() {
  if (drag || !shown || (perch.spot && inView(hop ? hop.y : perch.y))) return;
  const texts = words(), middle = innerHeight * 0.45;
  const found = SPOTS.map((spot) => ({ spot, at: seat(spot, texts) }))
    .filter(({ at }) => at && inView(at.y))
    .map(({ spot, at }) => ({ at, spot: at.stand ? { ...spot, ledge: "floor" } : spot }))
    .sort((a, b) => Math.abs(a.at.y - scrollY - middle) - Math.abs(b.at.y - scrollY - middle))[0];
  if (!found) return;
  drop();
  talk.hidden = true;
  act(async (step) => {
    const first = !visited.has(found.spot.id);
    if (visited.size || still.matches) await goTo(found.spot, found.at, step);
    else {
      visited.add("entrance");
      await sneakIn(found.spot, found.at, step);
      if (found.spot.id === "calendar") await comeClose(found.spot, found.at, step);
    }
    visited.add(found.spot.id);
    if (!first) return;
    if (found.spot.id === "calendar") {
      if (stage.classList.contains("off")) return;
      setPose("wave");
      say("I’m Kal. Nice plan you’ve got there.", 3);
      await step(wait(2.9));
      if (!still.matches) await steal(step);
    } else if (found.spot.line) {
      await step(wait(0.35));
      say(found.spot.line);
    }
  });
}

// The signature trick: take the first study session, get caught, put it back
function sessionSpot(session) {
  const cell = session.parentElement.getBoundingClientRect();
  return { x: cell.left + cell.width / 2 + scrollX, y: cell.bottom - 8 + scrollY };
}
async function steal(step) {
  const session = stage.querySelector(".session");
  if (!session || stage.classList.contains("off")) return;
  const home = { x: perch.x, y: perch.y }, spot = perch.spot;
  const there = sessionSpot(session);
  if (!inView(there.y)) return;
  await step(jump(there.x, there.y));
  setPose("giggle", "ride");
  await step(wait(0.45));
  held = session;
  session.classList.add("stolen");
  loot.textContent = session.textContent;
  loot.className = `robot-loot ${session.classList[1]}`;
  loot.hidden = false;
  await goTo(spot, home, step);
  setFace("happy");
  say(`<span lang="hi">कल देखते हैं!</span> Catch me to get it back.`, 5);
  await step(wait(11));
  await giveBack(step, "You didn’t see that.");
}
async function giveBack(step, line, aloud) {
  const session = held, home = { x: perch.x, y: perch.y }, spot = perch.spot;
  const there = sessionSpot(session);
  talk.hidden = true;
  if (inView(there.y)) {
    await step(jump(there.x, there.y));
    drop();
    await step(wait(0.25));
    await goTo(spot, home, step);
  } else drop();
  rest();
  say(line, 3.2, aloud);
}
function drop() {
  held?.classList.remove("stolen");
  held = null;
  loot.hidden = true;
}

// ---------- Being poked ----------
let pokes = 0;
function weekday(session) {
  const names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  return names[session.parentElement.cellIndex];
}
function poke() {
  pointer.moved = performance.now();
  if (hiding || springs.near.to > 1) { // caught in the middle of its entrance
    const early = hiding;
    return act(async (step) => {
      const at = seat(perch.spot, words());
      if (!at) return;
      say(early ? "Eek! You saw me." : "Boop! Hello to you too.", 2.6, true);
      await goTo(perch.spot, at, step);
      visited.add(perch.spot.id);
      setPose("wave");
      await step(wait(2));
      rest();
    });
  }
  if (held) return act((step) => giveBack(step, `Fine, fine. ${weekday(held)} it is.`, true));
  if (asleep) {
    return act(async (step) => {
      asleep = false;
      setPose("cheer");
      setFace("open");
      springs.squash.speed = 4;
      wake();
      say("Now? As in, <em>now</em> now?", 3, true);
      await step(wait(6));
      rest();
    });
  }
  const tricks = [giggle, flip, dizzy];
  if (perch.spot?.id === "calendar" && !still.matches && !stage.classList.contains("off")) tricks.splice(1, 0, steal, press);
  const trick = tricks[pokes++ % tricks.length];
  return act((step) => trick(step));
}
async function giggle(step) {
  setPose("giggle");
  setFace("happy");
  wake();
  say("Hey! That tickles.", 2.4, true);
  await step(wait(1.8));
  rest();
}
async function flip(step) {
  const spot = perch.spot, home = hop ? { x: hop.x, y: hop.y } : { x: perch.x, y: perch.y };
  say("Watch this instead of studying.", 2.8, true);
  await goTo(spot, home, step, { flip: Math.random() < 0.5 ? 1 : -1, high: 95 });
  setPose("cheer");
  setFace("happy");
  wake();
  await step(wait(1.5));
  rest();
}
async function dizzy(step) {
  setFace("dizzy");
  setPose("giggle");
  springs.swing.speed = 5;
  wake();
  say("Everything is spinning. Let’s study tomorrow.", 3, true);
  await step(wait(2.6));
  rest();
}
async function press(step) { // it pushes “Put it off again” by itself
  const box = again.getBoundingClientRect(), spot = perch.spot, home = { x: perch.x, y: perch.y };
  if (again.disabled || !inView(box.top + scrollY)) return giggle(step);
  await step(jump(box.left + box.width / 2 + scrollX, box.top + scrollY, { high: 60 }));
  dip(again);
  ownClick = true;
  again.click();
  setFace("happy");
  setPose("giggle", "ride");
  say("Oops. My foot slipped.", 3, true);
  await step(wait(2.4));
  await goTo(spot, home, step);
}

// ---------- Listening to the page ----------
let ownClick = false;
again.addEventListener("click", () => {
  if (ownClick) { ownClick = false; return; }
  if (hiding) return;
  if (!shown || perch.spot?.id !== "calendar") return drop();
  const off = again.textContent.startsWith("Put"); // main.js changes the label only when the posts land
  drop();
  act(async (step) => {
    rest();
    setPose(off ? "cheer" : "ride");
    setFace(off ? "happy" : "open");
    wake();
    say(off ? "That’s the spirit!" : "Aw. Back to work, then.", 2.6);
    await step(wait(2.4));
    rest();
  });
});
document.addEventListener("click", (event) => {
  if (!shown || !event.target.closest("pre button") || !visible()) return;
  act(async (step) => {
    asleep = false;
    setPose("cheer");
    springs.squash.speed = 4;
    wake();
    say("Oh no. You’re doing it <em>today</em>.", 3);
    await step(wait(2.6));
    rest();
  });
});
video.addEventListener("play", () => { talk.hidden = true; wake(); });

addEventListener("pointermove", (event) => {
  Object.assign(pointer, { x: event.clientX, y: event.clientY, moved: performance.now() });
}, { passive: true });

let settle = 0, before = scrollY;
addEventListener("scroll", () => {
  if (!shown) return;
  if (!drag) springs.swing.speed += THREE.MathUtils.clamp((scrollY - before) / 90, -0.6, 0.6);
  before = scrollY;
  clearTimeout(settle);
  settle = setTimeout(follow, 160);
  if (visible()) wake();
}, { passive: true });
document.addEventListener("visibilitychange", () => visible() && wake());

function measure() {
  scale = innerWidth < 680 ? 0.72 : 1;
  if (!shown) root.style.setProperty("--scale", scale);
  if (!shown || !perch.spot || hop || drag || slide || hiding || springs.near.to > 1) return;
  const at = seat(perch.spot, words());
  if (at && !held) { Object.assign(perch, at); wake(); if (still.matches) draw(0, performance.now()); }
}
new ResizeObserver(measure).observe(document.body);
addEventListener("resize", measure);

// Left alone for a while, it nods off
setInterval(() => {
  if (!shown || still.matches || asleep || hiding || held || hop || drag || !visible() || !video.paused) return;
  if (performance.now() - pointer.moved < 40000) return;
  act(async () => { asleep = true; setFace("shut"); setPose("sleep"); say("Zzz… five more minutes…", 4); });
}, 5000);

// Picking it up, with a mouse or pen. On touch screens a finger is for scrolling
let press0 = null;
body.addEventListener("pointerdown", (event) => {
  if (event.pointerType === "touch" || event.button || still.matches) return;
  press0 = { x: event.clientX, y: event.clientY };
  body.setPointerCapture(event.pointerId);
});
body.addEventListener("pointermove", (event) => {
  if (!press0) return;
  if (!drag && Math.hypot(event.clientX - press0.x, event.clientY - press0.y) > 6) {
    drop();
    ++turn;
    settleDown();
    hop?.done();
    hop = null;
    spin = 0;
    asleep = false;
    drag = { x: event.clientX, way: 0, shakes: 0 };
    root.classList.add("held");
    springs.turn.to = -0.2;
    setFace("open");
    setPose("hang", "hang");
    say("Put me down! …Or don’t. I’m not busy.", 3);
    wake();
  }
  if (!drag) return;
  const step = event.clientX - drag.x;
  if (Math.abs(step) > 5) {
    if (Math.sign(step) === -drag.way) drag.shakes++;
    drag.way = Math.sign(step);
    if (drag.shakes === 7) { setFace("dizzy"); say("Stop… shaking… me…", 2.5); }
  }
  drag.x = event.clientX;
  springs.swing.speed += THREE.MathUtils.clamp(step / 14, -1.4, 1.4);
  perch.x = event.clientX + scrollX;
  perch.y = event.clientY + scrollY + 104 * scale;
});
let justDragged = false;
function letGo() {
  press0 = null;
  if (!drag) return;
  const shaken = drag.shakes >= 7;
  drag = null;
  justDragged = true;
  setTimeout(() => (justDragged = false));
  root.classList.remove("held");
  act(async (step) => {
    const at = perch.spot && seat(perch.spot, words());
    if (!at || !inView(at.y)) { perch.spot = null; setTimeout(follow); return; }
    await goTo(perch.spot, at, step, { flip: shaken ? 0 : 1 });
    if (shaken) await dizzy(step);
  });
}
body.addEventListener("pointerup", letGo);
body.addEventListener("pointercancel", letGo);
body.addEventListener("click", () => justDragged || poke());

// ---------- Arriving ----------
function build() {
  renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, powerPreference: "low-power" });
  renderer.setPixelRatio(Math.min(2, devicePixelRatio) * 1.6);
  renderer.setSize(BOX, BOX, false);
  renderer.toneMapping = THREE.NeutralToneMapping;
  camera.position.set(0, 1.6, 11.3);
  camera.lookAt(0, 0.68, 0);
  light();
  print().then(wake);
}
function show() {
  try { build(); } catch { room.remove(); return; } // no WebGL: the page is fine without it
  document.body.append(room);
  shown = true;
  perch.spot = null;
  perch.y = -400;
  measure();
  follow();
}
if (!stage.classList.contains("off")) show();
else { // wait until the saved posts have landed in the calendar
  const landing = new MutationObserver(() => {
    if (stage.classList.contains("off")) return;
    landing.disconnect();
    setTimeout(show, 400);
  });
  landing.observe(stage, { attributes: true, attributeFilter: ["class"] });
}
