# Sketch2Site

Sketch2Site turns a plain-language brief into a working website. Describe what you want in the chat, see the result in a live preview, keep refining it in English or Arabic, compare themes, approve a version, and publish it to a local address.

The language models never write the final page directly. They produce validated edit operations and sanitized custom sections, and a deterministic renderer builds the HTML. This keeps AI output safe to display, easy to undo, and independent of any one model.

## Demo

[![Sketch2Site demo preview](demo/preview.gif)](demo/sketch2site-demo.mp4)

**[Watch the full demo with captions (2:40, MP4)](demo/sketch2site-demo.mp4).** The preview above is sped up. In the full video, longer AI waits are sped up 8x and labelled on screen.

## Features

- **Chat-driven building:** create a full page from a one-line or detailed brief, then change it through conversation.
- **Structured edits:** text, style, layout, section, and theme changes are applied as validated operations.
- **Custom sections:** when the building blocks are not enough, the AI can write HTML and CSS for a single section, which is sanitized and scoped.
- **English and Arabic:** requests and generated content work in both languages.
- **Themes:** the same page is rendered in Clean, Warm, and Bold, with side-by-side previews.
- **Version control:** every applied change creates a version, with undo, named saves, and restore.
- **Approve and publish:** publish an approved version at `http://<name>.localhost:8000`, or take it offline again.
- **Model flexibility:** use OpenRouter's free models with automatic fallback, or run locally with Ollama.

## Architecture

```mermaid
flowchart LR
  subgraph Frontend [React frontend]
    Chat[Chat panel]
    Preview[Sandboxed preview]
    Panels[Themes, history, publish]
  end

  subgraph Backend [FastAPI backend]
    WS[WebSocket session]
    REST[REST API]
    Edit[Edit engine]
    Compose[Tree + overlays]
    Render[Deterministic renderer]
    Safety[HTML and CSS sanitizers]
    LLM[LLM client]
    Publish[Local publisher]
  end

  Chat <--> WS
  Panels <--> REST
  WS --> LLM
  LLM --> Provider[(OpenRouter or Ollama)]
  LLM --> Edit --> Compose --> Safety --> Render
  Render --> WS --> Preview
  REST --> Publish
  WS --> DB[(SQLite)]
  REST --> DB
```

### Rendering model

```text
final page = base layout tree + AI overlay + user overlay -> theme -> HTML
```

Overlays are patches keyed by node ID, and user changes are applied last so they take priority. Because the page is rebuilt from this data each time, any version can be restored exactly and the same content can be rendered in any theme.

## Frontend

| Area | Technology |
|---|---|
| UI | React 18, TypeScript |
| Build and dev server | Vite 6 |
| Styling | Tailwind CSS |
| Realtime | Native WebSocket client with a custom React hook |
| Preview | Sandboxed `iframe` patched in place, without script permission |

The interface has a live preview above a chat panel, a desktop and mobile preview toggle, a theme picker, a version history panel, and a publish dialog. In development, Vite proxies `/api` and `/ws` to the backend.

## Backend

| Area | Technology |
|---|---|
| API | FastAPI, Uvicorn |
| Validation | Pydantic 2, pydantic-settings |
| Persistence | SQLAlchemy 2, SQLite |
| LLM HTTP client | httpx, with Server-Sent Events streaming |
| Tests | pytest |

| Module | Responsibility |
|---|---|
| `app/api` | REST routes for projects, versions, themes, approval, and publishing |
| `app/realtime` | WebSocket protocol, per-project session state, and background AI tasks |
| `app/pipeline` | Layout generation, edit operations, composition, rendering, themes, and sanitizing |
| `app/llm` | Provider client, prompts, and response cache |
| `app/publish` | Serving published sites by `Host` header |
| `app/db` | Database engine and models |

## AI methods

**Structured output instead of generated pages.** The chat model receives an outline of the current page and replies with one JSON object containing a short message and a list of edit operations. Each operation is validated before it is applied, and one invalid operation does not stop the others.

**Incremental streaming.** Replies are streamed, and an incremental parser extracts each edit from the unfinished JSON as soon as it is complete, so the page can update while the model is writing. How gradual this looks depends on the model: some free models deliver their output in one burst, and the whole page then appears at once.

