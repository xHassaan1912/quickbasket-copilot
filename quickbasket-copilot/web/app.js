(() => {
  const API_BASE =
    window.QUICKBASKET_API_BASE ||
    (window.location.protocol === "file:" ? "http://localhost:8000" : "http://localhost:8000");

  const state = {
    token: sessionStorage.getItem("qb_token") || "",
    customerId: sessionStorage.getItem("qb_customer_id") || "",
    name: sessionStorage.getItem("qb_customer_name") || "",
    chatId: createChatId(),
    busy: false,
  };

  const loginView = document.getElementById("login-view");
  const chatView = document.getElementById("chat-view");
  const ticketsView = document.getElementById("tickets-view");
  const sessionNav = document.getElementById("session-nav");
  const customerLabel = document.getElementById("customer-label");

  const loginForm = document.getElementById("login-form");
  const customerIdInput = document.getElementById("customer-id");
  const phoneLast4Input = document.getElementById("phone-last4");
  const loginError = document.getElementById("login-error");
  const loginBtn = document.getElementById("login-btn");

  const chatMessages = document.getElementById("chat-messages");
  const typingIndicator = document.getElementById("typing-indicator");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const sendBtn = document.getElementById("send-btn");
  const talkHumanBtn = document.getElementById("talk-human-btn");

  const tabChatBtn = document.getElementById("tab-chat-btn");
  const tabTicketsBtn = document.getElementById("tab-tickets-btn");
  const newChatBtn = document.getElementById("new-chat-btn");
  const logoutBtn = document.getElementById("logout-btn");
  const refreshTicketsBtn = document.getElementById("refresh-tickets-btn");
  const ticketsList = document.getElementById("tickets-list");

  function createChatId() {
    return "chat-" + Math.random().toString(36).slice(2, 10);
  }

  function authHeaders() {
    return {
      "Content-Type": "application/json",
      Authorization: `Bearer ${state.token}`,
    };
  }

  function showError(msg) {
    loginError.textContent = msg;
    loginError.classList.remove("hidden");
  }

  function clearError() {
    loginError.textContent = "";
    loginError.classList.add("hidden");
  }

  function setBusy(isBusy) {
    state.busy = isBusy;
    sendBtn.disabled = isBusy;
    talkHumanBtn.disabled = isBusy;
    chatInput.disabled = isBusy;
    typingIndicator.classList.toggle("hidden", !isBusy);
  }

  function showTab(tab) {
    const isChat = tab === "chat";
    chatView.classList.toggle("hidden", !isChat);
    ticketsView.classList.toggle("hidden", isChat);
    tabChatBtn.classList.toggle("active", isChat);
    tabTicketsBtn.classList.toggle("active", !isChat);
    if (!isChat) {
      loadTickets();
    }
  }

  function renderAuthState() {
    const loggedIn = Boolean(state.token);
    loginView.classList.toggle("hidden", loggedIn);
    sessionNav.classList.toggle("hidden", !loggedIn);
    if (loggedIn) {
      customerLabel.textContent = `${state.name} (${state.customerId})`;
      showTab("chat");
      if (!chatMessages.children.length) {
        appendMessage(
          "bot",
          `Assalam-o-Alaikum ${state.name}! How can I help with your QuickBasket order today?`,
          [],
          null
        );
      }
    } else {
      chatView.classList.add("hidden");
      ticketsView.classList.add("hidden");
      chatMessages.innerHTML = "";
    }
  }

  function appendMessage(role, text, sources = [], ticket = null) {
    const el = document.createElement("div");
    el.className = `msg ${role === "user" ? "msg-user" : "msg-bot"}`;

    const body = document.createElement("div");
    body.textContent = text;
    el.appendChild(body);

    if (Array.isArray(sources) && sources.length > 0) {
      const srcEl = document.createElement("div");
      srcEl.className = "msg-sources";
      srcEl.textContent = "Sources: " + sources.join(" · ");
      el.appendChild(srcEl);
    }

    if (ticket && ticket.ticket_id) {
      const tEl = document.createElement("div");
      tEl.className = "msg-ticket";
      tEl.textContent = `Ticket ${ticket.ticket_id} · Status: ${ticket.status}`;
      el.appendChild(tEl);
    }

    chatMessages.appendChild(el);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  async function sendChatMessage(message) {
    if (!message.trim() || state.busy) return;
    appendMessage("user", message);
    setBusy(true);
    try {
      const res = await fetch(`${API_BASE}/api/chat`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ chat_id: state.chatId, message }),
      });
      if (res.status === 401) {
        handleForceLogout("Your session expired. Please log in again.");
        return;
      }
      const data = await res.json();
      if (!res.ok) {
        appendMessage("bot", data.detail || "Sorry, something went wrong. Please try again.");
        return;
      }
      appendMessage("bot", data.reply || "", data.sources || [], data.ticket || null);
    } catch (_err) {
      appendMessage("bot", "Could not reach QuickBasket support. Please try again.");
    } finally {
      setBusy(false);
      chatInput.focus();
    }
  }

  async function loadTickets() {
    ticketsList.innerHTML = '<p class="muted">Loading your tickets…</p>';
    try {
      const res = await fetch(`${API_BASE}/api/tickets`, {
        method: "GET",
        headers: authHeaders(),
      });
      if (res.status === 401) {
        handleForceLogout("Your session expired. Please log in again.");
        return;
      }
      const data = await res.json();
      const tickets = Array.isArray(data.tickets) ? data.tickets : [];
      if (tickets.length === 0) {
        ticketsList.innerHTML = '<p class="muted">You have no support tickets yet.</p>';
        return;
      }
      ticketsList.innerHTML = "";
      tickets.forEach((t) => {
        const card = document.createElement("div");
        card.className = "ticket-card";

        const top = document.createElement("div");
        top.className = "ticket-card-top";
        top.innerHTML = `<strong>${t.ticket_id}${t.order_id ? ` · ${t.order_id}` : ""}</strong>`;

        const badge = document.createElement("span");
        badge.className = "status-badge";
        badge.textContent = t.status;
        top.appendChild(badge);
        card.appendChild(top);

        const summary = document.createElement("div");
        summary.textContent = t.summary;
        card.appendChild(summary);

        if (t.staff_reply) {
          const reply = document.createElement("div");
          reply.className = "ticket-reply";
          reply.textContent = `Team reply: ${t.staff_reply}`;
          card.appendChild(reply);
        }
        ticketsList.appendChild(card);
      });
    } catch (_err) {
      ticketsList.innerHTML = '<p class="error-msg">Could not load tickets right now.</p>';
    }
  }

  function clearSession() {
    state.token = "";
    state.customerId = "";
    state.name = "";
    state.chatId = createChatId();
    sessionStorage.removeItem("qb_token");
    sessionStorage.removeItem("qb_customer_id");
    sessionStorage.removeItem("qb_customer_name");
  }

  function handleForceLogout(message) {
    clearSession();
    renderAuthState();
    if (message) showError(message);
  }

  loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    clearError();
    loginBtn.disabled = true;
    try {
      const res = await fetch(`${API_BASE}/api/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          customer_id: customerIdInput.value.trim(),
          last4: phoneLast4Input.value.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        showError(data.detail || "Wrong customer ID or digits.");
        return;
      }
      state.token = data.token;
      state.customerId = data.customer_id;
      state.name = data.name;
      state.chatId = createChatId();
      sessionStorage.setItem("qb_token", state.token);
      sessionStorage.setItem("qb_customer_id", state.customerId);
      sessionStorage.setItem("qb_customer_name", state.name);
      phoneLast4Input.value = "";
      renderAuthState();
    } catch (_err) {
      showError("Unable to connect to the QuickBasket server.");
    } finally {
      loginBtn.disabled = false;
    }
  });

  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = chatInput.value.trim();
    if (!text) return;
    chatInput.value = "";
    sendChatMessage(text);
  });

  talkHumanBtn.addEventListener("click", () => {
    sendChatMessage("I want to talk to a real person");
  });

  newChatBtn.addEventListener("click", () => {
    state.chatId = createChatId();
    chatMessages.innerHTML = "";
    showTab("chat");
    appendMessage("bot", "Started a new chat. How can I help you today?", [], null);
  });

  logoutBtn.addEventListener("click", async () => {
    if (state.token) {
      try {
        await fetch(`${API_BASE}/api/logout`, {
          method: "POST",
          headers: authHeaders(),
        });
      } catch (_err) {
        // Ignore network errors on logout
      }
    }
    clearSession();
    clearError();
    renderAuthState();
  });

  tabChatBtn.addEventListener("click", () => showTab("chat"));
  tabTicketsBtn.addEventListener("click", () => showTab("tickets"));
  refreshTicketsBtn.addEventListener("click", () => loadTickets());

  renderAuthState();
})();
