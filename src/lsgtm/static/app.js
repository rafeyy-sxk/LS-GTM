import { createLeadDetail } from "./lead-detail.js";

const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
const stages = ["new", "researching", "qualified", "proposal", "won", "lost"];
const state = { page: 1, pageSize: 25, total: 0, selectedLeadId: null, searchTimer: null };
let openLead;
const elements = {
  companyCount: document.querySelector("#company-count"),
  leadCount: document.querySelector("#lead-count"),
  draftCount: document.querySelector("#draft-count"),
  qualifiedCount: document.querySelector("#qualified-count"),
  leadTotal: document.querySelector("#lead-total"),
  leadRows: document.querySelector("#lead-rows"),
  draftList: document.querySelector("#draft-list"),
  detail: document.querySelector("#lead-detail"),
  status: document.querySelector("#status-message"),
  search: document.querySelector("#search-input"),
  stage: document.querySelector("#stage-filter"),
  qualification: document.querySelector("#qualification-filter"),
  pageLabel: document.querySelector("#page-label"),
  previous: document.querySelector("#previous-page"),
  next: document.querySelector("#next-page"),
};

function node(tag, text = "", className = "") {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function labelFor(value) {
  return value ? value.replaceAll("_", " ") : "—";
}

function setStatus(message, isError = false) {
  elements.status.textContent = message;
  elements.status.classList.toggle("error", isError);
}

async function request(path, options = {}) {
  const headers = { Accept: "application/json", ...options.headers };
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    headers["X-LSGTM-CSRF"] = csrfToken;
  }
  const response = await fetch(path, { ...options, headers });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Request failed (${response.status}).`);
  return result;
}

async function refreshSummary() {
  const summary = await request("/api/summary");
  elements.companyCount.textContent = summary.company_count;
  elements.leadCount.textContent = summary.lead_count;
  elements.draftCount.textContent = summary.pending_drafts;
  elements.qualifiedCount.textContent = summary.stage_counts.qualified || 0;
}

function leadQuery() {
  const params = new URLSearchParams({
    page: state.page,
    page_size: state.pageSize,
  });
  if (elements.search.value.trim()) params.set("q", elements.search.value.trim());
  if (elements.stage.value) params.set("stage", elements.stage.value);
  if (elements.qualification.value) params.set("qualification", elements.qualification.value);
  return `/api/leads?${params}`;
}

async function refreshLeads() {
  const result = await request(leadQuery());
  state.total = result.total;
  elements.leadTotal.textContent = `${result.total} total`;
  elements.pageLabel.textContent = result.total
    ? `Page ${result.page} of ${Math.ceil(result.total / result.page_size)}`
    : "No results";
  elements.previous.disabled = result.page <= 1;
  elements.next.disabled = result.page * result.page_size >= result.total;
  elements.leadRows.replaceChildren();
  if (!result.leads.length) {
    const row = node("tr");
    const cell = node("td", "No leads match these filters.", "empty-state");
    cell.colSpan = 5;
    row.append(cell);
    elements.leadRows.append(row);
    return;
  }
  for (const lead of result.leads) {
    const row = node("tr");
    const identity = node("td");
    identity.append(node("span", lead.contact_name, "lead-name"));
    identity.append(node("span", lead.company_name, "lead-company"));
    row.append(identity, node("td", lead.service_interest));
    const stage = node("td");
    stage.append(node("span", labelFor(lead.stage), "pill pill-gray"));
    row.append(stage);
    const fit = node("td");
    const fitClass = lead.qualification === "qualified" ? "pill-green"
      : lead.qualification === "not_fit" ? "pill-amber" : "pill-gray";
    fit.append(node("span", labelFor(lead.qualification), `pill ${fitClass}`));
    row.append(fit);
    const action = node("td");
    const open = node("button", "Open", "button button-quiet");
    open.type = "button";
    open.addEventListener("click", () => openLead(lead.id));
    action.append(open);
    row.append(action);
    elements.leadRows.append(row);
  }
}

async function renderDrafts() {
  const drafts = await request("/api/drafts?status=pending_review");
  elements.draftList.replaceChildren();
  if (!drafts.length) {
    elements.draftList.append(node("p", "No drafts waiting for review.", "empty-state"));
    return;
  }
  for (const draft of drafts) {
    const card = node("article", "", "draft-card");
    card.append(node("h3", `${labelFor(draft.channel)} draft · Lead ${draft.lead_id}`));
    const open = node("button", "Open lead", "button button-quiet");
    open.type = "button";
    open.addEventListener("click", () => openLead(draft.lead_id));
    card.append(open);
    card.append(node("p", draft.body, "draft-preview"));
    const form = node("form", "", "draft-actions");
    const noteLabel = node("label", "Review note (optional)");
    const note = node("textarea");
    note.name = "note";
    note.required = false;
    noteLabel.append(note);
    const approve = node("button", "Approve", "button button-primary");
    approve.type = "submit";
    approve.dataset.decision = "approved";
    const reject = node("button", "Reject", "button button-danger");
    reject.type = "submit";
    reject.dataset.decision = "rejected";
    form.append(noteLabel, approve, reject);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const decision = event.submitter?.dataset.decision;
      if (!decision) return;
      try {
        const values = new FormData(form);
        await request(`/api/drafts/${draft.id}/review`, {
          method: "POST",
          body: JSON.stringify({ decision, note: values.get("note") }),
        });
        await refreshAll(state.selectedLeadId);
        setStatus(`Draft ${decision}. No message was sent.`);
      } catch (error) {
        setStatus(error.message, true);
      }
    });
    card.append(form);
    elements.draftList.append(card);
  }
}

async function refreshAll(leadId = null) {
  await Promise.all([refreshSummary(), refreshLeads(), renderDrafts()]);
  if (leadId) await openLead(leadId);
}

function initializeFilters() {
  for (const stage of stages) {
    const option = node("option", labelFor(stage));
    option.value = stage;
    elements.stage.append(option);
  }
}

openLead = createLeadDetail({
  request,
  refreshAll,
  setStatus,
  detail: elements.detail,
  state,
});

document.querySelector("#new-lead-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const payload = Object.fromEntries(new FormData(form).entries());
  try {
    const result = await request("/api/leads", { method: "POST", body: JSON.stringify(payload) });
    form.reset();
    state.page = 1;
    await refreshAll(result.lead_id);
    setStatus("Lead added to your local CRM.");
  } catch (error) {
    setStatus(error.message, true);
  }
});

for (const filter of [elements.stage, elements.qualification]) {
  filter.addEventListener("change", () => { state.page = 1; refreshLeads().catch((error) => setStatus(error.message, true)); });
}
elements.search.addEventListener("input", () => {
  clearTimeout(state.searchTimer);
  state.searchTimer = setTimeout(() => {
    state.page = 1;
    refreshLeads().catch((error) => setStatus(error.message, true));
  }, 180);
});
elements.previous.addEventListener("click", () => {
  if (state.page > 1) {
    state.page -= 1;
    refreshLeads().catch((error) => setStatus(error.message, true));
  }
});
elements.next.addEventListener("click", () => {
  if (state.page * state.pageSize < state.total) {
    state.page += 1;
    refreshLeads().catch((error) => setStatus(error.message, true));
  }
});

initializeFilters();
refreshAll().catch((error) => setStatus(error.message, true));
