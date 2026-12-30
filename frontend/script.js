
// ==========================================
// AI POWERED STUDY ASSISTANT
// FastAPI + JWT Authentication
// ==========================================

const API_BASE_URL = "http://127.0.0.1:8000";
const STORAGE_KEY = "studyAssistantDataV2";
const TOKEN_KEY = "studyAssistantToken";
const USER_KEY = "studyAssistantUser";

const $ = id => document.getElementById(id);

const defaultState = {
  notes: [],
  history: [],
  name: "",
  email: ""
};

function loadState() {
  try {
    return {
      ...defaultState,
      ...(JSON.parse(localStorage.getItem(STORAGE_KEY)) || {})
    };
  } catch {
    return { ...defaultState };
  }
}

let state = loadState();
let authToken = localStorage.getItem(TOKEN_KEY) || "";
let currentUser = JSON.parse(localStorage.getItem(USER_KEY) || "null");

let selectedDocumentId = null;
let selectedDocumentName = "";
let chatSessionId = "default";

const documentChatMessages = {};

let quizQuestions = [];
let currentQuestionIndex = 0;
let selectedAnswers = {};
let quizSubmitted = false;
let currentQuizId = null;


// ==========================================
// COMMON HELPERS
// ==========================================

function saveState() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
}

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;"
  })[char]);
}

async function apiRequest(endpoint, options = {}, authenticated = true) {
  const headers = new Headers(options.headers || {});

  if (authenticated && authToken) {
    headers.set("Authorization", `Bearer ${authToken}`);
  }

  let response;

  try {
    response = await fetch(`${API_BASE_URL}${endpoint}`, {
      ...options,
      headers
    });
  } catch {
    throw new Error(
      `Cannot connect to the backend. Make sure FastAPI is running at ${API_BASE_URL}`
    );
  }

  let data;

  try {
    data = await response.json();
  } catch {
    data = {};
  }

  if (response.status === 401 && authenticated) {
    logout(false);
    showAuthScreen("Your login session expired. Please log in again.");
    throw new Error("Your session expired. Please log in again.");
  }

  if (!response.ok) {
    throw new Error(
      data.detail || data.message || `Request failed (${response.status})`
    );
  }

  return data;
}

function showToast(message) {
  const toast = $("toast");
  if (!toast) return;

  toast.textContent = message;
  toast.classList.add("show");

  clearTimeout(showToast.timer);

  showToast.timer = setTimeout(() => {
    toast.classList.remove("show");
  }, 3000);
}

function setButtonLoading(button, loading, loadingText = "PLEASE WAIT...") {
  if (!button) return;

  if (loading) {
    if (!button.dataset.originalText) {
      button.dataset.originalText = button.textContent;
    }

    button.textContent = loadingText;
    button.disabled = true;
  } else {
    button.textContent =
      button.dataset.originalText || button.textContent;

    button.disabled = false;
    delete button.dataset.originalText;
  }
}


// ==========================================
// MARKDOWN FORMATTER
// ==========================================


