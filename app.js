const byId = (id) => document.getElementById(id);
const pair = byId("pair");
const exportForm = byId("export");
const installation = byId("installation");
const start = byId("start");
const end = byId("end");
const address = byId("address");
const discoverButton = byId("discover-button");
const discoveredCic = byId("discovered-cic");
const progress = byId("progress");
const error = byId("error");
const dateFormat = new Intl.DateTimeFormat("nl-NL", { dateStyle: "medium", timeZone: "UTC" });
let csrf;
let pending = false;
let lastStatus;
let lastInstallations = "";
let lastDiscovery;

function alert(text) {
  error.textContent = text;
  error.hidden = !text;
}

function defaultDates(today) {
  const yesterday = new Date(today + "T00:00:00Z");
  yesterday.setUTCDate(yesterday.getUTCDate() - 1);
  end.value = yesterday.toISOString().slice(0, 10);
  const earliest = installation.selectedOptions[0]?.dataset.from;
  if (earliest && earliest <= end.value) {
    start.value = earliest;
  } else {
    yesterday.setUTCDate(yesterday.getUTCDate() - 29);
    start.value = yesterday.toISOString().slice(0, 10);
  }
}

function renderDiscovery(status) {
  discoverButton.hidden = !Object.hasOwn(status, "discovered_cics");
  const encoded = JSON.stringify(status.discovered_cics);
  if (encoded === lastDiscovery) return;
  lastDiscovery = encoded;
  const devices = status.discovered_cics || [];
  byId("discovery-choices").hidden = devices.length < 2;
  if (devices.length === 1) {
    address.value = devices[0].id;
  } else if (devices.length > 1) {
    discoveredCic.replaceChildren(
      new Option("Kies je CiC", "", true, true),
      ...devices.map((device) => new Option(`${device.id} · ${device.address}`, device.id)),
    );
  }
}

function render(status) {
  lastStatus = status;
  csrf = status.csrf;
  const paired = status.installations.length > 0;
  pair.hidden = paired;
  byId("paired").hidden = !paired;
  byId("period").hidden = !paired;
  for (const control of [installation, start, end, address, discoverButton, discoveredCic, byId("pair-button"),
                         byId("export-button"), byId("reset")]) {
    control.disabled = pending || status.busy;
  }
  progress.hidden = !status.message || (!status.busy && (paired || status.export));
  if (progress.textContent !== status.message) progress.textContent = status.message;
  progress.classList.toggle("attention", status.waiting_for_button);
  if (error.textContent !== status.error) alert(status.error);
  renderDiscovery(status);

  const encoded = JSON.stringify(status.installations);
  if (encoded !== lastInstallations) {
    lastInstallations = encoded;
    const options = [];
    if (status.installations.length > 1) {
      const choice = new Option("Kies je installatie", "", true, true);
      choice.disabled = true;
      options.push(choice);
    }
    for (const item of status.installations) {
      const label = item.label === item.id ? item.label : `${item.label} · ${item.id}`;
      const option = new Option(label, item.id);
      option.dataset.from = item.insights_from || "";
      options.push(option);
    }
    installation.replaceChildren(...options);
    if (status.export) {
      installation.value = status.export.installation.id;
      start.value = status.export.start;
      end.value = status.export.end;
    } else {
      defaultDates(status.today);
    }
  }
  start.max = end.max = status.today;
  const download = status.export;
  byId("result").hidden = !download;
  if (download) {
    const range = dateFormat.formatRange(new Date(download.start + "T00:00:00Z"), new Date(download.end + "T00:00:00Z"));
    byId("export-range").textContent = `${download.installation.label} · ${range}`;
    const missing = download.missing_days.length;
    const dayCount = (count) => `${count} ${count === 1 ? "dag" : "dagen"}`;
    byId("summary").textContent = `${dayCount(download.days)} gevonden · ${dayCount(missing)} zonder volledig dagtotaal`;
    byId("missing").hidden = !missing;
    byId("missing-dates").textContent = download.missing_days.join(", ");
  }
}

async function refresh() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) throw new Error();
    render(await response.json());
  } catch {
    alert("De lokale importer is niet bereikbaar. Controleer of hij nog draait.");
  }
}

async function submit(action, values) {
  if (pending || !csrf || lastStatus?.busy) return;
  pending = true;
  render(lastStatus);
  let message = "";
  try {
    const response = await fetch(`/api/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Importer-CSRF": csrf },
      body: JSON.stringify(values),
    });
    if (!response.ok) message = (await response.json()).error;
  } catch {
    message = "De aanvraag kon niet worden verstuurd. Probeer het opnieuw.";
  } finally {
    pending = false;
    await refresh();
    if (message) alert(message);
  }
}

pair.addEventListener("submit", (event) => {
  event.preventDefault();
  submit("pair", Object.fromEntries(new FormData(pair)));
});
exportForm.addEventListener("submit", (event) => {
  event.preventDefault();
  submit("export", Object.fromEntries(new FormData(exportForm)));
});
installation.addEventListener("change", () => defaultDates(lastStatus.today));
discoverButton.addEventListener("click", () => submit("discover", {}));
discoveredCic.addEventListener("change", () => {
  if (discoveredCic.value) address.value = discoveredCic.value;
});
byId("reset").addEventListener("click", () => submit("reset", {}));

async function watch() {
  if (!pending && (!lastStatus || lastStatus.busy)) await refresh();
  setTimeout(watch, 650);
}
watch();
