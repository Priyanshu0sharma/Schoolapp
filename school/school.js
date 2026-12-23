const app = document.querySelector("#app");
const editor = document.querySelector("#editor");
const toast = document.querySelector("#toast");
const roles = { admin: "Administrator", principal: "Principal", vice_principal: "Vice Principal",
  teacher: "Teacher", accountant: "Accountant", parent: "Parent" };
const sections = {
  dashboard: ["Overview", "dashboard"], students: ["Students", "users"],
  attendance: ["Attendance", "attendance"], academics: ["Academics", "academics"],
  notices: ["Notice Board", "notices"], calendar: ["Academic Calendar", "calendar"],
  notifications: ["Notifications", "bell"], accounts: ["User Accounts", "settings"],
  settings: ["School Settings", "school"],
  admissions: ["Admissions", "users"], fees: ["Fees", "book"],
  homework: ["Homework", "book"], timetable: ["Timetable", "calendar"],
  materials: ["Study Material", "book"],
};
const states = ["Present", "Absent", "Late", "Excused"];
const noticeTypes = ["Academic", "Important", "Meeting", "Holiday", "General"];
const eventTypes = ["Holiday", "Exam", "Meeting", "Activity"];
const audience = { all: "Everyone", teacher: "Teachers", parent: "Parents" };
const view = { page: "dashboard", group: "", query: "", day: "", month: "", student: "", exam: "", year: "", child: "" };
const attendanceDrafts = new Map();
let savingAttendance = false;
let model;
let demo = false;
let readOnly = false;
let workspace = { name: "CampusDesk", location: "", theme: "forest", logo: "" };
const workspaceMatch = location.pathname.match(/^\/s\/([a-z0-9-]+)\/?$/);
const apiRoot = workspaceMatch ? "/api/s/" + workspaceMatch[1] + "/" : "/api/";
const studyLink = () => "/s/" + encodeURIComponent(workspaceMatch?.[1] || workspace.slug || "demo") + "/study";
let toastTimer;
let editorAction;

const safe = (value = "") => String(value ?? "").replace(/[&<>"']/g, char => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const how = (date, options) => new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", ...options }).format(
  new Date(date.length === 10 ? date + "T12:00:00+05:30" : date),
);
const dateLabel = date => how(date, { day: "numeric", month: "short", year: "numeric" });
const fullDate = date => how(date, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const monthLabel = date => how(date, { month: "long", year: "numeric" });
const initials = name => safe(name.trim().split(/\s+/).slice(0, 2).map(word => word[0]).join("").toUpperCase());
const parent = () => model.user.role === "parent";
const admin = () => model.user.role === "admin";
const leadership = () => ["admin", "principal", "vice_principal"].includes(model.user.role);
const finance = () => leadership() || model.user.role === "accountant";
const studentFor = id => model.students.find(student => student.id === Number(id));
const selectedChild = () => studentFor(view.child) || model.students[0];
const viewing = record => !parent() || record.student_id === selectedChild()?.id;
const placementAt = (student, day) => model.placements.find(item => item.student_id === student.id && item.effective_on <= day);
const yearOf = day => Number(day.slice(0, 4)) - (day.slice(5, 7) < "04" ? 1 : 0);
const yearLabel = year => year + " - " + (Number(year) + 1);
const rangeLabel = event => event.start === event.end ? dateLabel(event.start)
  : dateLabel(event.start) + " - " + dateLabel(event.end);
const unread = () => model.notifications.filter(item => !item.read).length;
const rate = entries => {
  const marked = entries.filter(row => row.status !== "Excused");
  return marked.length ? (100 * marked.filter(row => row.status !== "Absent").length / marked.length).toFixed(1) + "%" : "-";
};
const average = marks => marks.length
  ? (100 * marks.reduce((sum, mark) => sum + mark.score, 0) / marks.reduce((sum, mark) => sum + mark.maximum, 0)).toFixed(1) + "%"
  : "-";
const action = (label, name, glyph = "", klass = "outline") =>
  `<button type="button" class="btn ${klass}" data-action="${name}">${glyph ? icon(glyph) : ""}${safe(label)}</button>`;
const iconButton = (label, name, glyph, extra = "") =>
  `<button type="button" class="icon-btn" title="${safe(label)}" aria-label="${safe(label)}" data-action="${name}" ${extra}>${icon(glyph)}</button>`;
const pageLink = (name, label) => `<a class="text-link" href="#${name}">${safe(label)}${icon("chevron")}</a>`;
const pill = text => `<span class="pill ${safe(text.toLowerCase().replace(/[^a-z]+/g, "-"))}">${safe(text)}</span>`;
const empty = text => `<p class="empty">${safe(text)}</p>`;
const avatar = (name, variant = 0) => `<span class="avatar shade-${variant % 4}" aria-hidden="true">${initials(name)}</span>`;
const logo = () => `<span class="logo-mark">${workspace.logo ? `<img src="${safe(workspace.logo)}" alt="">` : icon("school")}</span><span class="school-brand">${safe(workspace.name)}<span class="brand-sub">CAMPUSDESK</span></span>`;

function applyWorkspace(next) {
  workspace = next;
  document.documentElement.dataset.theme = next.theme;
  document.title = next.name + " | CampusDesk";
}

async function api(path, method = "GET", data) {
  const options = method === "GET" ? {} : {
    method, headers: { "Content-Type": "application/json", "X-School-Request": "1" },
    body: JSON.stringify(data || {}),
  };
  const response = await fetch(apiRoot + path, options);
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || "Something went wrong.");
    error.status = response.status;
    throw error;
  }
  return result;
}

function flash(message) {
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toast.hidden = true; }, 4500);
}

function showError(error) {
  if (error.status === 401 && model) {
    attendanceDrafts.clear();
    stopLiveUpdates();
    model = null;
    if (editor.open) editor.close();
    renderLogin("Your session ended. Please sign in again.");
    return;
  }
  flash(error.message);
}

async function refresh() {
  const previousToday = model?.today;
  model = await api("portal");
  applyWorkspace(model.workspace);
  if (!view.day || view.day === previousToday) view.day = model.today;
  view.month ||= model.today.slice(0, 7) + "-01";
  app.setAttribute("aria-busy", "false");
  render();
}

let stopLive;
let liveStart = 0;

function stopLiveUpdates() {
  liveStart++;
  stopLive?.();
  stopLive = undefined;
}

async function startLiveUpdates() {
  stopLiveUpdates();
  const generation = liveStart;
  try {
    const initial = (await api("live/notifications")).subscription;
    if (!initial || generation !== liveStart || !model) return;
    const { watchNotifications } = await import("/realtime-browser.js");
    if (generation !== liveStart || !model) return;
    let first = initial;
    stopLive = watchNotifications(async () => {
      if (first) {
        const subscription = first;
        first = undefined;
        return subscription;
      }
      return (await api("live/notifications")).subscription;
    }, syncReadOnlyPage);
  } catch {
    // The existing refresh loop continues if Realtime is unavailable.
  }
}

function renderLogin(message = "", unavailable = false) {
  app.setAttribute("aria-busy", "false");
  app.innerHTML = `
    <main class="login">
      <div class="login-content">
        <div class="brand">${logo()}</div>
        <div class="login-form">
          <div class="overline">SCHOOL WORKSPACE</div>
          <h1>Welcome back.</h1>
          <p class="muted">Sign in to the school portal.</p>
          ${unavailable ? `<p class="error" role="alert">${safe(message)}</p>` : `<form id="login-form">
            <label>Email address<input type="email" name="email" required autocomplete="username" placeholder="you@example.com"></label>
            <label>Password<input type="password" name="password" required autocomplete="current-password"></label>
            <p class="error" role="alert" id="login-error">${safe(message)}</p>
            <button class="btn primary" type="submit">Sign in ${icon("arrow")}</button>
          </form>`}
          ${demo && !unavailable ? `<div class="demo-options"><span>Try a demo account</span><div>
            ${Object.entries(roles).map(([role, label]) => action(label, "demo-" + role)).join("")}
          </div></div>` : ""}
          <p class="login-footer login-links"><a href="/review/">Open product tour</a> &middot; <a href="/admin">Platform admin</a></p>
        </div>
        <p class="login-footer"><a href="${studyLink()}">Study Material</a> &middot; <a href="/app">Change school</a> &middot; <a href="/privacy">Privacy</a></p>
        <p class="login-footer">${icon("lock")} CampusDesk ${workspace.email ? '&middot; <a href="mailto:' + safe(workspace.email) + '">Contact school</a>' : ""}</p>
      </div>
      <div class="login-image">
        <div>${workspace.location ? `<span class="overline">${safe(workspace.location)}</span>` : ""}<p>${safe(workspace.name)}</p></div>
      </div>
    </main>`;
}

function enabled(page) {
  if (page === "materials" && (parent() || model.user.role === "accountant")) return false;
  if (page === "admissions" && !leadership()) return false;
  if (page === "fees" && !finance() && !parent()) return false;
  if (model.user.role === "accountant" && ["students", "attendance", "academics", "homework", "timetable"].includes(page)) return false;
  return model.modules?.[page] !== false;
}

function allowedPage(page) {
  return Object.hasOwn(sections, page) && enabled(page) &&
    (!["accounts", "settings"].includes(page) || admin()) ? page : "dashboard";
}

function navigate() {
  if (!model) return;
  view.page = allowedPage(location.hash.slice(1));
  view.group = "";
  view.query = "";
  view.student = "";
  view.exam = "";
  render();
  window.scrollTo(0, 0);
  if (["dashboard", "notices", "calendar", "notifications"].includes(view.page)) syncReadOnlyPage();
}