function renderMarkdown(text) {
  // Decode HTML entities from PDF-extracted text.
  const decoder = document.createElement("textarea");
  decoder.innerHTML = String(text ?? "");
  let source = decoder.value;

  source = source
    .replace(/\r\n?/g, "\n")
    .replace(/\\\*/g, "*")
    .replace(/[ \t]+/g, " ");

  // Restore readable sections in programming examples.
  source = source
    .replace(/\s*(Logic\s*:-?)/gi, "\n\n## Logic\n")
    .replace(/\s*(Code\s*:-?)/gi, "\n\n## Code\n")
    .replace(/\s*(Output\s*:-?)/gi, "\n\n## Output\n");

  // Improve Java code layout when extracted as one long line.
  source = source.replace(
    /(import\s+[\w.*]+;|package\s+[\w.]+;|class\s+\w+[^{]*\{|public\s+static\s+void\s+main[^{]*\{|System\.out\.print(?:ln)?\s*\([^;]*\);|Scanner\s+\w+\s*=\s*new\s+Scanner\([^;]*\);)/g,
    "$1\n"
  );

  source = source
    .replace(/\s*\{\s*/g, " {\n")
    .replace(/\s*}\s*/g, "\n}\n")
    .replace(/;\s*/g, ";\n")
    .replace(/\n{3,}/g, "\n\n");

  const lines = source.split("\n");
  const html = [];

  let inList = false;
  let inCode = false;
  let codeLines = [];

  function inlineMarkdown(value) {
    let result = escapeHTML(value);
    result = result.replace(/`([^`]+)`/g, "<code>$1</code>");
    result = result.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    result = result.replace(/__(.+?)__/g, "<strong>$1</strong>");
    result = result.replace(/\*(.+?)\*/g, "<em>$1</em>");
    return result;
  }

  function closeList() {
    if (inList) html.push("</ul>");
    inList = false;
  }

  function closeCode() {
    if (inCode) {
      html.push(
        `<pre class="summary-code"><code>${escapeHTML(codeLines.join("\n"))}</code></pre>`
      );
      codeLines = [];
      inCode = false;
    }
  }

  for (const line of lines) {
    const trimmed = line.trim();

    if (trimmed.startsWith("```")) {
      closeList();

      if (!inCode) {
        inCode = true;
        codeLines = [];
      } else {
        closeCode();
      }
      continue;
    }

    if (inCode) {
      codeLines.push(line);
      continue;
    }

    if (!trimmed) {
      closeList();
      continue;
    }

    const heading = trimmed.match(/^(#{1,6})\s+(.+)$/);

    if (heading) {
      closeList();
      const level = heading[1].length;
      html.push(
        `<h${level}>${inlineMarkdown(heading[2])}</h${level}>`
      );
      continue;
    }

    const ordered = trimmed.match(/^\d+[.)]\s+(.+)$/);
    const unordered = trimmed.match(/^[-*+]\s+(.+)$/);

    if (ordered || unordered) {
      if (!inList) {
        html.push("<ul>");
        inList = true;
      }
      html.push(`<li>${inlineMarkdown((ordered || unordered)[1])}</li>`);
      continue;
    }

    closeList();
    html.push(`<p>${inlineMarkdown(trimmed)}</p>`);
  }

  closeList();
  closeCode();

  return html.join("");
}


// ==========================================
// LOGIN AND SIGNUP
// ==========================================

function showAuthScreen(message = "") {
  $("authScreen")?.classList.add("active");

  const topbar = document.querySelector(".topbar");
  const appShell = document.querySelector(".app-shell");

  if (topbar) topbar.style.display = "none";
  if (appShell) appShell.style.display = "none";

  if (message) showToast(message);
}

function showApplication() {
  $("authScreen")?.classList.remove("active");

  const topbar = document.querySelector(".topbar");
  const appShell = document.querySelector(".app-shell");

  if (topbar) topbar.style.display = "";
  if (appShell) appShell.style.display = "";
}

function switchAuthForm(showSignup) {
  $("loginSection")?.classList.toggle("hidden", showSignup);
  $("signupSection")?.classList.toggle("hidden", !showSignup);
}

$("showSignup")?.addEventListener("click", () => {
  switchAuthForm(true);
});

$("showLogin")?.addEventListener("click", () => {
  switchAuthForm(false);
});

$("loginForm")?.addEventListener("submit", async event => {
  event.preventDefault();

  const button = $("loginForm").querySelector('button[type="submit"]');
  setButtonLoading(button, true, "LOGGING IN...");

  try {
    const result = await apiRequest("/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: $("loginEmail").value.trim(),
        password: $("loginPassword").value
      })
    }, false);

    if (!result.access_token) {
      throw new Error("The backend did not return a login token.");
    }

    authToken = result.access_token;
    localStorage.setItem(TOKEN_KEY, authToken);

    await loadCurrentUser();

    showApplication();
    await loadDocuments();
    renderAll();

    showToast(`Welcome back, ${state.name || "Student"}!`);

  } catch (error) {
    showToast(error.message);
  } finally {
    setButtonLoading(button, false);
  }
});

$("signupForm")?.addEventListener("submit", async event => {
  event.preventDefault();

  const button = $("signupForm").querySelector('button[type="submit"]');

  const name = $("signupName").value.trim();
  const email = $("signupEmail").value.trim();
  const password = $("signupPassword").value;

  if (!name) {
    showToast("Please enter your name.");
    return;
  }

  setButtonLoading(button, true, "CREATING ACCOUNT...");

  try {
    await apiRequest("/signup", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, email, password })
    }, false);

    $("loginEmail").value = email;
    $("loginPassword").value = "";

    switchAuthForm(false);
    showToast("Account created! Please log in.");

  } catch (error) {
    showToast(error.message);
  } finally {
    setButtonLoading(button, false);
  }
});


