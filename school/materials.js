const slug = location.pathname.split("/")[2];
const schoolLink = "/s/" + encodeURIComponent(slug);
const endpoint = "/public" + schoolLink + "/materials";
const elements = Object.fromEntries(["school", "filters", "class", "subject", "status", "resources", "more"]
  .map(name => [name, document.getElementById("study-" + name)]));
document.getElementById("school-login").href = schoolLink;
let index = [];
let cursor = null;
let generation = 0;
const reportDialog = document.getElementById("report-dialog");
const reportForm = document.getElementById("report-form");
const reportError = document.getElementById("report-error");
const restore = document.getElementById("study-clear-hidden");
const hiddenKey = "campusdesk.hidden-publishers." + slug;
let hidden = new Set();
let reportId;
try { hidden = new Set(JSON.parse(localStorage.getItem(hiddenKey) || "[]")); } catch {}
restore.hidden = !hidden.size;

function keepHidden() {
  restore.hidden = !hidden.size;
  try { localStorage.setItem(hiddenKey, JSON.stringify([...hidden])); } catch {}
}

function fill(select, values, label) {
  const selected = select.value;
  select.replaceChildren(new Option(label, ""), ...[...new Set(values)].map(value => new Option(value, value)));
  if ([...select.options].some(option => option.value === selected)) select.value = selected;
}

function text(tag, value, className) {
  const element = document.createElement(tag);
  element.textContent = value;
  if (className) element.className = className;
  return element;
}

function resource(item) {
  const card = text("article", "", "study-resource");
  card.append(text("p", "Class " + item.class + " / " + item.subject, "study-category"), text("h2", item.title));
  if (item.body) {
    const notes = text("details", "", "study-notes");
    notes.append(text("summary", "Read notes"), text("p", item.body));
    card.append(notes);
  }
  const actions = text("div", "", "row-actions");
  if (item.file_name) {
    const pdf = text("a", "Download PDF", "btn outline");
    pdf.href = endpoint + "/" + item.id + "/pdf";
    actions.append(pdf);
  }
  if (item.link) {
    const link = text("a", "Open resource", "btn outline");
    link.href = item.link;
    link.rel = "noopener noreferrer";
    link.target = "_blank";
    actions.append(link);
  }
  const report = text("button", "Report", "btn outline");
  report.type = "button";
  report.addEventListener("click", () => {
    reportId = item.id;
    reportForm.reset();
    reportError.textContent = "";
    reportDialog.showModal();
  });
  const hide = text("button", "Block publisher", "btn outline");
  hide.type = "button";
  hide.addEventListener("click", () => { hidden.add(item.publisher); keepHidden(); load(); });
  actions.append(report, hide);
  card.append(actions);
  return card;
}

function subjects() {
  fill(elements.subject, index.filter(item => !elements.class.value || item.class === elements.class.value)
    .map(item => item.subject), "All subjects");
}

async function load(append = false) {
  const request = ++generation;
  const filters = new URLSearchParams();
  if (elements.class.value) filters.set("class", elements.class.value);
  if (elements.subject.value) filters.set("subject", elements.subject.value);
  if (append && cursor) filters.set("before", cursor);
  if (!append) elements.resources.replaceChildren();
  elements.status.textContent = "Loading study material...";
  elements.more.hidden = true;
  elements.resources.setAttribute("aria-busy", "true");
  try {
    const response = await fetch(endpoint + "?" + filters);
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Study Material is unavailable.");
    if (request !== generation) return;
    elements.school.textContent = result.school;
    document.title = "Study Material | " + result.school;
    index = result.subjects;
    fill(elements.class, index.map(item => item.class), "All classes");
    subjects();
    elements.filters.hidden = !index.length;
    elements.resources.append(...result.materials.filter(item => !hidden.has(item.publisher)).map(resource));
    elements.status.textContent = elements.resources.childElementCount ? "" : "No published material matches this selection.";
    cursor = result.next;
    elements.more.hidden = !cursor;
  } catch (error) {
    if (request !== generation) return;
    elements.status.textContent = error instanceof TypeError ? "Could not connect. Check your internet and reload." : error.message;
    elements.more.hidden = !(append && cursor);
  } finally {
    if (request === generation) elements.resources.setAttribute("aria-busy", "false");
  }
}

elements.class.addEventListener("change", () => { subjects(); load(); });
elements.subject.addEventListener("change", () => load());
elements.more.addEventListener("click", () => load(true));
restore.addEventListener("click", () => { hidden.clear(); keepHidden(); load(); });
document.getElementById("report-cancel").addEventListener("click", () => reportDialog.close());
reportForm.addEventListener("submit", async event => {
  event.preventDefault();
  const submit = event.submitter;
  submit.disabled = true;
  reportError.textContent = "";
  try {
    const response = await fetch(endpoint + "/" + reportId + "/report", {
      method: "POST", headers: { "Content-Type": "application/json", "X-School-Request": "1" },
      body: JSON.stringify(Object.fromEntries(new FormData(reportForm))),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Could not send the report.");
    reportDialog.close();
    elements.status.textContent = "Report sent to the school.";
  } catch (error) {
    reportError.textContent = error.message;
  } finally {
    submit.disabled = false;
  }
});
load();
