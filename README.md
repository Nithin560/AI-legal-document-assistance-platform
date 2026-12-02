# LexFab AI

LexFab is a legal research assistant with two ways to work: search for Indian
legal precedents, or ask questions about a PDF you upload. It retrieves source
material first, then uses an AI model to help explain it. Please check important
answers against the original documents; LexFab is a project prototype, not a
lawyer or a substitute for legal advice.

## Get it running

The easiest way to run the whole project is with Docker Compose. You’ll need
Docker Desktop running on your computer and API keys for the AI features you
want to use.

Open PowerShell in the project folder:

```powershell
cd C:\Users\nithi\OneDrive\Desktop\LexFab_AI
```

Create your private backend settings file from the example:

```powershell
Copy-Item .\backend\.env.example .\backend\.env
notepad .\backend\.env
```

Add your `GOOGLE_API_KEY` for AI answers and `IKANOON_API_TOKEN` for precedent
search. Save the file, and keep it private—don’t upload it or share its
credentials.

Build and start the app:

```powershell
docker compose up --build
```

The first start can take a while while Docker installs dependencies. When the
services are ready, open:

- **LexFab:** <http://localhost:5173>
- **Backend health check:** <http://localhost:8000/api/health>
- **Interactive API docs:** <http://localhost:8000/docs>

### Keep it running in the background

If you’d rather get your terminal prompt back:

```powershell
docker compose up -d --build
docker compose ps
```

To follow backend logs later:

```powershell
docker compose logs -f backend
```

Pressing **Ctrl+C** while following logs stops the log display, not the
background containers. By contrast, pressing **Ctrl+C** on a foreground
`docker compose up` stops the app. To stop the background app:

```powershell
docker compose down
```

This leaves the database, indexed document text, and uploaded files in their
Docker volumes.
Avoid `docker compose down -v` unless you deliberately want to delete that
saved data.

## How Docker is set up

Docker Compose runs LexFab as three connected services. You don’t have to
install Python, Node.js, or PostgreSQL separately to use the Docker setup.

| Container | What runs inside | Host address |
|---|---|---|
| `lexfab-frontend` | Node.js 20 and the Vite development server for the React interface. | `http://localhost:5173` |
| `lexfab-backend` | Python 3.12, FastAPI, and Uvicorn for the API and RAG workflows. | `http://localhost:8000` |
| `lexfab-db` | PostgreSQL 16 for sessions, messages, and document metadata. | Port `5432` |

Each app service is built from its own Dockerfile: `frontend/Dockerfile` installs
the JavaScript dependencies and starts Vite, while `backend/Dockerfile`
installs the Python requirements and starts Uvicorn. PostgreSQL uses the
official PostgreSQL image. Compose connects the services on a private Docker
network; from inside the backend, the database hostname is `db` (not
`localhost`).

Compose also starts the services in order. It waits for PostgreSQL's readiness
check before starting the backend, then waits for the backend health endpoint
before starting the frontend. Repeated
`GET /api/health ... 200 OK` lines in attached logs are normal health checks,
not repeated user queries.

### What Docker keeps between runs

Named Docker volumes preserve:

- PostgreSQL data, including saved conversations
- Indexed document and precedent text used by PostgreSQL full-text search
- Uploaded PDFs

These volumes survive `docker compose down`, which removes the running
containers. Removing the volumes with `docker compose down -v` deletes the
persistent database, indexed text, and uploads too.

### Deploying on a free host

The backend uses PostgreSQL full-text search instead of loading a local
Sentence Transformers model and ChromaDB. This reduces memory use and stores
chat history and searchable document chunks in the same PostgreSQL database.
Search is keyword-based rather than semantic, so results may be less relevant
for queries that use different wording from the source text.

For a host with an ephemeral filesystem, set `DATABASE_URL` to a hosted
PostgreSQL database so chat history and indexed text persist across restarts.
The original PDF files may not persist on a free host, but indexed text and
conversation history remain in PostgreSQL.

### Handy Docker commands

Run these from the project folder:

```powershell
# Build the images and run the services in the foreground  --> It will Takes around 30 Minutes (1800+ Seconds) to Setup 
docker compose up --build

# Build and run in the background
docker compose up -d --build

# Check whether each service is running and healthy
docker compose ps

# Follow logs (Ctrl+C stops following logs, not background containers)
docker compose logs -f backend

# Stop and remove containers while keeping saved volumes
docker compose down
```

After changing application code or a Dockerfile, rebuild the affected image;
for example, `docker compose up -d --build frontend` rebuilds and restarts the
frontend. The environment file at `backend/.env` supplies backend settings and
API credentials. Compose supplies the database connection address and Docker
volume paths to the backend.

## What you can do

### Search Indian precedents

