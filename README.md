# Sketch2Site

Sketch2Site turns a rough sketch or a plain-language brief into a working website. Draw a layout on the canvas or describe what you want in the chat, see the result in a live preview, keep refining it in English or Arabic, compare themes, approve a version, and publish it to a local address.

The language models never write the final page directly. They produce validated edit operations and sanitized custom sections, and a deterministic renderer builds the HTML. This keeps AI output safe to display, easy to undo, and independent of any one model.

## Demo

### Hala's Café: from a drawing to a five-page site

[![Hala's Café demo preview](demo/halas-cafe-preview.gif)](demo/halas-cafe-demo.mp4)

**[Watch the café demo (about 6 minutes, MP4)](demo/halas-cafe-demo.mp4).** A café on Al-Irsal Street, Ramallah, starts from a hand-drawn layout:

1. Boxes drawn on the canvas appear in the preview as they are drawn, and a box reading "Map: Al-Irsal Street, Ramallah" becomes a Google map.
2. The logo is added, then one brief with the menu, prices, hours and the look (white with blush pink, italic serif headings, pill buttons, rounded cards) turns the drawing into the site: a split hero, highlights, drink and sweet cards, reviews and a visit section.
3. The site is split into five pages (home, menu, gallery, about us, contact), each with its own address.
4. Attached photos go where they belong: the hero image, each drink and sweet card, and a gallery grid.
5. A photo of a printed drinks menu is read and added to the menu page with its prices.
6. A Wikipedia link becomes a section on the tradition of Arabic coffee.
7. A question about Instagram posts is answered without changing the page.
8. A booking form takes at most 12 guests at each date and time, and the bookings are kept in the Data panel.
9. The knafeh card shows how many trays are left today. The owner adds 12 trays in the Data panel and the number appears on the page.
10. A dark theme is undone, and the next request keeps the light design.
11. The styles, an order cart, the version history, Arabic translation and the phone view.
12. The site is approved, published and toured page by page. The live menu shows the trays left, a customer books a table from the contact page, and the booking appears in the Data panel.

Waiting for the models and scrolling through long pages are sped up. The café, phone number and reviews are made up. Photos from Wikimedia Commons: [Latte art on cappuccino](https://commons.wikimedia.org/wiki/File:Latte_art_on_cappuccino_(Unsplash).jpg) (CC0), [A dallah of Arabic coffee](https://commons.wikimedia.org/wiki/File:A_dallah_of_Arabic_coffee.jpg) (CC BY 2.0), [Knafeh khishneh](https://commons.wikimedia.org/wiki/File:Knafeh_khishneh.jpg) (CC BY-SA 4.0), [Zaatar Mankousheh](https://commons.wikimedia.org/wiki/File:Zaatar_Mankousheh.jpg) (CC BY-SA 4.0), [Homemade Mint Lemonade](https://commons.wikimedia.org/wiki/File:Homemade_Mint_Lemonade,Bangladesh.jpg) (CC BY-SA 4.0), [Cappuccino latte art](https://commons.wikimedia.org/wiki/File:Cappuccino_latte_art_20260712_-_02.jpg) (CC BY-SA 4.0) and [Red date walnut cakes](https://commons.wikimedia.org/wiki/File:Red_date_walnut_cakes.jpg) (CC0).

### Home décor shop: built from the chat

[![Sketch2Site demo preview](demo/preview.gif)](demo/sketch2site-demo.mp4)

**[Watch the demo (about 95 seconds, MP4)](demo/sketch2site-demo.mp4).** In one session, a home décor shop in Ramallah gets its website:

1. A rough sketch appears in the preview as it is drawn.
2. A short brief with the address, phone number and opening hours turns the drawn boxes into a full shop website.
3. A photo from the computer goes straight onto the page as the hero image.
4. Three product photos attached in the chat become the glass, ceramics and embroidery collections, with descriptions and prices.
5. The style picker shows every theme as a live preview, and one click switches the whole site.
6. The address becomes a live Google map in the visit section.
7. A Wikipedia link becomes a short section on the craft of Hebron glass.
8. A marketing question gets a full answer, written live, without touching the page.
9. An order cart with a live total in shekels is added from chat.
10. The interface switches to Arabic and the whole site is translated and laid out right to left.
11. The site is checked on a phone, approved and published.
12. A tour of the live site, then a customer order.
13. The order arrives in the owner's inbox and is marked done.

Everything runs on the real models. Waiting for them is sped up: the session took about four and a half minutes. The shop, phone number and reviews are made up.

Photos in the demo come from Wikimedia Commons: [Hebron glass display](https://commons.wikimedia.org/wiki/File:Hebron_glass_display.jpg) (CC BY-SA 4.0), [Hebron glass I](https://commons.wikimedia.org/wiki/File:Hebron_glass_I.jpg) (CC BY-SA 3.0), [Pottery in Hebron](https://commons.wikimedia.org/wiki/File:Pottery_in_hebron.jpg) (CC BY-SA 4.0) and [Six cushions from Palestine](https://commons.wikimedia.org/wiki/File:Six_cushions_from_Palestine.jpg) (CC BY-SA 3.0).

## Features

- **Drawing canvas:** sketch boxes, text, and freehand strokes, and the preview updates instantly.
- **Chat-driven building:** create a full page from a one-line or detailed brief, then change it through conversation.
- **Builds first, asks later:** vague requests such as "I want a website" or "make it better" get a working result right away, with clear placeholders for missing details and clickable next edits. If the assistant says it changed the page but sent no change, it is asked again, and the user is told plainly when nothing changed.
- **Branding and navigation:** upload a logo, and generated navbar links jump to their matching sections.
- **Working order forms:** forms on published sites save submissions to the builder's Orders inbox, with a notice and a count of orders that are still new. Each order can be marked done or cancelled, and reopened. This does not process payments.
- **Bookings and stock:** each site can keep its own tables, such as bookings and stock, in a Data panel with editing, paging and a CSV download. Ask the chat for "a booking form, at most 6 guests per time" and it creates the table, its rules and the form. Visitors add rows only through forms and never see other people's rows. A capacity rule refuses a booking when a slot is full, and a stock rule takes each order from stock and refuses it when there is not enough; cancelling gives the places or stock back. Refusals are shown in the visitor's language.
- **Live numbers:** text such as "Knafeh: {left} left today" or "Friday 8 pm: {left} places left" shows the current count each time the page opens, and "Sold out" or "Fully booked" when nothing is left. The server fills the numbers in, so published pages still run no scripts.
- **Interactive widgets:** carts with live totals, countdowns, quizzes and calculators run in an isolated sandbox with no storage access. Their requests to other sites are blocked, and code that tries to reach outside is refused. Checkout is trial only, with no real payment.
- **Photos:** Add photo uploads a picture from your device and places it on the page in one step. A photo can also come from an https link or a linked page.
- **YouTube and Google Maps:** paste a YouTube link or an address and the video plays, or the map shows, inside the page. Only these two embeds are allowed; every other frame is removed before publishing, and the page's security policy allows frames from these hosts only.
- **Images in chat:** attach, paste or drop up to four images in the chat. The assistant reads them: it rebuilds a design you like with your own content, turns a photo of a menu into a menu section, takes colors from a logo, or answers questions about the image. Messages with images go to vision models, set as `chat_vision` in `backend/app/config.py`.
- **Links in chat:** paste up to two links in a message. The app reads the pages and the assistant uses them: your old site or menu page for real details, another site only for ideas. The app fetches public internet addresses only, never this computer or a private network, and treats page text as data, not instructions.
- **Search and link previews:** published pages carry a description, Open Graph and Twitter tags, the first photo as the preview image, the logo as the tab icon, and a canonical address.
- **Saved sites:** keep several sites in one browser, rename or delete them, and open one on another device with a private link.
- **Structured edits:** text, style, layout, section, and theme changes are applied as validated operations.
- **Custom sections:** when the building blocks are not enough, the AI can write HTML and CSS for a single section, which is sanitized and scoped.
- **English and Arabic:** the interface, requests and generated content work in both languages, and Arabic pages are rendered right to left.
- **Themes:** the same page is rendered in Clean, Warm, and Bold, with side-by-side previews and automatic correction of unreadable text.
- **Version control:** every applied change creates a version, with undo, named saves, and restore.
- **Approve and publish:** publish an approved version at `http://<name>.localhost:8000`, or take it offline again.
- **Model flexibility:** use OpenRouter's free models with automatic fallback, or run locally with Ollama.

## Architecture

![Sketch2Site architecture](docs/architecture.svg)

### Rendering model

```text
final page = base layout tree + AI overlay + user overlay -> theme -> HTML
```

Overlays are patches keyed by node ID, and user changes are applied last so they take priority. Because the page is rebuilt from this data each time, any version can be restored exactly and the same content can be rendered in any theme.

## Security model

There are no user accounts yet. Each site has a secret owner token, stored in the browser that created it. Every project route needs it in the `X-Owner-Token` header, and the WebSocket needs it in its first message. The project id appears in published pages and is not a secret.

- **Another device:** the Sites panel copies a private link. Anyone with that link can edit the site, so treat it like a password.
- **Older projects:** projects without a saved token do not open automatically. Run `python -m app.owner_link` in `backend` to list projects, and `python -m app.owner_link <id>` to print a private link.
- **Limits:** orders, chat, new sites, uploads and daily model calls are rate limited in memory, per process. Behind a reverse proxy, run Uvicorn with `--proxy-headers` and a trusted `--forwarded-allow-ips` so limits apply to visitors rather than to the proxy.
- **Visitor data:** details that visitors send through forms, bookings and orders included, are deleted automatically after 90 days. Rows the owner adds, such as stock items, are kept. Table fields for card numbers, security codes or passwords are refused. Simultaneous bookings for one site are checked one at a time, so a slot never takes more than its limit.
- **Known gap:** a widget's scripts run in a browser sandbox, and no browser policy can stop a page from navigating itself. A determined site owner could hide such code from the check and send a visitor to another address with what they typed in that widget. Run widgets only for sites you trust until accounts and moderation exist.
- **Link reading:** the server checks every address it fetches, including after each redirect, and refuses local and private ones. The name is resolved again when connecting, so a site that changes its address between the check and the request could still reach a private address; run the app behind a firewall that blocks internal traffic from it.

## Frontend

| Area | Technology |
|---|---|
| UI | React 18, TypeScript |
| Build and dev server | Vite 6 |
| Styling | Tailwind CSS |
| Realtime | Native WebSocket client with a custom React hook |
| Drawing | tldraw |
| Preview | Sandboxed `iframe` patched in place, with its own scripts blocked by Content Security Policy |
| Tests | Vitest |

The interface has a drawing canvas beside a live preview, with a chat panel below them. It also has a desktop and mobile preview toggle, a theme picker, a version history panel, and a publish dialog. In development, Vite proxies `/api` and `/ws` to the backend.

## Backend

| Area | Technology |
|---|---|
| API | FastAPI, Uvicorn |
| Validation | Pydantic 2, pydantic-settings |
| Persistence | SQLAlchemy 2, Alembic, SQLite |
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

**Incremental streaming.** Replies are streamed, and an incremental parser extracts each edit from the unfinished JSON as soon as it is complete. Edits are applied one at a time with a short interval, so the page builds up in visible steps even when a model delivers its whole reply in one burst. The wait before the first edit depends on the model and is shown in the chat.

**Low latency.** Reasoning is turned off for models that allow it, and streamed requests do not use provider JSON mode, because both delay output until the whole reply is ready. The first edit usually arrives within seconds. If a model requires reasoning, the request is retried with it on.

**Reliability for free models.** The client tries the listed models in order when one fails before producing output, and combines this with retries with exponential backoff, removal of models that are no longer available, and a non-streaming fallback. If a reply is not valid JSON, the model is asked once to correct it. Valid non-streaming results are cached by input hash, and recent calls are logged with model, latency, and outcome at `GET /api/llm/calls` when `DEBUG_ENDPOINTS` is on.

**Conversation context.** Each request includes the page outline, current theme, and recent chat history, so follow-ups such as "make that section darker" refer to the current page.

**Defense in depth.** Model output is treated as untrusted:

- Text is escaped, and style tokens are checked against allowed values.
- Custom HTML passes through an allowlist sanitizer that removes scripts, event handlers, iframes, and unsafe URLs.
- Custom CSS is filtered and scoped to its own section.
- Colors are checked against the active theme and the background behind them at render time, and text with too little contrast is corrected.
- Fixed grids and flex rows in AI-written CSS are converted to fluid layouts so they fit on phones.
- The preview `iframe` blocks its own scripts through Content Security Policy, and published pages are served with a strict policy that allows no scripts, no outside requests except images, fonts and media, and form submissions only to this server.
- Widgets run in a separate sandbox and can load images only from this server. Requests such as `fetch` are blocked by the browser, and code that uses them or leaves the page is refused before it is saved.
- Password and card fields are removed from custom sections and widgets, and such values are dropped when a form is received.

**Sketch recognition.** Canvas shapes are sent over the WebSocket as you draw. A rule-based layer classifies them and arranges them into rows and columns with a recursive XY-cut, so the preview updates in about a millisecond without any model call. When you stop drawing for a moment, a vision model reviews an image of the sketch and refines the result. Only changed sections are sent, and results that arrive after you draw again are discarded.

| You draw | It becomes |
|---|---|
| Rectangle or closed freehand loop | Section, card, or form |
| Wide box at the very top or bottom | Navbar or footer |
| Small box with a label | Button |
| Short, wide, empty box | Input |
| Ellipse, X-box, or a box crossed by diagonals | Image |
| Large text (L or XL) | Heading |
| Small text or a sticky note | Paragraph |
| Flat line | Divider |
| Tall, narrow box at the edge | Sidebar |
| Text with `-` or `1.` lines | List |

## Machine learning

Three small models run inside the backend. Two are trained here and saved as JSON, so the server reads them with plain Python and needs no extra packages.

**Drawn boxes.** A random forest reads 26 measurements of each box, all relative to the drawing (size and position against the whole sketch, shape, nesting, what is inside, what sits beside it), and names it as a navbar, footer, sidebar, section, card, button, input or image. It is trained on generated sketches drawn at many sizes and with shaky lines. It only decides when it is at least 60% sure; otherwise the rules above decide. On 500 harder sketches it never saw, it labels 93.0% of boxes correctly, against 68.4% for the rules alone, and 94.2% against 57.4% on sketches drawn large.

**Questions or changes.** A character n-gram TF-IDF model with logistic regression decides whether a chat message only asks something, so it can be answered with the short prompt. Character pieces cope with dialect and Arabizi spelling. It works alongside the keyword rules and never sends a message with a clear change word, a photo or a link down the short route. On 30 dialect and Arabizi messages kept out of training it catches 15 of 16 questions, against 11 for the rules, with no change sent the short way.

**Photos on the right cards.** When several photos are added at once, CLIP compares each photo with the text of the card it landed on and swaps clear mix-ups, such as a lemonade on the latte card. Close calls are left as the chat placed them. This needs `fastembed` (about 600 MB of model files, downloaded once) and is skipped when it is not installed.

To retrain or measure the models:

```bash
cd backend
pip install -r requirements-ml.txt
python -m ml.train_sketch_model
python -m ml.evaluate_sketch_model
python -m ml.train_request_model
python -m ml.evaluate_request_model
```

`SKETCH_MODEL=false` and `PHOTO_MATCHING=false` turn the drawing model and photo matching off.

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

The canvas uses [tldraw](https://tldraw.dev), whose default license covers local development. Using it in production requires a license key from tldraw, set as `VITE_TLDRAW_LICENSE_KEY` in `frontend/.env.local`.

### 3. Tests

```powershell
cd backend
python -m pytest

cd ..\frontend
npm test
```

GitHub Actions runs these, the production build and the Docker build on every push.

### Chat quality check

`backend/evals/chat_cases.json` holds 71 chat requests: page edits, maps and videos, bookings and stock tables, new sites, questions, general topics, requests the platform cannot do, harmful requests, vague messages, follow-ups, attached images and links from `backend/evals/images`, in English, Arabic and Arabizi. The runner sends each one to the real model on a temporary database and checks whether the page changed when it should, whether questions were answered without touching the page, the reply language, the tables and rules a request should create, and claims of changes that did not happen.

```powershell
cd backend
python -m evals.run_chat_eval --out eval-results.json
python -m evals.run_chat_eval --only answer-
python -m evals.run_chat_eval --free-only --start vague-change-it
```

`--free-only` keeps the run on the free models, so the paid fallback never hides how they do, and `--start` resumes from a case after the daily free limit runs out. Each result line shows which model answered.

It uses the key in `backend/.env`, so it spends model calls: one per case, plus one for each follow-up step. The free OpenRouter limit is 50 requests a day, so a full run on free models takes two days. Model replies vary, so compare scores across runs rather than expecting every case to pass every time.

### Run with Docker

```powershell
$env:OPENROUTER_API_KEY = "your-key-here"
docker compose up --build
```

Open http://localhost:8000. A single container serves the builder, the API and published sites, and keeps its data in a volume. For a public address, set `PUBLIC_HOST`, `PUBLIC_PORT` and `PUBLIC_SCHEME`, point a wildcard DNS record at the server, and put a reverse proxy with TLS in front of it.

### Updating an existing install

Run `pip install -r requirements.txt` again. The database is migrated automatically when the server starts, and existing data is kept.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `OPENROUTER_API_KEY` | empty | API key for OpenRouter |
| `PROVIDER` | `openrouter` | `openrouter` or `ollama` |
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` | Ollama endpoint |
| `AI_ENABLED` | `true` | Turns AI features on or off |
| `PUBLIC_PORT` | `8000` | Port used in published-site URLs |
| `DISABLE_REASONING` | `true` | Turns model reasoning off for faster replies |
| `DATABASE_URL` | local SQLite file | Database connection string |
| `PUBLIC_HOST` | `localhost` | Domain that published sites live under |
| `PUBLIC_SCHEME` | `http` | Scheme used in published-site URLs |
| `FRONTEND_ORIGINS` | local Vite addresses | Other pages allowed to open the WebSocket |
| `DEBUG_ENDPOINTS` | `false` | Turns on `/docs` and `/api/llm/calls` |
| `LLM_CALLS_PER_DAY` | `2000` | Most model calls per day, per server process |
| `ORDERS_PER_MINUTE`, `ORDERS_PER_DAY` | `10`, `2000` | Order limits per visitor and per site |
| `CHATS_PER_MINUTE` | `20` | Chat messages per minute, per site |
| `PROJECTS_PER_HOUR` | `30` | New sites per hour, per address |
| `MAX_SHAPES` | `1000` | Most shapes in one drawing |
| `VISITOR_DATA_DAYS` | `90` | Days that visitors' details are kept |
| `MAX_TABLES_PER_SITE`, `MAX_RECORDS_PER_TABLE` | `20`, `5000` | Size limits for site tables |
| `MAX_VERSIONS_PER_PROJECT` | `50` | Versions kept per site, along with the current, approved and published ones |

Model lists are in `backend/app/config.py`. For chat, the app tries `nvidia/nemotron-3.5-super-vl:free`, then `nvidia/nemotron-3-ultra-550b-a55b:free`, and then `deepseek/deepseek-v4-flash`. The last one is a low-cost paid model, used only when the free models fail or their daily limit is reached; a site build cost about $0.001 in testing. To stay free only, remove it from the list. In testing, a full site took about 6 to 12 seconds with the first model, compared with about 50 seconds or more with reasoning on. Model availability, speed, and quality can change over time.

To run locally with Ollama, pull the models listed in `OLLAMA_MODELS` and set `PROVIDER=ollama`.

## API overview

**WebSocket:** `/ws/projects/{id}`

| Direction | Messages |
|---|---|
| Client to server | `auth` (always first), `chat.message`, `shapes.snapshot`, `shapes.diff`, `canvas.idle`, `brand.logo`, `editor.claim`, `ping` |
| Server to client | `session.state`, `editor.status`, `preview.instant`, `preview.ai`, `preview.update`, `ai.status`, `chat.reply`, `canvas.load`, `versions.changed`, `orders.changed`, `tables.changed`, `error` |

One tab edits a site at a time. Other tabs are view only until they send `editor.claim`.

**REST:**

| Endpoint | Purpose |
|---|---|
| `POST /api/projects`, `GET`, `PATCH`, `DELETE /api/projects/{id}` | Create, fetch, rename and delete projects |
| `POST /api/projects/summaries` | Describe the projects whose tokens are supplied |
| `POST /api/projects/{id}/images` | Upload a photo |
| `GET /api/projects/{id}/orders` | Read orders, newest first, with `?before=` for older pages |
| `GET`, `POST /api/projects/{id}/tables`, `DELETE .../tables/{name}` | List, create and delete site tables |
| `PUT /api/projects/{id}/tables/{name}/rules` | Set a table's visitor, capacity and stock rules |
| `GET`, `POST`, `PATCH`, `DELETE .../tables/{name}/records` | Read and change rows, newest first, with `?before=` |
| `GET .../tables/{name}/export.csv` | Download a table |
| `POST /api/public/records/{id}/{table}` | A visitor's form, checked against the table's rules |
| `GET`, `POST /api/projects/{id}/versions` | List and save versions |
| `POST /api/projects/{id}/versions/{vid}/restore` | Restore a version |
| `POST /api/projects/{id}/undo` | Go back one version |
| `GET /api/projects/{id}/themes`, `POST /api/projects/{id}/theme` | Preview and select themes |
| `POST /api/projects/{id}/approve` | Approve the current version |
| `POST`, `DELETE /api/projects/{id}/publish` | Publish and unpublish |
| `GET /api/health` | Health check |

All `/api/projects/{id}` routes need the owner token. Public routes are under `/api/public`. With `DEBUG_ENDPOINTS=true`, interactive documentation is available at http://localhost:8000/docs.

## Project structure

```text
backend/
  app/
    api/        REST routes
    db/         Database engine and models
    llm/        Provider client, prompts, cache
    ml/         Trained models and the code that runs them
    limits.py   Rate limits
    live_values.py  Live numbers in published pages
    site_data.py, site_rules.py, site_setup.py  Site tables, their rules, and tables the chat creates
    pipeline/   Layout, edits, composition, rendering, themes, contrast, sanitizers
    publish/    Local site publishing
    realtime/   WebSocket handling, sessions, AI scheduling
    config.py   Settings and model lists
    main.py     Application entry point
    schemas.py  Shared data models
  migrations/   Database migrations
  ml/           Training data, training and evaluation scripts
  tests/
frontend/
  src/
    components/ Canvas, chat, preview, themes, history, publish dialog
    hooks/      WebSocket hook
    lib/        REST client, saved sites, page patching, translations
demo/           Demo video and preview
```

## Limitations and roadmap

- Publishing serves sites from this backend. Hosting them publicly needs a server, a domain and TLS, as described above.
- There are no user accounts yet, so access depends on the owner token and private links.
- New orders and bookings appear inside the app. There are no email or SMS notifications, and bookings are not tied to payments.
- Generated image areas stay placeholders until a photo is uploaded or linked; there is no image generation.
- The drawing and request models are trained on generated sketches and hand-written messages, not on real users' work, so their accuracy on real use is still to be measured.
- Photo matching cannot tell very similar dishes apart, such as knafeh and manakish, so it leaves those to the chat.
- Hosting the app publicly requires a tldraw production license.