async function syncReadOnlyPage() {
  const current = model;
  const page = view.page;
  const readOnlyPage = ["dashboard", "notices", "calendar", "notifications"].includes(page) ||
    (current?.user.role === "parent" && ["attendance", "academics", "fees", "homework", "timetable"].includes(page));
  if (!current || !readOnlyPage || editor.open || document.hidden) return;
  try {
    const next = await api("portal");
    if (model !== current || editor.open || view.page !== page || document.hidden) return;
    if (JSON.stringify(next) !== JSON.stringify(current)) {
      model = next;
      applyWorkspace(model.workspace);
      if (view.day === current.today) view.day = next.today;
      view.page = allowedPage(view.page);
      render();
    }
  } catch (error) {
    if (error.status === 401 && model === current) showError(error);
    if (error.status === 403 && model === current) {
      attendanceDrafts.clear();
      stopLiveUpdates();
      model = null;
      renderLogin(error.message);
    }
  }
}

function navItem(key) {
  if (!enabled(key)) return "";
  const [label, glyph] = sections[key];
  return `<a href="#${key}" class="nav-link ${view.page === key ? "active" : ""}" ${view.page === key ? 'aria-current="page"' : ""}>
    ${icon(glyph)}<span>${key === "students" && parent() ? "My Child" : label}</span>
    ${key === "notifications" && unread() ? `<span class="nav-count">${unread()}</span>` : ""}
  </a>`;
}

function render() {
  const title = sections[view.page][0];
  const user = model.user;
  const pages = {
    dashboard: dashboard, students: studentsPage, attendance: attendancePage, academics: academicsPage,
    notices: noticesPage, calendar: calendarPage, notifications: notificationsPage, accounts: accountsPage,
    settings: schoolSettingsPage, admissions: admissionsPage, fees: feesPage,
    homework: homeworkPage, timetable: timetablePage,
    materials: staffMaterialsPage,
  };
  app.innerHTML = `
    <div class="shell">
      <button class="scrim" data-action="menu" aria-label="Close navigation" hidden></button>
      <aside class="sidebar" id="sidebar">
        <a class="brand" href="#dashboard">${logo()}</a>
        <div class="term"><div class="term-icon">${icon("book")}</div><div><strong>Academic year</strong><span>${schoolYear()}</span></div></div>
        <nav aria-label="School portal">
          <div class="nav-group"><p>WORKSPACE</p>
          ${["dashboard", "students", "attendance", "academics"].map(navItem).join("")}</div>
          ${["admissions", "fees"].some(enabled) ? `<div class="nav-group"><p>SCHOOL OFFICE</p>${["admissions", "fees"].map(navItem).join("")}</div>` : ""}
          <div class="nav-group"><p>SCHOOL LIFE</p>
          ${["homework", "timetable", "materials", "notices", "calendar", "notifications"].map(navItem).join("")}
          ${parent() && model.modules.materials !== false ? `<a class="nav-link" href="${studyLink()}">${icon("book")}<span>Study Material</span></a>` : ""}</div>
          ${admin() ? `<div class="nav-group"><p>ADMINISTRATION</p>${navItem("accounts")}${navItem("settings")}</div>` : ""}
        </nav>
        <div class="sidebar-bottom">
          <button class="nav-link" type="button" data-action="password">${icon("settings")}<span>Account settings</span></button>
          <button class="nav-link" type="button" data-action="logout">${icon("logout")}<span>Sign out</span></button>
        </div>
      </aside>
      <div class="workspace">
        <header class="topbar">
          <div class="breadcrumb">
            ${iconButton("Toggle navigation", "menu", "menu", 'aria-expanded="false" aria-controls="sidebar"')}
            <span>${parent() ? "Parent Portal" : "School Portal"}</span>${icon("chevron")}<strong>${parent() && view.page === "students" ? "My Children" : title}</strong>
          </div>
          <div class="top-actions">
            ${enabled("notifications") ? `<a class="icon-btn top-bell" href="#notifications" aria-label="Notifications, ${unread()} unread" title="Notifications">${icon("bell")}${unread() ? "<i></i>" : ""}</a>` : ""}
            <button type="button" class="account-button" data-action="password" title="Account settings" aria-label="Account settings">
              ${avatar(user.name)}<span><strong>${safe(user.name)}</strong><small>${roles[user.role]}</small></span>${icon("down")}
            </button>
          </div>
        </header>
        <main class="content" id="main">${readOnly ? '<p class="demo-banner">Sample workspace &middot; Read-only demo</p>' : ""}
          ${parent() && model.students.length > 1 ? `<div class="family-selector">${select("Viewing student", "child", studentChoices(), selectedChild().id, 'data-filter="child"')}</div>` : ""}
          ${pages[view.page]()}</main>
      </div>
      <nav class="mobile-tabs" aria-label="Quick navigation">
        ${[["dashboard", "Home"], [parent() ? "students" : "attendance", parent() ? "Children" : "Attendance"],
          ["fees", "Fees"],
          ["academics", "Marks"], ["calendar", "Calendar"]].filter(([key]) => enabled(key)).map(([key, label]) =>
          `<a href="#${key}" ${view.page === key ? 'aria-current="page"' : ""}>${icon(sections[key][1])}<span>${label}</span></a>`).join("")}
        <button type="button" data-action="menu" aria-expanded="false" aria-controls="sidebar">${icon("menu")}<span>More</span></button>
      </nav>
    </div>`;
  labelTableRows(app);
}

function schoolYear() {
  return workspace.academic_year;
}

function labelTableRows(container) {
  for (const table of container.querySelectorAll("table")) {
    const headings = [...table.querySelectorAll("th")].map(th => th.textContent);
    for (const row of table.tBodies[0].rows) {
      [...row.cells].forEach((cell, index) => { cell.dataset.label = headings[index] || ""; });
    }
  }
}

function heading(title, subtitle, controls = "") {
  return `<div class="page-heading"><div><h1>${safe(title)}</h1><p>${safe(subtitle)}</p></div><div class="heading-actions">${controls}</div></div>`;
}

function panel(title, subtitle, content, controls = "", className = "") {
  return `<section class="panel ${className}"><div class="panel-head"><div><h2>${safe(title)}</h2>${subtitle ? `<p>${safe(subtitle)}</p>` : ""}</div>${controls}</div>${content}</section>`;
}

function kpi(label, number, detail, glyph, tone, page) {
  return `<a class="kpi" href="#${page}"><span class="metric-icon ${tone}">${icon(glyph)}</span><span class="metric-label">${safe(label)}</span>
    <strong>${safe(number)}</strong><span class="metric-detail">${safe(detail)}</span>${icon("chevron", "kpi-arrow")}</a>`;
}

function attendanceChart() {
  const attendance = model.attendance.filter(viewing);
  const dates = [...new Set(attendance.map(item => item.day))].sort().slice(-10);
  if (!dates.length) return empty("Attendance will appear here after the first register is saved.");
  const values = dates.map(day => Number.parseFloat(rate(attendance.filter(item => item.day === day))));
  const known = values.filter(Number.isFinite);
  if (!known.length) return empty("No attendance rate is available for these dates.");
  const low = Math.max(0, Math.min(85, 5 * Math.floor((Math.min(...known) - 4) / 5)));
  const x = index => 51 + index * (586 / Math.max(1, dates.length - 1));
  const y = value => 149 - (value - low) / (100 - low) * 124;
  const points = values.flatMap((value, index) => Number.isFinite(value) ? [[x(index), y(value), index]] : []);
  const route = points.map(point => point.slice(0, 2).join(",")).join(" ");
  const scale = [100, Math.round(low + (100 - low) * 2 / 3), Math.round(low + (100 - low) / 3), low];
  return `<div class="chart"><svg viewBox="0 0 655 185" preserveAspectRatio="none" role="img" aria-label="Attendance percentages for the last ${dates.length} recorded school days">
    ${scale.map(value => `<line x1="51" x2="637" y1="${y(value)}" y2="${y(value)}" stroke="#e4ebe7" stroke-dasharray="4 4"/>
      <text x="41" y="${y(value) + 4}" text-anchor="end">${value}%</text>`).join("")}
    <polygon points="${points[0][0]},149 ${route} ${points.at(-1)[0]},149" fill="#e7f2eb"/>
    <polyline points="${route}" fill="none" stroke="#347451" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>
    ${points.map(([px, py, index]) => `<circle cx="${px}" cy="${py}" r="3.4" fill="#fff" stroke="#347451" stroke-width="2">
      <title>${dateLabel(dates[index])}: ${values[index]}%</title></circle>`).join("")}
    ${dates.map((day, index) => dates.length > 7 && index % 2 && index !== dates.length - 1 ? ""
      : `<text text-anchor="middle" x="${x(index)}" y="175">${how(day, { day: "numeric", month: "short" })}</text>`).join("")}
  </svg></div>`;
}

function eventList(items) {
  return items.length ? `<div class="event-list">${items.map(event => `
    <div class="event-row">
      <div class="date-tile"><span>${how(event.start, { month: "short" })}</span><strong>${Number(event.start.slice(8))}</strong></div>
      <button class="row-link" data-action="event-view:${event.id}" type="button">
        <strong>${safe(event.title)}</strong><small>${safe(event.location || rangeLabel(event))}</small>
      </button>${pill(event.type)}
    </div>`).join("")}</div>` : empty("No upcoming events.");
}

