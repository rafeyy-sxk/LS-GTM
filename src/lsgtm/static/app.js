import { createLeadDetail } from "./lead-detail.js";

const csrfToken = document.querySelector('meta[name="csrf-token"]').content;
const stages = ["new", "researching", "qualified", "proposal", "won", "lost"];
const state = { page: 1, pageSize: 25, total: 0, selectedLeadId: null, searchTimer: null };
let openLead;

const elements = {
  alertBanner: document.querySelector("#alert-banner"),
  companyCount: document.querySelector("#company-count"),
  leadCount: document.querySelector("#lead-count"),
  signalCount: document.querySelector("#signal-count"),
  draftCount: document.querySelector("#draft-count"),
  qualifiedCount: document.querySelector("#qualified-count"),
  leadTotal: document.querySelector("#lead-total"),
  leadRows: document.querySelector("#lead-rows"),
  signalRows: document.querySelector("#signal-rows"),
  signalSource: document.querySelector("#signal-source-filter"),
  signalQualifiedOnly: document.querySelector("#signal-qualified-only"),
  keywordChips: document.querySelector("#keyword-chips"),
  integrationList: document.querySelector("#integration-list"),
  domainHealthList: document.querySelector("#domain-health-list"),
  draftList: document.querySelector("#draft-list"),
  detail: document.querySelector("#lead-detail"),
  status: document.querySelector("#status-message"),
  search: document.querySelector("#search-input"),
  stage: document.querySelector("#stage-filter"),
  qualification: document.querySelector("#qualification-filter"),
  pageLabel: document.querySelector("#page-label"),
  previous: document.querySelector("#previous-page"),
  next: document.querySelector("#next-page"),
  statusBadge: document.querySelector("#status-badge-text"),
  outboxList: document.querySelector("#outbox-list"),
  replyList: document.querySelector("#reply-list"),
  outreachMode: document.querySelector("#control-outreach-mode"),
  discoveryStatus: document.querySelector("#control-discovery-status"),
  budget: document.querySelector("#control-budget"),
  inboxCap: document.querySelector("#control-inbox-cap"),
  cooldown: document.querySelector("#control-cooldown"),
  suppressed: document.querySelector("#control-suppressed"),
};