// ==========================================
// LOAD USER AND DOCUMENTS
// ==========================================

async function loadCurrentUser() {
  const user = await apiRequest("/me");

  currentUser = user;
  localStorage.setItem(USER_KEY, JSON.stringify(user));

  state.name = user.name || "Student";
  state.email = user.email || "";
  state.notes = [];

  saveState();
}

async function loadDocuments() {
  const result = await apiRequest("/documents");

  const docs = Array.isArray(result.documents)
    ? result.documents
    : [];

  state.notes = docs.map(doc => ({
    id: doc.document_id,
    document_id: doc.document_id,
    name: doc.filename,
    pages: doc.pages || 0,
    chunks: doc.total_chunks || 0,
    size: 0,
    date: doc.created_at || new Date().toISOString()
  }));

  saveState();
  renderNotes();
}


// ==========================================
// LOGOUT
// ==========================================

function logout(showMessage = true) {
  authToken = "";
  currentUser = null;

  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);

  selectedDocumentId = null;
  selectedDocumentName = "";
  chatSessionId = "default";

  state.notes = [];
  state.name = "";
  state.email = "";

  saveState();

  showAuthScreen(
    showMessage ? "You have been logged out." : ""
  );
}

function addLogoutButton() {
  if ($("logoutBtn")) return;

  const saveButton = $("saveSettings");
  if (!saveButton || !saveButton.parentElement) return;

  const button = document.createElement("button");

  button.id = "logoutBtn";
  button.type = "button";
  button.className = "outline-button";
  button.textContent = "LOG OUT";
  button.style.marginLeft = "10px";

  saveButton.insertAdjacentElement("afterend", button);

  button.addEventListener("click", () => logout(true));
}


// ==========================================
// PROFILE AND SETTINGS
// ==========================================

function renderProfile() {
  const name = state.name.trim() || "Student";
  const initial = name.charAt(0).toUpperCase();

  if ($("welcomeName")) {
    $("welcomeName").textContent = `${name.toUpperCase()}.`;
  }

  if ($("profileBtn")) {
    $("profileBtn").textContent = initial;
  }

  if ($("settingsInitial")) {
    $("settingsInitial").textContent = initial;
  }

  if ($("settingsName")) {
    $("settingsName").textContent = name.toUpperCase();
  }

  if ($("displayName")) {
    $("displayName").value = name;
    $("displayName").readOnly = true;
  }

  if ($("emailAddress")) {
    $("emailAddress").value = state.email;
    $("emailAddress").readOnly = true;
  }
}

$("saveSettings")?.addEventListener("click", () => {
  showToast("Your account name and email are managed by your account.");
});


// ==========================================
// PAGE NAVIGATION
// ==========================================

function openPage(pageName) {
  document.querySelectorAll(".page").forEach(page => {
    page.classList.remove("active");
  });

  const targetPage = $(`page-${pageName}`);

  if (targetPage) {
    targetPage.classList.add("active");
  }

  document.querySelectorAll(".nav-link[data-page]").forEach(button => {
    button.classList.toggle(
      "active",
      button.dataset.page === pageName
    );
  });
}

document.querySelectorAll("[data-page]").forEach(button => {
  button.addEventListener("click", event => {
    event.preventDefault();
    openPage(button.dataset.page);
  });
});

document.querySelectorAll("[data-go]").forEach(button => {
  button.addEventListener("click", event => {
    event.preventDefault();
    openPage(button.dataset.go);
  });
});

$("profileBtn")?.addEventListener("click", () => {
  openPage("settings");
});


// ==========================================
// SELECT A PDF
// ==========================================

function selectDocument(note) {
  if (!note || !note.document_id) {
    showToast("Please select a PDF first.");
    return false;
  }

  selectedDocumentId = note.document_id;
  selectedDocumentName = note.name;
  chatSessionId = `study-${note.document_id}`;

  return true;
}


// ==========================================
// HISTORY
// ==========================================

