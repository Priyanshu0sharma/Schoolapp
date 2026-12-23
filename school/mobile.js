const picker = document.getElementById("school-picker");
const error = document.getElementById("school-picker-error");
try { picker.elements.school.value = localStorage.getItem("campusdesk.school") || ""; } catch {}

function schoolCode(value) {
  if (/^[a-z][a-z0-9-]{1,38}[a-z0-9]$/i.test(value)) return value.toLowerCase();
  try {
    const url = new URL(value);
    if (url.origin !== location.origin) return "";
    return url.pathname.match(/^\/s\/([a-z][a-z0-9-]{1,38}[a-z0-9])(?:\/study)?\/?$/)?.[1] || "";
  } catch {
    return "";
  }
}

picker.addEventListener("submit", event => {
  event.preventDefault();
  const code = schoolCode(picker.elements.school.value.trim());
  if (!code || code === "platform-internal") {
    error.textContent = "Enter the school code or CampusDesk link provided by your school.";
    return;
  }
  error.textContent = "";
  try { localStorage.setItem("campusdesk.school", code); } catch {}
  location.assign("/s/" + code + (event.submitter?.value === "study" ? "/study" : ""));
});

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/offline-worker.js").catch(() => {});
