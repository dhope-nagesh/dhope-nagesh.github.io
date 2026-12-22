# CLAUDE.md

## Project Overview

Jekyll-based personal portfolio and technical blog for Nagesh Dhope (Staff SDE). Hosted on GitHub Pages at https://nageshdhope.me.

## Tech Stack

- **Jekyll** via `github-pages` gem — static site generator
- **Vanilla CSS** with CSS custom properties for light/dark theming
- **Vanilla JS** — no frameworks or build tools
- **GitHub Actions** for deployment (`.github/workflows/deploy.yml`)

## Key Files

- `pages/index.html` — Main portfolio page at `/` using `layout: default` (sections: hero, about, skills, experience, projects, education, blogs, contact). Blog cards loop over `site.posts`.
- `pages/blog.html` — Blog listing page at `/blog/`. Uses Jekyll Liquid templates to loop over `site.posts`. Has custom multi-select dropdown filters (topics with search, dates) built with vanilla JS.
- `pages/tutorials.html` — YouTube tutorials playlist page at `/tutorials/` rendered from `_data/playlists.json`.
- `_includes/navbar.html` — Shared floating pill navbar included by `_layouts/default.html`.
- `assets/css/styles.css` — All styles. Uses CSS variables defined in `:root` and `[data-theme="dark"]`. No preprocessor.
- `assets/js/script.js` — Shared site JS (theme toggle, palette switcher, mobile nav, dropdowns, scroll effects, fade-in animations).
- `_layouts/default.html` — Base layout for all pages. Includes `_includes/navbar.html`, footer, and copy-to-clipboard JS for code blocks.
- `_layouts/post.html` — Individual blog post layout.
- `_posts/` — Blog posts in Markdown with YAML front matter (`layout`, `title`, `date`, `tags`, `read_time`, `excerpt`).
- `_config.yml` — Jekyll config. Permalink pattern: `/blog/:title/`.

## Common Tasks

### Adding a new blog post
1. Create `_posts/YYYY-MM-DD-slug.md` with front matter: `layout: post`, `title`, `date`, `tags` (array), `read_time`, `excerpt`
2. Place any post diagrams or images under `assets/images/<slug>/` and reference them as `/assets/images/<slug>/<file>`
3. Both `pages/index.html` and `pages/blog.html` automatically render posts from `site.posts`
4. Tags will automatically appear in the blog listing page filters

### Local development
```bash
# Native
bundle install
bundle exec jekyll serve

# Docker (preferred)
docker compose up
```
Site runs at `http://localhost:4000`. Docker setup uses `Dockerfile.dev` + `docker-compose.yml` with live reload and volume-mounted sources.

### Deployment
Push to `main` — GitHub Actions builds and deploys automatically.

## Conventions

- No build tools, bundlers, or JS frameworks — keep it vanilla
- CSS variables for all theme colors — never hardcode colors
- Theme variables are in `:root` (light) and `[data-theme="dark"]` (dark) at top of `assets/css/styles.css`
- Blog post tags should use existing tags when possible: `Go`, `Kubernetes`, `AI`, `Python`, `LangChain`, `LangFlow`, `PostgreSQL`, `Performance`, `Observability`, `Microservices`, `MCP`, `Design Pattern`, `Security`, `TLS`
- Keep blog prose direct and engineering-focused — avoid formulaic openings/conclusions, repeated `- **Label** — description` bullet templates, and marketing buzzwords
- Do not use LaTeX math (`$...$`) in posts; KaTeX/MathJax is not loaded, so use Unicode characters (e.g., `→`) or plain text
- Avoid inline markdown links inside `h2`/`h3` headings so the auto-generated TOC sidebar renders cleanly
- Use `var()` for spacing, colors, shadows, border-radius throughout CSS
- JS uses `var` declarations and `.forEach` style (ES5-compatible, no arrow functions)