function noticeList(items) {
  return items.length ? `<div class="notice-list">${items.map(notice => `
    <div class="notice-row"><span class="notice-icon">${icon("notices")}</span>
      <button type="button" class="row-link" data-action="notice-view:${notice.id}">
        <strong>${safe(notice.title)}</strong><small>${safe(notice.author)} &middot; ${dateLabel(notice.day)}</small>
      </button>${pill(notice.tag)}${icon("chevron")}
    </div>`).join("")}</div>` : empty("No notices have been posted.");
}

function dashboard() {
  const student = selectedChild();
  const name = model.user.name.split(" ")[0];
  if (model.user.role === "accountant") return heading("Finance Overview", "Review recorded charges and collections.",
    enabled("fees") ? pageLink("fees", "Open fees") : "") + (enabled("fees") ? feesSummary(model.fee_charges) : "");
  const published = model.marks.filter(mark => mark.published && viewing(mark) && mark.academic_year === yearOf(model.today));
  const next = model.events.filter(event => event.end >= model.today);
  const todaysRecords = model.attendance.filter(item => item.day === model.today && viewing(item));
  const enrolledToday = model.students.filter(item => item.joined <= model.today).length;
  const controls = leadership() && enabled("notices") ? action("New notice", "notice-edit", "plus", "primary")
    : parent() ? `<a href="#students" class="btn primary">${icon("users")} Student profile</a>`
    : enabled("attendance") && !admin() ? `<a href="#attendance" class="btn primary">${icon("attendance")} Take attendance</a>` : "";
  return heading("Overview", parent() ? "Your child's school activity at a glance." : "Your school at a glance.", controls) + `
    <section class="welcome">
      <div class="welcome-copy">
        <div class="welcome-date">${icon("calendar")}${fullDate(model.today)}</div>
        <h2>Welcome, ${safe(name)}.</h2>
        <p>${parent() && student ? "See " + safe(student.name.split(" ")[0]) + "’s attendance, results and school updates." :
          "Keep up with attendance, academic progress and school announcements."}</p>
        ${enabled("calendar") ? `<a href="#calendar">View academic calendar ${icon("arrow")}</a>` : ""}
      </div>
    </section>
    <div class="metrics">
      ${kpi(parent() ? "Student profile" : "Total students", parent() ? student?.class || "-" : model.students.length,
        parent() ? student?.name || "No linked student" : "Across " + new Set(model.students.map(item => item.class)).size + " classes", "users", "green", "students")}
      ${enabled("attendance") ? kpi("Today's attendance", parent() ? todaysRecords[0]?.status || "Not marked" :
        todaysRecords.length + " / " + enrolledToday, "Overall rate " + rate(model.attendance.filter(viewing)), "attendance", "lime", "attendance") : ""}
      ${enabled("academics") ? kpi("Average score", average(published), published.length + " published subject results", "academics", "lilac", "academics") : ""}
      ${enabled("notifications") ? kpi("Unread updates", unread(), "School notifications", "bell", "amber", "notifications") : ""}
    </div>
    <div class="dashboard-grid">
      ${enabled("attendance") ? panel("Attendance overview", "Last 10 recorded school days", attendanceChart(), pageLink("attendance", "View attendance"), "chart-panel") : ""}
      ${enabled("calendar") ? panel("Upcoming events", "", eventList(next.slice(0, 3)), pageLink("calendar", "View calendar")) : ""}
    </div>
    ${enabled("notices") ? panel("Notice board", "Latest school announcements", noticeList(model.notices.slice(0, 3)), pageLink("notices", "All notices"), "dashboard-notices") : ""}`;
}

function options(items, value) {
  return items.map(item => {
    const [key, label] = Array.isArray(item) ? item : [item, item];
    return `<option value="${safe(key)}" ${String(key) === String(value) ? "selected" : ""}>${safe(label)}</option>`;
  }).join("");
}

function input(label, name, value = "", type = "text", extra = "") {
  return `<label>${safe(label)}<input name="${name}" type="${type}" value="${safe(value)}" ${extra}></label>`;
}

function select(label, name, items, value, extra = "") {
  return `<label>${safe(label)}<select name="${name}" ${extra}>${options(items, value)}</select></label>`;
}

function textarea(label, name, value = "", extra = "") {
  return `<label class="wide">${safe(label)}<textarea name="${name}" rows="3" ${extra}>${safe(value)}</textarea></label>`;
}

function table(labels, body, placeholder) {
  return `<div class="table-wrap"><table><thead><tr>${labels.map(label => `<th scope="col">${safe(label)}</th>`).join("")}</tr></thead>
    <tbody>${body || `<tr><td colspan="${labels.length}">${empty(placeholder)}</td></tr>`}</tbody></table></div>`;
}

function studentRows() {
  const query = view.query.toLowerCase().trim();
  return model.students.filter(student => (!view.group || student.class === view.group) &&
    [student.name, student.admission, student.guardian].join(" ").toLowerCase().includes(query))
    .map(student => `<tr>
      <td><button class="record-link" type="button" data-action="student-view:${student.id}">${avatar(student.name, student.id)}
        <span><strong>${safe(student.name)}</strong><small>${safe(student.admission)}</small></span></button></td>
      <td>${pill(student.class)}</td><td>${student.roll}</td><td>${safe(student.guardian)}</td>
      <td>${rate(model.attendance.filter(row => row.student_id === student.id))}</td>
      <td><div class="row-actions">${leadership() ? iconButton("Edit student", "student-edit:" + student.id, "edit") : ""}
        ${iconButton("View " + student.name, "student-view:" + student.id, "chevron")}</div></td>
    </tr>`).join("") || `<tr><td colspan="6">${empty("No students match these filters.")}</td></tr>`;
}

function profile(student) {
  if (!student) return empty("No linked student record.");
  const data = {
    "Admission number": student.admission, "Class and section": student.class, "Roll number": student.roll,
    "Date of birth": dateLabel(student.dob), "Enrollment date": dateLabel(student.joined), Guardian: student.guardian,
    "Guardian email": student.email, "Guardian phone": student.phone, Address: student.address || "-",
  };
  return `<div class="profile-intro">${avatar(student.name, student.id)}<div><strong>${safe(student.name)}</strong><small>${safe(student.admission)} &middot; Class ${safe(student.class)}</small></div></div>
    <dl class="profile-data">${Object.entries(data).map(([key, value]) => `<div><dt>${safe(key)}</dt><dd>${safe(value)}</dd></div>`).join("")}</dl>
    ${(parent() || leadership()) ? table(["Effective date", "Class", "Roll no.", "Record"], model.placements.filter(row => row.student_id === student.id)
      .map(row => `<tr><td>${dateLabel(row.effective_on)}</td><td>${safe(row.class)}</td><td>${row.roll}</td>
      <td>${row.source === "baseline" ? "Starting record" : row.source === "transfer" ? "Class change" : "Enrollment"}</td></tr>`).join(""), "No class history.") : ""}
    ${!parent() && student.notes ? `<div class="profile-notes"><strong>Internal notes</strong><p>${safe(student.notes)}</p></div>` : ""}`;
}

function studentsPage() {
  if (parent()) return heading("My Children", "Student and guardian details.") +
    panel("Student profile", "", profile(selectedChild()), `<div class="row-actions">
    ${enabled("attendance") ? pageLink("attendance", "View attendance") : ""}
    ${enabled("academics") ? pageLink("academics", "View marksheet") : ""}</div>`);
  const classes = [["", "All classes"], ...(leadership() ? model.classes : [model.user.scope])];
  return heading("Students", "Find student records, class details and guardian contacts.",
    leadership() ? action("Add student", "student-edit", "plus", "primary") : "") +
    panel("Student directory", model.students.length + " enrolled students", `
      <div class="filters"><label class="search">${icon("search")}<input data-filter="query" aria-label="Search students" placeholder="Search name or admission number" value="${safe(view.query)}"></label>
      ${select("Class", "group", classes, view.group, 'data-filter="group"')}</div>
      <div class="table-wrap"><table><thead><tr><th>Student</th><th>Class</th><th>Roll no.</th><th>Guardian</th><th>Attendance</th><th>Actions</th></tr></thead>
      <tbody id="student-rows">${studentRows()}</tbody></table></div>`);
}

