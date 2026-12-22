# Portfolio, Blog & Tutorials — Nagesh Dhope

Personal engineering portfolio, technical blog, and YouTube tutorial hub built with Jekyll and hosted on GitHub Pages.

**Live site:** [nageshdhope.me](https://nageshdhope.me)

---

## Pages & Sections

- **Portfolio (`/`)** — Single-page overview with sections for **About**, **Skills & Technologies**, **Work Experience**, **Key Projects**, **Education & Certifications**, **Blogs**, and **Contact**.
- **Blogs (`/blog/`)** — Searchable technical articles with multi-select topic/date filters, pagination, RSS feed (`/feed.xml`), reading progress bar, and per-post Table of Contents sidebar.
- **Tutorials (`/tutorials/`)** — YouTube playlists from [`@nageshdhope`](https://www.youtube.com/@nageshdhope) featuring playlist search, episode previews, and an interactive split-pane theater player.

---

## Blog Posts

| Date | Title | Tags |
|------|-------|------|
| Dec 2026 | TLS and mTLS Explained: How They Work and When to Use Each | Security, TLS, Microservices, Go |
| Dec 2026 | CloudNativePG Distributed Topology: Multi-Region DR, Controlled Switchover, and Unplanned Failover | Kubernetes, PostgreSQL |
| May 2026 | MCP for PostgreSQL: Query Analysis and Index Tuning with pg-airman-mcp | PostgreSQL, AI, MCP, Performance |
| Apr 2026 | Idempotency Design Pattern: Building Reliable Distributed Systems | Microservices, Go, Design Pattern |
| Apr 2026 | RAG Without Embeddings: Using Graph Databases for Better Retrieval | AI, Python, Performance |
| Mar 2026 | Building RAG Pipelines Visually with LangFlow | AI, LangFlow |
| Mar 2026 | Building an MCP Server for a Todo App with FastAPI and LangChain | AI, Python, MCP |
| Mar 2026 | How to Add Prometheus Metrics for gRPC Services | Go, Observability |
| Feb 2026 | PostgreSQL EXPLAIN and ANALYZE: A Practical Guide to Query Plans | PostgreSQL, Performance |
| Feb 2026 | Building Custom Kubernetes Operators with Kubebuilder | Kubernetes, Go |
| Jan 2026 | Getting Started with RAG Using LangChain and PostgreSQL | AI, Python, LangChain |
| Dec 2025 | Designing gRPC Microservices in Go: Patterns and Pitfalls | Go, Microservices |

---

## Tech Stack

- **Static Site Generator:** Jekyll (via `github-pages` gem)
- **Hosting & CI/CD:** GitHub Pages via `.github/workflows/deploy.yml`
- **Styling:** Vanilla CSS (`assets/css/styles.css`) using CSS custom properties, glassmorphism surfaces, ambient aurora backgrounds, light/dark modes, and 7 color palettes
- **JavaScript:** Vanilla JS (`assets/js/script.js` + inline page scripts) — theme toggle, palette switcher, dropdown/mobile navigation, scroll-spy, blog search & filters, tutorial theater player, and code copy buttons

---

## Project Structure

```text
.
├── _config.yml               # Jekyll configuration & sitemap/feed plugins
├── _data/
│   └── playlists.json        # Synced YouTube tutorial playlists & videos
├── _includes/
│   └── navbar.html           # Unified floating pill navigation bar
├── _layouts/
│   ├── default.html          # Base layout shared by all pages
│   └── post.html             # Individual blog post layout with TOC sidebar
├── _posts/                   # Markdown blog posts
├── pages/
│   ├── index.html            # Portfolio landing page (/)
│   ├── blog.html             # Blog listing page (/blog/)
│   └── tutorials.html        # YouTube tutorial playlists page (/tutorials/)
├── scripts/
│   └── sync_youtube.py       # Zero-API-key YouTube playlist sync script
├── assets/
│   ├── css/
│   │   └── styles.css        # Site-wide styles & theme palettes
│   ├── js/
│   │   └── script.js         # Shared navigation, theme, palette & scroll logic
│   ├── images/               # Blog & project images
│   ├── favicon.svg
│   └── photo.jpeg
├── .github/workflows/
│   └── deploy.yml            # GitHub Pages build & deployment workflow
├── robots.txt                # Search crawler directives
├── docker-compose.yml        # Local Docker Jekyll environment
├── Dockerfile.dev            # Development container image
├── Gemfile                   # Ruby dependencies
├── CLAUDE.md                 # Repository conventions & notes
└── .gitignore
```

---

## Local Development

### Using Docker (Recommended)

```bash
docker compose up
```

### Using Native Ruby / Bundler

```bash
# Install dependencies
bundle install

# Serve locally with live reload
bundle exec jekyll serve
```

The site will be available at `http://localhost:4000`.

### Syncing YouTube Tutorial Playlists

Refresh `_data/playlists.json` from `@nageshdhope` without any YouTube API key (uses Python standard library only):

```bash
python3 scripts/sync_youtube.py
```

---

## Features

- **Unified Navigation:** Shared floating pill navbar across all pages with a **Portfolio** section dropdown, **Blogs**, and **Tutorials**.
- **7 Color Palettes + Light/Dark Mode:** Instant switching between *Indigo Aurora*, *Terminal Emerald*, *Deep Oceanic*, *Warm Editorial*, *Cyber Violet*, *Monochrome Zinc*, and *Nordic Frost*, persisted in `localStorage` without flash on load.
- **Interactive Tutorials Hub:** Filterable YouTube playlist cards and an embedded `youtube-nocookie.com` theater player with episode queue and URL deep-linking (`?list=...&v=...`).
- **Developer-Friendly Blog:** Topic & date multi-select filters, live search, reading progress indicator, Table of Contents sidebar, and one-click code copy buttons.
- **SEO Ready:** JSON-LD structured data (`WebSite`, `Person`, `BlogPosting`, `BreadcrumbList`), Open Graph/Twitter cards, RSS feed, and XML sitemap.