function addHistory(type, description) {
  state.history.unshift({
    type,
    description,
    date: new Date().toISOString()
  });

  state.history = state.history.slice(0, 50);

  saveState();
  renderActivity();
}

function renderActivity() {
  const empty = `
    <div class="empty-state">
      No activity yet. Upload notes or start studying.
    </div>
  `;

  const makeItems = items => items.map(item => `
    <div class="activity-item">
      <div class="activity-icon">✦</div>
      <div>
        <strong>${escapeHTML(item.type)}</strong>
        <p>${escapeHTML(item.description)}</p>
        <small>${new Date(item.date).toLocaleString()}</small>
      </div>
    </div>
  `).join("");

  if ($("historyList")) {
    $("historyList").innerHTML = makeItems(state.history) || empty;
  }

  if ($("dashboardActivity")) {
    $("dashboardActivity").innerHTML =
      makeItems(state.history.slice(0, 4)) || empty;
  }
}

$("clearHistory")?.addEventListener("click", () => {
  state.history = [];
  saveState();
  renderActivity();
  showToast("History cleared.");
});


// ==========================================
// PDF UPLOAD
// ==========================================

async function uploadPDF(file) {
  if (!file) return;

  if (
    file.type !== "application/pdf" &&
    !file.name.toLowerCase().endsWith(".pdf")
  ) {
    showToast("Please select a PDF file.");
    return;
  }

  if (file.size > 20 * 1024 * 1024) {
    showToast("File size must be less than 20 MB.");
    return;
  }

  const formData = new FormData();
  formData.append("file", file);

  showToast(`Uploading ${file.name}...`);

  try {
    const result = await apiRequest("/upload-pdf", {
      method: "POST",
      body: formData
    });

    await loadDocuments();

    const note = state.notes.find(item =>
      item.document_id === result.document_id
    );

    if (!note) {
      throw new Error(
        "The PDF was uploaded, but it could not be found in your Personal Library."
      );
    }

    selectDocument(note);

    // Open the Personal Library page after upload.
    openPage("notes");

    // Display the uploaded PDF under YOUR DOCUMENTS.
    renderNotes();

    if (result.duplicate) {
      showToast(
        `${note.name} is already uploaded. Opening your Personal Library.`
      );
      return;
    }

    addHistory(
      "PDF Uploaded",
      `${note.name} (${note.pages} pages)`
    );

    showToast(`${note.name} uploaded successfully!`);

  } catch (error) {
    showToast(error.message);
  }
}

async function handleFiles(files) {
  for (const file of Array.from(files || [])) {
    await uploadPDF(file);
  }
}

function setupFileInput(inputId, buttonId, dropId) {
  const input = $(inputId);
  const button = $(buttonId);
  const drop = $(dropId);

  if (!input) return;

  if (button) {
    // Prevent upload button from submitting a parent form.
    button.type = "button";

    button.addEventListener("click", event => {
      event.preventDefault();
      event.stopPropagation();
      input.click();
    });
  }

  input.addEventListener("change", async event => {
    event.preventDefault();

    await handleFiles(input.files);

    input.value = "";
  });

  if (drop) {
    drop.addEventListener("dragover", event => {
      event.preventDefault();
      drop.classList.add("drag-over");
    });

    drop.addEventListener("dragleave", () => {
      drop.classList.remove("drag-over");
    });

    drop.addEventListener("drop", async event => {
      event.preventDefault();
      drop.classList.remove("drag-over");

      await handleFiles(event.dataTransfer.files);
    });
  }
}

setupFileInput("dashboardFile", "dashboardChoose", "dashboardDrop");
setupFileInput("largeFile", "largeChoose", "largeDrop");


// ==========================================
// DISPLAY UPLOADED NOTES
// ==========================================