function attendancePage() {
  const classes = [...new Set([...model.classes, ...model.placements.map(item => item.class).filter(Boolean)])];
  const group = view.group || model.students[0]?.class || classes[0];
  const dayClass = student => placementAt(student, view.day)?.class;
  const students = parent() ? model.students.filter(item => item.id === selectedChild()?.id)
    : model.students.filter(item => dayClass(item) === (leadership() ? group : model.user.scope));
  const entries = new Map(model.attendance.filter(item => item.day === view.day).map(item => [item.student_id, item.status]));
  const holiday = (model.attendance_holidays || model.events).find(event =>
    (!event.type || event.type === "Holiday") && event.start <= view.day && event.end >= view.day);
  const editable = !parent() && !readOnly && !holiday;
  const eligible = students.filter(student => placementAt(student, view.day));
  const marked = eligible.filter(student => entries.has(student.id)).length;
  const draft = attendanceDrafts.get(view.day);
  const body = eligible.map(student => {
    const status = entries.get(student.id) || "";
    const current = draft?.get(student.id)?.status ?? status;
    return `<tr><td><div class="record-link">${avatar(student.name, student.id)}<span><strong>${safe(student.name)}</strong><small>${safe(student.admission)}</small></span></div></td>
      <td>${safe(dayClass(student))}</td><td>${placementAt(student, view.day)?.roll}</td><td>
      ${editable ? `<select name="student-${student.id}" data-original="${status}" aria-label="Attendance for ${safe(student.name)}" ${savingAttendance ? "disabled" : ""}>
        ${options(status ? states : [["", "Not marked"], ...states], current)}</select>` : pill(status || "Not marked")}</td></tr>`;
  }).join("");
  const historyRecords = model.attendance.filter(item => item.day.startsWith(view.day.slice(0, 7)) &&
    (parent() ? viewing(item) : placementAt(studentFor(item.student_id), item.day)?.class === (leadership() ? group : model.user.scope)));
  const history = historyRecords
    .map(item => `<tr><td>${dateLabel(item.day)}</td><td>${safe(studentFor(item.student_id)?.name)}</td><td>${pill(item.status)}</td></tr>`).join("");
  const controls = !editable || !eligible.length ? "" : action("Mark unmarked present", "all-present", "check");
  const dayControls = `<div class="row-actions">${iconButton("Previous date", "attendance-prev", "left")}
    ${action("Today", "attendance-today")}${view.day < model.today ? iconButton("Next date", "attendance-next", "chevron") : ""}</div>`;
  return heading("Attendance", parent() ? "Daily records for your child." : "Daily class register and monthly history.",
    leadership() ? action("Change log", "attendance-audit", "book") : "") +
    panel(parent() ? "Daily attendance" : "Daily register", fullDate(view.day), `
      <div class="filters">${input("Date", "day", view.day, "date", `data-filter="day" max="${model.today}"`)}
      ${leadership() ? select("Class", "group", classes, group, 'data-filter="group"' + (savingAttendance ? " disabled" : "")) : ""}</div>
      ${holiday ? `<p class="attendance-summary">School holiday${holiday.title ? " &middot; " + safe(holiday.title) : ""}. The register is closed.</p>` : ""}
      ${parent() ? `<p class="attendance-summary">${eligible.length ? pill(entries.get(eligible[0].id) || (holiday ? "Holiday" : "Not marked")) : "Not enrolled on this date."}</p>` :
        `<p class="attendance-summary">${marked} of ${eligible.length} saved &middot; ${eligible.length - marked} unmarked
           <span id="attendance-pending" aria-live="polite">${attendancePending(eligible, draft)}</span></p>
         <form id="attendance-form" data-day="${view.day}">${table(["Student", "Class", "Roll no.", "Status"], body, "No students enrolled for this date.")}
         ${editable && eligible.length ? `<div class="panel-footer">${controls}<button class="btn primary" type="submit" ${savingAttendance ? "disabled" : ""}>Save attendance</button></div>` : ""}</form>`}`, dayControls) +
    panel("Attendance history", `${monthLabel(view.day)} / ${rate(historyRecords)} attendance rate`,
      table(["Date", "Student", "Status"], history, "No saved records for this month."), "", "stack-panel");
}

function setAttendanceDay(day) {
  if (savingAttendance || day > model.today) return;
  view.day = day;
  render();
}

function stepAttendanceDay(offset) {
  const date = new Date(view.day + "T12:00:00Z");
  date.setUTCDate(date.getUTCDate() + offset);
  setAttendanceDay(date.toISOString().slice(0, 10));
}

function attendancePending(students, changes) {
  const count = students.filter(student => changes?.has(student.id)).length;
  return count ? ` &middot; ${count} unsaved` : "";
}

function recordAttendanceDraft(control) {
  const day = control.form.dataset.day;
  const student = Number(control.name.slice(8));
  const changes = attendanceDrafts.get(day) || new Map();
  if (control.value === control.dataset.original) changes.delete(student);
  else changes.set(student, {
    student_id: student, status: control.value,
    previous_status: changes.has(student) ? changes.get(student).previous_status : control.dataset.original || null,
  });
  if (changes.size) attendanceDrafts.set(day, changes);
  else attendanceDrafts.delete(day);
  const visible = [...control.form.querySelectorAll("select")].map(item => ({ id: Number(item.name.slice(8)) }));
  document.querySelector("#attendance-pending").innerHTML = attendancePending(visible, changes);
}

function filteredMarks() {
  return model.marks.filter(mark => viewing(mark) && (!view.year || Number(view.year) === mark.academic_year)
    && (!view.student || Number(view.student) === mark.student_id)
    && (!view.exam || view.exam === mark.exam));
}

function academicsPage() {
  const marks = filteredMarks();
  const scoped = model.marks.filter(viewing);
  const exams = [...new Set(scoped.map(mark => mark.exam))];
  const years = [...new Set([yearOf(model.today), ...scoped.map(mark => mark.academic_year)])].sort((a, b) => b - a);
  const rows = marks.map(mark => `<tr><td><strong>${safe(mark.subject)}</strong><small class="cell-sub">${safe(mark.exam)}</small></td>
    ${parent() ? "" : `<td>${safe(studentFor(mark.student_id)?.name)}</td>`}
    <td><strong>${mark.score}</strong> / ${mark.maximum}</td>
    <td>${(100 * mark.score / mark.maximum).toFixed(1)}%</td><td>${dateLabel(mark.day)}</td>
    ${parent() ? `<td>${safe(mark.remarks || "-")}</td>` : `<td>${pill(mark.published ? "Published" : "Draft")}</td>
    <td>${iconButton("Edit " + mark.subject, "mark-edit:" + mark.id, "edit")}</td>`}</tr>`).join("");
  return heading(parent() ? "Marksheet" : "Academics", parent() ? "Published assessment results by subject." : "Manage assessment scores and publish results to parents.",
    parent() ? "" : action("Add marks", "mark-edit", "plus", "primary")) +
    panel("Assessment results", "Published average " + average(marks.filter(mark => mark.published)), `
      <div class="filters">
        ${select("Academic year", "year", [["", "All years"], ...years.map(year => [year, yearLabel(year)])], view.year, 'data-filter="year"')}
        ${parent() ? "" : select("Student", "student", [["", "All students"], ...studentChoices()], view.student, 'data-filter="student"')}
        ${select("Assessment", "exam", [["", "All assessments"], ...exams], view.exam, 'data-filter="exam"')}
      </div>
      ${table(parent() ? ["Subject", "Score", "Percentage", "Date", "Remarks"]
        : ["Subject", "Student", "Score", "Percentage", "Date", "Status", "Actions"], rows, "No assessment results match these filters.")}`,
      `<div class="row-actions">${marks.length ? action("Export CSV", "export-marks", "download") : ""}
      ${marks.some(mark => mark.published) ? action("Report card", "report-card", "book") : ""}</div>`);
}

function noticesPage() {
  return heading("Notice Board", "Important information and school announcements.",
    leadership() ? action("New notice", "notice-edit", "plus", "primary") : "") +
    panel("School notices", "", noticeList(model.notices));
}

function dateKey(date) {
  return date.getFullYear() + "-" + String(date.getMonth() + 1).padStart(2, "0") + "-" + String(date.getDate()).padStart(2, "0");
}

function calendarPage() {
  const [year, month] = view.month.split("-").map(Number);
  const first = new Date(year, month - 1, 1);
  const startOffset = (first.getDay() + 6) % 7;
  const dayCount = new Date(year, month, 0).getDate();
  const end = dateKey(new Date(year, month, 0));
  const monthEvents = model.events.filter(event => event.start <= end && event.end >= view.month);
  const cells = Array.from({ length: 7 * Math.ceil((dayCount + startOffset) / 7) }, (_, index) => {
    const date = new Date(year, month - 1, index + 1 - startOffset);
    const key = dateKey(date);
    return `<div class="calendar-cell ${date.getMonth() + 1 !== month ? "other-month" : ""}">
      <button class="day-number ${key === model.today ? "today" : ""}" type="button" data-action="day:${key}"
        aria-label="${fullDate(key)}" ${key === model.today ? 'aria-current="date"' : ""}>${date.getDate()}</button>
      ${model.events.filter(event => event.start <= key && event.end >= key).map(event =>
        `<button type="button" class="calendar-event ${event.type.toLowerCase()}" title="${safe(event.title)}"
          aria-label="${safe(event.title)}" data-action="event-view:${event.id}">${safe(event.title)}</button>`).join("")}
    </div>`;
  }).join("");
  return heading("Academic Calendar", "School holidays, assessments, meetings and activities.",
    leadership() ? action("Add event", "event-edit", "plus", "primary") : "") +
    panel(monthLabel(view.month), "", `
      <div class="calendar-legend">${eventTypes.map(pill).join("")}</div>
      <div class="calendar-grid">${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(day =>
        `<div class="calendar-weekday">${day}</div>`).join("")}${cells}</div>`,
    `<div class="row-actions">${iconButton("Previous month", "month-prev", "left")}${action("Today", "month-today")}${iconButton("Next month", "month-next", "chevron")}</div>`) +
    panel("This month", "", eventList(monthEvents), "", "stack-panel");
}

function notificationsPage() {
  return heading("Notifications", "Stay up to date with school and student activity.",
    unread() ? action("Mark all as read", "read-all", "check") : "") +
    panel("Inbox", unread() + " unread", model.notifications.length ? `<div class="notice-list">
      ${model.notifications.map(item => `<div class="notice-row notification ${item.read ? "" : "unread"}">
        <div class="notice-icon">${icon("bell")}</div><div class="notification-copy"><strong>${safe(item.title)}</strong>
          <p>${safe(item.details)}</p><small>${dateLabel(item.created)}</small></div>
        <div class="row-actions">${item.read ? "" : iconButton("Mark as read", "read:" + item.id, "check")}
          ${pageLink(item.page, "Open")}</div>
      </div>`).join("")}</div>` : empty("You have no notifications."));
}

