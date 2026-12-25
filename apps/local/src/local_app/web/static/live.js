// Keeps the progress page up to date. The app sends the page again whenever something changes,
// and only the parts that differ are touched, so nothing flickers or scrolls.
// Text from screenshots and websites is already escaped by the app, and the page's rules stop it from running.

function update(old, fresh) {
  if (old.isEqualNode(fresh)) return;
  if (old.nodeType !== Node.ELEMENT_NODE || old.nodeName !== fresh.nodeName) {
    old.replaceWith(document.importNode(fresh, true));
    return;
  }
  for (const { name } of [...old.attributes]) if (!fresh.hasAttribute(name)) old.removeAttribute(name);
  for (const { name, value } of fresh.attributes) if (old.getAttribute(name) !== value) old.setAttribute(name, value);
  const before = [...old.childNodes], after = [...fresh.childNodes];
  after.forEach((node, n) => (n < before.length ? update(before[n], node) : old.append(document.importNode(node, true))));
  before.slice(after.length).forEach((node) => node.remove());
}

const updates = new EventSource("/events"); // reconnects by itself if the connection drops
updates.addEventListener("page", (event) => {
  update(document.body, new DOMParser().parseFromString(JSON.parse(event.data), "text/html").body);
});
updates.addEventListener("next", () => {
  updates.close();
  history.scrollRestoration = "manual"; // the next step opens at the top
  location.replace("/");
});
