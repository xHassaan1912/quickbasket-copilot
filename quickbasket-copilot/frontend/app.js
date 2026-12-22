(() => {
  const ACTION_TOOLS = new Set(["issue_refund", "create_ticket"]);

  function createThreadId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return "web-" + window.crypto.randomUUID().slice(0, 8);
    }
    return "web-" + Math.random().toString(36).slice(2, 10);
  }

  const state = {
    threadId: createThreadId(),
    pendingApprovals: [],
    activeTab: "tickets",
    tickets: [],
    refunds: [],
    busy: false,
  };

  const threadIdLabel = document.getElementById("thread-id-label");
  const newChatBtn = document.getElementById("new-chat-btn");
  const chatMessages = document.getElementById("chat-messages");
  const errorBanner = document.getElementById("error-banner");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const sendBtn = document.getElementById("send-btn");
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

  function appendMessage(role, text, toolsCalled) {
    const row = document.createElement("div");
    row.className = "msg-row msg-row--" + role;

    if (role !== "system") {
      const meta = document.createElement("div");
      meta.className = "msg-meta";
      meta.textContent = role === "user" ? "Customer" : "QuickBasket Copilot";
      row.appendChild(meta);
    }

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble msg-bubble--" + role;
    bubble.textContent = text;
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
    bubble.textContent = "Checking guardrails & tools...";
    row.appendChild(bubble);
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return row;
  }

  function renderApprovalCard() {
    const pending = state.pendingApprovals;
    if (!pending || pending.length === 0) {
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

  async function refreshStaffPanel() {
    try {
      const [summaryRes, ticketsRes, refundsRes] = await Promise.all([
        fetch("/logs/summary"),
        fetch("/tickets"),
        fetch("/refunds"),
      ]);
      if (!summaryRes.ok || !ticketsRes.ok || !refundsRes.ok) {
        throw new Error("Could not refresh staff panel data.");
      }
      const [summary, tickets, refunds] = await Promise.all([
        summaryRes.json(),
        ticketsRes.json(),
        refundsRes.json(),
      ]);
      renderMetrics(summary);
      state.tickets = Array.isArray(tickets) ? tickets : [];
      state.refunds = Array.isArray(refunds) ? refunds : [];
      renderRecords();
    } catch (err) {
      showError(err instanceof Error ? err.message : "Failed to load staff panel.");
    }
  }

  function handleAgentResponse(data) {
    if (data.status === "approval_required") {
      state.pendingApprovals = Array.isArray(data.pending_approvals)
        ? data.pending_approvals
        : [];
      renderApprovalCard();
      appendMessage(
        "system",
        "Refund paused for staff approval. Review details in the Staff Panel to approve or reject.",
        data.tools_called
      );
      return;
    }

    state.pendingApprovals = [];
    renderApprovalCard();
    appendMessage("bot", data.reply || "", data.tools_called);
  }

  async function sendChatMessage(text) {
    if (state.busy) {
      return;
    }
    showError("");
    appendMessage("user", text || "(empty message)", []);
    const typingRow = appendTypingIndicator();
    setBusy(true);

    try {
      const res = await fetch("/chat", {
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
      typingRow.remove();
      handleAgentResponse(data);
    } catch (err) {
      typingRow.remove();
      showError(err instanceof Error ? err.message : "Failed to send message.");
    } finally {
      setBusy(false);
      await refreshStaffPanel();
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
      const res = await fetch("/approve", {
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
      typingRow.remove();
      handleAgentResponse(data);
    } catch (err) {
      typingRow.remove();
      showError(err instanceof Error ? err.message : "Approval failed.");
    } finally {
      setBusy(false);
      await refreshStaffPanel();
    }
  }

  function resetChat() {
    state.threadId = createThreadId();
    state.pendingApprovals = [];
    threadIdLabel.textContent = state.threadId;
    chatMessages.replaceChildren();
    showError("");
    renderApprovalCard();
    appendMessage(
      "bot",
      "Assalam-o-Alaikum! I am QuickBasket Support Copilot. Ask about your order, products, delivery, or refunds.",
      []
    );
  }

  chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = chatInput.value;
    chatInput.value = "";
    sendChatMessage(text);
  });

  newChatBtn.addEventListener("click", () => {
    resetChat();
  });

  refreshBtn.addEventListener("click", () => {
    refreshStaffPanel();
  });

  approveBtn.addEventListener("click", () => {
    submitApproval("approve");
  });

  rejectBtn.addEventListener("click", () => {
    submitApproval("reject");
  });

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

  for (const chip of document.querySelectorAll("[data-quick-msg]")) {
    chip.addEventListener("click", () => {
      const msg = chip.getAttribute("data-quick-msg") || "";
      if (msg) {
        sendChatMessage(msg);
      }
    });
  }

  resetChat();
  refreshStaffPanel();
})();