function renderNotes() {
  const uploadList = $("uploadList");
  const notesList = $("notesList");

  if ($("uploadCount")) {
    $("uploadCount").textContent = `${state.notes.length} FILES`;
  }

  const search = ($("notesSearch")?.value || "").toLowerCase();
  const sort = $("notesSort")?.value || "newest";

  let notes = state.notes.filter(note =>
    note.name.toLowerCase().includes(search)
  );

  if (sort === "oldest") {
    notes = [...notes].reverse();
  }

  if (sort === "name") {
    notes = [...notes].sort((a, b) =>
      a.name.localeCompare(b.name)
    );
  }

  const empty = `
    <div class="empty-state">
      No uploaded PDF files yet.
    </div>
  `;

  const cards = notes.map(note => `
    <div class="file-item">
      <div class="file-icon">PDF</div>

      <div class="file-info">
        <strong>${escapeHTML(note.name)}</strong>
        <small>
          ${note.pages || 0} pages ·
          ${new Date(note.date).toLocaleDateString()}
        </small>
      </div>

      <button
        class="outline-button summarize-note"
        data-id="${escapeHTML(note.document_id)}"
        type="button"
      >SUMMARIZE</button>

      <button
        class="outline-button remove-note"
        data-id="${escapeHTML(note.document_id)}"
        type="button"
      >REMOVE FROM LIST</button>
    </div>
  `).join("");

  if (uploadList) {
    uploadList.innerHTML = notes.length
      ? notes.map(note => `
          <div class="file-item">
            <div class="file-icon">PDF</div>

            <div class="file-info">
              <strong>${escapeHTML(note.name)}</strong>
              <small>
                ${note.pages || 0} pages ·
                ${note.chunks || 0} chunks
              </small>
            </div>
          </div>
        `).join("")
      : empty;
  }

  if (notesList) {
    notesList.innerHTML = cards || empty;
  }
}

$("notesSearch")?.addEventListener("input", renderNotes);
$("notesSort")?.addEventListener("change", renderNotes);


document.addEventListener("click", async event => {
  const summaryButton = event.target.closest(".summarize-note");
  const removeButton = event.target.closest(".remove-note");

  // SUMMARIZE BUTTON
  if (summaryButton) {
    const note = state.notes.find(item =>
      item.document_id === summaryButton.dataset.id
    );

    if (note) {
      await generateSummary(note);
    }

    return;
  }

  // PERMANENTLY REMOVE PDF BUTTON
  if (removeButton) {
    const documentId = removeButton.dataset.id;

    const note = state.notes.find(item =>
      item.document_id === documentId
    );

    if (!note) {
      showToast("Document not found.");
      return;
    }

    const confirmed = confirm(
      `Permanently delete "${note.name}"? This will also delete its saved chats and quiz records.`
    );

    if (!confirmed) return;

    removeButton.disabled = true;
    removeButton.textContent = "DELETING...";

    try {
      const result = await apiRequest(
        `/documents/${encodeURIComponent(documentId)}`,
        {
          method: "DELETE"
        }
      );

      // Clear selected document if it was deleted.
      if (selectedDocumentId === documentId) {
        selectedDocumentId = null;
        selectedDocumentName = "";
        chatSessionId = "default";

        delete documentChatMessages[documentId];
      }

      // Refresh both document lists from the backend.
      await loadDocuments();

      renderNotes();

      if (selectedDocumentId === null) {
        if ($("chatMessages")) {
          $("chatMessages").innerHTML = `
            <div class="chat-bubble assistant">
              <b>Study Assistant</b>
              <div class="chat-content">
                <p>Please upload and select a PDF to start studying.</p>
              </div>
            </div>
          `;
        }
      }

      showToast(
        result.file_deleted
          ? "PDF permanently deleted successfully."
          : "PDF removed from database, but its file could not be deleted."
      );

    } catch (error) {
      showToast(`Delete failed: ${error.message}`);
      removeButton.disabled = false;
      removeButton.textContent = "REMOVE FROM LIST";
    }
  }
});


// ==========================================
// PDF SUMMARY
// ==========================================

