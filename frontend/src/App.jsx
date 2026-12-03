import React, { useEffect, useRef, useState } from "react";

const MINIMUM_LOADING_MS = 850;

async function keepLoadingVisible(startedAt) {
  const remaining = MINIMUM_LOADING_MS - (Date.now() - startedAt);
  if (remaining > 0) {
    await new Promise((resolve) => setTimeout(resolve, remaining));
  }
}

function getCurrentTime() {
  return new Date().toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function formatStoredMessageTime(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function formatSessionDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? ""
    : date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

function LoadingProgress({ message }) {
  return (
    <div className="loading-progress-state" role="status">
      <span className="loading-spinner" aria-hidden="true" />
      <div className="loading-progress-copy">
        <p>{message}</p>
        <div className="loading-progress-track" aria-hidden="true">
          <span />
        </div>
      </div>
    </div>
  );
}

function FormattedMessage({ text }) {
  const cleaned = String(text || "")
    .replace(/^Precedents were retrieved from the Indian Kanoon API, but Gemini generation failed\..*?\n+/i, "")
    .replace(/^Retrieved precedents:\s*\n+/i, "")
    .replace(/^Indian Kanoon search results\s*\(.*?\):\s*\n+/i, "")
    .replace(/\b(?:due to |because of )?(?:retrieval limitations\s*)?\(?HTTP\s+\d+\)?/gi, "provider full-document retrieval limitations")
    .replace(/\bHTTP\s+\d+\b/gi, "provider full-document retrieval limitations")
    .replace(/^\s*#{1,6}\s*/gm, "")
    .replace(/\s+#{1,6}\s*$/gm, "")
    .trim();
  const lines = cleaned.split("\n");
  const labelRegex = /^(\s*(?:(?:[-*]\s+|\d+[.)]\s+))?)(\s*(?:\*\*)?(?:\[\s*Precedent\s*\d+\s*\]|Case\s+\d+|(?:Case Title|Title|Court and Date|Court & Date|Citation or Case ID|Citation|Source-Supported Relevant Facts(?: and Issue\s*\/\s*Holding)?|Issue\s*\/\s*Holding|Relevance Assessment|Supporting Retrieved Passage|Court\/Source|Court|Date|Doc ID|Source URL|URL|Snippet|Source|Relevance|Conclusion|Author|Bench|Document Type)\s*:)(?:\*\*)?)\s*(.*)$/i;

  const renderInline = (value, keyPrefix) => {
    const inlineRegex = /(\(\s*\*Source\s+\d+\b[^*\n]*\*\s*\)|\[[^\]\n]+\]\(https?:\/\/[^)\s]+\)|\*\*[^*\n]+\*\*|\*[^*\n]+\*|https?:\/\/[^\s)]+)/g;
    const parts = [];
    let lastIndex = 0;
    let match;

    while ((match = inlineRegex.exec(value)) !== null) {
      const [token] = match;
      const start = match.index;
      if (start > lastIndex) parts.push(value.slice(lastIndex, start));

      if (/^\(\s*\*Source\s+\d+\b[^*\n]*\*\s*\)$/i.test(token)) {
        const citation = token.replace(/^\(\s*\*|\*\s*\)$/g, "").trim();
        parts.push(<span key={`${keyPrefix}-citation-${start}`} className="source-citation">{citation}</span>);
      } else if (token.startsWith("[") && token.includes("](")) {
        const markdownLink = token.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/);
        if (markdownLink) {
          parts.push(
            <a key={`${keyPrefix}-url-${start}`} href={markdownLink[2]} target="_blank" rel="noopener noreferrer">
              {markdownLink[1]}
            </a>
          );
        } else {
          parts.push(token);
        }
      } else if (token.startsWith("**") && token.endsWith("**")) {
        const rawLabel = token.slice(2, -2);
        const precedentHeading = rawLabel.match(/^\[\s*Precedent\s+(\d+)\s*\]$/i);
        const label = precedentHeading ? `Case ${precedentHeading[1]}` : rawLabel;
        const isDocumentLabel = /^(Institution Name|Duration|Degree and Specialization|Academic Performance):$/i.test(label);
        parts.push(
          <strong key={`${keyPrefix}-bold-${start}`} className={isDocumentLabel ? "document-answer-label" : undefined}>
            {label}
          </strong>
        );
      } else if (token.startsWith("*") && token.endsWith("*")) {
        const emphasis = token.slice(1, -1);
        parts.push(
          /^Source\s+\d+\b/i.test(emphasis) ? (
            <span key={`${keyPrefix}-citation-${start}`} className="source-citation">{emphasis}</span>
          ) : (
            <em key={`${keyPrefix}-italic-${start}`}>{emphasis}</em>
          )
        );
      } else {
        const cleanUrl = token.replace(/[.,;:]+$/, "");
        const trailing = token.slice(cleanUrl.length);
        parts.push(
          <React.Fragment key={`${keyPrefix}-url-${start}`}>
            <a href={cleanUrl} target="_blank" rel="noopener noreferrer">{cleanUrl}</a>
            {trailing}
          </React.Fragment>
        );
      }
      lastIndex = start + token.length;
    }

    if (lastIndex < value.length) parts.push(value.slice(lastIndex));
    return parts.length ? parts : value;
  };

  return (
    <>
      {lines.map((line, index) => {
        const labelMatch = line.match(labelRegex);
        const standaloneHeading = /^\s*(Precedent\s+List|Conclusion)\s*:?\s*$/i.test(line);
        const responseLabel = labelMatch?.[2]
          .replace(/\*\*/g, "")
          .replace(/^\s*\[\s*Precedent\s+(\d+)\s*\]\s*$/i, "Case $1")
          .trim();
        return (
          <React.Fragment key={`line-${index}`}>
            {standaloneHeading ? (
              <strong className="response-label">{line.trim().replace(/:$/, "")}</strong>
            ) : labelMatch ? (
              <>
                {labelMatch[1]}
                <strong className="response-label">{responseLabel}</strong>
                {labelMatch[3] ? <> {renderInline(labelMatch[3], `${index}`)}</> : null}
              </>
            ) : (
              renderInline(line, `${index}`)
            )}
            {index < lines.length - 1 ? <br /> : null}
          </React.Fragment>
        );
      })}
    </>
  );
}