function accountsPage() {
  const rows = model.accounts.map(account => `<tr><td><div class="record-link">${avatar(account.name, account.id)}
    <span><strong>${safe(account.name)}</strong><small>${safe(account.email)}</small></span></div></td>
    <td>${pill(roles[account.role])}</td><td>${safe(account.scope || account.student_ids?.map(id => studentFor(id)?.name).filter(Boolean).join(", ") || "School-wide")}</td>
    <td><div class="row-actions">${account.role === "parent" ? action("Linked children", "account-children:" + account.id, "users") : ""}
    ${account.role === "admin" ? "-" : action("Reset password", "reset:" + account.id, "lock")}</div></td></tr>`).join("");
  return heading("User Accounts", "Manage leadership, staff and parent access.",
    action("Create account", "account-edit", "plus", "primary")) +
    panel("Account directory", model.accounts.length + " accounts", table(["Name", "Role", "Access", "Actions"], rows, "No accounts."));
}

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const money = paise => inr.format(paise / 100);

function toPaise(value) {
  if (!/^\d{1,7}(?:\.\d{1,2})?$/.test(value)) throw new Error("Enter a valid amount in rupees.");
  const [whole, fraction = ""] = value.split(".");
  return Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
}

function paidFor(charge) {
  return model.fee_payments.filter(payment => payment.charge_id === charge.id).reduce((sum, payment) => sum + payment.amount, 0);
}

function feesSummary(charges) {
  const billed = charges.reduce((sum, charge) => sum + charge.amount, 0);
  const paid = charges.reduce((sum, charge) => sum + paidFor(charge), 0);
  return `<div class="metrics fee-metrics">
    ${kpi("Charges", money(billed), charges.length + " charges", "book", "lilac", "fees")}
    ${kpi("Paid", money(paid), "Recorded payments", "check", "green", "fees")}
    ${kpi("Balance", money(billed - paid), "Outstanding", "calendar", "amber", "fees")}
  </div>`;
}

function feesPage() {
  const charges = model.fee_charges.filter(charge => viewing(charge) && (!view.student || charge.student_id === Number(view.student)));
  const rows = charges.map(charge => {
    const balance = charge.amount - paidFor(charge);
    return `<tr><td><strong>${safe(charge.description)}</strong><small class="cell-sub">${safe(studentFor(charge.student_id)?.name)}</small></td>
      <td>${dateLabel(charge.due_on)}</td><td>${money(charge.amount)}</td><td>${money(balance)}</td>
      <td>${pill(!balance ? "Paid" : charge.due_on < model.today ? "Overdue" : "Due")}</td>
      ${finance() ? `<td>${balance ? action("Record payment", "fee-payment:" + charge.id, "plus") : "-"}</td>` : ""}</tr>`;
  }).join("");
  const chargeById = new Map(charges.map(charge => [charge.id, charge]));
  const payments = model.fee_payments.filter(payment => chargeById.has(payment.charge_id)).map(payment => `<tr>
    <td>${dateLabel(payment.paid_on)}</td><td>${safe(chargeById.get(payment.charge_id).description)}</td>
    <td>${money(payment.amount)}</td><td>${safe(payment.method)}</td>
    <td>${action("Receipt", "fee-receipt:" + payment.id, "book")}</td></tr>`).join("");
  return heading("Fees", "Charges, balances and recorded payments.",
    finance() ? action("New charge", "fee-new", "plus", "primary") : "") + feesSummary(charges) +
    panel("Fee charges", "", (finance() ? `<div class="filters">${select("Student", "student", [["", "All students"], ...studentChoices()],
      view.student, 'data-filter="student"')}</div>` : "") + table(["Charge", "Due on", "Amount", "Balance", "Status",
      ...(finance() ? ["Actions"] : [])], rows, "No charges yet.")) +
    panel("Payment history", "", table(["Date", "Charge", "Amount", "Method", "Receipt"], payments, "No payments recorded."), "", "stack-panel");
}

function feeEditor() {
  if (!model.students.length) return flash("Enroll a student before adding a charge.");
  openDialog("New fee charge", [
    select("Student", "student_id", studentChoices(), view.student),
    input("Charge description", "description", "", "text", "required maxlength=120"),
    input("Due date", "due_on", model.today, "date", "required"),
    input("Amount (INR)", "amount", "", "number", "required min=0.01 max=1000000 step=0.01"),
  ].join(""), "", data => saveEditor("fees", null, "Fee charge created.")({ ...data, amount: toPaise(data.amount) }));
}

function paymentEditor(id) {
  const charge = model.fee_charges.find(item => item.id === id);
  if (!charge) return;
  const balance = (charge.amount - paidFor(charge)) / 100;
  openDialog("Record payment", [
    input("Amount (INR)", "amount", balance, "number", `required min=0.01 max="${balance}" step=0.01`),
    input("Payment date", "paid_on", model.today, "date", `required max="${model.today}"`),
    select("Payment method", "method", ["Cash", "UPI", "Bank transfer", "Cheque"], "Cash"),
    input("Transaction reference (required except cash)", "reference", "", "text", "maxlength=100"),
  ].join(""), "", data => saveEditor("fees/" + id + "/payments", null, "Payment recorded.")({
    ...data, amount: toPaise(data.amount),
  }));
}

function printDocument(title, metadata, content = "") {
  openDialog(title, `<article class="print-document"><div class="print-brand">${logo()}</div><h2>${safe(title)}</h2>
    <dl class="profile-data">${Object.entries(metadata).map(([key, value]) =>
      `<div><dt>${safe(key)}</dt><dd>${safe(value)}</dd></div>`).join("")}</dl>${content}</article>`,
    action("Print", "print-document", "", "primary"));
}

function feeReceipt(id) {
  const payment = model.fee_payments.find(item => item.id === id);
  const charge = payment && model.fee_charges.find(item => item.id === payment.charge_id);
  if (!charge || !viewing(charge)) return;
  const student = studentFor(charge.student_id);
  printDocument("Fee receipt", { Receipt: "F-" + payment.id, Student: student?.name, Admission: student?.admission,
    Charge: charge.description, "Amount received": money(payment.amount), "Payment date": dateLabel(payment.paid_on),
    Method: payment.method, Reference: payment.reference || "-" });
}

function admissionsPage() {
  const rows = model.admissions.map(item => `<tr><td><strong>${safe(item.name)}</strong>
    <small class="cell-sub">${safe(item.guardian)} &middot; ${safe(item.phone)}</small></td>
    <td>${safe(item.class)}</td><td>${dateLabel(item.applied_on)}</td><td>${pill(item.status)}</td>
    <td><div class="row-actions">${item.status === "Pending" ? action("Enroll", "admission-enroll:" + item.id) +
      action("Decline", "admission-decline:" + item.id) : item.student_id ? action("Student record", "student-view:" + item.student_id) : "-"}</div></td></tr>`).join("");
  return heading("Admissions", "Review applications and enroll new students.",
    action("New application", "admission-new", "plus", "primary")) + panel("Application register",
    model.admissions.filter(item => item.status === "Pending").length + " pending",
    table(["Applicant", "Requested class", "Applied on", "Status", "Actions"], rows, "No applications yet."));
}

function admissionEditor() {
  openDialog("New application", [
    input("Student name", "name", "", "text", "required maxlength=120"),
    input("Date of birth", "dob", "", "date", `required max="${model.today}"`),
    select("Requested class", "class", model.classes, ""),
    input("Guardian name", "guardian", "", "text", "required maxlength=120"),
    input("Guardian email", "email", "", "email", "required maxlength=150"),
    input("Guardian phone", "phone", "", "tel", "required maxlength=30"),
    textarea("Notes", "notes", "", "maxlength=1200"),
  ].join(""), "", saveEditor("admissions", null, "Application saved."));
}

function decideAdmission(id, status) {
  const entry = model.admissions.find(item => item.id === id);
  if (!entry || entry.status !== "Pending") return;
  const enroll = status === "Enrolled";
  openDialog((enroll ? "Enroll " : "Decline application: ") + entry.name, enroll ? [
    input("Admission number", "admission", "", "text", "required maxlength=35"),
    select("Class", "class", model.classes, entry.class),
    input("Roll number", "roll", "", "number", "required min=1 max=999"),
    input("Address", "address", "", "text", "maxlength=300"),
  ].join("") : '<p class="wide">Decline this application? The application will remain in the register.</p>', "",
    data => saveEditor("admissions/" + id + "/decision", null, enroll ? "Student enrolled." : "Application declined.")({ ...data, status }),
    enroll ? "Enroll student" : "Decline application");
}

const weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const classOptions = () => leadership() ? model.classes : [model.user.scope];
const matchesClass = item => parent() ? item.class === selectedChild()?.class : !view.group || item.class === view.group;
const classFilter = () => leadership() ? `<div class="filters">${select("Class", "group",
  [["", "All classes"], ...model.classes], view.group, 'data-filter="group"')}</div>` : "";

function homeworkPage() {
  const rows = model.homework.filter(matchesClass).map(item => `<tr>
    <td><button class="record-link" type="button" data-action="homework-view:${item.id}"><strong>${safe(item.title)}</strong></button>
      <small class="cell-sub">${safe(item.subject)}</small></td><td>${safe(item.class)}</td>
    <td>${dateLabel(item.assigned_on)}</td><td>${dateLabel(item.due_on)}</td>
    ${parent() ? "" : `<td>${item.editable ? iconButton("Edit homework", "homework-edit:" + item.id, "edit") : "-"}</td>`}</tr>`).join("");
  return heading("Homework", "Class assignments and due dates.",
    parent() ? "" : action("Assign homework", "homework-edit", "plus", "primary")) +
    panel("Assignments", "", classFilter() + table(["Assignment", "Class", "Assigned on", "Due on",
      ...(parent() ? [] : ["Actions"])], rows, "No homework available."));
}