async function generateSummary(note) {
  if (!selectDocument(note)) return;

  const fileName = $("summaryPageFileName");
  const status = $("summaryPageStatus");
  const content = $("summaryPageContent");

  if (!fileName || !status || !content) {
    showToast("Summary page elements were not found.");
    return;
  }

  openPage("summary");

  fileName.textContent = note.name;
  status.textContent = "GENERATING";

  content.innerHTML = `
    <p>Generating your PDF summary. Please wait...</p>
  `;

  if ($("summaryAskQuestion")) {
    $("summaryAskQuestion").disabled = true;
  }

  try {
    const result = await apiRequest("/summarize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        document_id: note.document_id
      })
    });

    if (!result.summary) {
      throw new Error("The backend did not return a summary.");
    }

    content.innerHTML = renderMarkdown(result.summary);
    status.textContent = "COMPLETED";

    if ($("summaryAskQuestion")) {
      $("summaryAskQuestion").disabled = false;
    }

    addHistory(
      "Summary Generated",
      `Summary generated for ${note.name}`
    );

    showToast("PDF summary is ready!");

  } catch (error) {
    status.textContent = "FAILED";

    content.innerHTML = `
      <p>Sorry, the summary could not be generated.</p>
      <p>${escapeHTML(error.message)}</p>
    `;

    showToast(`Summary failed: ${error.message}`);
  }
}

$("summaryBackToNotes")?.addEventListener("click", () => {
  openPage("notes");
});

$("summaryAskQuestion")?.addEventListener("click", () => {
  if (!selectedDocumentId) {
    showToast("Please select a PDF first.");
    return;
  }

  openChatForSelectedDocument();
});


// ==========================================
// ASK A QUESTION
// ==========================================

async function askDashboardQuestion(question) {
  if (!question.trim()) {
    showToast("Please enter a question.");
    return;
  }

  if (!selectedDocumentId) {
    showToast("Please upload and select a PDF first.");
    return;
  }

  const button = $("dashboardQuestionForm")
    ?.querySelector('button[type="submit"]');

  setButtonLoading(button, true, "ASKING...");

  try {
    const result = await apiRequest("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        question: question.trim(),
        document_id: selectedDocumentId
      })
    });

    addHistory("Question Asked", question.trim());

    openPage("questions");

    addChatMessage(question, "user");
    addChatMessage(result.answer, "assistant");

    if ($("dashboardQuestion")) {
      $("dashboardQuestion").value = "";
    }

  } catch (error) {
    showToast(error.message);
  } finally {
    setButtonLoading(button, false);
  }
}

$("dashboardQuestionForm")?.addEventListener("submit", async event => {
  event.preventDefault();

  await askDashboardQuestion(
    $("dashboardQuestion").value
  );
});


// ==========================================
// CHAT SYSTEM
// ==========================================

function openChatForSelectedDocument() {
  if (!selectedDocumentId) {
    showToast("Please upload and select a PDF first.");
    return;
  }

  chatSessionId = `study-${selectedDocumentId}`;

  openPage("questions");
  renderDocumentChat();
}

function renderDocumentChat() {
  const container = $("chatMessages");
  if (!container) return;

  container.innerHTML = "";

  const messages = documentChatMessages[selectedDocumentId] || [];

  if (!messages.length) {
    const welcome = document.createElement("div");

    welcome.className = "chat-bubble assistant";

    welcome.innerHTML = `
      <b>Study Assistant</b>
      <div class="chat-content">
        <p>
          Hello! Ask me anything about
          <strong>${escapeHTML(selectedDocumentName)}</strong>.
          I'll use this PDF to answer your questions.
        </p>
      </div>
    `;

    container.appendChild(welcome);
    return;
  }

  messages.forEach(message => {
    addChatMessage(message.content, message.sender, false);
  });
}

function addChatMessage(message, sender, saveMessage = true) {
  const container = $("chatMessages");
  if (!container) return;

  const bubble = document.createElement("div");
  bubble.className = `chat-bubble ${sender}`;

  const heading = document.createElement("b");

  heading.textContent = sender === "user"
    ? (state.name || "You")
    : "Study Assistant";

  const content = document.createElement("div");
  content.className = "chat-content";

  if (sender === "assistant") {
    content.innerHTML = renderMarkdown(message);
  } else {
    const paragraph = document.createElement("p");
    paragraph.textContent = message;
    content.appendChild(paragraph);
  }

  bubble.append(heading, content);
  container.appendChild(bubble);

  container.scrollTop = container.scrollHeight;

  if (saveMessage && selectedDocumentId) {
    if (!documentChatMessages[selectedDocumentId]) {
      documentChatMessages[selectedDocumentId] = [];
    }

    documentChatMessages[selectedDocumentId].push({
      sender,
      content: message
    });
  }
}

