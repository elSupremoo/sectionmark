// The page works without this file: the form and every link lead to complete pages.
// With it, the answer arrives step by step and paragraphs open beside it.

const form = document.getElementById("ask");
const field = document.getElementById("q");
const button = form.querySelector("button");
const examples = document.getElementById("examples");
const status = document.getElementById("status");
const answer = document.getElementById("answer");
const book = document.getElementById("book");
let source = null;

function stop() {
  source?.close();
  source = null;
  button.textContent = "Ask";
  status.replaceChildren();
}

function failed(text) {
  stop();
  const note = document.createElement("p");
  note.className = "problem";
  note.textContent = text;
  answer.replaceChildren(note);
}

function ask(question) {
  stop();
  examples.hidden = true;
  answer.replaceChildren();
  field.value = question;
  button.textContent = "Stop";
  document.title = `${question} | sectionmark`;
  const steps = document.createElement("ul");
  status.append(steps);
  steps.innerHTML = "<li>Searching the regulation</li>";
  let first = true;
  source = new EventSource(`/ask?q=${encodeURIComponent(question)}`);
  const add = (event) => {
    if (first) steps.replaceChildren();
    first = false;
    steps.insertAdjacentHTML("beforeend", JSON.parse(event.data).html);
  };
  source.addEventListener("step", add);
  source.addEventListener("rejected", add);
  source.addEventListener("answer", (event) => {
    stop();
    answer.innerHTML = JSON.parse(event.data).html;
    answer.querySelector("h2").focus({ preventScroll: true });
    const cite = answer.querySelector(".cite");
    show(cite ? cite.href : "/", false); // a paragraph of the last answer would mislead
  });
  // The browser would ask the same question again after a lost connection.
  source.onerror = () => failed("The connection to the server was lost. Ask again.");
}

async function show(address, move = true) {
  const url = new URL(address, location.href);
  let response;
  try {
    response = await fetch(url, { headers: { "X-Fragment": "1" } });
  } catch {
    response = null;
  }
  if (!response?.ok) {
    location.href = url;
    return;
  }
  book.innerHTML = await response.text();
  for (const cite of answer.querySelectorAll(".cite")) {
    if (cite.href === url.href) cite.setAttribute("aria-current", "true");
    else cite.removeAttribute("aria-current");
  }
  book.querySelector(".marked")?.scrollIntoView({ block: "nearest" });
  if (move) {
    book.scrollIntoView({ block: "start" });
    book.focus({ preventScroll: true });
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (source) {
    stop();
  } else if (field.value.trim()) {
    ask(field.value.trim());
  }
});

field.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    if (source) stop();
    form.requestSubmit();
  }
});

document.addEventListener("click", (event) => {
  const link = event.target.closest("a");
  if (!link || event.button || event.ctrlKey || event.metaKey || event.shiftKey) return;
  const url = new URL(link.href);
  if (url.origin !== location.origin) return;
  if (url.pathname === "/" && url.searchParams.has("q")) {
    event.preventDefault();
    ask(url.searchParams.get("q"));
  } else if (url.pathname.startsWith("/p/")) {
    event.preventDefault();
    show(link.href);
  }
});