**Reliability for free models.** The client combines model fallback lists, retries with exponential backoff, removal of models that are no longer available, and a non-streaming fallback. If a reply is not valid JSON, the model is asked once to correct it. Valid non-streaming results are cached by input hash, and recent calls are logged with model, latency, and outcome at `GET /api/llm/calls`.

**Conversation context.** Each request includes the page outline, current theme, and recent chat history, so follow-ups such as "make that section darker" refer to the current page.

**Defense in depth.** Model output is treated as untrusted:

- Text is escaped, and style tokens are checked against allowed values.
- Custom HTML passes through an allowlist sanitizer that removes scripts, event handlers, iframes, and unsafe URLs.
- Custom CSS is filtered and scoped to its own section.
- The preview `iframe` cannot run scripts, and published pages are served with `script-src 'none'`.

**Sketch recognition (backend only).** The backend also has a pipeline for hand-drawn wireframes. A rule-based layer classifies shapes and arranges them with a recursive XY-cut, and a vision model can then refine the result, with only changed sections sent and stale results discarded. The current frontend is chat-first and has no drawing canvas, so this path is exercised through the WebSocket protocol and tests.

## Getting started

Requirements: Python 3.11+ and Node.js 18+.

### 1. Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy ..\.env.example .env         # macOS/Linux: cp ../.env.example .env
uvicorn app.main:app --reload --port 8000
```

Add your [OpenRouter API key](https://openrouter.ai/keys) to `backend/.env`:

```env
OPENROUTER_API_KEY=your-key-here
```

Never commit this file. Without a key, the themes, versions, and local publishing still work, but AI generation and chat edits are disabled.

### 2. Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:5173.

### 3. Tests

```powershell
cd backend
python -m pytest
```

## Configuration

| Variable | Default | Description |
|---|---|---|
| `OPENROUTER_API_KEY` | empty | API key for OpenRouter |
| `PROVIDER` | `openrouter` | `openrouter` or `ollama` |
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` | Ollama endpoint |
| `AI_ENABLED` | `true` | Turns AI features on or off |
| `PUBLIC_PORT` | `8000` | Port used in published-site URLs |
| `DATABASE_URL` | local SQLite file | Database connection string |

Model lists are in `backend/app/config.py`. By default, tasks use `openrouter/free`, which routes to an available free model. Free models change often, so speed and output quality can vary between runs.

To run locally with Ollama, pull the models listed in `OLLAMA_MODELS` and set `PROVIDER=ollama`.

## API overview

**WebSocket:** `/ws/projects/{id}`

| Direction | Messages |
|---|---|
| Client to server | `chat.message`, `shapes.snapshot`, `shapes.diff`, `canvas.idle`, `ping` |
| Server to client | `session.state`, `preview.instant`, `preview.ai`, `preview.update`, `ai.status`, `chat.reply`, `canvas.load`, `versions.changed`, `error` |

**REST:**

| Endpoint | Purpose |
|---|---|
| `POST /api/projects`, `GET /api/projects/{id}` | Create and fetch projects |
| `GET`, `POST /api/projects/{id}/versions` | List and save versions |
| `POST /api/projects/{id}/versions/{vid}/restore` | Restore a version |
| `POST /api/projects/{id}/undo` | Go back one version |
| `GET /api/projects/{id}/themes`, `POST /api/projects/{id}/theme` | Preview and select themes |
| `POST /api/projects/{id}/approve` | Approve the current version |
| `POST`, `DELETE /api/projects/{id}/publish` | Publish and unpublish |
| `GET /api/health` | Health check |

Interactive documentation is available at http://localhost:8000/docs while the backend is running.

## Project structure

```text
backend/
  app/
    api/        REST routes
    db/         Database engine and models
    llm/        Provider client, prompts, cache
    pipeline/   Layout, edits, composition, rendering, themes, sanitizers
    publish/    Local site publishing
    realtime/   WebSocket handling, sessions, AI scheduling
    config.py   Settings and model lists
    main.py     Application entry point
    schemas.py  Shared data models
  tests/
frontend/
  src/
    components/ Chat, preview, themes, history, publish dialog
    hooks/      WebSocket hook
    lib/        REST client
demo/           Demo video and preview
```

## Limitations and roadmap

- Publishing is local only and serves sites from the backend. Public hosting is planned.
- Generated image areas are placeholders; there is no image generation or upload yet.
- A drawing canvas for the existing sketch pipeline is planned for the frontend.