$("chatForm")?.addEventListener("submit", async event => {
  event.preventDefault();

  const input = $("chatInput");
  const question = input.value.trim();

  if (!question) return;

  if (!selectedDocumentId) {
    showToast("Please select a PDF before starting a chat.");
    return;
  }

  const button = $("chatForm")
    .querySelector('button[type="submit"]');

  addChatMessage(question, "user");
  input.value = "";

  setButtonLoading(button, true, "SENDING...");

  try {
    const result = await apiRequest("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        document_id: selectedDocumentId,
        session_id: chatSessionId,
        question
      })
    });

    addChatMessage(result.answer, "assistant");

    addHistory(
      "Chat Question",
      `${selectedDocumentName}: ${question}`
    );

  } catch (error) {
    addChatMessage(
      `Sorry, something went wrong: ${error.message}`,
      "assistant"
    );
  } finally {
    setButtonLoading(button, false);
  }
});

$("clearChat")?.addEventListener("click", async () => {
  if (!selectedDocumentId) {
    showToast("Please select a PDF first.");
    return;
  }

  try {
    await apiRequest("/chat/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        document_id: selectedDocumentId,
        session_id: chatSessionId
      })
    });

    documentChatMessages[selectedDocumentId] = [];
    renderDocumentChat();

    showToast("Chat cleared.");

  } catch (error) {
    showToast(error.message);
  }
});


// ==========================================
// DASHBOARD PROMPTS
// ==========================================

document.querySelectorAll("[data-prompt]").forEach(button => {
  button.addEventListener("click", async () => {
    const prompt = button.dataset.prompt;

    if (prompt.toLowerCase().includes("summar")) {
      const latest = state.notes.find(note => note.document_id);

      if (!latest) {
        showToast("Please upload a PDF first.");
        return;
      }

      await generateSummary(latest);

    } else if ($("dashboardQuestion")) {
      $("dashboardQuestion").value = prompt;
      $("dashboardQuestion").focus();
    }
  });
});


// ==========================================
// QUIZ GENERATION
// ==========================================

async function generateQuiz() {
  if (!selectedDocumentId) {
    showToast("Please upload and select a PDF first.");
    return;
  }

  const button = $("startQuiz");
  setButtonLoading(button, true, "GENERATING...");

  try {
    const result = await apiRequest("/generate-quiz", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        document_id: selectedDocumentId
      })
    });

    if (
      !Array.isArray(result.questions) ||
      result.questions.length !== 5
    ) {
      throw new Error(
        "The backend did not return exactly five questions."
      );
    }

    quizQuestions = result.questions;
    currentQuizId = result.quiz_id || null;

    currentQuestionIndex = 0;
    selectedAnswers = {};
    quizSubmitted = false;

    $("quizSetup")?.classList.add("hidden");
    $("quizResult")?.classList.add("hidden");
    $("quizArea")?.classList.remove("hidden");

    renderQuizQuestion();

    addHistory(
      "Quiz Generated",
      `Generated a five-question quiz for ${selectedDocumentName}`
    );

    showToast("Quiz generated successfully!");

  } catch (error) {
    showToast(error.message);
  } finally {
    setButtonLoading(button, false);
  }
}

$("startQuiz")?.addEventListener("click", generateQuiz);


// ==========================================
// DISPLAY QUIZ QUESTIONS
// ==========================================

function renderQuizQuestion() {
  const question = quizQuestions[currentQuestionIndex];
  if (!question) return;

  $("quizProgressText").textContent =
    `QUESTION ${currentQuestionIndex + 1} OF ${quizQuestions.length}`;

  $("quizProgressBar").style.width =
    `${((currentQuestionIndex + 1) / quizQuestions.length) * 100}%`;

  $("quizQuestion").textContent = question.question;
  $("quizFeedback").textContent = "";

  const container = $("quizOptions");
  container.innerHTML = "";

  Object.entries(question.options || {}).forEach(([letter, value]) => {
    const option = document.createElement("button");

    option.type = "button";
    option.className = "quiz-option";

    if (selectedAnswers[currentQuestionIndex] === letter) {
      option.classList.add("selected");
    }

    option.innerHTML = `
      <span class="option-letter">${escapeHTML(letter)}</span>
      <span>${escapeHTML(value)}</span>
    `;

    option.addEventListener("click", () => {
      if (quizSubmitted) return;

      selectedAnswers[currentQuestionIndex] = letter;

      document.querySelectorAll(".quiz-option").forEach(item => {
        item.classList.remove("selected");
      });

      option.classList.add("selected");

      $("quizFeedback").textContent = "Answer selected.";
      $("nextQuestion").disabled = false;
    });

    container.appendChild(option);
  });

  $("nextQuestion").disabled =
    !selectedAnswers[currentQuestionIndex];

  $("nextQuestion").textContent =
    currentQuestionIndex === quizQuestions.length - 1
      ? "SUBMIT QUIZ →"
      : "NEXT →";
}