function showHomework(id) {
  const item = model.homework.find(row => row.id === id);
  if (!item) return;
  openDialog(item.title, `<p class="detail-meta">${safe(item.subject)} &middot; ${safe(item.class)}
    &middot; Due ${dateLabel(item.due_on)}</p><p class="detail-text">${safe(item.instructions)}</p>`,
    leadership() ? action("Delete", "homework-delete:" + id, "trash", "danger") : "");
}

function homeworkEditor(id) {
  const item = model.homework.find(row => row.id === id) || {};
  openDialog(id ? "Edit homework" : "Assign homework", [
    select("Class", "class", classOptions(), item.class || view.group),
    input("Subject", "subject", item.subject, "text", "required maxlength=80"),
    input("Title", "title", item.title, "text", "required maxlength=120"),
    input("Due date", "due_on", item.due_on || model.today, "date", `required min="${item.assigned_on || model.today}"`),
    textarea("Instructions", "instructions", item.instructions, "required maxlength=3000"),
  ].join(""), "", saveEditor("homework", id, "Homework saved."));
}

function timetablePage() {
  const rows = model.timetable.filter(matchesClass).map(item => `<tr><td><strong>${safe(item.subject)}</strong>
    <small class="cell-sub">${safe(item.class)}</small></td><td>${weekdays[item.weekday - 1]}</td>
    <td>${safe(item.start_at)} - ${safe(item.end_at)}</td><td>${safe(item.teacher || "-")}</td><td>${safe(item.room || "-")}</td>
    ${leadership() ? `<td><div class="row-actions">${iconButton("Edit period", "period-edit:" + item.id, "edit")}
    ${iconButton("Delete period", "period-delete:" + item.id, "trash")}</div></td>` : ""}</tr>`).join("");
  return heading("Timetable", "Weekly class schedule.",
    leadership() ? action("Add period", "period-edit", "plus", "primary") : "") +
    panel("Weekly periods", "", classFilter() + table(["Period", "Day", "Time (IST)", "Teacher", "Room",
      ...(leadership() ? ["Actions"] : [])], rows, "No periods scheduled."));
}

function periodEditor(id) {
  const item = model.timetable.find(row => row.id === id) || {};
  openDialog(id ? "Edit period" : "Add period", [
    select("Class", "class", model.classes, item.class || view.group),
    select("Day", "weekday", weekdays.map((day, i) => [i + 1, day]), item.weekday || 1),
    input("Start time", "start_at", item.start_at, "time", "required"),
    input("End time", "end_at", item.end_at, "time", "required"),
    input("Subject", "subject", item.subject, "text", "required maxlength=80"),
    input("Teacher", "teacher", item.teacher, "text", "maxlength=100"),
    input("Room", "room", item.room, "text", "maxlength=80"),
  ].join(""), "", saveEditor("timetable", id, "Timetable saved."));
}

function staffMaterialsPage() {
  const rows = model.materials.filter(matchesClass).map(item => `<tr>
    <td><strong>${safe(item.title)}</strong><small class="cell-sub">${safe(item.subject)}</small></td>
    <td>${safe(item.class)}</td><td>${dateLabel(item.added_on)}</td><td>${pill(item.published ? "Published" : "Draft")}
    ${item.reports && leadership() ? `<div class="cell-sub">${action("Review reports (" + item.reports + ")", "material-reports:" + item.id)}</div>` : ""}</td>
    <td>${item.editable ? `<div class="row-actions">
    ${iconButton("Edit material", "material-edit:" + item.id, "edit")}
    ${iconButton("Delete material", "material-delete:" + item.id, "trash")}</div>` : "-"}</td></tr>`).join("");
  return heading("Study Material", "Class notes, PDFs and resource links.",
    `<a class="btn outline" href="${studyLink()}">${icon("arrow")} Student view</a>` +
    action("Add material", "material-edit", "plus", "primary")) +
    panel("Resource library", "", classFilter() + table(["Material", "Class", "Added on", "Visibility", "Actions"], rows, "No material added."));
}

function materialEditor(id) {
  const item = model.materials.find(row => row.id === id) || {};
  openDialog(id ? "Edit study material" : "Add study material", [
    select("Class", "class", classOptions(), item.class || view.group),
    input("Subject", "subject", item.subject, "text", "required maxlength=80"),
    input("Title", "title", item.title, "text", "required maxlength=120"),
    select("Visibility", "visibility", ["Draft", "Published"], item.published ? "Published" : "Draft"),
    textarea("Notes", "body", item.body, "maxlength=12000"),
    `<div class="wide">${input("Resource link (HTTPS)", "link", item.link, "url", "maxlength=2000")}</div>`,
    '<label class="wide">PDF (up to 2 MB)<input name="pdf_upload" type="file" accept=".pdf,application/pdf"></label>',
    item.file_name ? `<label class="wide checkbox-label"><input name="remove_pdf" type="checkbox" value="yes"> Remove ${safe(item.file_name)}</label>` : "",
    '<div class="wide"><label class="checkbox-label"><input name="confirm_public" type="checkbox" value="yes"> This material can be shared publicly without a password.</label><a class="text-link" href="/privacy#publishing" target="_blank" rel="noopener">Publishing rules</a></div>',
  ].join(""), "", async data => {
    const file = data.pdf_upload;
    delete data.pdf_upload;
    if (file?.size) {
      if (file.size > 2 * 1024 * 1024) throw new Error("Choose a PDF no larger than 2 MB.");
      data.pdf = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",")[1]);
        reader.onerror = () => reject(new Error("Could not read the PDF."));
        reader.readAsDataURL(file);
      });
      data.file_name = file.name.slice(0, 100);
    }
    await saveEditor("materials", id, "Study material saved.")(data);
  });
}

async function attendanceAudit() {
  const day = view.day;
  const { changes } = await api("attendance/audit/" + day);
  openDialog("Attendance changes: " + dateLabel(day), table(["Student", "Previous", "New", "Changed by", "Time"],
    changes.map(row => `<tr><td>${safe(row.student)}</td><td>${safe(row.previous_status || "Unmarked")}</td>
      <td>${safe(row.status)}</td><td>${safe(row.actor)}</td><td>${how(row.changed_at, { hour: "numeric", minute: "2-digit", second: "2-digit" })}</td></tr>`).join(""),
    "No tracked changes for this date."));
  labelTableRows(editor);
}

function reportCard() {
  const published = filteredMarks().filter(item => item.published);
  if (!published.length) return;
  const choices = new Map();
  for (const mark of published) {
    const key = JSON.stringify([mark.student_id, mark.academic_year, mark.exam]);
    choices.set(key, [key, [studentFor(mark.student_id)?.name, yearLabel(mark.academic_year), mark.exam].join(" / ")]);
  }
  function show(key) {
    const [id, year, exam] = JSON.parse(key);
    const student = studentFor(id);
    const marks = published.filter(mark => mark.student_id === id && mark.academic_year === year && mark.exam === exam);
    printDocument("Report card", { Student: student.name, Admission: student.admission, "Academic year": yearLabel(year),
      Assessment: exam, "Class on assessment date": placementAt(student, marks[0].day)?.class || "-", Overall: average(marks) },
    table(["Subject", "Score", "Maximum", "Remarks"], marks.map(mark => `<tr><td>${safe(mark.subject)}</td>
      <td>${mark.score}</td><td>${mark.maximum}</td><td>${safe(mark.remarks || "-")}</td></tr>`).join(""), ""));
    labelTableRows(editor);
  }
  if (choices.size === 1) return show(choices.keys().next().value);
  openDialog("Select a report card", select("Published report", "report", [...choices.values()], "", "data-report-choice"),
    action("Open report", "report-preview", "book", "primary"));
  editor.reportPreview = () => show(editor.querySelector("[data-report-choice]").value);
}

function schoolSettingsPage() {
  const settings = model.workspace;
  const link = location.origin + location.pathname;
  return heading("School Settings", "Manage your school identity and academic structure.") +
    `<div class="settings-layout">
      ${panel("School profile", "", `<form id="workspace-form">
        <div class="dialog-body form-grid">
          ${input("School name", "name", settings.name, "text", "required maxlength=75")}
          ${input("City or location", "location", settings.location, "text", "maxlength=100")}
          ${input("Office email", "email", settings.email, "email", "maxlength=150")}
          ${input("Office phone", "phone", settings.phone, "tel", "maxlength=30")}
          ${textarea("Postal address", "address", settings.address, "maxlength=300")}
          ${input("Academic year", "academic_year", settings.academic_year, "text", "required maxlength=40")}
          ${select("Workspace theme", "theme", [["forest", "Forest"], ["ocean", "Ocean"], ["plum", "Plum"]], settings.theme)}
          ${textarea("Classes and sections, comma separated", "classes", settings.classes.join(", "), "required maxlength=700")}
          <div class="wide logo-field">
            <span class="logo-mark" id="logo-preview">${settings.logo ? `<img src="${safe(settings.logo)}" alt="">` : icon("school")}</span>
            <label>School logo (PNG, up to 60 KB)<input id="logo-file" type="file" accept="image/png"></label>
            <input type="hidden" name="logo" value="${safe(settings.logo)}">
            ${action("Remove", "remove-logo")}
          </div>
        </div>
        <p class="error dialog-error" role="alert"></p>
        <div class="panel-footer"><button type="submit" class="btn primary">${icon("check")} Save settings</button></div>
      </form>`)}
      ${panel("School access link", "Share this link with teachers and parents.", `<div class="settings-link">
        <input aria-label="School login link" readonly value="${safe(link)}">
        ${action("Copy link", "copy-workspace")}
      </div>`)}
    </div>`;
}

