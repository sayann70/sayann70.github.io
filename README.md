
<p align="center">
  <img src="assets/favicon.ico" alt="ofcsayan.in" width="48" height="48">
</p>

<p align="center">
Personal portfolio & photography gallery — built with Tailwind CSS, GSAP, and a Telegram bot as a headless CMS.
</p>

<p align="center">
  <a href="https://ofcsayan.in"><strong>Live Site ↗</strong></a>&nbsp;&nbsp;·&nbsp;&nbsp;<a href="https://ofcsayan.in/random"><strong>Gallery ↗</strong></a>&nbsp;&nbsp;·&nbsp;&nbsp;<a href="https://github.com/sayann70"><strong>GitHub ↗</strong></a>
</p>

---

## How It Works

<p align="center">
  <img src="assets/architecture.svg" alt="Workflow — How the visitor journey, gallery, and Telegram bot pipeline connect" width="100%">
</p>

### Visitor Workflow (Steps 1–9)

A user lands on `index.html` → the canvas background starts rendering walking characters → they scroll through **Hero**, **About**, **Projects** (ScrollTrigger swaps the navbar to a corner menu) → they hit the **Gallery CTA** → clicking "View Gallery" takes them to `random.html` → the page fetches `gallery-data.json` → renders a responsive masonry grid → clicking any photo opens a full-screen lightbox with GSAP transitions.

### Bot Upload Workflow (Steps A–I)

The site owner sends a photo as a document via **Telegram** → the bot checks authorization → extracts **EXIF GPS** coordinates → reverse geocodes the location (Nominatim, Photon fallback) → asks for a caption → **optimizes** the image (2400px max, 85% JPEG) → builds a **Git tree** with the image blob + updated JSON → pushes a single **atomic commit** to `main` → **GitHub Pages** rebuilds and the photo is live in ~60 seconds. Optionally cross-posts to a Telegram channel.

The cyan "feeds into gallery" loop shows how bot uploads flow back into the visitor experience — new entries get prepended to `gallery-data.json`, which `random.html` fetches on every page load.

---

## Project Structure

```
ofcsayan.in/
├── index.html              Main portfolio — hero, about, projects, contact
├── random.html             Photography gallery — masonry grid + lightbox
├── script.js               Canvas background animation (walking peeps)
├── gallery-data.json       Photo entries with metadata (auto-managed by bot)
├── bot.py                  Telegram bot — headless CMS for the gallery
├── .env.example            Required environment variables for the bot
├── CNAME                   Custom domain → ofcsayan.in
└── assets/
    ├── favicon.ico
    ├── architecture.svg    Workflow diagram
    └── photography/        Optimized JPEGs (25 photos, uploaded via bot)
```

---


| Variable | Required | Description |
|---|:---:|---|
| `TELEGRAM_TOKEN` | ✅ | Bot token from [@BotFather](https://t.me/BotFather) |
| `GITHUB_TOKEN` | ✅ | Personal access token with `repo` scope |
| `ALLOWED_USER_IDS` | ✅ | Comma-separated Telegram user IDs |
| `TELEGRAM_CHANNEL_ID` | — | Channel ID to cross-post photos (optional) |

---

## Tech Stack

| Layer | Tools |
|---|---|
| **Styling** | Tailwind CSS (CDN) |
| **Animations** | GSAP 3, ScrollTrigger |
| **Icons** | Lucide |
| **Typography** | Syne + Space Grotesk (Google Fonts) |
| **Bot** | Python, pyTelegramBotAPI, PyGithub, Pillow, geopy |
| **Hosting** | GitHub Pages — custom domain via Godaddy |



<p align="center">
  <sub>© Sayan Sarkar 2026</sub>
</p>