function node(tag, text = "", className = "") {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function labelFor(value) {
  return value ? String(value).replaceAll("_", " ") : "—";
}

function setStatus(message, isError = false) {
  elements.status.textContent = message;
  elements.status.classList.toggle("error", isError);
}

async function request(path, options = {}) {
  const headers = { Accept: "application/json", ...options.headers };
  if (options.body !== undefined || options.method === "DELETE") {
    headers["X-LSGTM-CSRF"] = csrfToken;
  }
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  const token = sessionStorage.getItem("lsgtm.idToken");
  if (token) headers.Authorization = `Bearer ${token}`;
  const apiBase = (window.LSGTM_CONFIG && window.LSGTM_CONFIG.apiBase) || "";
  const response = await fetch(`${apiBase}${path}`, { ...options, headers });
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

  const controls = summary.controls || {};
  const budget = summary.budget || {};
  elements.statusBadge.textContent = summary.status_badge || "Draft only · human approval required";
  elements.outreachMode.textContent = controls.outreach_mode || "DRAFT_ONLY";
  elements.discoveryStatus.textContent = controls.discovery_enabled ? "Running hourly" : "Paused (safety brake)";
  elements.budget.textContent = `$${Number(budget.daily_spend_usd || 0).toFixed(2)} / $${Number(budget.budget_cap_usd || 5).toFixed(2)}`;
  elements.inboxCap.textContent = `${controls.sends_per_inbox_min || 25}–${controls.sends_per_inbox_max || 30} / day`;
  elements.cooldown.textContent = `${controls.reaudit_cooldown_days || 75} days`;
  elements.suppressed.textContent = `${summary.suppressed_count || 0} blocked`;

  const unackAlerts = (summary.alerts || []).filter((item) => !item.acknowledged);
  if (unackAlerts.length) {
    elements.alertBanner.hidden = false;
    elements.alertBanner.textContent = unackAlerts[0].message;
  } else {
    elements.alertBanner.hidden = true;
    elements.alertBanner.textContent = "";
  }
}

async function refreshKeywords() {
  const keywords = await request("/api/keywords");
  elements.keywordChips.replaceChildren();
  if (!keywords.length) {
    elements.keywordChips.append(node("span", "Using default niche keywords (voice ai, sms ai, crm automation).", "muted"));
    return;
  }
  for (const item of keywords) {
    const chip = node("span", "", "chip");
    chip.append(node("span", item.keyword));
    const remove = node("button", "×");
    remove.type = "button";
    remove.setAttribute("aria-label", `Remove ${item.keyword}`);
    remove.addEventListener("click", async () => {
      try {
        await request(`/api/keywords/${item.id}`, { method: "DELETE" });
        await refreshKeywords();
        setStatus(`Removed keyword "${item.keyword}".`);
      } catch (error) {
        setStatus(error.message, true);
      }
    });
    chip.append(remove);
    elements.keywordChips.append(chip);
  }
}

async function refreshSignals() {
  const params = new URLSearchParams();
  if (elements.signalSource.value) params.set("source", elements.signalSource.value);
  if (elements.signalQualifiedOnly.checked) params.set("qualified_only", "true");
  const signals = await request(`/api/signals?${params}`);
  const qualifiedCount = signals.filter((s) => s.audit_passed).length;
  elements.signalCount.textContent = qualifiedCount;
  elements.signalRows.replaceChildren();
  if (!signals.length) {
    const row = node("tr");
    const cell = node("td", "No buying signals yet. Add niche keywords or pull from Hacker News.", "empty-state");
    cell.colSpan = 6;
    row.append(cell);
    elements.signalRows.append(row);
    return;
  }
  for (const signal of signals) {
    const row = node("tr");
    const titleCell = node("td");
    const link = node("a", signal.title, "signal-link");
    link.href = signal.source_url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    titleCell.append(link, node("span", labelFor(signal.source), "lead-company"));

    const scoreCell = node("td");
    const wrap = node("div", "", "score-wrap");
    const bar = node("div", "", "score-bar");
    const fill = node("div", "", `score-fill${signal.audit_passed ? "" : " low"}`);
    fill.style.width = `${signal.confidence_score}%`;
    bar.append(fill);
    wrap.append(bar, node("span", `${signal.confidence_score}%`, "tabular"));
    scoreCell.append(wrap);

    const budgetCell = node("td", signal.budget_signal || "unconfirmed");
    const gapCell = node("td");
    gapCell.append(
      node("span", signal.gap_summary || "—", "lead-name"),
      node("span", signal.recommended_fix || "", "lead-company")
    );

    const statusCell = node("td");
    const pillClass = signal.status === "converted" ? "pill-green"
      : signal.audit_passed ? "pill-green"
      : signal.intent_label === "vendor" ? "pill-red" : "pill-gray";
    const statusLabel = signal.status === "converted" ? "Converted"
      : signal.intent_label === "vendor" ? "Vendor / launch"
      : signal.audit_passed ? "Ready (75%+)" : "Auditing";
    statusCell.append(node("span", statusLabel, `pill ${pillClass}`));

    const convertCell = node("td");
    if (signal.status !== "converted" && signal.audit_passed) {
      const convert = node("button", "Convert to lead", "button button-primary");
      convert.type = "button";
      convert.addEventListener("click", async () => {
        try {
          const result = await request(`/api/signals/${signal.id}/convert`, {
            method: "POST",
            body: JSON.stringify({}),
          });
          await refreshAll(result.lead_id);
          setStatus(`Converted signal into lead ${result.lead_id}.`);
        } catch (error) {
          setStatus(error.message, true);
        }
      });
      convertCell.append(convert);
    } else if (signal.converted_lead_id) {
      const open = node("button", "Open lead", "button button-quiet");
      open.type = "button";
      open.addEventListener("click", () => openLead(signal.converted_lead_id));
      convertCell.append(open);
    } else {
      convertCell.append(node("span", "—", "muted"));
    }

    row.append(titleCell, scoreCell, budgetCell, gapCell, statusCell, convertCell);
    elements.signalRows.append(row);
  }
}

async function refreshIntegrations() {
  const integrations = await request("/api/integrations");
  elements.integrationList.replaceChildren();
  for (const item of integrations) {
    const card = node("article", "", "integration-card");
    const top = node("div", "", "integration-top");
    top.append(node("h3", item.label));
    const pillClass = item.status === "connected" ? "pill-green"
      : item.status === "ready" || item.status === "pending_oauth" ? "pill-amber"
      : "pill-gray";
    top.append(node("span", labelFor(item.status), `pill ${pillClass}`));

    const desc = node("p", `${item.protocol}${item.display_name ? ` · ${item.display_name}` : ""}`, "muted");
    const button = node("button", item.configured ? `Connect ${item.label}` : "Add OAuth keys in env", "button button-quiet");
    button.type = "button";
    button.disabled = !item.configured || !item.connect_path;
    if (item.configured && item.connect_path) {
      button.addEventListener("click", async () => {
        try {
          const result = await request(item.connect_path, { method: "POST", body: JSON.stringify({}) });
          setStatus(`OAuth URL ready for ${item.label}. Redirecting…`);
          if (result.authorization_url) window.open(result.authorization_url, "_blank", "noopener,noreferrer");
        } catch (error) {
          setStatus(error.message, true);
        }
      });
    }
    card.append(top, desc, button);
    elements.integrationList.append(card);
  }
}

async function refreshDomains() {
  const domains = await request("/api/domains");
  elements.domainHealthList.replaceChildren();
  if (!domains.length) {
    elements.domainHealthList.append(node("p", "No sending domains registered yet.", "empty-state"));
    return;
  }
  for (const domain of domains) {
    const row = node("div", "", "domain-row");
    const meta = node("div");
    meta.append(
      node("span", domain.domain, "lead-name"),
      node("span", `Bounce rate: ${(Number(domain.bounce_rate || 0) * 100).toFixed(2)}%`, "lead-company")
    );
    const pillClass = domain.status === "healthy" ? "pill-green" : domain.status === "failing" ? "pill-red" : "pill-gray";
    row.append(meta, node("span", labelFor(domain.status), `pill ${pillClass}`));
    elements.domainHealthList.append(row);
  }
}

function leadQuery() {
  const params = new URLSearchParams({ page: state.page, page_size: state.pageSize });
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
    card.append(open, node("p", draft.body, "draft-preview"));
    const form = node("form", "", "draft-actions");
    const noteLabel = node("label", "Review note (optional)");
    const note = node("textarea");
    note.name = "note";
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
        setStatus(decision === "approved"
          ? "Draft approved. The first email is queued and still needs send approval."
          : "Draft rejected. Nothing was queued.");
      } catch (error) {
        setStatus(error.message, true);
      }
    });
    card.append(form);
    elements.draftList.append(card);
  }
}

