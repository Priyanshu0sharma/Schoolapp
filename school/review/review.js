const workspace = document.querySelector("#workspace");
const tabs = [...document.querySelectorAll("[data-role]")];
const toast = document.querySelector(".toast");
const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const features = { attendance: "Attendance", marks: "Academics", notices: "Notice board", calendar: "Calendar" };
const roles = { owner: "dashboard", school: "school", parent: "users" };
const statuses = ["Present", "Absent", "Late", "Excused"];
const storageKey = "campusdesk-review-v2";
const today = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Kolkata" }).format(new Date());
const yesterday = new Date(Date.parse(today + "T12:00:00Z") - 86400000).toISOString().slice(0, 10);
const formatDay = day => new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "Asia/Kolkata" })
  .format(new Date(day + "T12:00:00Z"));
const seed = {
  schools: [
    { name: "Cedar Grove School", city: "Pune, Maharashtra", plan: "Growth", status: "Active", fee: 4999, students: 284 },
    { name: "Bluebell Academy", city: "Jaipur, Rajasthan", plan: "Starter", status: "Trial", fee: 2499, students: 168 },
    { name: "Riverstone Public School", city: "Kochi, Kerala", plan: "Growth", status: "Active", fee: 4999, students: 312 },
  ].map(school => ({ ...school, modules: Object.fromEntries(Object.keys(features).map(id => [id, true])) })),
  attendance: { [yesterday]: ["Present", "Present", "Late", "Present"] },
  notices: ["Parent-teacher meetings are scheduled for Friday.", "Bring your library book on Monday."],
  marks: [{ subject: "Mathematics", score: 42 }, { subject: "Science", score: 46 }, { subject: "English", score: 44 }],
};
const names = ["Aarav Sharma", "Diya Patel", "Ishaan Mehta", "Myra Kapoor"];
const safe = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const badge = text => `<span class="status ${["Present", "Active"].includes(text) ? "green" : ["Absent", "Suspended"].includes(text) ? "red" : ""}">${safe(text)}</span>`;
const stat = (label, value, glyph) => `<article>${icon(glyph)}<span>${label}</span><strong>${safe(value)}</strong></article>`;
const panel = (title, body) => `<section class="panel"><div class="panel-head"><h3>${safe(title)}</h3></div><div class="panel-body">${body}</div></section>`;
const list = rows => `<ul class="list">${rows.join("")}</ul>`;
const row = (label, aside, detail = "") => `<li class="row"><div><strong>${safe(label)}</strong>${detail ? `<small>${safe(detail)}</small>` : ""}</div>${aside}</li>`;
const options = (values, current) => values.map(value => `<option ${value === current ? "selected" : ""}>${safe(value)}</option>`).join("");
const header = (title, subtitle) => `<div class="heading"><div><h2>${safe(title)}</h2><p>${safe(subtitle)}</p></div></div>`;
const off = title => panel(title, '<p class="muted">This module is disabled for Cedar Grove School.</p>');
let active = "owner";
let selected = 0;
let attendanceDay = today;
let timer;
let state = load();

function load() {
  try {
    return JSON.parse(sessionStorage.getItem(storageKey)) || structuredClone(seed);
  } catch {
    return structuredClone(seed);
  }
}

function persist(message) {
  try { sessionStorage.setItem(storageKey, JSON.stringify(state)); } catch {}
  clearTimeout(timer);
  toast.textContent = message;
  toast.hidden = false;
  timer = setTimeout(() => { toast.hidden = true; }, 3400);
}

function ownerView() {
  const activeSchools = state.schools.filter(school => school.status === "Active");
  const school = state.schools[selected];
  return header("Platform console", "School network and subscription activity") + `
    <div class="stats">${stat("Schools", state.schools.length, "school")}${stat("Active subscriptions", activeSchools.length, "check")}
    ${stat("Monthly plan value", money.format(activeSchools.reduce((sum, item) => sum + item.fee, 0)), "dashboard")}</div>
    <div class="grid">${panel("School directory", list(state.schools.map((item, index) =>
      row(item.name, `<button type="button" class="button ${index === selected ? "selected-school" : ""}" data-school="${index}"
        aria-pressed="${index === selected}" aria-label="Manage ${safe(item.name)}">Manage</button>`, item.city + " · " + item.status))))}
    ${panel(school.name, `<form id="policy">
      <label>Subscription status<select name="status">${options(["Trial", "Active", "Suspended"], school.status)}</select></label>
      <p class="data-note">${safe(school.plan)} · ${school.students} enrolled students</p>
      <div class="controls">${Object.entries(features).map(([id, name]) =>
        `<label class="check"><input type="checkbox" name="${id}" ${school.modules[id] ? "checked" : ""}>${name}</label>`).join("")}</div>
      <div class="controls"><button class="button primary">Save policy</button></div>
    </form>`)}</div>`;
}