function openDialog(title, body, footer = "", submit = null, submitLabel = "Save changes") {
  editorAction = submit;
  editor.innerHTML = `<div class="dialog-head"><h2 id="dialog-title">${safe(title)}</h2>
    ${iconButton("Close dialog", "dialog-close", "close")}</div>
    ${submit ? `<form id="editor-form"><div class="dialog-body form-grid">${body}</div>
      <p class="error dialog-error" role="alert"></p><div class="dialog-footer">
      ${action("Cancel", "dialog-close")}<button class="btn primary" type="submit" ${readOnly ? "disabled" : ""}>${readOnly ? "Read-only demo" : safe(submitLabel)}</button></div></form>` :
    `<div class="dialog-body">${body}</div>${footer ? `<div class="dialog-footer">${footer}</div>` : ""}`}`;
  if (!editor.open) editor.showModal();
}

function saveEditor(path, id, label) {
  return async data => {
    await api(path + (id ? "/" + id : ""), id ? "PUT" : "POST", data);
    await refresh();
    flash(label);
  };
}

function studentEditor(id) {
  const student = studentFor(id) || {};
  openDialog(id ? "Edit student" : "Add student", [
    input("Full name", "name", student.name, "text", "required maxlength=120"),
    input("Admission number", "admission", student.admission, "text", "required maxlength=35"),
    select("Class", "class", model.classes, student.class),
    input("Roll number", "roll", student.roll, "number", "required min=1 max=999"),
    input("Date of birth", "dob", student.dob, "date", `required max="${model.today}"`),
    input("Enrollment date", "joined", student.joined || model.today, "date", `required max="${model.today}"`),
    input("Guardian name", "guardian", student.guardian, "text", "required maxlength=120"),
    input("Guardian email", "email", student.email, "email", "required maxlength=150"),
    input("Guardian phone", "phone", student.phone, "tel", "required maxlength=30"),
    input("Address", "address", student.address, "text", "maxlength=300"),
    textarea("Internal notes", "notes", student.notes, "maxlength=1200"),
  ].join(""), "", saveEditor("students", id, "Student record saved."));
}

function markEditor(id) {
  if (!model.students.length) return flash("Add a student before entering marks.");
  const mark = model.marks.find(item => item.id === id) || {};
  const students = (id ? model.students.filter(item => item.id === mark.student_id) : model.students)
    .map(item => [item.id, item.name + " (" + item.class + ")"]);
  openDialog(id ? "Edit marks" : "Add marks", [
    select("Student", "student_id", students, mark.student_id || view.student),
    input("Assessment", "exam", mark.exam || view.exam, "text", 'required maxlength=80 placeholder="e.g. Term 2"'),
    input("Subject", "subject", mark.subject, "text", "required maxlength=80"),
    input("Assessment date", "day", mark.day || model.today, "date", "required"),
    input("Score", "score", mark.score, "number", "required min=0 max=1000"),
    input("Maximum score", "maximum", mark.maximum || 100, "number", "required min=1 max=1000"),
    select("Visibility", "visibility", ["Draft", "Published"], mark.published ? "Published" : "Draft"),
    textarea("Teacher remarks", "remarks", mark.remarks, "maxlength=600"),
  ].join(""), "", saveEditor("marks", id, "Assessment result saved."));
}

function noticeEditor(id) {
  const notice = model.notices.find(item => item.id === id) || {};
  openDialog(id ? "Edit notice" : "New notice", [
    `<div class="wide">${input("Title", "title", notice.title, "text", "required maxlength=120")}</div>`,
    select("Category", "tag", noticeTypes, notice.tag || "General"),
    select("Audience", "audience", Object.entries(audience), notice.audience),
    textarea("Notice details", "details", notice.details, "required maxlength=3000"),
  ].join(""), "", saveEditor("notices", id, id ? "Notice updated." : "Notice posted."), id ? "Save changes" : "Post notice");
}

function eventEditor(id, day = model.today) {
  const event = model.events.find(item => item.id === id) || {};
  openDialog(id ? "Edit event" : "Add calendar event", [
    input("Title", "title", event.title, "text", "required maxlength=120"),
    select("Category", "type", eventTypes, event.type || "Activity"),
    input("Start date", "start", event.start || day, "date", "required"),
    input("End date", "end", event.end || day, "date", "required"),
    `<div class="wide">${input("Location (optional)", "location", event.location, "text", "maxlength=120")}</div>`,
    textarea("Event details", "details", event.details, "required maxlength=3000"),
  ].join(""), "", saveEditor("events", id, "Calendar event saved."));
}

function showNotice(id) {
  const notice = model.notices.find(item => item.id === id);
  openDialog(notice.title, `<div class="detail-meta">${pill(notice.tag)}<span>${dateLabel(notice.day)} &middot; ${safe(notice.author)}</span></div>
    <p class="detail-text">${safe(notice.details)}</p>`,
  leadership() ? action("Delete", "delete-notice:" + id, "trash", "danger") + action("Edit notice", "notice-edit:" + id, "edit") : "");
}

function showEvent(id) {
  const event = model.events.find(item => item.id === id);
  openDialog(event.title, `<div class="detail-meta">${pill(event.type)}<span>${safe(rangeLabel(event))}</span></div>
    ${event.location ? `<p><strong>Location</strong> &middot; ${safe(event.location)}</p>` : ""}
    <p class="detail-text">${safe(event.details)}</p>`,
  leadership() ? action("Delete", "delete-event:" + id, "trash", "danger") + action("Edit event", "event-edit:" + id, "edit") : "");
}

function showDay(day) {
  openDialog(fullDate(day), eventList(model.events.filter(event => event.start <= day && event.end >= day)),
    leadership() ? action("Add event", "event-new-day:" + day, "plus", "primary") : "");
}

function accountEditor() {
  openDialog("Create account", [
    input("Full name", "name", "", "text", "required maxlength=120"),
    input("Sign-in email", "email", "", "email", "required maxlength=150"),
    select("Role", "role", Object.entries(roles).filter(([role]) => role !== "admin"), "teacher"),
    `<div id="teacher-scope">${select("Assigned class", "class", model.classes, "")}</div>`,
    `<div id="parent-scope" class="wide" hidden>${childOptions()}</div>`,
    `<div class="wide">${input("Temporary password", "password", "", "password", "required minlength=12 maxlength=128 autocomplete=new-password")}</div>`,
  ].join(""), "", saveEditor("accounts", null, "Account created."), "Create account");
}

function studentChoices() {
  return model.students.map(item => [item.id, item.name + " (" + item.class + ")"]);
}

function childOptions(selected = []) {
  return `<fieldset class="child-list"><legend>Linked children</legend>${model.students.length ? model.students.map(item =>
    `<label><input type="checkbox" name="student_ids" value="${item.id}" ${selected.includes(item.id) ? "checked" : ""}>
    ${safe(item.name)} &middot; ${safe(item.class)} / ${safe(item.admission)}</label>`).join("") : empty("No enrolled students.")}</fieldset>`;
}

function editChildren(id) {
  const account = model.accounts.find(item => item.id === Number(id) && item.role === "parent");
  if (!account) return;
  openDialog("Linked children: " + account.name, `<div class="wide">${childOptions(account.student_ids)}</div>`, "",
    saveEditor("accounts/" + account.id, "children", "Parent access updated."));
}

function passwordEditor(id) {
  const account = model.accounts?.find(item => item.id === id);
  openDialog(account ? "Reset password for " + account.name : "Change your password", [
    account ? "" : `<div class="wide">${input("Current password", "current", "", "password", "required autocomplete=current-password")}</div>`,
    `<div class="wide">${input("New password", "password", "", "password", "required minlength=12 maxlength=128 autocomplete=new-password")}</div>`,
  ].join(""), "", async data => {
    await api(account ? "accounts/" + id + "/password" : "password", "POST", data);
    if (account) flash("Password reset.");
    else {
      stopLiveUpdates();
      attendanceDrafts.clear();
      model = null;
      renderLogin("Password changed. Sign in with your new password.");
    }
  }, account ? "Reset password" : "Change password");
}

function confirmDelete(path, id, noun) {
  openDialog("Delete " + noun + "?", `<p class="wide">This ${noun} will be removed from the portal.</p>`, "", async () => {
    await api(path + "/" + id, "DELETE");
    await refresh();
    flash(noun[0].toUpperCase() + noun.slice(1) + " deleted.");
  }, "Delete");
}