Choose **Precedent research** and describe the legal issue you’re investigating.
LexFab searches the Indian Kanoon API, retrieves available judgment text or
search excerpts, and looks for relevant passages. It then asks Gemini to
summarize the retrieved material and explain its possible relevance. Results
may be limited when the API cannot provide full judgment text.

### Ask questions about a PDF

Choose **Document Q&A**, upload a PDF, and ask questions about its contents.
LexFab extracts text and page details, finds relevant passages, and uses those
passages to prepare an answer. Scanned PDFs that contain only images aren’t
OCR-processed and may not be searchable.

### Return to saved chats

Recent conversations are stored in PostgreSQL, so they remain available after a
refresh or restart. Browsers using this local app share the same workspace and
history. This is intended for a single-user local setup; it does not have
accounts or private workspaces for multiple users.

## Looking at the database

PostgreSQL runs in the `lexfab-db` container. With the app running, open a
database prompt from PowerShell:

```powershell
docker exec -it lexfab-db psql -U postgres -d lexfab
```

At the `lexfab=#` prompt, list the tables:

```text
\dt
```

The main tables are `chat_sessions`, `chat_messages`, `documents`, and
`workspace_bootstrap`. For example, to see recent chats:

```sql
SELECT id, title, mode, created_at
FROM chat_sessions
ORDER BY created_at DESC
LIMIT 20;
```

SQL statements need a semicolon at the end. To leave the database prompt, type
`\q`.

The database name, user, and password can be customized through the
`POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD` Compose variables. For
a local setup with no overrides, the database is `lexfab` and the user and
password default to `postgres`.

### Database screenshots

Here are the database views from this project: the first shows the tables, and
the second shows saved chat sessions.

![PostgreSQL tables used by LexFab](./Database2.png)

![Example of saved LexFab conversations in PostgreSQL](./Database.png)

## How the pieces fit together

```mermaid
flowchart LR
    Browser[React interface] --> API[FastAPI backend]
    API -->|Precedent search| Kanoon[Indian Kanoon API]
    API -->|PDF text extraction| PDF[PyPDF]
    Kanoon --> Chunks[Shared text chunking]
    PDF --> Chunks
    Chunks --> SearchIndex[(PostgreSQL full-text index)]
    API --> SearchIndex
    API --> History[(PostgreSQL sessions, messages, and indexed text)]
    SearchIndex --> Workflow[LangGraph retrieve and answer]
    History --> Workflow
    Workflow --> Gemini[Google Gemini]
    Gemini --> API
    API --> Browser
```

In short, the browser sends a question to the backend. The backend finds
relevant legal text or PDF passages, supplies that evidence and a limited
amount of recent chat history to the answer workflow, and saves the response
for the next visit.

## Tools used

| Tool | What it does in LexFab |
|---|---|
| React and Vite | Build and serve the browser interface. |
| Python and FastAPI | Handle uploads, chat requests, and API responses. |
| LangChain and LangGraph | Connect document processing, retrieval, and the answer workflow. |
| Indian Kanoon API | Search for Indian legal decisions and retrieve available case text. |
| PyPDF | Extract text and page information from uploaded PDFs. |
| PostgreSQL full-text search | Index and retrieve document and precedent passages without a local embedding model. |
| Google Gemini | Generate answers using the retrieved evidence and conversation context. |
| PostgreSQL and SQLAlchemy | Save conversations, messages, document details, and searchable text chunks. |
| Docker Compose | Start the frontend, backend, and database together. |

## Project layout

```text
LexFab_AI/
├── README.md
├── Database.png                 # Screenshot of saved chat sessions
├── Database2.png                # Screenshot of database tables
├── docker-compose.yml
├── backend/
│   ├── app/
│   │   ├── api/                 # HTTP endpoints
│   │   ├── core/                # Gemini integration
│   │   ├── db/                  # PostgreSQL models and connections
│   │   ├── graph/               # Retrieve-and-answer workflow
│   │   ├── rag/                 # PDF/text ingestion and retrieval
│   │   └── services/            # Chat, document, memory, and case-law logic
│   ├── samples/                 # Synthetic example PDF
│   ├── tests/                   # Backend tests
│   └── .env.example             # Safe settings template
└── frontend/
    └── src/                     # React interface and styles
```

## Before using it with real information

- LexFab is a prototype. Check case citations and legal claims against the
  original judgment.
- The precedent workflow depends on Indian Kanoon API access and the
  availability of full judgment text.
- The local shared workspace has no sign-in. Anyone who can reach this local
  app can access its saved conversations and documents; don’t expose it as a
  public or multi-user service.
- Uploaded PDFs and conversations are saved locally. Retrieved text and recent
  chat context are sent to Gemini to generate answers. Only upload material you
  are authorized to use.
- Keep API keys in `backend/.env`; never commit real credentials.


