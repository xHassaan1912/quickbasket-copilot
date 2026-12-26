(() => {
  const ACTION_TOOLS = new Set(["issue_refund", "create_ticket"]);
  const IS_LOCAL_FRONTEND =
    (window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost") &&
    window.location.port === "3000";
  const API_BASE =
    (typeof window.QUICKBASKET_API_URL === "string" &&
      window.QUICKBASKET_API_URL.trim().replace(/\/+$/, "")) ||
    (IS_LOCAL_FRONTEND ? "http://127.0.0.1:8000" : "");

  function createThreadId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return "web-" + window.crypto.randomUUID().slice(0, 8);
    }
    return "web-" + Math.random().toString(36).slice(2, 10);
  }

  function currentTimestamp() {
    const now = new Date();
    const hh = String(now.getHours()).padStart(2, "0");
    const mm = String(now.getMinutes()).padStart(2, "0");
    return hh + ":" + mm;
  }

  const state = {
    threadId: createThreadId(),
    activeView: "customer",
    pendingApprovals: [],
    activeTab: "tickets",
    tickets: [],
    refunds: [],
    busy: false,
  };

  // Navigation & status elements
  const viewCustomerBtn = document.getElementById("view-customer-btn");
  const viewStaffBtn = document.getElementById("view-staff-btn");
  const backToStoreBtn = document.getElementById("back-to-store-btn");
  const customerView = document.getElementById("customer-view");
  const staffView = document.getElementById("staff-view");
  const staffPendingBadge = document.getElementById("staff-pending-badge");
  const backendStatus = document.getElementById("backend-status");
  const backendStatusText = document.getElementById("backend-status-text");

  // Help Center & self-service elements
  const helpSearchForm = document.getElementById("help-search-form");
  const helpSearchInput = document.getElementById("help-search");
  const trackOrderForm = document.getElementById("track-order-form");
  const trackOrderInput = document.getElementById("track-order-input");

  // Embedded Live Support Chat elements
  const chatPanel = document.getElementById("chat-panel");
  const customerThreadLabel = document.getElementById("customer-thread-label");
  const threadIdLabel = document.getElementById("thread-id-label");
  const newChatBtn = document.getElementById("new-chat-btn");
  const chatMessages = document.getElementById("chat-messages");
  const errorBanner = document.getElementById("error-banner");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const sendBtn = document.getElementById("send-btn");

  // Staff Panel elements
  const refreshBtn = document.getElementById("refresh-btn");
  const approvalCard = document.getElementById("approval-card");
  const approvalBadge = document.getElementById("approval-status-badge");
  const approvalEmpty = document.getElementById("approval-empty");
  const approvalDetails = document.getElementById("approval-details");
  const approvalTool = document.getElementById("approval-tool");
  const approvalOrder = document.getElementById("approval-order");
  const approvalSku = document.getElementById("approval-sku");
  const approvalArgReason = document.getElementById("approval-arg-reason");
  const approvalReasonInput = document.getElementById("approval-reason");
  const approveBtn = document.getElementById("approve-btn");
  const rejectBtn = document.getElementById("reject-btn");

  const tabTickets = document.getElementById("tab-tickets");
  const tabRefunds = document.getElementById("tab-refunds");
  const ticketsCount = document.getElementById("tickets-count");
  const refundsCount = document.getElementById("refunds-count");
  const recordsList = document.getElementById("records-list");

  function setBackendStatus(isOnline) {
    backendStatus.classList.remove("status-pill--checking", "status-pill--online", "status-pill--offline");
    if (isOnline) {
      backendStatus.classList.add("status-pill--online");
      backendStatusText.textContent = "Support API Online";
    } else {
      backendStatus.classList.add("status-pill--offline");
      backendStatusText.textContent = "Start Backend (:8000)";
    }
  }

  function switchView(viewName) {
    state.activeView = viewName;
    const isCustomer = viewName === "customer";
    customerView.classList.toggle("hidden", !isCustomer);
    staffView.classList.toggle("hidden", isCustomer);

    viewCustomerBtn.classList.toggle("view-tab--active", isCustomer);
    viewStaffBtn.classList.toggle("view-tab--active", !isCustomer);
    viewCustomerBtn.setAttribute("aria-selected", String(isCustomer));
    viewStaffBtn.setAttribute("aria-selected", String(!isCustomer));

    if (!isCustomer) {
      refreshStaffPanel(true);
    }
  }

  function focusChatPanel() {
    switchView("customer");
    if (chatPanel && typeof chatPanel.scrollIntoView === "function") {
      chatPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
    chatInput.focus();
  }

  function showError(message) {
    if (!message) {
      errorBanner.textContent = "";
      errorBanner.classList.add("hidden");
      return;
    }
    errorBanner.textContent = message;
    errorBanner.classList.remove("hidden");
  }

  function setBusy(isBusy) {
    state.busy = isBusy;
    sendBtn.disabled = isBusy;
    chatInput.disabled = isBusy;
    approveBtn.disabled = isBusy || state.pendingApprovals.length === 0;
    rejectBtn.disabled = isBusy || state.pendingApprovals.length === 0;
  }

  function appendMessage(role, text, toolsCalled, actionButton) {
    const row = document.createElement("div");
    row.className = "msg-row msg-row--" + role;

    if (role !== "system") {
      const meta = document.createElement("div");
      meta.className = "msg-meta";

      const sender = document.createElement("span");
      sender.textContent = role === "user" ? "You" : "QuickBasket Care";

      const stamp = document.createElement("span");
      stamp.className = "msg-time";
      stamp.textContent = currentTimestamp();

      meta.appendChild(sender);
      meta.appendChild(stamp);
      row.appendChild(meta);
    }

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble msg-bubble--" + role;
    bubble.textContent = text;

    if (actionButton) {
      const btnWrap = document.createElement("div");
      btnWrap.appendChild(actionButton);
      bubble.appendChild(btnWrap);
    }

    row.appendChild(bubble);

    if (Array.isArray(toolsCalled) && toolsCalled.length > 0) {
      const badgeRow = document.createElement("div");
      badgeRow.className = "tool-badges";
      for (const toolName of toolsCalled) {
        const badge = document.createElement("span");
        const isAction = ACTION_TOOLS.has(toolName);
        badge.className =
          "tool-badge " + (isAction ? "tool-badge--action" : "tool-badge--read");
        badge.textContent = toolName;
        badgeRow.appendChild(badge);
      }
      row.appendChild(badgeRow);
    }

    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return row;
  }

  function appendTypingIndicator() {
    const row = document.createElement("div");
    row.className = "msg-row msg-row--bot";
    const bubble = document.createElement("div");
    bubble.className = "msg-bubble msg-bubble--bot msg-bubble--typing";
    bubble.textContent = "Checking order records & store policy...";
    row.appendChild(bubble);
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return row;
  }

  function renderApprovalCard() {
    const pending = state.pendingApprovals;
    if (!pending || pending.length === 0) {
      staffPendingBadge.classList.add("hidden");
      staffPendingBadge.textContent = "0";
      approvalCard.classList.remove("approval-card--active");
      approvalBadge.textContent = "Idle";
      approvalEmpty.classList.remove("hidden");
      approvalDetails.classList.add("hidden");
      approvalReasonInput.value = "";
      approveBtn.disabled = true;
      rejectBtn.disabled = true;
      return;
    }

    const first = pending[0];
    const args = first.args || {};
    staffPendingBadge.classList.remove("hidden");
    staffPendingBadge.textContent = String(pending.length);

    approvalCard.classList.add("approval-card--active");
    approvalBadge.textContent = "Action Needed";
    approvalEmpty.classList.add("hidden");
    approvalDetails.classList.remove("hidden");

    approvalTool.textContent = String(first.name || "issue_refund");
    approvalOrder.textContent = String(args.order_id || "-");
    approvalSku.textContent = String(args.sku || "-");
    approvalArgReason.textContent = String(args.reason || "-");
    approveBtn.disabled = state.busy;
    rejectBtn.disabled = state.busy;
  }

  function renderMetrics(summary) {
    const nodes = document.querySelectorAll("[data-metric]");
    for (const node of nodes) {
      const key = node.getAttribute("data-metric");
      if (key && Object.prototype.hasOwnProperty.call(summary, key)) {
        node.textContent = String(summary[key]);
      }
    }

    const blockedCard = document.querySelector('[data-metric-card="blocked"]');
    if (blockedCard) {
      blockedCard.classList.toggle("metric-tile--alert", Number(summary.blocked) > 0);
    }
    const errorsCard = document.querySelector('[data-metric-card="errors"]');
    if (errorsCard) {
      errorsCard.classList.toggle("metric-tile--alert", Number(summary.errors) > 0);
    }
  }

  function renderRecords() {
    ticketsCount.textContent = String(state.tickets.length);
    refundsCount.textContent = String(state.refunds.length);

    const items = [];
    if (state.activeTab === "tickets") {
      if (state.tickets.length === 0) {
        const empty = document.createElement("p");
        empty.className = "record-empty";
        empty.textContent = "No tickets recorded yet.";
        recordsList.replaceChildren(empty);
        return;
      }
      for (const ticket of state.tickets) {
        const card = document.createElement("div");
        card.className = "record-card";

        const top = document.createElement("div");
        top.className = "record-card__top";

        const idSpan = document.createElement("span");
        idSpan.className = "record-id";
        idSpan.textContent = String(ticket.ticket_id || "");

        const priSpan = document.createElement("span");
        const pri = String(ticket.priority || "normal").toLowerCase();
        priSpan.className = "priority-badge priority-" + pri;
        priSpan.textContent = pri;

        top.appendChild(idSpan);
        top.appendChild(priSpan);

        const summary = document.createElement("div");
        summary.textContent = String(ticket.summary || "");

        const meta = document.createElement("div");
        meta.className = "record-meta";
        const orderPart = ticket.order_id ? " | Order: " + ticket.order_id : "";
        meta.textContent = "Category: " + String(ticket.category || "other") + orderPart;

        card.appendChild(top);
        card.appendChild(summary);
        card.appendChild(meta);
        items.push(card);
      }
    } else {
      if (state.refunds.length === 0) {
        const empty = document.createElement("p");
        empty.className = "record-empty";
        empty.textContent = "No refunds issued yet.";
        recordsList.replaceChildren(empty);
        return;
      }
      for (const refund of state.refunds) {
        const card = document.createElement("div");
        card.className = "record-card";

        const top = document.createElement("div");
        top.className = "record-card__top";

        const idSpan = document.createElement("span");
        idSpan.className = "record-id";
        idSpan.textContent = String(refund.refund_id || "");

        const amtSpan = document.createElement("span");
        amtSpan.className = "record-id";
        amtSpan.textContent = "Rs " + String(refund.amount || 0);

        top.appendChild(idSpan);
        top.appendChild(amtSpan);

        const meta = document.createElement("div");
        meta.className = "record-meta";
        meta.textContent =
          "Order: " +
          String(refund.order_id || "") +
          " | SKU: " +
          String(refund.sku || "") +
          " | Reason: " +
          String(refund.reason || "");

        card.appendChild(top);
        card.appendChild(meta);
        items.push(card);
      }
    }

    recordsList.replaceChildren(...items);
  }

  async function refreshStaffPanel(surfaceErrors) {
    try {
      const [summaryRes, ticketsRes, refundsRes] = await Promise.all([
        fetch(API_BASE + "/logs/summary"),
        fetch(API_BASE + "/tickets"),
        fetch(API_BASE + "/refunds"),
      ]);
      if (!summaryRes.ok || !ticketsRes.ok || !refundsRes.ok) {
        throw new Error("Could not refresh staff panel data.");
      }
      const [summary, tickets, refunds] = await Promise.all([
        summaryRes.json(),
        ticketsRes.json(),
        refundsRes.json(),
      ]);
      setBackendStatus(true);
      renderMetrics(summary);
      state.tickets = Array.isArray(tickets) ? tickets : [];
      state.refunds = Array.isArray(refunds) ? refunds : [];
      renderRecords();
    } catch (err) {
      setBackendStatus(false);
      if (surfaceErrors) {
        showError(
          err instanceof Error
            ? err.message + " Make sure FastAPI is running on " + API_BASE + "."
            : "Failed to load staff panel."
        );
      }
    }
  }

  function handleAgentResponse(data) {
    if (data.status === "approval_required") {
      state.pendingApprovals = Array.isArray(data.pending_approvals)
        ? data.pending_approvals
        : [];
      renderApprovalCard();

      const openStaffBtn = document.createElement("button");
      openStaffBtn.type = "button";
      openStaffBtn.className = "system-action-btn";
      openStaffBtn.textContent = "Open Staff Panel to Approve/Reject";
      openStaffBtn.addEventListener("click", () => {
        switchView("staff");
      });

      appendMessage(
        "system",
        "Your refund request is waiting for staff confirmation.",
        data.tools_called,
        openStaffBtn
      );
      return;
    }

    state.pendingApprovals = [];
    renderApprovalCard();
    appendMessage("bot", data.reply || "", data.tools_called, null);
  }

  async function sendChatMessage(text) {
    if (state.busy) {
      return;
    }
    showError("");
    appendMessage("user", text || "(empty message)", [], null);
    const typingRow = appendTypingIndicator();
    setBusy(true);

    try {
      const res = await fetch(API_BASE + "/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          thread_id: state.threadId,
          message: text,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Chat request failed.");
      }
      setBackendStatus(true);
      typingRow.remove();
      handleAgentResponse(data);
    } catch (err) {
      setBackendStatus(false);
      typingRow.remove();
      showError(
        err instanceof Error
          ? err.message + " Check that FastAPI backend is running on " + API_BASE + "."
          : "Failed to send message."
      );
    } finally {
      setBusy(false);
      await refreshStaffPanel(false);
    }
  }

  async function submitApproval(decision) {
    if (state.busy || state.pendingApprovals.length === 0) {
      return;
    }
    showError("");
    const reason = approvalReasonInput.value.trim();
    const typingRow = appendTypingIndicator();
    setBusy(true);

    try {
      const res = await fetch(API_BASE + "/approve", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          thread_id: state.threadId,
          decision: decision,
          reason: reason,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Approval request failed.");
      }
      setBackendStatus(true);
      typingRow.remove();
      handleAgentResponse(data);
    } catch (err) {
      setBackendStatus(false);
      typingRow.remove();
      showError(err instanceof Error ? err.message : "Approval failed.");
    } finally {
      setBusy(false);
      await refreshStaffPanel(false);
    }
  }

  function resetChat() {
    state.threadId = createThreadId();
    state.pendingApprovals = [];
    threadIdLabel.textContent = state.threadId;
    customerThreadLabel.textContent = state.threadId;
    chatMessages.replaceChildren();
    showError("");
    renderApprovalCard();
    appendMessage(
      "bot",
      "Assalam-o-Alaikum! Welcome to QuickBasket Customer Care. Share your Order ID or question and I will check our records right away.",
      [],
      null
    );
  }

  // Wire view switchers
  viewCustomerBtn.addEventListener("click", () => switchView("customer"));
  viewStaffBtn.addEventListener("click", () => switchView("staff"));
  backToStoreBtn.addEventListener("click", () => switchView("customer"));

  // Wire Help Center search hero
  helpSearchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const query = helpSearchInput.value.trim();
    if (!query) {
      focusChatPanel();
      return;
    }
    helpSearchInput.value = "";
    focusChatPanel();
    sendChatMessage(query);
  });

  // Wire Quick Order Tracker card
  trackOrderForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const orderText = trackOrderInput.value.trim();
    focusChatPanel();
    if (orderText) {
      sendChatMessage("Where is my order " + orderText + "?");
      trackOrderInput.value = "";
    }
  });

  // Wire chat composer, quick prompts, and staff controls
  chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = chatInput.value;
    chatInput.value = "";
    sendChatMessage(text);
  });

  newChatBtn.addEventListener("click", resetChat);
  refreshBtn.addEventListener("click", () => refreshStaffPanel(true));
  approveBtn.addEventListener("click", () => submitApproval("approve"));
  rejectBtn.addEventListener("click", () => submitApproval("reject"));

  tabTickets.addEventListener("click", () => {
    state.activeTab = "tickets";
    tabTickets.classList.add("tab-btn--active");
    tabRefunds.classList.remove("tab-btn--active");
    tabTickets.setAttribute("aria-selected", "true");
    tabRefunds.setAttribute("aria-selected", "false");
    renderRecords();
  });

  tabRefunds.addEventListener("click", () => {
    state.activeTab = "refunds";
    tabRefunds.classList.add("tab-btn--active");
    tabTickets.classList.remove("tab-btn--active");
    tabRefunds.setAttribute("aria-selected", "true");
    tabTickets.setAttribute("aria-selected", "false");
    renderRecords();
  });

  for (const trigger of document.querySelectorAll("[data-quick-msg]")) {
    trigger.addEventListener("click", () => {
      const msg = trigger.getAttribute("data-quick-msg") || "";
      if (msg) {
        focusChatPanel();
        sendChatMessage(msg);
      }
    });
  }

  resetChat();
  refreshStaffPanel(false);
})();