function Icon({ name, size = 20 }) {
  const common = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.7,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": true,
  };

  const paths = {
    scale: (
      <>
        <path d="M12 3v18M5 7h14M7 7l-4 7h8L7 7Zm10 0-4 7h8l-4-7ZM8 21h8" />
      </>
    ),
    search: (
      <>
        <circle cx="10.8" cy="10.8" r="6.8" />
        <path d="m16 16 4.3 4.3" />
      </>
    ),
    document: (
      <>
        <path d="M7 3.8h7l4.2 4.3v12.1H7a2 2 0 0 1-2-2V5.8a2 2 0 0 1 2-2Z" />
        <path d="M14 4v5h4M8.5 13h7M8.5 16.5h7" />
      </>
    ),
    clock: (
      <>
        <circle cx="12" cy="12" r="8.5" />
        <path d="M12 7v5l3.2 2" />
      </>
    ),
    upload: (
      <>
        <path d="M12 15V4m0 0L8 8m4-4 4 4M5 14v4.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V14" />
      </>
    ),
    arrow: <path d="M5 12h14m-6-6 6 6-6 6" />,
    send: (
      <>
        <path d="m21 3-7.5 18-3.8-7.7L2 9.5 21 3Z" />
        <path d="M21 3 9.7 13.3" />
      </>
    ),
    check: <path d="m5 12 4 4L19 6" />,
    close: <path d="m18 6-12 12M6 6l12 12" />,
    spark: (
      <>
        <path d="m12 3 1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3Z" />
        <path d="m19 15 .8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z" />
      </>
    ),
    shield: (
      <>
        <path d="M12 3 5 6v5c0 4.6 2.9 8 7 10 4.1-2 7-5.4 7-10V6l-7-3Z" />
        <path d="m9 12 2 2 4-4" />
      </>
    ),
    menu: <path d="M4 7h16M4 12h16M4 17h16" />,
    sidebarCollapse: <path d="M4 5h16v14H4zM9 5v14m6-10-3 3 3 3" />,
    sidebarExpand: <path d="M4 5h16v14H4zM9 5v14m3-10 3 3-3 3" />,
  };

  return <svg {...common}>{paths[name]}</svg>;
}

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const WORKSPACE_STORAGE_KEY = "lexfab-workspace-id";

