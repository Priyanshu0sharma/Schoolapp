const root = document.querySelector("#platform");
const dialog = document.querySelector("#platform-dialog");
const toast = document.querySelector(".toast");
const plans = ["Starter", "Growth", "Enterprise"];
const statuses = ["Trial", "Active", "Suspended"];
const featureNames = {
  attendance: "Attendance", academics: "Academics", notices: "Notice board",
  calendar: "Calendar", notifications: "Notifications", admissions: "Admissions", fees: "Fees",
  homework: "Homework", timetable: "Timetable", materials: "Study Material",
};
const currency = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const safe = value => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const button = (label, action, glyph, style = "outline") =>
  `<button type="button" class="btn ${style}" data-action="${action}">${glyph ? icon(glyph) : ""}${label}</button>`;
const text = (label, name, type = "text", value = "", rules = "") =>
  `<label>${label}<input name="${name}" type="${type}" value="${safe(value)}" ${rules}></label>`;
const select = (label, name, options, value) =>
  `<label>${label}<select name="${name}">${options.map(item =>
    `<option ${item === value ? "selected" : ""}>${safe(item)}</option>`).join("")}</select></label>`;
const brand = `<span class="logo-mark">${icon("school")}</span><span>CampusDesk<span class="brand-sub">PLATFORM ADMIN</span></span>`;
const empty = message => `<p class="empty">${message}</p>`;
let model;
let filter = "";
let save;
let timer;
let dialogRequest = 0;

async function api(path, method = "GET", body) {
  const response = await fetch("/api/platform/" + path, method === "GET" ? {} : {
    method, headers: { "Content-Type": "application/json", "X-School-Request": "1" },
    body: JSON.stringify(body || {}),
  });
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || "Request failed.");
    error.status = response.status;
    throw error;
  }
  return result;
}

function notify(message) {
  clearTimeout(timer);
  toast.textContent = message;
  toast.hidden = false;
  timer = setTimeout(() => { toast.hidden = true; }, 4000);
}

function loginScreen(message = "") {
  model = null;
  root.setAttribute("aria-busy", "false");
  root.innerHTML = `<main class="platform-login"><section class="panel">
    <div class="brand">${brand}</div><h1>Platform sign in</h1><p class="muted">Owner and supervisor accounts</p>
    <form id="operator-login">
      ${text("Email", "email", "email", "", "required autocomplete=username")}
      ${text("Password", "password", "password", "", "required autocomplete=current-password")}
      <p class="error" role="alert">${safe(message)}</p>
      <button class="btn primary" type="submit">Sign in</button>
    </form>
  </section></main>`;
}

async function refresh() {
  model = await api("overview");
  render();
}

function heading(title, subtitle, controls = "") {
  return `<div class="page-heading"><div><h1>${title}</h1><p>${subtitle}</p></div>${controls}</div>`;
}

function panel(title, content) {
  return `<section class="panel"><div class="panel-head"><h2>${title}</h2></div>${content}</section>`;
}