// ==========================================
// QUIZ SUBMISSION
// ==========================================

$("nextQuestion")?.addEventListener("click", async () => {
  if (!selectedAnswers[currentQuestionIndex]) {
    showToast("Please select an answer first.");
    return;
  }

  if (currentQuestionIndex < quizQuestions.length - 1) {
    currentQuestionIndex++;
    renderQuizQuestion();
  } else {
    await submitQuiz();
  }
});

async function submitQuiz() {
  const button = $("nextQuestion");
  setButtonLoading(button, true, "SUBMITTING...");

  try {
    const result = await apiRequest("/submit-quiz", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        quiz_id: currentQuizId,
        answers: selectedAnswers
      })
    });

    quizSubmitted = true;

    $("quizArea").classList.add("hidden");
    $("quizResult").classList.remove("hidden");

    $("quizScore").textContent =
      `YOUR SCORE: ${result.score}/${result.total_questions}`;

    $("quizMessage").textContent =
      `You answered ${result.correct_answers} correctly and ${result.incorrect_answers} incorrectly. Your percentage is ${result.percentage}%.`;

    addHistory(
      "Quiz Completed",
      `Score: ${result.score}/${result.total_questions} (${result.percentage}%)`
    );

    showToast("Quiz submitted successfully!");

  } catch (error) {
    showToast(error.message);
  } finally {
    setButtonLoading(button, false);
  }
}


// ==========================================
// RETRY QUIZ
// ==========================================

$("retryQuiz")?.addEventListener("click", () => {
  quizQuestions = [];
  currentQuizId = null;
  currentQuestionIndex = 0;
  selectedAnswers = {};
  quizSubmitted = false;

  $("quizResult")?.classList.add("hidden");
  $("quizArea")?.classList.add("hidden");
  $("quizSetup")?.classList.remove("hidden");
});


// ==========================================
// GLOBAL SEARCH
// ==========================================

$("globalSearch")?.addEventListener("input", event => {
  const search = event.target.value.trim();

  if (search) {
    openPage("notes");

    if ($("notesSearch")) {
      $("notesSearch").value = search;
      renderNotes();
    }
  }
});


// ==========================================
// NOTIFICATIONS
// ==========================================

$("notificationBtn")?.addEventListener("click", () => {
  showToast(
    state.notes.length
      ? `You have ${state.notes.length} uploaded file(s).`
      : "You have not uploaded any notes yet."
  );
});


// ==========================================
// RESET LOCAL ACTIVITY
// ==========================================

$("resetData")?.addEventListener("click", () => {
  const confirmed = confirm(
    "Are you sure you want to clear this browser's activity history? Your account and server PDFs will not be deleted."
  );

  if (!confirmed) return;

  state.history = [];
  saveState();
  renderAll();

  showToast("Local activity history has been cleared.");
});


// ==========================================
// INITIAL PAGE SETUP
// ==========================================

function renderAll() {
  renderProfile();
  renderNotes();
  renderActivity();
}

function setTodayLabel() {
  if ($("todayLabel")) {
    $("todayLabel").textContent = new Date()
      .toLocaleDateString("en-IN", {
        weekday: "short",
        day: "numeric",
        month: "short"
      })
      .toUpperCase();
  }
}


// ==========================================
// START APPLICATION
// ==========================================

async function initializeApp() {
  setTodayLabel();
  addLogoutButton();

  if (!authToken) {
    showAuthScreen();
    return;
  }

  try {
    await loadCurrentUser();

    showApplication();

    await loadDocuments();

    renderAll();

  } catch (error) {
    logout(false);
    showAuthScreen("Please log in to continue.");
  }
}

initializeApp();