function getWorkspaceId() {
  let workspaceId = window.localStorage.getItem(WORKSPACE_STORAGE_KEY);
  if (!workspaceId) {
    workspaceId = window.crypto.randomUUID();
    window.localStorage.setItem(WORKSPACE_STORAGE_KEY, workspaceId);
  }
  return workspaceId;
}

function apiHeaders(headers = {}) {
  return { ...headers, "X-Workspace-ID": getWorkspaceId() };
}

function App() {
  const [mode, setMode] = useState("research");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [query, setQuery] = useState("");
  const [researchMessages, setResearchMessages] = useState([]);
  const [researchSessionId, setResearchSessionId] = useState(null);
  const [researchLoading, setResearchLoading] = useState(false);
  const [file, setFile] = useState(null);
  const [documentId, setDocumentId] = useState(null);
  const [documentSessionId, setDocumentSessionId] = useState(null);
  const [uploadError, setUploadError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [docLoading, setDocLoading] = useState(false);
  const [sessions, setSessions] = useState([]);
  const [sessionsLoading, setSessionsLoading] = useState(true);
  const [sessionsError, setSessionsError] = useState("");
  const [openingSessionId, setOpeningSessionId] = useState(null);
  const [deletingSessionId, setDeletingSessionId] = useState(null);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const fileInput = useRef(null);

  async function refreshSessions() {
    try {
      const response = await fetch(`${API_BASE}/api/sessions`, { headers: apiHeaders() });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || `Request failed (${response.status})`);
      }
      setSessions(Array.isArray(payload.sessions) ? payload.sessions : []);
      setSessionsError("");
    } catch (error) {
      setSessionsError(`Unable to load saved conversations. ${error.message}`);
    } finally {
      setSessionsLoading(false);
    }
  }

  useEffect(() => {
    async function initializeWorkspace() {
      try {
        const workspaceResponse = await fetch(`${API_BASE}/api/workspaces/local`);
        const workspacePayload = await workspaceResponse.json().catch(() => ({}));
        if (!workspaceResponse.ok) {
          throw new Error(workspacePayload.detail || `Request failed (${workspaceResponse.status})`);
        }
        if (typeof workspacePayload.workspace_id !== "string") {
          throw new Error("The server did not return a local workspace identity.");
        }
        window.localStorage.setItem(WORKSPACE_STORAGE_KEY, workspacePayload.workspace_id);

        const response = await fetch(`${API_BASE}/api/workspaces/claim-legacy`, {
          method: "POST",
          headers: apiHeaders(),
        });
        if (!response.ok) {
          const payload = await response.json().catch(() => ({}));
          throw new Error(payload.detail || `Request failed (${response.status})`);
        }
        await refreshSessions();
      } catch (error) {
        setSessionsError(`Unable to initialize workspace. ${error.message}`);
        setSessionsLoading(false);
      }
    }

    initializeWorkspace();
  }, []);

  async function openSession(session) {
    setOpeningSessionId(session.id);
    setSessionsError("");

    try {
      const response = await fetch(`${API_BASE}/api/sessions/${session.id}/messages`, {
        headers: apiHeaders(),
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || `Request failed (${response.status})`);
      }
      if (session.mode === "documents" && !session.document_id) {
        throw new Error("The uploaded document for this conversation could not be found.");
      }

      const restoredMessages = (payload.messages || [])
        .filter((message) => message.role === "user" || message.role === "assistant")
        .map((message) => ({
          role: message.role,
          text: message.content,
          time: formatStoredMessageTime(message.created_at),
        }));

      setActiveSessionId(session.id);
      if (session.mode === "documents") {
        setMode("documents");
        setDocumentSessionId(session.id);
        setDocumentId(session.document_id);
        setFile({
          name: session.document_filename || session.title || "Uploaded document",
          size: session.document_file_size || 0,
        });
        setMessages(restoredMessages);
        setDraft("");
        setUploadError("");
        if (fileInput.current) fileInput.current.value = "";
      } else {
        setMode("research");
        setResearchSessionId(session.id);
        setResearchMessages(restoredMessages);
        setQuery("");
      }
    } catch (error) {
      setSessionsError(`Unable to open conversation. ${error.message}`);
    } finally {
      setOpeningSessionId(null);
    }
  }

  async function deleteSession(session) {
    const title = session.document_filename || session.title || "this conversation";
    if (!window.confirm(`Delete the conversation "${title}"? The uploaded document will be kept.`)) return;

    setDeletingSessionId(session.id);
    setSessionsError("");
    try {
      const response = await fetch(`${API_BASE}/api/sessions/${session.id}`, {
        method: "DELETE",
        headers: apiHeaders(),
      });
      if (!response.ok) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.detail || `Request failed (${response.status})`);
      }

      setSessions((current) => current.filter((item) => item.id !== session.id));
      if (activeSessionId === session.id) {
        setActiveSessionId(null);
        if (session.mode === "documents") {
          setDocumentSessionId(null);
          setMessages([]);
          setDraft("");
        } else {
          setResearchSessionId(null);
          setResearchMessages([]);
          setQuery("");
        }
      }
    } catch (error) {
      setSessionsError(`Unable to delete conversation. ${error.message}`);
    } finally {
      setDeletingSessionId(null);
    }
  }

  function chooseMode(nextMode) {
    setMode(nextMode);
  }

  async function submitSearch(event) {
    event.preventDefault();
    const trimmedQuery = query.trim();
    if (!trimmedQuery || researchLoading) return;

    const userTime = getCurrentTime();
    const loadingStartedAt = Date.now();
    setResearchMessages((current) => [...current, { role: "user", text: trimmedQuery, time: userTime }]);
    setQuery("");
    setResearchLoading(true);

    try {
      const response = await fetch(`${API_BASE}/api/research/chat`, {
        method: "POST",
        headers: apiHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          message: trimmedQuery,
          session_id: researchSessionId,
          mode: "research",
        }),
      });

      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || `Request failed (${response.status})`);
      }

      await keepLoadingVisible(loadingStartedAt);
      const sessionId = payload.session_id || researchSessionId;
      setResearchSessionId(sessionId);
      setActiveSessionId(sessionId);
      setResearchMessages((current) => [
        ...current,
        {
          role: "assistant",
          text: payload.answer || "No answer was returned.",
          time: getCurrentTime(),
          sources: payload.sources || [],
        },
      ]);
      await refreshSessions();
    } catch (error) {
      await keepLoadingVisible(loadingStartedAt);
      setResearchMessages((current) => [
        ...current,
        {
          role: "assistant",
          text: `Unable to complete the research request. ${error.message}`,
          time: getCurrentTime(),
          isError: true,
        },
      ]);
    } finally {
      setResearchLoading(false);
    }
  }

  async function selectFile(event) {
    const selectedFile = event.target.files?.[0];
    if (!selectedFile) return;
    if (!selectedFile.name.toLowerCase().endsWith(".pdf")) {
      setUploadError("Choose a PDF file to continue.");
      event.target.value = "";
      return;
    }

    setFile(selectedFile);
    setUploadError("");
    setMessages([]);
    setDocumentId(null);
    setDocumentSessionId(null);
    setActiveSessionId(null);
    setUploading(true);

    try {
      const formData = new FormData();
      formData.append("file", selectedFile);

      const response = await fetch(`${API_BASE}/api/documents/upload`, {
        method: "POST",
        headers: apiHeaders(),
        body: formData,
      });

      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || `Upload failed (${response.status})`);
      }

      setDocumentId(payload.document?.id || null);
      setDocumentSessionId(payload.document?.session_id || documentSessionId);
    } catch (error) {
      setUploadError(`Failed to upload document. ${error.message}`);
      setFile(null);
      if (fileInput.current) fileInput.current.value = "";
    } finally {
      setUploading(false);
    }
  }

  function removeFile() {
    setFile(null);
    setDocumentId(null);
    setDocumentSessionId(null);
    setUploadError("");
    setMessages([]);
    setActiveSessionId(null);
    if (fileInput.current) fileInput.current.value = "";
  }

  async function submitQuestion(event) {
    event.preventDefault();
    const question = draft.trim();
    if (!question || docLoading) return;
    if (!documentId) {
      setUploadError("Upload a PDF before asking a question.");
      return;
    }

    const userTime = getCurrentTime();
    const loadingStartedAt = Date.now();
    setMessages((current) => [...current, { role: "user", text: question, time: userTime }]);
    setDraft("");
    setDocLoading(true);

    try {
      const response = await fetch(`${API_BASE}/api/documents/chat`, {
        method: "POST",
        headers: apiHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          document_id: documentId,
          message: question,
          session_id: documentSessionId,
        }),
      });

      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail || `Request failed (${response.status})`);
      }

      await keepLoadingVisible(loadingStartedAt);
      const sessionId = payload.session_id || documentSessionId;
      setDocumentSessionId(sessionId);
      setActiveSessionId(sessionId);
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          text: payload.answer || "No answer was returned.",
          time: getCurrentTime(),
          sources: payload.sources || [],
        },
      ]);
      await refreshSessions();
    } catch (error) {
      await keepLoadingVisible(loadingStartedAt);
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          text: `Unable to answer from the document. ${error.message}`,
          time: getCurrentTime(),
          isError: true,
        },
      ]);
    } finally {
      setDocLoading(false);
    }
  }

  const isDocumentMode = mode === "documents";
  const isResearchConversation = !isDocumentMode && researchMessages.length > 0;

  return (
    <div className={`app-shell ${sidebarCollapsed ? "sidebar-collapsed" : ""} ${isResearchConversation ? "has-research-conversation" : ""}`}>
      <aside className={`sidebar ${sidebarCollapsed ? "is-collapsed" : ""}`}>
        <div className="sidebar-header">
          <a className="brand" href="#" aria-label="LexFab home">
            <span className="brand-mark"><Icon name="scale" size={23} /></span>
            <span className="brand-name">lexfab<span>.</span></span>
          </a>
          <button
            className="sidebar-toggle"
            type="button"
            onClick={() => setSidebarCollapsed((collapsed) => !collapsed)}
            aria-label={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            title={sidebarCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-expanded={!sidebarCollapsed}
          >
            <Icon name={sidebarCollapsed ? "sidebarExpand" : "sidebarCollapse"} size={18} />
          </button>
        </div>

        <div className="sidebar-divider" />
        <div className="workspace-label history-label">
          <span>RECENT SESSIONS</span>
          <Icon name="clock" size={16} />
        </div>
        {sessionsLoading && sessions.length === 0 ? (
          <div className="history-empty">Loading saved conversations...</div>
        ) : null}
        {sessionsError ? <div className="history-error" role="alert">{sessionsError}</div> : null}
        {sessions.length > 0 ? (
          <div className="session-list" aria-label="Recent conversations">
            {sessions.map((session) => {
              const isDocumentSession = session.mode === "documents";
              const title = session.document_filename || session.title || "Untitled conversation";
              return (
                <div
                  className={`session-row ${activeSessionId === session.id ? "active" : ""}`}
                  key={session.id}
                >
                  <button
                    className="session-item"
                    type="button"
                    disabled={Boolean(openingSessionId || deletingSessionId)}
                    aria-current={activeSessionId === session.id ? "page" : undefined}
                    aria-label={`Open ${isDocumentSession ? "Document Q&A" : "Precedent research"} conversation: ${title}`}
                    onClick={() => openSession(session)}
                  >
                    <span className="session-item-icon">
                      <Icon name={isDocumentSession ? "document" : "search"} size={15} />
                    </span>
                    <span className="session-item-copy">
                      <strong>{title}</strong>
                      <span>
                        {openingSessionId === session.id
                          ? "Opening conversation..."
                          : deletingSessionId === session.id
                            ? "Deleting conversation..."
                            : `${isDocumentSession ? "Document Q&A" : "Precedent research"} · ${formatSessionDate(session.updated_at)}`}
                      </span>
                    </span>
                  </button>
                  <button
                    className="session-delete"
                    type="button"
                    disabled={Boolean(openingSessionId || deletingSessionId)}
                    aria-label={`Delete ${isDocumentSession ? "Document Q&A" : "Precedent research"} conversation: ${title}`}
                    title="Delete conversation"
                    onClick={() => deleteSession(session)}
                  >
                    <Icon name="close" size={14} />
                  </button>
                </div>
              );
            })}
          </div>
        ) : !sessionsLoading && !sessionsError ? (
          <div className="history-empty">Your recent sessions will appear here.</div>
        ) : null}

        <div className="sidebar-spacer" />
        <div className="profile">
          <div className="avatar">L</div>
          <div className="profile-copy">
            <strong>Legal workspace</strong>
            <span>Frontend preview</span>
          </div>
          <span className="profile-menu" aria-hidden="true">···</span>
        </div>
      </aside>

      <main className="main-panel">
        <header className="topbar">
          <button className="mobile-menu" aria-label="Open navigation"><Icon name="menu" /></button>
          <div className="breadcrumb">
            <strong>Workspace</strong>
          </div>
          <nav className="mode-switch top-mode-switch" role="tablist" aria-label="Choose a research mode">
            <button
              className={`mode-tab ${!isDocumentMode ? "selected" : ""}`}
              role="tab"
              aria-selected={!isDocumentMode}
              onClick={() => chooseMode("research")}
            >
              <Icon name="search" size={17} /> Precedent research
            </button>
            <button
              className={`mode-tab ${isDocumentMode ? "selected" : ""}`}
              role="tab"
              aria-selected={isDocumentMode}
              onClick={() => chooseMode("documents")}
            >
              <Icon name="document" size={17} /> Document Q&amp;A
            </button>
          </nav>
          <div className="topbar-right">
            <div className="top-avatar">L</div>
          </div>
        </header>

        <div className={`page-content ${isResearchConversation ? "conversation-page" : ""}`}>
          {!isResearchConversation && (
            <section className="welcome-row">
              <div>
                <div className="eyebrow"><span className="eyebrow-line" /> LEGAL RESEARCH, MADE CLEAR</div>
                <h1>{isDocumentMode ? "Ask your document." : "Find the law that matters."}</h1>
                <p className="page-intro">
                  {isDocumentMode
                    ? "Explore a legal document with clear, page-level references."
                    : "Search Indian judgments and build a source-backed legal argument."}
                </p>
              </div>
            </section>
          )}
          {!isResearchConversation && (
            <p className="query-reminder">Please check twice before sending your query.</p>
          )}

          {!isDocumentMode ? (
            <ResearchPanel
              query={query}
              setQuery={setQuery}
              messages={researchMessages}
              onSubmit={submitSearch}
              loading={researchLoading}
            />
          ) : (
            <DocumentPanel
              file={file}
              messages={messages}
              draft={draft}
              setDraft={setDraft}
              fileInput={fileInput}
              onFile={selectFile}
              onRemoveFile={removeFile}
              uploadError={uploadError}
              onSubmit={submitQuestion}
              uploading={uploading}
              loading={docLoading}
              documentId={documentId}
            />
          )}

        </div>
        <footer className="page-footer">
          <span><span className="footer-dot" /> Your research stays yours</span>
          <span>LexFab <span className="footer-separator">·</span> Legal research assistant</span>
        </footer>
      </main>
    </div>
  );
}

function ResearchPanel({ query, setQuery, messages, onSubmit, loading }) {
  return (
    <section className={`workspace-card research-card ${messages.length ? "chat-active" : ""}`} aria-label="Precedent research">
      {messages.length === 0 ? (
        <div className="card-heading">
          <div className="heading-icon"><Icon name="search" size={19} /></div>
          <div>
            <h2>What are you researching?</h2>
            <p>Describe the legal issue, facts, or argument you want to explore.</p>
          </div>
        </div>
      ) : (
        <div className="research-chat" role="log" aria-live="polite" aria-label="Research conversation">
          {messages.map((message, index) => (
            <div className={`research-message ${message.role}`} key={`${message.role}-${index}`}>
              {message.role === "user" ? (
                <div className="research-user-content">
                  <p className="research-user-bubble">{message.text}</p>
                  <time className="research-message-time">{message.time}</time>
                </div>
              ) : (
                <>
                  <div className="research-assistant-mark"><Icon name="spark" size={16} /></div>
                  <div className="research-assistant-copy">
                    <div className="research-assistant-label">
                      <strong>LexFab</strong><span>{message.isError ? "ERROR" : "RESPONSE"}</span>
                      <time className="research-message-time">{message.time}</time>
                    </div>
                    <p className="formatted-response"><FormattedMessage text={message.text} /></p>
                  </div>
                </>
              )}
            </div>
          ))}
          {loading && (
            <div className="research-message assistant">
              <div className="research-assistant-mark"><Icon name="spark" size={16} /></div>
              <div className="research-assistant-copy">
                <div className="research-assistant-label">
                  <strong>LexFab</strong><span>SEARCHING</span>
                </div>
                <LoadingProgress message="Searching Indian Kanoon and preparing cited precedents..." />
              </div>
            </div>
          )}
        </div>
      )}
      <form className="search-form" onSubmit={onSubmit}>
        <label className="sr-only" htmlFor="research-query">Legal research query</label>
        <textarea
          id="research-query"
          rows="2"
          placeholder={messages.length ? "Enter another legal research query..." : "e.g. Find Indian consumer cases involving negligence by an automobile service centre..."}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          disabled={loading}
        />
        <div className="search-form-bottom">
          <span className="input-hint"><Icon name="shield" size={15} /> Do not include confidential client information</span>
          <button className="primary-button" type="submit" disabled={!query.trim() || loading}>
            {loading ? "Searching..." : messages.length ? "Send query" : "Search judgments"} <Icon name="arrow" size={17} />
          </button>
        </div>
      </form>

    </section>
  );
}

function DocumentPanel({ file, messages, draft, setDraft, fileInput, onFile, onRemoveFile, uploadError, onSubmit, uploading, loading, documentId }) {
  return (
    <section className="workspace-card document-card" aria-label="Document questions and answers">
      <div className="document-layout">
        <div className="document-main">
          <div className="card-heading">
            <div className="heading-icon"><Icon name="document" size={19} /></div>
            <div>
              <h2>Your legal document</h2>
              <p>Add a PDF to start a document Q&amp;A session.</p>
            </div>
          </div>

          <input
            ref={fileInput}
            className="sr-only"
            type="file"
            accept="application/pdf,.pdf"
            onChange={onFile}
            aria-label="Choose a legal PDF"
          />
          {file ? (
            <div className="selected-file">
              <div className="file-icon"><Icon name="document" size={20} /></div>
              <div className="file-copy">
                <strong title={file.name}>{file.name}</strong>
                <span>{formatBytes(file.size)} <span className="file-dot">·</span> {uploading ? "Uploading..." : documentId ? "Indexed in backend" : "Selected locally"}</span>
              </div>
              <button className="remove-file" onClick={onRemoveFile} aria-label="Remove selected PDF" disabled={uploading || loading}><Icon name="close" size={17} /></button>
            </div>
          ) : (
            <button className="upload-zone" onClick={() => fileInput.current?.click()} disabled={uploading}>
              <span className="upload-icon"><Icon name="upload" size={22} /></span>
              <strong>Choose a PDF to get started</strong>
              <span>PDF files only <span className="file-dot">·</span> Up to approximately 100 pages</span>
              <span className="browse-button">Browse files</span>
            </button>
          )}
          {uploadError && <p className="upload-error" role="alert">{uploadError}</p>}

          <div className="processing-note">
            <span className="processing-indicator" />
            <span>{uploading ? "Uploading and indexing document..." : file && documentId ? "Document indexed and ready" : file ? "Document selected" : "Waiting for a document"}</span>
          </div>

          <div className={`chat-area ${messages.length ? "has-messages" : ""}`}>
            {messages.length === 0 ? (
              <div className="chat-empty">
                <strong>Your document conversation</strong>
                <p>Ask about arguments, important dates, evidence, or conclusions. Answers should cite the relevant page.</p>
                <div className="question-suggestions">
                  <button onClick={() => setDraft("Summarize the main arguments in this document.")} disabled={!documentId || uploading}>Summarize the main arguments</button>
                  <button onClick={() => setDraft("What important dates are mentioned?")} disabled={!documentId || uploading}>Find important dates</button>
                </div>
              </div>
            ) : (
              <div className="messages" aria-live="polite">
                {messages.map((message, index) => (
                  <div className={`message ${message.role}`} key={`${message.role}-${index}`}>
                    <div className="message-avatar">{message.role === "user" ? "L" : <Icon name="spark" size={16} />}</div>
                    <div className="message-content">
                      <div className="message-meta">
                        <span className="message-author">{message.role === "user" ? "You" : "LexFab"}</span>
                        <time className="research-message-time">{message.time}</time>
                      </div>
                      {message.role === "assistant" ? (
                        <div className="document-answer"><FormattedMessage text={message.text} /></div>
                      ) : (
                        <p>{message.text}</p>
                      )}
                    </div>
                  </div>
                ))}
                {loading && (
                  <div className="message assistant">
                    <div className="message-avatar"><Icon name="spark" size={16} /></div>
                    <div className="message-content">
                      <div className="message-meta">
                        <span className="message-author">LexFab</span>
                        <time className="research-message-time">{getCurrentTime()}</time>
                      </div>
                      <LoadingProgress message="Searching the document and generating an answer..." />
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>

          <form className="chat-form" onSubmit={onSubmit}>
            <label className="sr-only" htmlFor="document-question">Ask a question about the document</label>
            <input
              id="document-question"
              type="text"
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder={documentId ? "Ask a question about your document..." : "Upload a PDF to ask questions..."}
              disabled={!documentId || uploading || loading}
            />
            <button type="submit" aria-label="Send question" disabled={!draft.trim() || !documentId || uploading || loading}><Icon name="send" size={17} /></button>
          </form>
          <p className="chat-disclaimer">Answers are generated from retrieved document context; verify important details against the source.</p>
        </div>

      </div>
    </section>
  );
}

function formatBytes(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default App;
