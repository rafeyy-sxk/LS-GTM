function node(tag, text = "", className = "") {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function labelFor(value) {
  return value ? value.replaceAll("_", " ") : "—";
}

export function createLeadDetail({ request, refreshAll, setStatus, detail, state }) {
  const stageTransitions = {
    new: ["researching", "lost"],
    researching: ["lost"],
    qualified: ["proposal", "lost"],
    proposal: ["won", "lost"],
    won: [],
    lost: [],
  };

  function createField(labelText, name, options = {}) {
    const label = node("label", labelText);
    let input;
    if (options.choices) {
      input = node("select");
      input.name = name;
      for (const [value, text] of options.choices) {
        const option = node("option", text);
        option.value = value;
        input.append(option);
      }
    } else if (options.multiline) {
      input = node("textarea");
      input.name = name;
      input.required = options.required !== false;
    } else {
      input = node("input");
      input.name = name;
      input.type = options.type || "text";
      input.required = options.required !== false;
    }
    if (options.placeholder) input.placeholder = options.placeholder;
    label.append(input);
    return label;
  }

  function submitButton(text, className = "button button-primary") {
    const button = node("button", text, className);
    button.type = "submit";
    return button;
  }

  async function submitLeadAction(event, path, form) {
    event.preventDefault();
    const values = new FormData(form);
    const payload = Object.fromEntries(values.entries());
    const checkbox = form.querySelector('input[type="checkbox"][name="verified"]');
    if (checkbox) payload.verified = checkbox.checked;
    try {
      await request(path, { method: "POST", body: JSON.stringify(payload) });
      await refreshAll(state.selectedLeadId);
      setStatus("Saved to your local CRM.");
    } catch (error) {
      setStatus(error.message, true);
    }
  }

  function renderEvidence(lead) {
    const section = node("section", "", "detail-section");
    section.append(node("h3", "Research evidence"));
    const list = node("ul", "", "detail-list");
    for (const item of lead.evidence) {
      const entry = node("li");
      entry.append(document.createTextNode(`${item.claim} · ${item.verified ? "Verified" : "Unverified"} · `));
      const link = node("a", item.source_url);
      link.href = item.source_url;
      link.target = "_blank";
      link.rel = "noreferrer";
      entry.append(link, document.createTextNode(` · Seen ${item.observed_at}`));
      list.append(entry);
    }
    if (!lead.evidence.length) list.append(node("li", "No evidence recorded yet."));
    section.append(list);
    const form = node("form");
    form.append(
      createField("What did you learn?", "claim"),
      createField("Public source URL", "source_url", { type: "url" }),
      createField("Date observed", "observed_at", { type: "date" }),
    );
    const verifiedLabel = node("label", "I checked this source");
    const verified = node("input");
    verified.type = "checkbox";
    verified.name = "verified";
    verifiedLabel.append(verified);
    form.append(verifiedLabel, submitButton("Save evidence"));
    form.addEventListener("submit", (event) => submitLeadAction(event, `/api/leads/${lead.id}/evidence`, form));
    section.append(form);
    return section;
  }

  function renderActivities(lead) {
    const section = node("section", "", "detail-section");
    section.append(node("h3", "Activity history"));
    const list = node("ul", "", "detail-list");
    for (const activity of lead.activities) {
      list.append(node("li", `${labelFor(activity.activity_type)} · ${activity.note} · ${activity.created_at}`));
    }
    if (!lead.activities.length) list.append(node("li", "No activity recorded yet."));
    section.append(list);
    const form = node("form");
    form.append(
      createField("Activity type", "activity_type", {
        choices: [["call", "Call"], ["meeting", "Meeting"], ["note", "Note"], ["reply", "Reply"]],
      }),
      createField("What happened?", "note", { multiline: true }),
      submitButton("Log activity"),
    );
    form.addEventListener("submit", (event) => submitLeadAction(event, `/api/leads/${lead.id}/activities`, form));
    section.append(form);
    return section;
  }

  function renderLeadActions(lead) {
    const section = node("section", "", "detail-section");
    section.append(node("h3", "Qualification and stage"));
    section.append(node("p", `Stage: ${labelFor(lead.stage)} · Fit: ${labelFor(lead.qualification)}`, "muted"));
    if (lead.stage === "researching") {
      const form = node("form");
      form.append(
        createField("Fit decision", "result", {
          choices: [["qualified", "Qualified"], ["not_fit", "Not a fit"]],
        }),
        createField("Reason", "reason", { multiline: true }),
        submitButton("Save fit decision"),
      );
      form.addEventListener("submit", (event) => submitLeadAction(event, `/api/leads/${lead.id}/qualification`, form));
      section.append(form);
    }
    const allowedStages = stageTransitions[lead.stage] || [];
    if (allowedStages.length) {
      const form = node("form");
      form.append(
        createField("Move to", "stage", {
          choices: allowedStages.map((stage) => [stage, labelFor(stage)]),
        }),
        submitButton("Update stage", "button button-quiet"),
      );
      form.addEventListener("submit", (event) => submitLeadAction(event, `/api/leads/${lead.id}/stage`, form));
      section.append(form);
    }
    if (!lead.do_not_contact) {
      const suppress = node("button", "Mark do not contact", "button button-danger");
      suppress.type = "button";
      suppress.addEventListener("click", async () => {
        try {
          await request(`/api/leads/${lead.id}/suppress`, { method: "POST", body: "{}" });
          await refreshAll(lead.id);
          setStatus("Lead suppressed. New drafts are blocked.");
        } catch (error) {
          setStatus(error.message, true);
        }
      });
      section.append(suppress);
    } else {
      section.append(node("p", "Do not contact: enabled. Draft creation is blocked.", "muted"));
    }
    const enrich = node("button", "Run enrichment", "button button-quiet");
    enrich.type = "button";
    enrich.addEventListener("click", async () => {
      try {
        const result = await request(`/api/leads/${lead.id}/enrich`, { method: "POST", body: "{}" });
        await refreshAll(lead.id);
        setStatus(`Enrichment: ${result.company_domain || "no domain"} · ${result.verifier_status || "unchecked"}`);
      } catch (error) {
        setStatus(error.message, true);
      }
    });
    section.append(enrich);
    if (lead.enrichment) {
      section.append(node(
        "p",
        `Last enrichment: ${lead.enrichment.company_domain || "no domain"} · ${lead.enrichment.contact_email || "no email"} · ${lead.enrichment.verifier_status || "unchecked"}`,
        "muted",
      ));
    }
    return section;
  }

  function renderSequence(lead) {
    const section = node("section", "", "detail-section");
    section.append(node("h3", "Follow-up sequence"));
    const list = node("ul", "", "detail-list");
    for (const step of lead.sequence_steps || []) {
      list.append(node("li", `Step ${step.step_number} · ${labelFor(step.status)} · ${step.scheduled_at || "unscheduled"}`));
    }
    if (!(lead.sequence_steps || []).length) list.append(node("li", "No sequence steps yet. Approve an email draft to create them."));
    section.append(list);
    section.append(node("h3", "Replies"));
    const replies = node("ul", "", "detail-list");
    for (const reply of lead.replies || []) {
      replies.append(node("li", `${reply.classification} · ${reply.subject || "No subject"}`));
    }
    if (!(lead.replies || []).length) replies.append(node("li", "No replies recorded yet."));
    section.append(replies);
    return section;
  }

  function renderLeadDrafts(lead) {
    const section = node("section", "", "detail-section");
    section.append(node("h3", "Outreach drafts"));
    if (lead.do_not_contact) {
      section.append(node("p", "Draft creation is blocked for this lead.", "muted"));
      return section;
    }
    if (lead.qualification !== "qualified" || !["qualified", "proposal"].includes(lead.stage)) {
      section.append(node("p", "Qualify this lead and add verified evidence before drafting.", "muted"));
      return section;
    }
    const form = node("form");
    form.append(
      createField("Channel", "channel", {
        choices: [["email", "Cold email"], ["linkedin", "LinkedIn"], ["x", "X"], ["instagram", "Instagram"]],
      }),
      createField("Optional local Ollama model", "ollama_model", {
        required: false,
        placeholder: "e.g. llama3.1",
      }),
      submitButton("Create draft"),
    );
    form.addEventListener("submit", (event) => submitLeadAction(event, `/api/leads/${lead.id}/drafts`, form));
    section.append(form);
    for (const draft of lead.drafts) {
      section.append(node("p", `${labelFor(draft.channel)} · ${labelFor(draft.status)}`, "muted"));
    }
    return section;
  }

  async function openLead(leadId) {
    try {
      const lead = await request(`/api/leads/${leadId}`);
      state.selectedLeadId = leadId;
      detail.replaceChildren();
      detail.hidden = false;
      const heading = node("div", "", "detail-header");
      const title = node("div");
      title.append(node("p", "LEAD RECORD", "eyebrow"), node("h2", lead.contact_name));
      title.append(node("p", `${lead.company_name}${lead.role ? ` · ${lead.role}` : ""}${lead.email ? ` · ${lead.email}` : ""}`));
      const close = node("button", "Close", "button button-quiet");
      close.type = "button";
      close.addEventListener("click", () => {
        state.selectedLeadId = null;
        detail.hidden = true;
      });
      heading.append(title, close);
      detail.append(heading);
      const grid = node("div", "", "detail-grid");
      grid.append(renderEvidence(lead), renderActivities(lead), renderLeadActions(lead), renderLeadDrafts(lead), renderSequence(lead));
      detail.append(grid);
      detail.scrollIntoView({ block: "start" });
    } catch (error) {
      setStatus(error.message, true);
    }
  }

  return openLead;
}
