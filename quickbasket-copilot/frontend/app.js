(() => {
  const ACTION_TOOLS = new Set(["issue_refund", "create_ticket"]);
  const API_BASE =
    (typeof window.QUICKBASKET_API_URL === "string" &&
      window.QUICKBASKET_API_URL.trim().replace(/\/+$/, "")) ||
    "http://127.0.0.1:8000";

  function createThreadId() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return "web-" + window.crypto.randomUUID().slice(0, 8);
    }
    return "web-" + Math.random().toString(36).slice(2, 10);
  }

  const state = {
    threadId: createThreadId(),
    activeView: "customer",
    activeCategory: "all",
    searchQuery: "",
    pendingApprovals: [],
    activeTab: "tickets",
    tickets: [],
    refunds: [],
    busy: false,
  };

  // View switching elements
  const viewCustomerBtn = document.getElementById("view-customer-btn");
  const viewStaffBtn = document.getElementById("view-staff-btn");
  const backToStoreBtn = document.getElementById("back-to-store-btn");
  const customerView = document.getElementById("customer-view");
  const staffView = document.getElementById("staff-view");
  const staffPendingBadge = document.getElementById("staff-pending-badge");

  // Storefront elements
  const storeSearchForm = document.getElementById("store-search-form");
  const storeSearchInput = document.getElementById("store-search");
  const trackOrderForm = document.getElementById("track-order-form");
  const trackOrderInput = document.getElementById("track-order-input");
  const navTrackBtn = document.getElementById("nav-track-btn");
  const navChatBtn = document.getElementById("nav-chat-btn");
  const heroOpenChatBtn = document.getElementById("hero-open-chat-btn");
  const productsGrid = document.getElementById("products-grid");
  const catalogCount = document.getElementById("catalog-count");
  const categoryPills = document.querySelectorAll("[data-category]");

  // Floating chat widget elements
  const chatLauncher = document.getElementById("chat-launcher");
  const chatWidget = document.getElementById("chat-widget");
  const chatCloseBtn = document.getElementById("chat-close-btn");
  const threadIdLabel = document.getElementById("thread-id-label");
  const newChatBtn = document.getElementById("new-chat-btn");
  const chatMessages = document.getElementById("chat-messages");
  const errorBanner = document.getElementById("error-banner");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const sendBtn = document.getElementById("send-btn");

  // Staff panel elements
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
      refreshStaffPanel();
    }
  }

  function openChatWidget() {
    chatWidget.classList.remove("hidden");
    chatLauncher.classList.add("hidden");
    chatInput.focus();
  }

  function closeChatWidget() {
    chatWidget.classList.add("hidden");
    chatLauncher.classList.remove("hidden");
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
      meta.textContent = role === "user" ? "You" : "QuickBasket Copilot";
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
    bubble.textContent = "Checking guardrails & store data...";
    row.appendChild(bubble);
    chatMessages.appendChild(row);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return row;
  }

  function renderProducts(products) {
    catalogCount.textContent =
      "Showing " + String(products.length) + " QuickBasket item(s)";

    if (!products || products.length === 0) {
      const empty = document.createElement("p");
      empty.className = "record-empty";
      empty.textContent = "No matching products found. Try another search term.";
      productsGrid.replaceChildren(empty);
      return;
    }

    const cards = [];
    for (const item of products) {
      const card = document.createElement("article");
      card.className = "product-card";

      const thumb = document.createElement("div");
      const category = String(item.category || "grocery").toLowerCase();
      thumb.className = "product-card__thumb product-card__thumb--" + category;

      const catBadge = document.createElement("span");
      catBadge.className = "product-cat-badge";
      catBadge.textContent = category;

      const skuText = document.createElement("span");
      skuText.className = "product-sku";
      skuText.textContent = String(item.sku || "");

      thumb.appendChild(catBadge);
      thumb.appendChild(skuText);

      const body = document.createElement("div");
      body.className = "product-card__body";

      const title = document.createElement("h3");
      title.className = "product-card__name";
      title.textContent = String(item.name || "");

      const priceRow = document.createElement("div");
      priceRow.className = "product-card__row";

      const price = document.createElement("span");
      price.className = "product-price";
      price.textContent = "Rs " + String(item.price || 0);

      const stock = document.createElement("span");
      const inStock = Boolean(item.in_stock);
      stock.className =
        "stock-pill " + (inStock ? "stock-pill--in" : "stock-pill--out");
      stock.textContent = inStock ? "In Stock" : "Out of Stock";

      priceRow.appendChild(price);
      priceRow.appendChild(stock);

      const askBtn = document.createElement("button");
      askBtn.type = "button";
      askBtn.className = "product-ask-btn";
      askBtn.textContent = "Ask Support";
      askBtn.addEventListener("click", () => {
        openChatWidget();
        sendChatMessage(
          "Is " + String(item.name || "") + " (" + String(item.sku || "") + ") in stock and what is the price?"
        );
      });

      body.appendChild(title);
      body.appendChild(priceRow);
      body.appendChild(askBtn);

      card.appendChild(thumb);
      card.appendChild(body);
      cards.push(card);
    }

    productsGrid.replaceChildren(...cards);
  }

  async function loadProducts() {
    const params = new URLSearchParams();
    if (state.activeCategory && state.activeCategory !== "all") {
      params.set("category", state.activeCategory);
    }
    if (state.searchQuery.trim()) {
      params.set("q", state.searchQuery.trim());
    }
    const qs = params.toString();
    const url = API_BASE + (qs ? "/products?" + qs : "/products");

    try {
      const res = await fetch(url);
      if (!res.ok) {
        throw new Error("Could not load products.");
      }
      const items = await res.json();
      renderProducts(Array.isArray(items) ? items : []);
    } catch (_err) {
      catalogCount.textContent =
        "Unable to connect to backend API at " +
        API_BASE +
        ". Start FastAPI on port 8000.";
    }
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

  async function refreshStaffPanel() {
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
      "Assalam-o-Alaikum! Welcome to QuickBasket Support. Ask about your orders, products, delivery, or refunds.",
      [],
      null
    );
  }

  // Wire navigation & view switchers
  viewCustomerBtn.addEventListener("click", () => switchView("customer"));
  viewStaffBtn.addEventListener("click", () => switchView("staff"));
  backToStoreBtn.addEventListener("click", () => switchView("customer"));

  chatLauncher.addEventListener("click", openChatWidget);
  chatCloseBtn.addEventListener("click", closeChatWidget);
  navChatBtn.addEventListener("click", () => {
    switchView("customer");
    openChatWidget();
  });
  heroOpenChatBtn.addEventListener("click", openChatWidget);
  navTrackBtn.addEventListener("click", () => {
    switchView("customer");
    trackOrderInput.focus();
  });

  // Wire storefront search & category filters
  storeSearchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    state.searchQuery = storeSearchInput.value;
    switchView("customer");
    loadProducts();
  });

  for (const pill of categoryPills) {
    pill.addEventListener("click", () => {
      state.activeCategory = pill.getAttribute("data-category") || "all";
      for (const p of categoryPills) {
        p.classList.toggle("cat-pill--active", p === pill);
      }
      loadProducts();
    });
  }

  // Wire hero order tracker
  trackOrderForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const orderText = trackOrderInput.value.trim();
    openChatWidget();
    if (orderText) {
      sendChatMessage("Where is my order " + orderText + "?");
      trackOrderInput.value = "";
    }
  });

  // Wire chat form, quick chips, and staff controls
  chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = chatInput.value;
    chatInput.value = "";
    sendChatMessage(text);
  });

  newChatBtn.addEventListener("click", resetChat);
  refreshBtn.addEventListener("click", refreshStaffPanel);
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

  for (const chip of document.querySelectorAll("[data-quick-msg]")) {
    chip.addEventListener("click", () => {
      const msg = chip.getAttribute("data-quick-msg") || "";
      if (msg) {
        openChatWidget();
        sendChatMessage(msg);
      }
    });
  }

  resetChat();
  loadProducts();
  refreshStaffPanel();
})();