function schoolView() {
  const school = state.schools[0];
  const title = header("School workspace", school.name + " · Class 7-A");
  if (school.status === "Suspended") return title + panel("Workspace suspended", '<p class="muted">An active or trial subscription is needed to use this workspace.</p>');
  const saved = state.attendance[attendanceDay] || [];
  const attendance = school.modules.attendance ? panel("Daily attendance register", `
    <label>Register date<input id="register-day" type="date" max="${today}" value="${attendanceDay}"></label>
    <p class="data-note">${saved.filter(Boolean).length} of ${names.length} saved</p>
    <form id="attendance">${list(names.map((name, index) =>
    row(name, `<select name="student-${index}" aria-label="Attendance for ${safe(name)}">
      ${options(saved[index] ? statuses : ["Not marked", ...statuses], saved[index] || "Not marked")}</select>`,
      "Roll " + (index + 1))))}<div class="controls"><button class="button primary">Save attendance</button></div></form>`) : off("Attendance register");
  const notices = school.modules.notices ? panel("Notice board", `<form class="notice-form" id="notice">
    <label>New school notice<textarea required name="notice" rows="2" maxlength="180"></textarea></label>
    <button class="button primary">Post notice</button>
  </form>${list(state.notices.slice(0, 3).map(notice => row(notice, "", "School office")))}`) : off("Notice board");
  return title + `<div class="stats">${stat("Class students", names.length, "users")}
    ${stat("School enrollment", school.students, "school")}${stat("Subscription", school.status, "check")}</div>
    <div class="grid">${attendance}${notices}</div>`;
}

function parentView() {
  const school = state.schools[0];
  const title = header("Parent view", names[0] + " · Class 7-A · " + school.name);
  if (school.status === "Suspended") return title + panel("Workspace suspended", '<p class="muted">School updates are paused. Contact the school office.</p>');
  const attendance = school.modules.attendance ? panel("Daily attendance",
    list([...new Set([today, ...Object.keys(state.attendance)])].sort().reverse().map(day =>
      row(day === today ? "Today" : formatDay(day), badge(state.attendance[day]?.[0] || "Not marked"),
        day === today ? formatDay(day) : "Class 7-A")))) : off("Daily attendance");
  const marks = school.modules.marks ? panel("Published marksheet",
    list(state.marks.map(mark => row(mark.subject, `<strong>${mark.score} / 50</strong>`, "Term 1")))) : off("Published marksheet");
  const notices = school.modules.notices ? panel("School notices",
    list(state.notices.slice(0, 4).map(notice => row(notice, "", "School office")))) : off("School notices");
  const events = school.modules.calendar ? panel("Academic calendar", list([
    row("Parent-teacher meetings", "", "Friday · Main hall"), row("Library week", "", "Monday · School library"),
  ])) : off("Academic calendar");
  return title + `<div class="grid"><div class="side-panels">${attendance}${marks}</div><div class="side-panels">${notices}${events}</div></div>`;
}

function render() {
  tabs.forEach(tab => tab.setAttribute("aria-current", String(tab.dataset.role === active)));
  workspace.innerHTML = active === "owner" ? ownerView() : active === "school" ? schoolView() : parentView();
}

function route() {
  const requested = location.hash.slice(1);
  if (Object.hasOwn(roles, requested)) active = requested;
  else if (!requested) active = "owner";
  render();
}

tabs.forEach(tab => {
  tab.insertAdjacentHTML("afterbegin", icon(roles[tab.dataset.role]));
  tab.addEventListener("click", () => { location.hash = tab.dataset.role; });
});

workspace.addEventListener("click", event => {
  const school = event.target.closest("[data-school]");
  if (!school) return;
  selected = Number(school.dataset.school);
  render();
  document.querySelector(`[data-school="${selected}"]`).focus();
});

workspace.addEventListener("submit", event => {
  event.preventDefault();
  const data = new FormData(event.target);
  if (event.target.id === "policy") {
    const school = state.schools[selected];
    school.status = data.get("status");
    school.modules = Object.fromEntries(Object.keys(features).map(key => [key, data.has(key)]));
    persist("School policy saved.");
  } else if (event.target.id === "attendance") {
    const entries = names.map((_, index) => {
      const status = data.get("student-" + index);
      return statuses.includes(status) ? status : null;
    });
    if (!entries.some(Boolean)) return;
    state.attendance[attendanceDay] = entries;
    persist("Attendance saved for " + formatDay(attendanceDay) + ".");
  } else if (event.target.id === "notice") {
    const notice = data.get("notice").trim();
    if (!notice) return;
    state.notices = [notice, ...state.notices].slice(0, 10);
    persist("Notice posted to the parent view.");
  }
  render();
});

workspace.addEventListener("change", event => {
  if (event.target.id !== "register-day") return;
  const day = event.target.value;
  if (day && day <= today) attendanceDay = day;
  render();
});

document.querySelector("#reset").addEventListener("click", () => {
  state = structuredClone(seed);
  selected = 0;
  attendanceDay = today;
  persist("Demo reset.");
  render();
});
window.addEventListener("hashchange", route);
route();