function table(labels, rows) {
  return `<div class="table-wrap"><table class="platform-table"><thead><tr>${labels.map(label =>
    `<th scope="col">${label}</th>`).join("")}</tr></thead><tbody>${rows.map(row =>
    `<tr>${row.map((cell, index) => `<td data-label="${labels[index]}">${cell}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function metric(label, amount, context) {
  return `<article><span>${label}</span><strong>${safe(amount)}</strong><small>${context}</small></article>`;
}

function overviewPage(owner) {
  const total = model.schools.length;
  const distribution = Object.entries(model.plans).map(([plan, count]) =>
    `<div class="plan-row"><span>${safe(plan)}</span><meter min="0" max="${Math.max(total, 1)}" value="${count}" aria-label="${safe(plan)} schools"></meter><strong>${count}</strong></div>`).join("");
  return heading("Overview", owner ? "School network and subscription activity" : "Your assigned school network",
    owner ? button("Add school", "school-add", "plus", "primary") : "") +
    `<div class="summary-band">
      ${metric(owner ? "Schools" : "Assigned schools", total, "In your directory")}
      ${metric("Active schools", model.counts.Active, "Active subscriptions")}
      ${metric("Trial schools", model.counts.Trial, "In onboarding")}
      ${owner ? metric("Monthly recurring value", currency.format(model.mrr), "Active plan fees") :
        metric("Suspended schools", model.counts.Suspended, "Workspace access paused")}
    </div><div class="platform-columns">
      ${panel("Schools by plan", `<div class="plan-strip">${distribution}</div>`)}
      ${panel("Subscription status", `<div class="plan-strip">${statuses.map(status =>
        `<div class="plan-row"><span>${status}</span><meter min="0" max="${Math.max(total, 1)}" value="${model.counts[status]}" aria-label="${status} subscriptions"></meter><strong>${model.counts[status]}</strong></div>`).join("")}</div>`)}
    </div>` + panel("School performance", schoolTable(owner, model.schools.slice(0, 8)));
}

function schoolTable(owner, schools) {
  if (!schools.length) return empty("No schools to show.");
  return table(["School", "Plan", "Status", ...(owner ? ["Monthly fee", "Renewal"] : []), "Actions"], schools.map(school => [
    `<strong>${safe(school.name)}</strong><small class="cell-sub">${safe(school.location || school.slug)}</small>`,
    safe(school.plan), `<span class="pill ${school.status.toLowerCase()}">${safe(school.status)}</span>`,
    ...(owner ? [currency.format(school.monthly_fee), safe(school.renewal || "-")] : []),
    `<div class="row-actions">${button("Metrics", "metrics:" + school.slug, "dashboard")}
      ${owner ? button("Manage", "school-edit:" + school.slug, "settings") : ""}
      <a class="text-link" href="/s/${school.slug}" target="_blank" rel="noopener">School portal</a></div>`,
  ]));
}

function directory(owner) {
  return heading("Schools", owner ? "Manage school workspaces and subscriptions" : "Monitor assigned schools",
    owner ? button("Add school", "school-add", "plus", "primary") : "") +
    panel("School directory", `<div class="filters"><label class="search">${icon("search")}
      <input id="school-search" aria-label="Search schools" placeholder="Search schools" value="${safe(filter)}"></label></div>
      <div id="school-results">${schoolTable(owner, filteredSchools())}</div>`);
}

function filteredSchools() {
  const query = filter.trim().toLowerCase();
  return model.schools.filter(item => [item.name, item.slug, item.location].some(value => value.toLowerCase().includes(query)));
}

function supervisors() {
  return heading("Supervisors", "Manage accounts and assign schools",
    button("Add supervisor", "supervisor-add", "plus", "primary")) +
    panel("Supervisor directory", model.supervisors.length ? table(["Name", "Assigned schools", "Actions"], model.supervisors.map(item => [
      `<strong>${safe(item.name)}</strong><small class="cell-sub">${safe(item.email)}</small>`,
      item.schools.length ? item.schools.map(slug => safe(model.schools.find(school => school.slug === slug)?.name || slug)).join(", ") : "None",
      button("Assign schools", "assign:" + model.supervisors.indexOf(item), "users"),
    ])) : empty("No supervisors yet."));
}

function render() {
  root.setAttribute("aria-busy", "false");
  const owner = model.user.role === "owner";
  const pages = [["overview", "Overview", "dashboard"], ["schools", "Schools", "school"]];
  if (owner) pages.push(["supervisors", "Supervisors", "users"]);
  const page = pages.find(item => "#" + item[0] === location.hash)?.[0] || "overview";
  root.innerHTML = `<div class="platform-shell"><aside class="platform-sidebar">
    <a href="#overview" class="brand">${brand}</a>
    <nav aria-label="Platform">${pages.map(([id, label, glyph]) => `<a href="#${id}" class="nav-link ${id === page ? "active" : ""}"
      ${id === page ? 'aria-current="page"' : ""}>${icon(glyph)}${label}</a>`).join("")}</nav>
    <button type="button" class="nav-link signout" data-action="logout">${icon("logout")} Sign out</button>
  </aside><div class="platform-main">
    <header class="topbar"><div><strong>Platform console</strong></div>
    <div class="account-summary"><span><strong>${safe(model.user.name)}</strong><small>${owner ? "Owner" : "Supervisor"}</small></span></div></header>
    <main class="content">${page === "schools" ? directory(owner) : page === "supervisors" ? supervisors() : overviewPage(owner)}</main>
  </div></div>`;
}

function open(title, fields, handler = null, submit = "Save changes") {
  save = handler;
  dialog.innerHTML = `<div class="dialog-head"><h2 id="platform-title">${safe(title)}</h2>
    <button type="button" class="icon-btn" data-action="close" aria-label="Close dialog">${icon("close")}</button></div>` +
    (handler ? `<form id="operator-form"><div class="dialog-body form-grid">${fields}</div><p class="error dialog-error" role="alert"></p>
      <div class="dialog-footer">${button("Cancel", "close")}<button class="btn primary" type="submit">${submit}</button></div></form>`
      : `<div class="dialog-body">${fields}</div>`);
  if (!dialog.open) dialog.showModal();
}

function subscriptionFields(school = {}) {
  return select("Plan", "plan", plans, school.plan) + select("Status", "status", statuses, school.status) +
    text("Monthly fee (INR)", "monthly_fee", "number", school.monthly_fee ?? 0, "required min=0 max=10000000") +
    text("Renewal date (optional)", "renewal", "date", school.renewal);
}

function loginFields(emailName = "email") {
  return text("Email", emailName, "email", "", "required maxlength=150") +
    text("Initial password", "password", "password", "", "required minlength=12 maxlength=128 autocomplete=new-password");
}

function addSchool() {
  open("Add school", text("School name", "name", "text", "", "required maxlength=75") +
    text("Workspace slug", "slug", "text", "", 'required pattern="[a-z][a-z0-9\\-]{1,38}[a-z0-9]" placeholder="green-valley"') +
    text("City or location", "location", "text", "", "maxlength=100") + subscriptionFields() +
    text("School administrator name", "admin_name", "text", "", "required maxlength=120") + loginFields("admin_email"),
  data => api("schools", "POST", data), "Create school");
}

function editSchool(slug) {
  const school = model.schools.find(item => item.slug === slug);
  open(school.name, subscriptionFields(school) + `<fieldset class="module-list"><legend>School modules</legend>
    ${Object.entries(featureNames).map(([name, label]) => `<label><input type="checkbox" name="${name}"
      ${school.modules[name] ? "checked" : ""}>${label}</label>`).join("")}</fieldset>`,
  data => api("schools/" + slug, "PUT", { ...data, modules: Object.fromEntries(Object.keys(featureNames).map(name => [name, data[name] === "on"])) }));
}

function assignSchools(index) {
  const account = model.supervisors[Number(index)];
  open("Schools for " + account.name, `<fieldset class="module-list"><legend>Assigned schools</legend>
    ${model.schools.map(school => `<label><input type="checkbox" name="school:${school.slug}"
      ${account.schools.includes(school.slug) ? "checked" : ""}>${safe(school.name)}</label>`).join("") || "Add a school first."}</fieldset>`,
  data => api("assignments", "PUT", {
    email: account.email, schools: Object.keys(data).filter(key => key.startsWith("school:")).map(key => key.slice(7)),
  }));
}

async function schoolMetrics(slug) {
  const school = model.schools.find(item => item.slug === slug);
  const current = ++dialogRequest;
  open(school.name, "<p>Loading school metrics...</p>");
  const result = await api("metrics/" + slug);
  if (!dialog.open || current !== dialogRequest) return;
  const ratio = (score, total) => total ? (100 * score / total).toFixed(1) + "%" : "-";
  const entries = [["Students", result.students], ["School accounts", result.accounts.reduce((sum, row) => sum + row.total, 0)]];
  if (result.attendance) entries.push(["Attendance (last 30 days)", ratio(result.attendance.attended, result.attendance.recorded)]);
  if (result.results) entries.push(["Published average", ratio(result.results.score, result.results.maximum)]);
  open(school.name, `<dl class="metric-details">${entries.map(([title, value]) =>
    `<div><dt>${title}</dt><dd>${safe(value)}</dd></div>`).join("")}</dl>`);
}

function showError(error) {
  if (error.status === 401 && model) {
    if (dialog.open) dialog.close();
    loginScreen("Your session ended. Sign in again.");
  } else notify(error.message);
}

document.addEventListener("click", async event => {
  const control = event.target.closest("[data-action]");
  if (!control) return;
  const [action, value] = control.dataset.action.split(":");
  try {
    if (action === "close") { dialogRequest++; dialog.close(); }
    if (action === "logout") { await api("logout", "POST"); loginScreen(); }
    if (action === "school-add") addSchool();
    if (action === "school-edit") editSchool(value);
    if (action === "metrics") await schoolMetrics(value);
    if (action === "assign") assignSchools(value);
    if (action === "supervisor-add") open("Add supervisor",
      text("Name", "name", "text", "", "required maxlength=120") + loginFields(),
      data => api("supervisors", "POST", data), "Create supervisor");
  } catch (error) { showError(error); }
});

document.addEventListener("submit", async event => {
  event.preventDefault();
  const form = event.target;
  const control = form.querySelector("button[type=submit]");
  const errorText = form.querySelector(".error");
  if (control.disabled) return;
  control.disabled = true;
  errorText.textContent = "";
  try {
    const data = Object.fromEntries(new FormData(form));
    if (form.id === "operator-login") await api("login", "POST", data);
    else {
      await save(data);
      dialog.close();
      notify("Changes saved.");
    }
    await refresh();
  } catch (error) {
    if (error.status === 401 && model) showError(error);
    else if (form.isConnected) errorText.textContent = error.message;
    else notify(error.message);
  } finally { control.disabled = false; }
});

root.addEventListener("input", event => {
  if (event.target.id !== "school-search") return;
  filter = event.target.value;
  document.querySelector("#school-results").innerHTML = schoolTable(model.user.role === "owner", filteredSchools());
});

window.addEventListener("hashchange", () => { if (model) render(); });
refresh().catch(error => loginScreen(error.status === 401 ? "" : error.message));