async function refreshOutbox() {
  const items = await request("/api/outbox");
  elements.outboxList.replaceChildren();
  if (!items.length) {
    elements.outboxList.append(node("p", "No emails in the send queue.", "empty-state"));
    return;
  }
  for (const item of items) {
    const card = node("article", "", "draft-card");
    card.append(node("h3", `${item.to_email || "No recipient"} · ${labelFor(item.status)}`));
    card.append(node("p", item.subject || "No subject", "queue-meta"));
    card.append(node("p", item.body, "draft-preview"));
    if (item.blocked_reason) {
      card.append(node("p", `Hold: ${labelFor(item.blocked_reason)}`, "muted"));
    }
    if (item.status === "queued" || item.status === "blocked") {
      const send = node("button", item.send_approved ? "Send approved message" : "Approve and send", "button button-primary");
      send.type = "button";
      send.addEventListener("click", async () => {
        try {
          const result = await request(`/api/outbox/${item.id}/send`, {
            method: "POST",
            body: JSON.stringify({}),
          });
          await refreshAll();
          const sent = result.processed?.sent || 0;
          setStatus(sent ? "Message sent through the mocked transport." : "Send approval recorded. Check the hold reason if it did not leave the queue.");
        } catch (error) {
          setStatus(error.message, true);
        }
      });
      card.append(send);
    }
    elements.outboxList.append(card);
  }
}

