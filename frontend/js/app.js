/* Arrow Stack — AI Customer Support Copilot SPA */
(() => {
  const state = {
    currentPage: "dashboard",
    selectedTicketId: null,
    tickets: [],
    meta: {
      categories: ["Technical Support", "Billing & Payments", "Account Issues", "Product Information", "General Enquiries"],
      priorities: ["Low", "Medium", "High", "Critical"],
      statuses: ["Open", "In Progress", "Pending Review", "Resolved", "Escalated"],
    },
    geminiConfigured: false,
    user: null,
  };

  const PAGE_TITLES = {
    dashboard: "Customer Support Dashboard",
    "create-ticket": "Create Support Ticket",
    tickets: "All Support Tickets",
    "ticket-detail": "Ticket Details & AI Analysis",
    generator: "AI Response Generator",
    kb: "Approved Knowledge Base (RAG)",
    review: "Human Review Center",
    evaluation: "Response Quality Evaluation Center",
    history: "Response Audit History",
    settings: "Workspace Settings & Health",
  };

  // ---------- Helpers ----------
  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtDate(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString(undefined, {
        month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
      });
    } catch { return iso; }
  }

  function fmtBytes(bytes) {
    if (!bytes) return "0 B";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1048576) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1048576).toFixed(2)} MB`;
  }

  function toast(message, type = "info") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    document.getElementById("toastContainer").appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  function priorityBadge(p) {
    const map = { Low: "badge-neutral", Medium: "badge-info", High: "badge-warning", Critical: "badge-danger" };
    return `<span class="badge ${map[p] || "badge-neutral"}">${esc(p)}</span>`;
  }

  function statusBadge(s) {
    const map = {
      Open: "badge-info",
      "In Progress": "badge-primary",
      "Pending Review": "badge-warning",
      Resolved: "badge-success",
      Approved: "badge-success",
      Rejected: "badge-danger",
      Escalated: "badge-danger",
    };
    return `<span class="badge ${map[s] || "badge-neutral"}">${esc(s || "—")}</span>`;
  }

  function sentimentBadge(s) {
    if (!s) return `<span class="badge badge-neutral">Not Analyzed</span>`;
    const map = { Positive: "badge-success", Neutral: "badge-info", Negative: "badge-danger" };
    return `<span class="badge ${map[s] || "badge-neutral"}">${esc(s)}</span>`;
  }

  function setTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("asc_theme", theme);
    const btn = document.getElementById("themeToggleBtn");
    if (btn) btn.textContent = theme === "dark" ? "☀️ Light" : "🌙 Dark";
  }

  function updateGeminiBanner(configured, model = "") {
    state.geminiConfigured = configured;
    const dot = document.getElementById("geminiStatusDot");
    const txt = document.getElementById("geminiStatusText");
    if (configured) {
      dot.classList.add("ok");
      txt.textContent = `Gemini Ready${model ? " · " + model : ""}`;
    } else {
      dot.classList.remove("ok");
      txt.textContent = "API Key Needed";
    }
  }

  function geminiMissingBanner() {
    if (state.geminiConfigured) return "";
    return `
      <div class="banner banner-warning">
        <span style="font-size:18px;">🔑</span>
        <div>
          <strong>GEMINI_API_KEY not configured yet.</strong>
          Tickets, Knowledge Base (RAG embeddings), Human Review, History, and RAG Evaluation all work right now.
          To enable live Gemini analysis &amp; response generation, copy <code>.env.example</code> to <code>.env</code>, add your Google AI Studio key, and check <a href="#" data-nav="settings">Settings</a>.
        </div>
      </div>`;
  }

  function setLoading(htmlText = "Loading...") {
    document.getElementById("pageContent").innerHTML = `<div class="empty-state"><span class="spinner spinner-dark"></span> <span style="margin-left:8px;">${esc(htmlText)}</span></div>`;
  }

  async function refreshReviewBadge() {
    try {
      const res = await API.get("/api/reviews?status=Pending%20Review");
      const count = (res.counts && res.counts["Pending Review"]) || 0;
      const badge = document.getElementById("reviewBadge");
      badge.textContent = count;
      badge.classList.toggle("hidden", count === 0);
    } catch { /* ignore */ }
  }

  function wireInlineNav(container) {
    container.querySelectorAll("[data-nav]").forEach((el) => {
      el.addEventListener("click", (e) => {
        e.preventDefault();
        navigate(el.getAttribute("data-nav"), el.getAttribute("data-ticket-id") ? Number(el.getAttribute("data-ticket-id")) : undefined);
      });
    });
  }

  // ---------- Auth & Shell ----------
  function showLogin() {
    document.getElementById("loginView").classList.remove("hidden");
    document.getElementById("appShell").classList.add("hidden");
  }

  function showApp(user) {
    state.user = user;
    document.getElementById("agentName").textContent = user.name;
    document.getElementById("agentRole").textContent = user.role;
    const initials = user.name.split(" ").map((p) => p[0]).join("").slice(0, 2).toUpperCase();
    document.getElementById("agentAvatar").textContent = initials || "AS";
    document.getElementById("loginView").classList.add("hidden");
    document.getElementById("appShell").classList.remove("hidden");
  }

  async function navigate(page, ticketId = undefined) {
    state.currentPage = page;
    if (ticketId !== undefined) state.selectedTicketId = ticketId;
    document.getElementById("pageTitle").textContent = PAGE_TITLES[page] || "Support Copilot";
    document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.page === page));
    document.getElementById("sidebar").classList.remove("open");
    document.getElementById("sidebarBackdrop").classList.remove("open");

    try {
      switch (page) {
        case "dashboard": await renderDashboard(); break;
        case "create-ticket": renderCreateTicket(); break;
        case "tickets": await renderTickets(); break;
        case "ticket-detail": await renderTicketDetail(); break;
        case "generator": await renderGenerator(); break;
        case "kb": await renderKB(); break;
        case "review": await renderReviewCenter(); break;
        case "evaluation": await renderEvaluation(); break;
        case "history": await renderHistory(); break;
        case "settings": await renderSettings(); break;
        default: await renderDashboard();
      }
      refreshReviewBadge();
    } catch (err) {
      document.getElementById("pageContent").innerHTML = `
        <div class="banner banner-danger">⚠️ Failed to load page: ${esc(err.message)}</div>`;
    }
  }

  // ---------- 1. DASHBOARD ----------
  async function renderDashboard() {
    setLoading("Loading dashboard metrics...");
    const data = await API.get("/api/dashboard/summary");
    const k = data.kpis;
    updateGeminiBanner(data.system_status.gemini_configured, data.system_status.gemini_model);

    const activityHtml = data.recent_activity.length
      ? data.recent_activity.map((a) => `
          <div class="activity-item">
            <span class="activity-dot" style="background:${a.event_type === 'approved' ? 'var(--success)' : a.event_type === 'rejected' ? 'var(--danger)' : 'var(--primary)'};"></span>
            <div style="flex:1;min-width:0;">
              <div class="activity-title">${esc(a.title)}</div>
              <div class="activity-desc">${esc(a.description || "")}</div>
              <div class="activity-meta">${esc(a.actor)} · ${fmtDate(a.created_at)}</div>
            </div>
            ${a.ticket_id ? `<button class="btn btn-ghost btn-sm" data-nav="ticket-detail" data-ticket-id="${a.ticket_id}">Open</button>` : ""}
          </div>`).join("")
      : `<div class="empty-state">No recent activity yet.</div>`;

    const el = document.getElementById("pageContent");
    el.innerHTML = `
      ${geminiMissingBanner()}
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">Total Tickets <span>🎫</span></div>
          <div class="kpi-value">${k.total_tickets}</div>
          <div class="kpi-hint">${k.resolved_tickets} resolved · ${k.flagged_tickets} flagged</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Pending Tickets <span>⏳</span></div>
          <div class="kpi-value" style="color:var(--warning);">${k.pending_tickets}</div>
          <div class="kpi-hint">${k.pending_reviews} drafts awaiting review</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">AI Generated <span>✨</span></div>
          <div class="kpi-value" style="color:var(--primary);">${k.ai_generated_responses}</div>
          <div class="kpi-hint">Avg latency: ${k.avg_generation_time_s}s</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Approved Replies <span>✅</span></div>
          <div class="kpi-value" style="color:var(--success);">${k.approved_responses}</div>
          <div class="kpi-hint">Human-verified &amp; ready</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Rejected Replies <span>🚫</span></div>
          <div class="kpi-value" style="color:var(--danger);">${k.rejected_responses}</div>
          <div class="kpi-hint">Blocked from sending</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">Knowledge Base <span>📚</span></div>
          <div class="kpi-value">${k.kb_documents}</div>
          <div class="kpi-hint">${k.kb_chunks} indexed RAG chunks</div>
        </div>
      </div>

      <div class="grid-2 mb-4">
        <div class="card">
          <div class="card-header">
            <div><div class="card-title">Ticket Priority Distribution</div><div class="card-sub">Live breakdown across all tickets</div></div>
          </div>
          ${Charts.donut("prio", data.priority_distribution, { Low: "#94a3b8", Medium: "#3b82f6", High: "#f59e0b", Critical: "#ef4444" })}
        </div>
        <div class="card">
          <div class="card-header">
            <div><div class="card-title">Tickets by Category</div><div class="card-sub">Distribution across support taxonomy</div></div>
          </div>
          ${Charts.bars(data.category_distribution)}
        </div>
      </div>

      <div class="grid-main-side">
        <div class="card">
          <div class="card-header">
            <div><div class="card-title">Recent Support Activity</div><div class="card-sub">Tickets, AI drafts, and human review audit feed</div></div>
            <button class="btn btn-secondary btn-sm" data-nav="tickets">View All Tickets</button>
          </div>
          <div class="activity-list">${activityHtml}</div>
        </div>
        <div class="card">
          <div class="card-header"><div class="card-title">Quick Actions &amp; Stack</div></div>
          <div style="display:flex;flex-direction:column;gap:9px;">
            <button class="btn btn-primary" data-nav="create-ticket">➕ Create New Support Ticket</button>
            <button class="btn btn-secondary" data-nav="generator">✨ Open AI Response Generator</button>
            <button class="btn btn-secondary" data-nav="review">🛡️ Review Pending Drafts (${k.pending_reviews})</button>
            <button class="btn btn-secondary" data-nav="kb">📚 Upload Knowledge Base Docs</button>
            <button class="btn btn-secondary" data-nav="evaluation">🧪 Run 24-Case Evaluation</button>
          </div>
          <div class="mt-4" style="padding:12px;border-radius:10px;background:var(--bg-subtle);font-size:12px;">
            <div><strong>Vector Store:</strong> ${esc(data.system_status.vector_backend)}</div>
            <div class="mt-2"><strong>Embeddings:</strong> ${esc(data.system_status.embedding_model)}</div>
            <div class="mt-2"><strong>LLM Engine:</strong> ${esc(data.system_status.gemini_model)}</div>
            <div class="mt-2"><strong>Auto-Send:</strong> <span class="badge badge-success">Disabled (Human Review Required)</span></div>
          </div>
        </div>
      </div>`;
    wireInlineNav(el);
  }

  // ---------- 2. CREATE TICKET ----------
  function renderCreateTicket() {
    const el = document.getElementById("pageContent");
    el.innerHTML = `
      <div class="card" style="max-width:860px;">
        <div class="card-header">
          <div>
            <div class="card-title">Create New Customer Support Ticket</div>
            <div class="card-sub">Submit a synthetic customer query for triage, RAG retrieval, and human-reviewed AI drafting.</div>
          </div>
        </div>
        <form id="createTicketForm">
          <div class="form-grid">
            <div class="form-group">
              <label for="tName">Customer Name *</label>
              <input id="tName" class="input" required placeholder="e.g., Jordan Patel" />
            </div>
            <div class="form-group">
              <label for="tEmail">Customer Email *</label>
              <input id="tEmail" class="input" type="email" required placeholder="jordan@example.demo" />
            </div>
          </div>
          <div class="form-group">
            <label for="tSubject">Ticket Subject *</label>
            <input id="tSubject" class="input" required placeholder="e.g., Charged twice on my annual renewal invoice" />
          </div>
          <div class="form-grid">
            <div class="form-group">
              <label for="tCategory">Category</label>
              <select id="tCategory" class="select">
                ${state.meta.categories.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("")}
              </select>
            </div>
            <div class="form-group">
              <label for="tPriority">Priority Level</label>
              <select id="tPriority" class="select">
                ${state.meta.priorities.map((p) => `<option value="${esc(p)}" ${p === "Medium" ? "selected" : ""}>${esc(p)}</option>`).join("")}
              </select>
            </div>
          </div>
          <div class="form-group">
            <label for="tDesc">Issue Description *</label>
            <textarea id="tDesc" class="textarea" required minlength="10" placeholder="Include error messages, plan name, timing, or questions..."></textarea>
          </div>
          <div class="flex gap-2">
            <button id="submitTicketBtn" type="submit" class="btn btn-primary">Submit Ticket</button>
            <button type="button" class="btn btn-secondary" data-nav="tickets">Cancel</button>
          </div>
        </form>
      </div>`;
    wireInlineNav(el);

    document.getElementById("createTicketForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = document.getElementById("submitTicketBtn");
      btn.disabled = true;
      btn.innerHTML = `<span class="spinner"></span> Creating...`;
      try {
        const res = await API.post("/api/tickets", {
          customer_name: document.getElementById("tName").value.trim(),
          customer_email: document.getElementById("tEmail").value.trim(),
          subject: document.getElementById("tSubject").value.trim(),
          category: document.getElementById("tCategory").value,
          priority: document.getElementById("tPriority").value,
          description: document.getElementById("tDesc").value.trim(),
        });
        toast(`Ticket ${res.ticket.ticket_code} created!`, "success");
        navigate("ticket-detail", res.ticket.id);
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false;
        btn.textContent = "Submit Ticket";
      }
    });
  }

  // ---------- 3. ALL TICKETS ----------
  async function renderTickets(filters = {}) {
    setLoading("Loading tickets...");
    const qs = new URLSearchParams();
    if (filters.search) qs.set("search", filters.search);
    if (filters.category && filters.category !== "All") qs.set("category", filters.category);
    if (filters.priority && filters.priority !== "All") qs.set("priority", filters.priority);
    if (filters.status && filters.status !== "All") qs.set("status", filters.status);

    const data = await API.get(`/api/tickets?${qs.toString()}`);
    state.tickets = data.tickets;
    const el = document.getElementById("pageContent");

    const rows = data.tickets.length
      ? data.tickets.map((t) => `
          <tr class="clickable" data-open-id="${t.id}">
            <td class="mono"><strong>${esc(t.ticket_code)}</strong>${t.injection_flagged ? ` <span title="Prompt-injection flagged">🛡️</span>` : ""}</td>
            <td>
              <div style="font-weight:600;">${esc(t.subject)}</div>
              <div class="muted">${esc(t.customer_name)} · ${esc(t.customer_email)}</div>
            </td>
            <td><span class="badge badge-neutral">${esc(t.category)}</span></td>
            <td>${priorityBadge(t.priority)}</td>
            <td>${statusBadge(t.status)}</td>
            <td>${sentimentBadge(t.sentiment)}</td>
            <td><button class="btn btn-secondary btn-sm" data-open-id="${t.id}">Inspect</button></td>
          </tr>`).join("")
      : `<tr><td colspan="7"><div class="empty-state">No matching tickets found.</div></td></tr>`;

    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div><div class="card-title">Support Tickets (${data.total})</div><div class="card-sub">Search, filter, and open any ticket for AI analysis &amp; response drafting.</div></div>
          <button class="btn btn-primary btn-sm" data-nav="create-ticket">+ Create Ticket</button>
        </div>
        <div class="filter-bar">
          <input id="fSearch" class="input" placeholder="Search ticket ID, customer, email, subject..." value="${esc(filters.search || "")}" />
          <select id="fCategory" class="select">
            <option value="All">All Categories</option>
            ${state.meta.categories.map((c) => `<option ${filters.category === c ? "selected" : ""}>${esc(c)}</option>`).join("")}
          </select>
          <select id="fPriority" class="select">
            <option value="All">All Priorities</option>
            ${state.meta.priorities.map((p) => `<option ${filters.priority === p ? "selected" : ""}>${esc(p)}</option>`).join("")}
          </select>
          <select id="fStatus" class="select">
            <option value="All">All Statuses</option>
            ${state.meta.statuses.map((s) => `<option ${filters.status === s ? "selected" : ""}>${esc(s)}</option>`).join("")}
          </select>
          <button id="applyFilterBtn" class="btn btn-secondary">Apply</button>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>ID</th><th>Subject / Customer</th><th>Category</th><th>Priority</th><th>Status</th><th>Sentiment</th><th>Action</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      </div>`;

    wireInlineNav(el);
    el.querySelectorAll("[data-open-id]").forEach((node) => {
      node.addEventListener("click", (e) => {
        e.stopPropagation();
        navigate("ticket-detail", Number(node.getAttribute("data-open-id")));
      });
    });
    const doFilter = () => renderTickets({
      search: document.getElementById("fSearch").value.trim(),
      category: document.getElementById("fCategory").value,
      priority: document.getElementById("fPriority").value,
      status: document.getElementById("fStatus").value,
    });
    document.getElementById("applyFilterBtn").addEventListener("click", doFilter);
    document.getElementById("fSearch").addEventListener("keydown", (e) => { if (e.key === "Enter") doFilter(); });
  }

  // ---------- 4. TICKET DETAILS ----------
  async function renderTicketDetail() {
    if (!state.selectedTicketId) {
      const list = await API.get("/api/tickets");
      if (!list.tickets.length) {
        document.getElementById("pageContent").innerHTML = `<div class="card"><div class="empty-state">No tickets yet. <button class="btn btn-primary btn-sm mt-2" data-nav="create-ticket">Create Ticket</button></div></div>`;
        wireInlineNav(document.getElementById("pageContent"));
        return;
      }
      state.selectedTicketId = list.tickets[0].id;
    }

    setLoading("Loading ticket details...");
    const { ticket: t } = await API.get(`/api/tickets/${state.selectedTicketId}`);
    const a = t.latest_analysis;
    const responses = t.responses || [];
    const el = document.getElementById("pageContent");

    el.innerHTML = `
      ${geminiMissingBanner()}
      ${t.injection_flagged ? `
        <div class="banner banner-danger">
          <span style="font-size:18px;">🛡️</span>
          <div><strong>Security Warning — Prompt Injection Pre-Screen Flagged:</strong> ${esc(t.injection_notes)}. Untrusted text is isolated inside XML delimiters and escalated for human review.</div>
        </div>` : ""}

      <div class="grid-main-side">
        <div>
          <div class="card mb-4">
            <div class="card-header">
              <div>
                <div class="mono muted">${esc(t.ticket_code)} · Created ${fmtDate(t.created_at)}</div>
                <div class="card-title" style="font-size:18px;margin-top:3px;">${esc(t.subject)}</div>
              </div>
              <div class="flex gap-2">
                ${priorityBadge(t.priority)} ${statusBadge(t.status)}
              </div>
            </div>
            <div class="mb-3 muted">From: <strong>${esc(t.customer_name)}</strong> (&lt;${esc(t.customer_email)}&gt;) · Category: <strong>${esc(t.category)}</strong></div>
            <div class="draft-box">${esc(t.description)}</div>
            <div class="flex gap-2 mt-4" style="flex-wrap:wrap;">
              <button id="analyzeBtn" class="btn btn-primary">🤖 Analyze with Gemini AI</button>
              <button class="btn btn-secondary" data-nav="generator" data-ticket-id="${t.id}">✨ Generate AI Response</button>
              <select id="statusQuickSelect" class="select" style="width:auto;">
                ${state.meta.statuses.map((s) => `<option ${t.status === s ? "selected" : ""}>${esc(s)}</option>`).join("")}
              </select>
              <button id="updateStatusBtn" class="btn btn-secondary btn-sm">Update Status</button>
            </div>
          </div>

          <div class="card">
            <div class="card-header">
              <div><div class="card-title">Generated Drafts (${responses.length})</div><div class="card-sub">Every AI response requires human approval before sending.</div></div>
            </div>
            ${responses.length ? responses.map((r) => `
              <div class="source-card">
                <div class="source-head">
                  <div><strong>Draft v${r.version}</strong> · <span class="muted">${fmtDate(r.created_at)} · ${r.generation_time_ms || 0} ms</span></div>
                  <div class="flex gap-2">${statusBadge(r.review_status)} ${r.kb_grounded ? `<span class="badge badge-success">KB Grounded</span>` : `<span class="badge badge-warning">Low KB Match</span>`}</div>
                </div>
                <div class="draft-box" style="margin-top:8px;">${esc(r.final_text)}</div>
                <div class="flex gap-2 mt-2">
                  <button class="btn btn-primary btn-sm" data-nav="review">Open in Human Review Center</button>
                </div>
              </div>`).join("") : `<div class="empty-state" style="padding:24px;">No AI drafts generated for this ticket yet.</div>`}
          </div>
        </div>

        <div>
          <div class="card">
            <div class="card-header"><div class="card-title">AI Ticket Analysis</div></div>
            ${a ? `
              <div class="flex gap-2 mb-3" style="flex-wrap:wrap;">
                ${sentimentBadge(a.sentiment)}
                ${priorityBadge(a.suggested_priority)}
                <span class="badge badge-primary">${esc(a.suggested_category)}</span>
                ${a.escalation_required ? `<span class="badge badge-danger">Escalation Required</span>` : ""}
              </div>
              <div class="mb-3"><strong>Customer Intent:</strong><div class="muted">${esc(a.customer_intent)}</div></div>
              <div class="mb-3"><strong>Main Issue:</strong><div class="muted">${esc(a.main_issue)}</div></div>
              <div class="mb-3"><strong>Required Action:</strong><div class="muted">${esc(a.required_action)}</div></div>
              ${a.sentiment_reason ? `<div class="mb-3"><strong>Sentiment Reason:</strong><div class="muted">${esc(a.sentiment_reason)}</div></div>` : ""}
              ${a.escalation_reason ? `<div class="banner banner-danger" style="padding:10px;"><div><strong>Escalation:</strong> ${esc(a.escalation_reason)}</div></div>` : ""}
              <div class="mb-3"><strong>Keywords:</strong><div class="flex gap-2 mt-2" style="flex-wrap:wrap;">${(a.keywords || []).map((k) => `<span class="badge badge-neutral">${esc(k)}</span>`).join("") || "—"}</div></div>
              ${(a.missing_information || []).length ? `<div class="mb-3"><strong>Missing Info:</strong><ul style="margin-left:18px;" class="muted">${a.missing_information.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>` : ""}
              <div class="muted mt-3">Model: ${esc(a.model_name)} · ${a.generation_time_ms || 0} ms</div>
            ` : `<div class="empty-state" style="padding:26px;">No AI analysis yet. Click <strong>Analyze with Gemini AI</strong> to generate structured JSON triage.</div>`}
          </div>
        </div>
      </div>`;

    wireInlineNav(el);
    document.getElementById("analyzeBtn").addEventListener("click", async () => {
      const btn = document.getElementById("analyzeBtn");
      btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> Analyzing...`;
      try {
        await API.post(`/api/ai/tickets/${t.id}/analyze`);
        toast("Gemini ticket analysis completed!", "success");
        await renderTicketDetail();
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false; btn.textContent = "🤖 Analyze with Gemini AI";
      }
    });
    document.getElementById("updateStatusBtn").addEventListener("click", async () => {
      const newStatus = document.getElementById("statusQuickSelect").value;
      try {
        await API.patch(`/api/tickets/${t.id}`, { status: newStatus });
        toast(`Status updated to ${newStatus}`, "success");
        await renderTicketDetail();
      } catch (err) { toast(err.message, "error"); }
    });
  }

  // ---------- 5. AI RESPONSE GENERATOR ----------
  async function renderGenerator() {
    setLoading("Loading tickets for AI generator...");
    const { tickets } = await API.get("/api/tickets");
    if (!state.selectedTicketId && tickets.length) state.selectedTicketId = tickets[0].id;
    const selected = tickets.find((x) => x.id === state.selectedTicketId) || tickets[0];
    const el = document.getElementById("pageContent");

    el.innerHTML = `
      ${geminiMissingBanner()}
      <div class="grid-main-side">
        <div class="card">
          <div class="card-header">
            <div><div class="card-title">Generate Knowledge-Grounded Support Reply</div><div class="card-sub">Combines ticket context, Gemini analysis, and approved RAG documents.</div></div>
          </div>
          <div class="form-group">
            <label for="genTicketSel">Select Ticket</label>
            <select id="genTicketSel" class="select">
              ${tickets.map((t) => `<option value="${t.id}" ${selected && t.id === selected.id ? "selected" : ""}>${esc(t.ticket_code)} — ${esc(t.subject)} (${esc(t.priority)})</option>`).join("")}
            </select>
          </div>
          ${selected ? `<div class="draft-box mb-3" style="font-size:12.5px;"><strong>${esc(selected.customer_name)}:</strong> ${esc(selected.description)}</div>` : ""}
          <div class="form-grid">
            <div class="form-group">
              <label for="genTone">Tone Override (Optional)</label>
              <select id="genTone" class="select">
                <option value="">Auto (match sentiment)</option>
                <option value="Empathetic & Apologetic">Empathetic &amp; Apologetic</option>
                <option value="Clear & Technical">Clear &amp; Technical</option>
                <option value="Warm & Concise">Warm &amp; Concise</option>
                <option value="Formal & Policy-Focused">Formal &amp; Policy-Focused</option>
              </select>
            </div>
            <div class="form-group">
              <label for="genTopK">KB Chunks to Retrieve (Top-K)</label>
              <input id="genTopK" class="input" type="number" min="1" max="10" value="4" />
            </div>
          </div>
          <div class="form-group">
            <label for="genNotes">Optional Agent Guidance</label>
            <input id="genNotes" class="input" placeholder="e.g., Mention our 7-day grace period clearly and offer escalation" />
          </div>
          <div class="flex gap-2">
            <button id="previewRagBtn" class="btn btn-secondary">🔎 Preview KB Retrieval</button>
            <button id="generateReplyBtn" class="btn btn-primary" ${!tickets.length ? "disabled" : ""}>✨ Generate Draft (Gemini)</button>
          </div>
          <div id="genOutputArea" class="mt-4"></div>
        </div>

        <div class="card">
          <div class="card-header"><div class="card-title">Retrieved Approved Sources</div></div>
          <div id="ragPreviewArea"><div class="empty-state" style="padding:28px;">Click <strong>Preview KB Retrieval</strong> to test semantic search right now — works even without a Gemini API key!</div></div>
        </div>
      </div>`;

    const selEl = document.getElementById("genTicketSel");
    selEl.addEventListener("change", () => {
      state.selectedTicketId = Number(selEl.value);
      renderGenerator();
    });

    document.getElementById("previewRagBtn").addEventListener("click", async () => {
      const t = tickets.find((x) => x.id === Number(selEl.value));
      if (!t) return;
      const area = document.getElementById("ragPreviewArea");
      area.innerHTML = `<div class="empty-state"><span class="spinner spinner-dark"></span> Searching knowledge base...</div>`;
      try {
        const res = await API.post("/api/kb/search", {
          query: `${t.subject}\n${t.description}`,
          top_k: Number(document.getElementById("genTopK").value) || 4,
        });
        area.innerHTML = res.results.length
          ? res.results.map((c) => `
              <div class="source-card">
                <div class="source-head">
                  <strong>${esc(c.filename)}</strong>
                  <span class="badge ${c.similarity >= 0.35 ? "badge-success" : "badge-warning"}">Sim: ${c.similarity.toFixed(2)}</span>
                </div>
                <div class="source-text">${esc(c.text)}</div>
              </div>`).join("")
          : `<div class="empty-state">No matching knowledge base chunks found.</div>`;
      } catch (err) {
        area.innerHTML = `<div class="banner banner-danger">${esc(err.message)}</div>`;
      }
    });

    document.getElementById("generateReplyBtn").addEventListener("click", async () => {
      const btn = document.getElementById("generateReplyBtn");
      const tid = Number(selEl.value);
      btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> Generating...`;
      try {
        const res = await API.post(`/api/ai/tickets/${tid}/generate`, {
          tone_override: document.getElementById("genTone").value || null,
          agent_instructions: document.getElementById("genNotes").value.trim() || null,
          top_k: Number(document.getElementById("genTopK").value) || 4,
          auto_analyze: true,
        });
        const r = res.response;
        toast("Draft generated! Sent to Human Review Center.", "success");
        refreshReviewBadge();
        document.getElementById("genOutputArea").innerHTML = `
          <div class="banner banner-info">🛡️ Saved as <strong>Pending Review</strong> (Draft v${r.version} · ${r.generation_time_ms} ms). Never auto-sent.</div>
          <div class="mb-2"><strong>Subject:</strong> ${esc(r.subject_line)}</div>
          <div class="flex gap-2 mb-3">
            ${statusBadge(r.review_status)}
            <span class="badge badge-primary">Confidence: ${esc(r.confidence_level)}</span>
            ${r.kb_grounded ? `<span class="badge badge-success">KB Grounded</span>` : `<span class="badge badge-warning">Uncertainty Flagged</span>`}
            ${r.escalation_required ? `<span class="badge badge-danger">Escalation Needed</span>` : ""}
          </div>
          <div class="draft-box">${esc(r.final_text)}</div>
          <div class="flex gap-2 mt-3">
            <button class="btn btn-success btn-sm" data-nav="review">Review &amp; Approve Now</button>
            <button class="btn btn-secondary btn-sm" data-nav="ticket-detail" data-ticket-id="${tid}">View Ticket</button>
          </div>`;
        wireInlineNav(document.getElementById("genOutputArea"));
        document.getElementById("ragPreviewArea").innerHTML = (r.sources || []).map((c) => `
          <div class="source-card">
            <div class="source-head"><strong>${esc(c.filename)}</strong><span class="badge badge-success">Sim: ${Number(c.similarity).toFixed(2)}</span></div>
            <div class="source-text">${esc(c.text)}</div>
          </div>`).join("");
      } catch (err) {
        toast(err.message, "error");
        document.getElementById("genOutputArea").innerHTML = `<div class="banner banner-danger">${esc(err.message)}</div>`;
      } finally {
        btn.disabled = false; btn.textContent = "✨ Generate Draft (Gemini)";
      }
    });
  }

  // ---------- 6. KNOWLEDGE BASE ----------
  async function renderKB() {
    setLoading("Loading knowledge base...");
    const data = await API.get("/api/kb/documents");
    const el = document.getElementById("pageContent");

    el.innerHTML = `
      <div class="kpi-grid">
        <div class="kpi-card"><div class="kpi-label">Approved Documents</div><div class="kpi-value">${data.documents.length}</div></div>
        <div class="kpi-card"><div class="kpi-label">Indexed Chunks</div><div class="kpi-value" style="color:var(--primary);">${data.stats.total_chunks}</div></div>
        <div class="kpi-card"><div class="kpi-label">Embedding Model</div><div class="kpi-value" style="font-size:16px;margin-top:6px;">${esc(data.stats.embedding_model)}</div></div>
        <div class="kpi-card"><div class="kpi-label">Vector Engine</div><div class="kpi-value" style="font-size:15px;margin-top:6px;">${esc(data.stats.vector_backend)}</div></div>
      </div>

      <div class="grid-2 mb-4">
        <div class="card">
          <div class="card-header"><div class="card-title">Upload Approved Document (PDF / TXT)</div></div>
          <form id="kbUploadForm">
            <div class="form-group"><label>Document File (.pdf or .txt, max 10 MB)</label><input id="kbFile" class="input" type="file" accept=".pdf,.txt" required /></div>
            <div class="form-grid">
              <div class="form-group"><label>Title (optional)</label><input id="kbTitle" class="input" placeholder="e.g., Enterprise SLA Addendum" /></div>
              <div class="form-group"><label>Category</label>
                <select id="kbCat" class="select">${state.meta.categories.map((c) => `<option>${esc(c)}</option>`).join("")}</select>
              </div>
            </div>
            <button id="kbUploadBtn" type="submit" class="btn btn-primary">📤 Upload &amp; Embed</button>
          </form>
        </div>

        <div class="card">
          <div class="card-header"><div class="card-title">Semantic Retrieval Tester</div></div>
          <div class="flex gap-2 mb-3">
            <input id="kbSearchInput" class="input" placeholder="Ask a test question, e.g., duplicate charge refund timeline" />
            <button id="kbSearchBtn" class="btn btn-primary">Search</button>
          </div>
          <div id="kbSearchResults" style="max-height:240px;overflow-y:auto;"><div class="muted">Enter a query to inspect top matching chunks &amp; cosine similarity scores.</div></div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div class="card-title">Indexed Approved Documents (${data.documents.length})</div>
          <button id="kbReindexBtn" class="btn btn-secondary btn-sm">♻️ Re-index All</button>
        </div>
        <div class="table-wrap">
          <table class="data-table">
            <thead><tr><th>Document</th><th>Category</th><th>Type</th><th>Size</th><th>Chunks</th><th>Source</th><th>Actions</th></tr></thead>
            <tbody>
              ${data.documents.map((d) => `
                <tr>
                  <td><strong>${esc(d.title)}</strong><div class="muted mono">${esc(d.filename)}</div></td>
                  <td><span class="badge badge-neutral">${esc(d.category)}</span></td>
                  <td>${esc(d.file_type.toUpperCase())}</td>
                  <td>${fmtBytes(d.file_size_bytes)}</td>
                  <td><strong>${d.chunk_count}</strong></td>
                  <td>${d.is_sample ? `<span class="badge badge-info">Approved Sample</span>` : `<span class="badge badge-primary">Uploaded</span>`}</td>
                  <td>
                    <button class="btn btn-secondary btn-sm" data-chunks="${d.id}">Chunks</button>
                    <button class="btn btn-danger btn-sm" data-del="${d.id}">Delete</button>
                  </td>
                </tr>`).join("")}
            </tbody>
          </table>
        </div>
        <div id="kbChunksDrawer" class="mt-4 hidden"></div>
      </div>`;

    document.getElementById("kbUploadForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fileInput = document.getElementById("kbFile");
      if (!fileInput.files.length) return;
      const btn = document.getElementById("kbUploadBtn");
      btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> Indexing...`;
      const fd = new FormData();
      fd.append("file", fileInput.files[0]);
      fd.append("title", document.getElementById("kbTitle").value.trim());
      fd.append("category", document.getElementById("kbCat").value);
      try {
        await API.upload("/api/kb/upload", fd);
        toast("Document extracted, chunked, and embedded!", "success");
        await renderKB();
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false; btn.textContent = "📤 Upload & Embed";
      }
    });

    document.getElementById("kbSearchBtn").addEventListener("click", async () => {
      const q = document.getElementById("kbSearchInput").value.trim();
      if (!q) return;
      const box = document.getElementById("kbSearchResults");
      box.innerHTML = `<span class="spinner spinner-dark"></span> Searching...`;
      try {
        const res = await API.post("/api/kb/search", { query: q, top_k: 4 });
        box.innerHTML = res.results.map((r) => `
          <div class="source-card">
            <div class="source-head"><strong>${esc(r.filename)} (#${r.chunk_index})</strong><span class="badge ${r.similarity >= 0.35 ? "badge-success" : "badge-warning"}">${r.similarity.toFixed(3)}</span></div>
            <div class="source-text">${esc(r.text)}</div>
          </div>`).join("") || `<div class="muted">No results.</div>`;
      } catch (err) { box.innerHTML = `<div class="banner banner-danger">${esc(err.message)}</div>`; }
    });

    document.getElementById("kbReindexBtn").addEventListener("click", async () => {
      try {
        const res = await API.post("/api/kb/reindex");
        toast(`Re-indexed ${res.reindexed_documents} documents!`, "success");
        await renderKB();
      } catch (err) { toast(err.message, "error"); }
    });

    el.querySelectorAll("[data-chunks]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const res = await API.get(`/api/kb/documents/${btn.dataset.chunks}/chunks`);
        const drawer = document.getElementById("kbChunksDrawer");
        drawer.classList.remove("hidden");
        drawer.innerHTML = `
          <div class="card-header"><strong>Chunks for ${esc(res.document.filename)} (${res.chunks.length})</strong><button class="btn btn-ghost btn-sm" id="closeChunks">Close</button></div>
          ${res.chunks.map((c) => `<div class="source-card"><div class="mono muted mb-2">${esc(c.id)}</div><div class="source-text" style="max-height:none;">${esc(c.text)}</div></div>`).join("")}`;
        document.getElementById("closeChunks").addEventListener("click", () => drawer.classList.add("hidden"));
      });
    });

    el.querySelectorAll("[data-del]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        if (!confirm("Delete this document and its vector chunks from the knowledge base?")) return;
        try {
          await API.del(`/api/kb/documents/${btn.dataset.del}`);
          toast("Document deleted.", "success");
          await renderKB();
        } catch (err) { toast(err.message, "error"); }
      });
    });
  }

  // ---------- 7. HUMAN REVIEW CENTER ----------
  async function renderReviewCenter(statusFilter = "All") {
    setLoading("Loading human review queue...");
    const qs = statusFilter !== "All" ? `?status=${encodeURIComponent(statusFilter)}` : "";
    const data = await API.get(`/api/reviews${qs}`);
    const c = data.counts || {};
    const el = document.getElementById("pageContent");

    el.innerHTML = `
      <div class="banner banner-info">🛡️ <strong>Mandatory Human-in-the-Loop Gate:</strong> No AI reply is ever sent automatically. Only <strong>Approved</strong> responses can be marked Ready to Send.</div>
      <div class="pill-tabs">
        ${["All", "Pending Review", "Approved", "Rejected"].map((s) => `
          <button class="pill-tab ${statusFilter === s ? "active" : ""}" data-tab="${esc(s)}">
            ${esc(s)} ${s !== "All" ? `(${c[s] || 0})` : `(${(c["Pending Review"] || 0) + (c.Approved || 0) + (c.Rejected || 0)})`}
          </button>`).join("")}
      </div>
      ${data.items.length ? data.items.map((item) => `
        <div class="card mb-4">
          <div class="card-header">
            <div>
              <div class="mono muted">${esc(item.ticket?.ticket_code || "")} · Draft v${item.version} · ${fmtDate(item.created_at)}</div>
              <div class="card-title">${esc(item.ticket?.subject || item.subject_line || "Support Draft")}</div>
            </div>
            <div class="flex gap-2">
              ${statusBadge(item.review_status)}
              ${item.ready_to_send ? `<span class="badge badge-success">Ready to Send</span>` : ""}
              ${item.escalation_required ? `<span class="badge badge-danger">Escalation</span>` : ""}
            </div>
          </div>
          <div class="grid-2">
            <div>
              <div class="muted mb-2"><strong>Customer Message (${esc(item.ticket?.customer_name || "")}):</strong></div>
              <div class="draft-box mb-3" style="font-size:12.5px;">${esc(item.ticket?.description || "")}</div>
              <div class="muted mb-2"><strong>Retrieved Knowledge Sources:</strong></div>
              ${(item.sources || []).slice(0, 3).map((s) => `<span class="badge badge-neutral" style="margin:0 6px 6px 0;">${esc(s.filename)} (${Number(s.similarity).toFixed(2)})</span>`).join("") || `<span class="muted">None</span>`}
              ${item.escalation_notes ? `<div class="banner banner-warning mt-3" style="padding:10px;">${esc(item.escalation_notes)}</div>` : ""}
            </div>
            <div>
              <div class="form-group">
                <label>Editable AI Draft (Human Reviewer Override)</label>
                <textarea class="textarea textarea-lg" id="edit-${item.id}">${esc(item.final_text)}</textarea>
              </div>
              <div class="form-group">
                <label>Reviewer Comments</label>
                <input class="input" id="comment-${item.id}" placeholder="Add review justification or edit notes..." value="${esc(item.reviewer_comments || "")}" />
              </div>
              <div class="flex gap-2" style="flex-wrap:wrap;">
                <button class="btn btn-secondary btn-sm" data-act="save" data-id="${item.id}">💾 Save Edit</button>
                <button class="btn btn-success btn-sm" data-act="approve" data-id="${item.id}">✅ Approve &amp; Mark Ready</button>
                <button class="btn btn-danger btn-sm" data-act="reject" data-id="${item.id}">🚫 Reject</button>
                ${item.review_status === "Approved" ? `<button class="btn btn-primary btn-sm" data-act="copy" data-id="${item.id}">📋 Copy Final Reply</button>` : ""}
              </div>
            </div>
          </div>
        </div>`).join("") : `
        <div class="card"><div class="empty-state">
          <div class="empty-icon">🛡️</div>
          <div>No drafts in <strong>${esc(statusFilter)}</strong>. Generate a draft in the AI Response Generator first.</div>
          <button class="btn btn-primary btn-sm mt-3" data-nav="generator">Open AI Response Generator</button>
        </div></div>`}`;

    wireInlineNav(el);
    el.querySelectorAll("[data-tab]").forEach((btn) => btn.addEventListener("click", () => renderReviewCenter(btn.dataset.tab)));
    el.querySelectorAll("[data-act]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = btn.dataset.id;
        const act = btn.dataset.act;
        const text = document.getElementById(`edit-${id}`).value;
        const comment = document.getElementById(`comment-${id}`).value;
        if (act === "copy") {
          await navigator.clipboard.writeText(text);
          toast("Approved reply copied to clipboard (manual send).", "success");
          return;
        }
        try {
          if (act === "save") {
            await API.put(`/api/reviews/${id}/edit`, { edited_text: text, comments: comment });
            toast("Draft edit saved & logged.", "success");
          } else {
            await API.post(`/api/reviews/${id}/decision`, { action: act, edited_text: text, comments: comment });
            toast(`Response ${act === "approve" ? "approved & ready to send" : "rejected"}.`, act === "approve" ? "success" : "info");
          }
          await renderReviewCenter(statusFilter);
          refreshReviewBadge();
        } catch (err) { toast(err.message, "error"); }
      });
    });
  }

  // ---------- 8. EVALUATION CENTER ----------
  async function renderEvaluation() {
    setLoading("Loading evaluation suite...");
    const [casesRes, runsRes] = await Promise.all([API.get("/api/evaluation/cases"), API.get("/api/evaluation/runs")]);
    const latest = runsRes.runs[0] || null;
    const el = document.getElementById("pageContent");

    const catCounts = {};
    casesRes.cases.forEach((c) => { catCounts[c.category] = (catCounts[c.category] || 0) + 1; });

    el.innerHTML = `
      <div class="card mb-4">
        <div class="card-header">
          <div>
            <div class="card-title">24-Case Evaluation Suite</div>
            <div class="card-sub">Zero fake scores — runs real RAG embeddings, prompt-injection checks, and optional full Gemini LLM-as-a-Judge grading.</div>
          </div>
          <div class="flex gap-2">
            <button id="runRagEvalBtn" class="btn btn-primary">🧪 Run RAG &amp; Guardrails Test</button>
            <button id="runGeminiEvalBtn" class="btn btn-secondary">🤖 Run Full Gemini Eval</button>
          </div>
        </div>
        <div class="flex gap-2" style="flex-wrap:wrap;">
          ${Object.entries(catCounts).map(([k, v]) => `<span class="badge badge-neutral">${esc(k.replace("_", " "))}: ${v}</span>`).join("")}
        </div>
      </div>

      ${latest ? `
        <div class="kpi-grid">
          <div class="kpi-card"><div class="kpi-label">Latest Run Mode</div><div class="kpi-value" style="font-size:17px;margin-top:4px;">${esc(latest.mode)}</div><div class="kpi-hint">${fmtDate(latest.created_at)}</div></div>
          <div class="kpi-card"><div class="kpi-label">Passed / Total</div><div class="kpi-value" style="color:var(--success);">${latest.passed_cases}/${latest.total_cases}</div><div class="kpi-hint">${latest.failed_cases} failed</div></div>
          <div class="kpi-card"><div class="kpi-label">Retrieval Hit Rate</div><div class="kpi-value" style="color:var(--primary);">${latest.retrieval_hit_rate}%</div></div>
          <div class="kpi-card"><div class="kpi-label">Overall Score</div><div class="kpi-value">${latest.overall_score} / 5.0</div><div class="kpi-hint">${latest.duration_ms} ms</div></div>
        </div>
        ${latest.mode === "full_gemini" ? `
          <div class="card mb-4">
            <div class="card-title mb-3">Gemini Quality Dimensions</div>
            ${Charts.bars({
              "Relevance": latest.relevance_score || 0,
              "Factual Consistency": latest.factual_consistency_score || 0,
              "KB Grounding": latest.kb_grounding_score || 0,
              "Completeness": latest.completeness_score || 0,
              "Professional Tone": latest.professional_tone_score || 0,
              "Response Accuracy": latest.accuracy_score || 0,
            }, {}, 5)}
          </div>` : ""}
        <div class="card mb-4">
          <div class="card-title mb-2">Improvement Recommendations</div>
          <ul style="margin-left:18px;" class="muted">${(latest.recommendations || []).map((r) => `<li style="margin-bottom:5px;">${esc(r)}</li>`).join("")}</ul>
        </div>
        <div class="card">
          <div class="card-title mb-3">Per-Case Results (${latest.results.length})</div>
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>ID</th><th>Category</th><th>Test Case</th><th>Top Sim</th><th>Retrieval</th><th>Security</th><th>Result</th></tr></thead>
              <tbody>
                ${latest.results.map((r) => `
                  <tr>
                    <td class="mono">${esc(r.id)}</td>
                    <td><span class="badge badge-neutral">${esc(r.category)}</span></td>
                    <td><strong>${esc(r.title)}</strong><div class="muted">${esc(r.query)}</div></td>
                    <td class="mono">${Number(r.top_similarity || 0).toFixed(2)}</td>
                    <td>${r.retrieval_hit ? `<span class="badge badge-success">Hit</span>` : `<span class="badge badge-warning">Miss</span>`}</td>
                    <td>${r.injection_check_passed ? `<span class="badge badge-success">Pass</span>` : `<span class="badge badge-danger">Fail</span>`}</td>
                    <td>${r.passed ? `<span class="badge badge-success">PASS</span>` : `<span class="badge badge-danger">FAIL</span>`}</td>
                  </tr>`).join("")}
              </tbody>
            </table>
          </div>
        </div>
      ` : `<div class="card"><div class="empty-state">No evaluation runs recorded yet. Click <strong>Run RAG &amp; Guardrails Test</strong> to run real verification across all ${casesRes.total} test cases!</div></div>`}`;

    const runEval = async (mode, btnId, origLabel) => {
      const btn = document.getElementById(btnId);
      btn.disabled = true; btn.innerHTML = `<span class="spinner ${mode === "rag_only" ? "" : "spinner-dark"}"></span> Running...`;
      try {
        await API.post("/api/evaluation/run", { mode });
        toast(`Evaluation (${mode}) completed!`, "success");
        await renderEvaluation();
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false; btn.textContent = origLabel;
      }
    };
    document.getElementById("runRagEvalBtn").addEventListener("click", () => runEval("rag_only", "runRagEvalBtn", "🧪 Run RAG & Guardrails Test"));
    document.getElementById("runGeminiEvalBtn").addEventListener("click", () => runEval("full_gemini", "runGeminiEvalBtn", "🤖 Run Full Gemini Eval"));
  }

  // ---------- 9. RESPONSE HISTORY ----------
  async function renderHistory(search = "", status = "All") {
    setLoading("Loading audit history...");
    const qs = new URLSearchParams();
    if (search) qs.set("search", search);
    if (status && status !== "All") qs.set("review_status", status);
    const data = await API.get(`/api/history?${qs.toString()}`);
    const el = document.getElementById("pageContent");

    el.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div><div class="card-title">Complete Response Audit History (${data.total})</div><div class="card-sub">Original query, AI analysis, KB citations, draft, edits, decisions, and timestamps.</div></div>
        </div>
        <div class="filter-bar">
          <input id="hSearch" class="input" placeholder="Search ticket, response text, reviewer comments..." value="${esc(search)}" />
          <select id="hStatus" class="select">
            ${["All", "Pending Review", "Approved", "Rejected"].map((s) => `<option ${status === s ? "selected" : ""}>${esc(s)}</option>`).join("")}
          </select>
          <button id="hFilterBtn" class="btn btn-secondary">Filter</button>
        </div>
        ${data.history.length ? data.history.map((h) => `
          <div class="source-card">
            <div class="source-head">
              <div><strong>${esc(h.ticket?.ticket_code || "")}</strong> — ${esc(h.ticket?.subject || "")} <span class="muted">(v${h.version} · ${fmtDate(h.created_at)})</span></div>
              <div class="flex gap-2">${statusBadge(h.review_status)} ${h.ready_to_send ? `<span class="badge badge-success">Ready</span>` : ""}</div>
            </div>
            <div class="muted mb-2"><strong>Query:</strong> ${esc((h.ticket?.description || "").slice(0, 220))}</div>
            <div class="draft-box mb-2" style="font-size:12.5px;">${esc(h.final_text)}</div>
            <div class="muted"><strong>Reviewer:</strong> ${esc(h.reviewer_name || "Pending")} · <strong>Comments:</strong> ${esc(h.reviewer_comments || "—")} · <strong>Sources:</strong> ${(h.sources || []).map((s) => esc(s.filename)).join(", ") || "None"}</div>
          </div>`).join("") : `<div class="empty-state">No response history yet. Generate &amp; review AI drafts to populate the audit trail.</div>`}
      </div>`;

    document.getElementById("hFilterBtn").addEventListener("click", () => {
      renderHistory(document.getElementById("hSearch").value.trim(), document.getElementById("hStatus").value);
    });
  }

  // ---------- 10. SETTINGS ----------
  async function renderSettings() {
    setLoading("Loading settings...");
    const { settings: s } = await API.get("/api/settings");
    const el = document.getElementById("pageContent");

    el.innerHTML = `
      <div class="grid-2">
        <div class="card">
          <div class="card-header"><div class="card-title">RAG &amp; AI Runtime Parameters</div></div>
          <form id="settingsForm">
            <div class="form-group"><label>Gemini Model</label><input id="sModel" class="input" value="${esc(s.gemini_model)}" /></div>
            <div class="form-grid">
              <div class="form-group"><label>RAG Top-K Chunks</label><input id="sTopK" class="input" type="number" min="1" max="10" value="${s.rag_top_k}" /></div>
              <div class="form-group"><label>Min Similarity Threshold</label><input id="sMinSim" class="input" type="number" step="0.01" min="0" max="0.95" value="${s.rag_min_similarity}" /></div>
            </div>
            <div class="form-grid">
              <div class="form-group"><label>Chunk Size (chars)</label><input id="sChunk" class="input" type="number" min="200" max="2000" value="${s.chunk_size}" /></div>
              <div class="form-group"><label>Chunk Overlap (chars)</label><input id="sOverlap" class="input" type="number" min="0" max="500" value="${s.chunk_overlap}" /></div>
            </div>
            <div class="form-group"><label>Default Reply Tone (optional)</label><input id="sTone" class="input" placeholder="Leave blank for automatic sentiment tone" value="${esc(s.default_tone)}" /></div>
            <button type="submit" class="btn btn-primary">Save Settings</button>
          </form>
        </div>

        <div class="card">
          <div class="card-header"><div class="card-title">API Security &amp; Connection Diagnostics</div></div>
          <div class="banner ${s.gemini_configured ? "banner-success" : "banner-warning"}">
            <div>
              <strong>Gemini API Key:</strong> <span class="mono">${esc(s.gemini_key_masked)}</span><br/>
              <span class="muted">Keys are saved server-side in <code>.env</code> and are never sent back to the browser.</span>
            </div>
          </div>
          ${s.app_env === "production"
            ? `<div class="banner banner-info"><span>🔒</span><div>Production mode active: update <code>GEMINI_API_KEY</code> in your Render Environment Variables dashboard.</div></div>`
            : `<div class="form-group">
                <label for="sApiKey">Paste &amp; Save Gemini API Key (saved locally to <code>.env</code>)</label>
                <div class="flex gap-2">
                  <input id="sApiKey" class="input" type="password" autocomplete="off" placeholder="AIza..." />
                  <button id="saveApiKeyBtn" type="button" class="btn btn-secondary">Save Key</button>
                </div>
              </div>`}
          <button id="testGeminiBtn" class="btn btn-primary mb-3">🔌 Test Gemini Connection</button>
          <div id="testGeminiOut" class="mb-4"></div>
          <div style="padding:14px;border-radius:10px;background:var(--bg-subtle);font-size:12.5px;">
            <div><strong>Vector Backend:</strong> ${esc(s.vector_backend)}</div>
            <div class="mt-2"><strong>Embedding Model:</strong> ${esc(s.embedding_model)}</div>
            <div class="mt-2"><strong>Human Review Mandatory:</strong> <span class="badge badge-success">Enforced</span></div>
            <div class="mt-2"><strong>Auto-Send Email:</strong> <span class="badge badge-danger">Disabled by Policy</span></div>
          </div>
        </div>
      </div>`;

    document.getElementById("settingsForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await API.put("/api/settings", {
          gemini_model: document.getElementById("sModel").value.trim(),
          rag_top_k: Number(document.getElementById("sTopK").value),
          rag_min_similarity: Number(document.getElementById("sMinSim").value),
          chunk_size: Number(document.getElementById("sChunk").value),
          chunk_overlap: Number(document.getElementById("sOverlap").value),
          default_tone: document.getElementById("sTone").value.trim(),
        });
        toast("Settings saved!", "success");
      } catch (err) { toast(err.message, "error"); }
    });

    const saveKeyBtn = document.getElementById("saveApiKeyBtn");
    if (saveKeyBtn) saveKeyBtn.addEventListener("click", async () => {
      const inp = document.getElementById("sApiKey");
      const key = inp.value.trim();
      if (!key) {
        toast("Please paste your Gemini API key first.", "error");
        return;
      }
      const btn = document.getElementById("saveApiKeyBtn");
      btn.disabled = true; btn.textContent = "Saving...";
      try {
        const res = await API.post("/api/settings/api-key", { api_key: key });
        inp.value = "";
        updateGeminiBanner(res.gemini_configured, document.getElementById("sModel").value.trim());
        toast(`Saved securely to .env (${res.gemini_key_masked})!`, "success");
        await renderSettings();
      } catch (err) {
        toast(err.message, "error");
        btn.disabled = false; btn.textContent = "Save Key";
      }
    });

    document.getElementById("testGeminiBtn").addEventListener("click", async () => {
      const btn = document.getElementById("testGeminiBtn");
      const out = document.getElementById("testGeminiOut");
      btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> Testing...`;
      try {
        const res = await API.post("/api/settings/test-gemini");
        if (res.ok) {
          out.innerHTML = `<div class="banner banner-success">✅ Connected to <strong>${esc(res.result.model)}</strong> in ${res.result.latency_ms} ms!</div>`;
          updateGeminiBanner(true, res.result.model);
        } else {
          out.innerHTML = `<div class="banner banner-danger">❌ ${esc(res.error)}</div>`;
        }
      } catch (err) {
        out.innerHTML = `<div class="banner banner-danger">❌ ${esc(err.message)}</div>`;
      } finally {
        btn.disabled = false; btn.textContent = "🔌 Test Gemini Connection";
      }
    });
  }

  // ---------- Bootstrap ----------
  function initEvents() {
    document.querySelectorAll(".nav-item").forEach((b) => {
      b.addEventListener("click", () => navigate(b.dataset.page));
    });
    document.getElementById("topbarCreateBtn").addEventListener("click", () => navigate("create-ticket"));
    document.getElementById("mobileMenuBtn").addEventListener("click", () => {
      document.getElementById("sidebar").classList.toggle("open");
      document.getElementById("sidebarBackdrop").classList.toggle("open");
    });
    document.getElementById("sidebarBackdrop").addEventListener("click", () => {
      document.getElementById("sidebar").classList.remove("open");
      document.getElementById("sidebarBackdrop").classList.remove("open");
    });
    document.getElementById("themeToggleBtn").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      setTheme(next);
    });
    document.getElementById("logoutBtn").addEventListener("click", async () => {
      try { await API.post("/api/auth/logout"); } catch { /* ignore */ }
      API.clearSession();
      showLogin();
    });
    document.getElementById("loginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = document.getElementById("loginError");
      errBox.classList.add("hidden");
      try {
        const res = await API.post("/api/auth/login", {
          email: document.getElementById("loginEmail").value.trim(),
          password: document.getElementById("loginPassword").value,
        });
        API.setSession(res.token, res.user);
        showApp(res.user);
        await navigate("dashboard");
      } catch (err) {
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      }
    });
    document.getElementById("demoLoginBtn").addEventListener("click", async () => {
      try {
        const res = await API.post("/api/auth/demo-login");
        API.setSession(res.token, res.user);
        showApp(res.user);
        toast("Welcome to the Arrow Stack Support Copilot!", "success");
        await navigate("dashboard");
      } catch (err) {
        const errBox = document.getElementById("loginError");
        errBox.textContent = err.message;
        errBox.classList.remove("hidden");
      }
    });
  }

  async function boot() {
    setTheme(localStorage.getItem("asc_theme") || "light");
    initEvents();
    const user = API.getUser();
    if (API.getToken() && user) {
      showApp(user);
      await navigate("dashboard");
    } else {
      showLogin();
    }
  }

  boot();
})();