function exportMarks() {
  const cell = value => '"' + String(value ?? "").replace(/^[=+\-@\t\r\n]/, char => "'" + char).replaceAll('"', '""') + '"';
  const rows = filteredMarks().map(mark => [
    studentFor(mark.student_id)?.name, mark.exam, mark.subject, mark.score, mark.maximum, mark.day,
    mark.published ? "Published" : "Draft", mark.remarks,
  ]);
  const data = [["Student", "Assessment", "Subject", "Score", "Maximum", "Date", "Status", "Remarks"], ...rows]
    .map(row => row.map(cell).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob([data], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "cedar-grove-marksheet.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function signIn(data) {
  try {
    await api("login", "POST", data);
    await refresh();
    if (location.hash) navigate();
    startLiveUpdates();
  } catch (error) {
    document.querySelector("#login-error").textContent = error.message;
  }
}

function signOut() {
  stopLiveUpdates();
  attendanceDrafts.clear();
  model = null;
  Object.assign(view, { page: "dashboard", group: "", query: "", day: "", month: "", student: "", exam: "", year: "", child: "" });
  history.replaceState(null, "", location.pathname);
  renderLogin();
}

const actions = {
  menu: () => {
    const expanded = document.querySelector(".shell").classList.toggle("menu-open");
    document.querySelector(".scrim").hidden = !expanded;
    for (const toggle of document.querySelectorAll("[data-action=menu][aria-expanded]")) {
      toggle.setAttribute("aria-expanded", expanded);
    }
  },
  "remove-logo": () => {
    const form = document.querySelector("#workspace-form");
    form.elements.logo.value = "";
    document.querySelector("#logo-file").value = "";
    document.querySelector("#logo-preview").innerHTML = icon("school");
  },
  "copy-workspace": async () => {
    const link = document.querySelector(".settings-link input");
    if (!navigator.clipboard) { link.select(); return; }
    await navigator.clipboard.writeText(link.value);
    flash("School link copied.");
  },
  logout: async () => { await api("logout", "POST"); signOut(); },
  password: () => passwordEditor(),
  reset: id => passwordEditor(Number(id)),
  "dialog-close": () => editor.close(),
  "student-view": id => {
    const student = studentFor(id);
    openDialog("Student profile", profile(student), leadership() ? action("Edit student", "student-edit:" + id, "edit") : "");
  },
  "student-edit": id => studentEditor(Number(id)),
  "mark-edit": id => markEditor(Number(id)),
  "notice-view": id => showNotice(Number(id)),
  "notice-edit": id => noticeEditor(Number(id)),
  "event-view": id => showEvent(Number(id)),
  "event-edit": id => eventEditor(Number(id)),
  "event-new-day": day => eventEditor(null, day),
  "delete-notice": id => confirmDelete("notices", id, "notice"),
  "delete-event": id => confirmDelete("events", id, "event"),
  "account-edit": accountEditor,
  "account-children": editChildren,
  "attendance-audit": attendanceAudit,
  "report-card": reportCard,
  "report-preview": () => editor.reportPreview?.(),
  "print-document": () => window.print(),
  "admission-new": admissionEditor,
  "admission-enroll": id => decideAdmission(Number(id), "Enrolled"),
  "admission-decline": id => decideAdmission(Number(id), "Declined"),
  "fee-new": feeEditor,
  "fee-payment": id => paymentEditor(Number(id)),
  "fee-receipt": id => feeReceipt(Number(id)),
  "homework-edit": id => homeworkEditor(Number(id)),
  "homework-view": id => showHomework(Number(id)),
  "homework-delete": id => confirmDelete("homework", id, "assignment"),
  "period-edit": id => periodEditor(Number(id)),
  "period-delete": id => confirmDelete("timetable", id, "period"),
  "material-edit": id => materialEditor(Number(id)),
  "material-delete": id => confirmDelete("materials", id, "resource"),
  "material-reports": async id => {
    const item = model.materials.find(row => row.id === Number(id));
    if (!item) return;
    const { reports } = await api("materials/" + id + "/reports");
    openDialog("Reports: " + item.title, table(["Category", "Reason", "Date"], reports.map(report =>
      `<tr><td>${safe(report.kind)}</td><td>${safe(report.reason)}</td><td>${dateLabel(report.reported_on)}</td></tr>`).join(""),
    "No reports."), item.published ? action("Unpublish", "material-unpublish:" + id) : "");
    labelTableRows(editor);
  },
  "material-unpublish": async id => {
    await api("materials/" + id + "/unpublish", "POST");
    editor.close();
    await refresh();
    flash("Material unpublished.");
  },
  day: showDay,
  "export-marks": exportMarks,
  "month-today": () => { view.month = model.today.slice(0, 7) + "-01"; render(); },
  "month-prev": () => stepMonth(-1),
  "month-next": () => stepMonth(1),
  "attendance-prev": () => stepAttendanceDay(-1),
  "attendance-next": () => stepAttendanceDay(1),
  "attendance-today": async () => {
    if (savingAttendance) return;
    await refresh();
    setAttendanceDay(model.today);
  },
  "all-present": () => {
    if (savingAttendance) return;
    for (const control of document.querySelectorAll("#attendance-form select")) {
      if (control.value) continue;
      control.value = "Present";
      recordAttendanceDraft(control);
    }
  },
  read: async id => { await api("notifications/read", "POST", { id: Number(id) }); await refresh(); },
  "read-all": async () => { await api("notifications/read", "POST"); await refresh(); },
};

function stepMonth(direction) {
  const [year, month] = view.month.split("-").map(Number);
  view.month = dateKey(new Date(year, month - 1 + direction, 1));
  render();
}

document.addEventListener("click", async event => {
  const button = event.target.closest("[data-action]");
  if (!button) {
    if (event.target.closest(".nav-link[href]") && document.querySelector(".menu-open")) actions.menu();
    return;
  }
  const [name, arg] = button.dataset.action.split(":");
  try {
    if (name.startsWith("demo-")) {
      const role = name.slice(5);
      const form = document.querySelector("#login-form");
      form.elements.email.value = role + "@cedargrove.school";
      form.elements.password.value = "CedarDemo!26";
      form.requestSubmit();
    } else if (Object.hasOwn(actions, name)) {
      await actions[name](arg);
    }
  } catch (error) {
    showError(error);
  }
});

document.addEventListener("submit", async event => {
  const form = event.target;
  event.preventDefault();
  const fields = new FormData(form);
  const data = Object.fromEntries(fields);
  if (form.querySelector("[name=student_ids]")) data.student_ids = fields.getAll("student_ids");
  const submit = form.querySelector('[type="submit"]');
  if (submit?.disabled) return;
  if (submit) submit.disabled = true;
  try {
    if (form.id === "login-form") {
      await signIn(data);
    } else if (form.id === "editor-form") {
      form.querySelector(".error").textContent = "";
      await editorAction(data);
      editor.close();
    } else if (form.id === "workspace-form") {
      form.querySelector(".error").textContent = "";
      await api("workspace", "PUT", data);
      await refresh();
      flash("School settings saved.");
    } else if (form.id === "attendance-form") {
      if (savingAttendance || readOnly) return;
      const day = form.dataset.day;
      const changes = attendanceDrafts.get(day);
      const entries = [...form.querySelectorAll("select")].map(control => changes?.get(Number(control.name.slice(8))))
        .filter(Boolean);
      if (!entries.length) return flash("No attendance changes to save.");
      savingAttendance = true;
      for (const control of form.querySelectorAll("select")) control.disabled = true;
      try {
        await api("attendance", "POST", { day, entries });
        for (const entry of entries) changes.delete(entry.student_id);
        if (!changes.size) attendanceDrafts.delete(day);
        await refresh();
        flash("Attendance saved for " + dateLabel(day) + ".");
      } catch (error) {
        if (error.status === 409) {
          await refresh();
          const saved = new Map(model.attendance.filter(item => item.day === day).map(item => [item.student_id, item.status]));
          for (const entry of entries) {
            if ((saved.get(entry.student_id) || null) !== entry.previous_status) changes.delete(entry.student_id);
          }
          if (!changes.size) attendanceDrafts.delete(day);
          flash("Register refreshed. Conflicting edits were cleared. Review the saved records before trying again.");
        } else throw error;
      } finally {
        savingAttendance = false;
        if (view.page === "attendance" && model) render();
      }
    }
  } catch (error) {
    if (["editor-form", "workspace-form"].includes(form.id) && error.status !== 401) form.querySelector(".error").textContent = error.message;
    else showError(error);
  } finally {
    if (submit) submit.disabled = false;
  }
});

document.addEventListener("input", event => {
  if (event.target.dataset.filter === "query") {
    view.query = event.target.value;
    document.querySelector("#student-rows").innerHTML = studentRows();
    labelTableRows(app);
  }
});

document.addEventListener("change", event => {
  if (event.target.form?.id === "attendance-form" && event.target.matches("select")) {
    recordAttendanceDraft(event.target);
  }
  if (event.target.id === "logo-file") {
    const file = event.target.files[0];
    if (!file) return;
    if (file.type !== "image/png" || file.size > 60 * 1024) {
      event.target.value = "";
      flash("Choose a PNG logo up to 60 KB.");
      return;
    }
    const form = event.target.form;
    const reader = new FileReader();
    reader.onload = () => {
      if (!form.isConnected || event.target.files[0] !== file) return;
      form.elements.logo.value = reader.result;
      document.querySelector("#logo-preview").innerHTML = `<img src="${safe(reader.result)}" alt="">`;
    };
    reader.readAsDataURL(file);
  }
  const field = event.target.dataset.filter;
  if (field && field !== "query") {
    if (field === "day" && (!event.target.value || savingAttendance || event.target.value > model.today)) {
      event.target.value = view.day;
      return;
    }
    view[field] = event.target.value;
    render();
  }
  if (event.target.name === "role" && event.target.form?.id === "editor-form") {
    document.querySelector("#teacher-scope").hidden = event.target.value !== "teacher";
    document.querySelector("#parent-scope").hidden = event.target.value !== "parent";
  }
});

window.addEventListener("hashchange", navigate);
setInterval(syncReadOnlyPage, 30000);
window.addEventListener("pagehide", stopLiveUpdates);
window.addEventListener("pageshow", event => { if (event.persisted && model) startLiveUpdates(); });

async function start() {
  try {
    const config = await api("config");
    demo = config.demo;
    readOnly = Boolean(config.read_only);
    applyWorkspace(config.workspace);
    await refresh();
    if (location.hash) navigate();
    startLiveUpdates();
  } catch (error) {
    renderLogin(error.status === 401 ? "" : error.message, error.status === 404 || error.status === 503);
  }
}

start();