async function refreshReplies() {
  const replies = await request("/api/replies");
  elements.replyList.replaceChildren();
  if (!replies.length) {
    elements.replyList.append(node("p", "No replies ingested yet.", "empty-state"));
    return;
  }
  for (const reply of replies) {
    const card = node("article", "", "draft-card");
    card.append(node("h3", `${reply.sender_email} · ${reply.classification}`));
    card.append(node("p", reply.subject || "No subject", "queue-meta"));
    card.append(node("p", reply.body || "", "draft-preview"));
    card.append(node("p", reply.action_taken || "", "muted"));
    elements.replyList.append(card);
  }
}

async function refreshAll(leadId = null) {
  await Promise.all([
    refreshSummary(),
    refreshKeywords(),
    refreshSignals(),
    refreshLeads(),
    renderDrafts(),
    refreshOutbox(),
    refreshReplies(),
    refreshIntegrations(),
    refreshDomains(),
  ]);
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

document.querySelector("#keyword-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const keyword = new FormData(form).get("keyword");
  try {
    await request("/api/keywords", { method: "POST", body: JSON.stringify({ keyword }) });
    form.reset();
    await refreshKeywords();
    setStatus(`Added niche keyword "${keyword}".`);
  } catch (error) {
    setStatus(error.message, true);
  }
});

document.querySelector("#reddit-pull-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const query = new FormData(form).get("query");
  try {
    const result = await request("/api/signals/pull/reddit", {
      method: "POST",
      body: JSON.stringify({ query, limit: 10 }),
    });
    await refreshSignals();
    setStatus(`Pulled ${result.stored} Reddit signals (${result.qualified} passed 75%+ audit).`);
  } catch (error) {
    setStatus(error.message, true);
  }
});

document.querySelector("#csv-import-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const csv = new FormData(form).get("csv");
  try {
    const result = await request("/api/signals/import/csv", {
      method: "POST",
      body: JSON.stringify({ csv }),
    });
    await refreshSignals();
    setStatus(`Imported ${result.stored} CSV signals (${result.qualified} passed).`);
  } catch (error) {
    setStatus(error.message, true);
  }
});

document.querySelector("#poll-inbox").addEventListener("click", async () => {
  try {
    const result = await request("/api/inbox/poll", { method: "POST", body: JSON.stringify({}) });
    await refreshAll();
    setStatus(`Ingested ${result.ingested} replies.`);
  } catch (error) {
    setStatus(error.message, true);
  }
});

document.querySelector("#hn-pull-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const query = new FormData(form).get("query");
  try {
    const result = await request("/api/signals/pull/hn", {
      method: "POST",
      body: JSON.stringify({ query, limit: 15 }),
    });
    await refreshSignals();
    setStatus(`Pulled ${result.stored} Hacker News signals (${result.qualified} passed 75%+ audit).`);
  } catch (error) {
    setStatus(error.message, true);
  }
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
    setStatus("Lead added to your pipeline.");
  } catch (error) {
    setStatus(error.message, true);
  }
});

for (const filter of [elements.signalSource, elements.signalQualifiedOnly]) {
  filter.addEventListener("change", () => refreshSignals().catch((error) => setStatus(error.message, true)));
}
for (const filter of [elements.stage, elements.qualification]) {
  filter.addEventListener("change", () => {
    state.page = 1;
    refreshLeads().catch((error) => setStatus(error.message, true));
  });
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
