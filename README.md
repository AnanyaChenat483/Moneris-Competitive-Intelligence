# Moneris Product & Program Competitive Insights

> An AI-powered competitive intelligence system that tracks, analyzes, and synthesizes signals from eight fintech competitors — automatically, weekly, in one dashboard.

---

## Try It

**[https://moneris-competitive-intel.streamlit.app](https://moneris-competitive-intel.streamlit.app)**

---

## Overview

This system monitors Stripe, Square, PayPal, Shopify Payments, Helcim, Nuvei, Global Payments and Clover across three live data sources — competitor website changes, Google Play Store app reviews, and Google News — and uses Claude AI (Anthropic) to classify signals, score competitive threats, and generate strategic recommendations for Moneris. Every scan produces a ranked threat score per competitor, a cross-dimensional comparison card, and a full audit trail of what changed, when, and why it matters. The result is a single dashboard that replaces hours of manual competitive research with an automated weekly intelligence brief.

---

## Why I Built This

Moneris's martech team had no systematic way to track competitor moves in the Canadian payments market — monitoring happened ad hoc and reactively. I built this to automate that process end-to-end: from raw web scraping and review ingestion, through AI-powered classification, to a polished dashboard that surfaces actionable intelligence without requiring anyone to open a browser. The goal was to make competitive awareness a continuous process, not a quarterly project.


---

## Features

### Product Insights
Scrapes each competitor's changelog, "shipped"/roadmap, newsroom, and blog pages — the richest source of concrete product moves, tracked separately from the marketing pricing/product pages under `page_type = product_updates`. Every detected change is mapped by Claude to the Moneris product area it threatens (Go Terminal/POS, Online/Total Commerce, MCP Server & developer tools, PAYD/Tap to Pay, Data & Insights, Payment Facilitation) or flagged as a product gap (e.g. BNPL, embedded finance, stablecoins) with a threat level and a one-sentence recommended action. Filterable by competitor and Moneris product area, with a dedicated Product Gaps summary.

### Website Changes
Scrapes pricing and product pages for all eight competitors on every scan. Detects content changes via SHA-256 hashing, diffs the old and new versions, and sends the diff to Claude for classification (pricing / feature / policy / UX) and impact scoring (1–10). Only changes scoring 2/10 or above are stored. Near-duplicates within the same day are automatically deduplicated.

### Offers & Promotions
Tracks pricing and promotions pages for offer-worthy changes — free trials, hardware discounts, fee waivers, cashback, bundles, and rate reductions. Every detected change is classified by Claude into offer type, target segment (SMB / LAKA / New merchants / Existing merchants), aggressiveness, duration (limited-time vs. ongoing), and whether Moneris currently matches the offer (Yes / No / Partial). Filterable by competitor, offer type, and segment, with a Moneris Gap Summary highlighting offers Moneris isn't matching.

### Social Channels
Tracks each competitor's LinkedIn and YouTube presence. LinkedIn has no public post feed for unauthenticated requests, so a Google News search scoped to `site:linkedin.com/posts` is used as a proxy signal instead. YouTube channels are resolved from their `@handle` to a canonical `channel_id` and pulled via YouTube's public RSS feed (the legacy `?user=` shortcut is avoided — it can silently match an unrelated old channel with the same name). Claude synthesizes both sources per competitor into: current messaging theme, campaign focus (product launch / merchant acquisition / brand awareness / thought leadership), target Moneris segment signals, tone shift (more aggressive / stable / retreating), and a one-sentence Moneris opportunity — shown as one card per competitor.

### Customer Reviews
Fetches the 20 most recent Google Play Store app reviews per competitor using `google-play-scraper` (no API key, no browser required). Claude analyzes the review set for recurring themes, top complaints, top praise, and a severity score (1–10, where 10 = widespread dissatisfaction = strongest Moneris opportunity). Results are stored per scan for trend tracking.

### Latest News
Queries Google News RSS for each competitor and scores every article for Moneris relevance (1–10) and impact type (pricing change / product launch / policy change / funding / partnership). Articles older than 90 days are filtered out automatically. High-credibility sources (Reuters, Bloomberg, TechCrunch, Globe and Mail, etc.) are flagged for weighting.

### Moneris vs Competitors
After each scan, Claude synthesizes all signals into a cross-competitor comparison card across seven strategic dimensions: Distribution Model, Developer Experience, SMB Onboarding Speed, POS Ecosystem Strength, Ecommerce Strength, Pricing Transparency, and Canadian Market Presence. Each cell is rated green (Moneris advantage) / yellow (comparable) / red (competitor advantage), with a one-sentence reasoning note accessible on hover. The card also surfaces the top three threats and top three Moneris advantages for the week.

### Trends
Tracks threat scores over time per competitor with a fully dark-themed Altair line chart. Each data point includes a Claude-generated one-sentence explanation of why the score moved. Historical seed data from real market events (2022–2025) provides baseline context from day one. The breakdown table shows every score component with the full attribution text.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Dashboard | [Streamlit](https://streamlit.io) — hosted on Streamlit Cloud |
| AI Analysis | [Claude API](https://www.anthropic.com) — `claude-opus-4-8` with adaptive thinking |
| Database | [Supabase](https://supabase.com) (PostgreSQL) — cloud-hosted, persists across deploys |
| Web Scraping | `requests` + `BeautifulSoup4` |
| App Reviews | `google-play-scraper` |
| News | Google News RSS (no API key required) |
| Charts | `altair` |
| Data | `pandas` |

---

## How the Threat Score Works

Each competitor receives a composite threat score on a 1–10 scale, computed as a weighted average of six signals captured on every scan:

```
Threat Score =
    App Review Sentiment  × 0.30
  + News Momentum         × 0.25
  + Feature Velocity      × 0.20
  + SMB Relevance         × 0.25
```

| Component | Weight | What it measures |
|---|---|---|
| **App Review Sentiment** | 20% | Severity of customer dissatisfaction in Google Play reviews (higher = more unhappy customers = more Moneris opportunity) |
| **News Momentum** | 20% | Average Moneris-relevance score across news articles fetched this scan |
| **Feature Velocity** | 15% | Average customer impact score of detected website changes |
| **SMB Relevance** | 20% | Static rating of how directly each competitor targets Moneris's SMB core market |
| **Social Activity** | 15% | Competitor LinkedIn/YouTube activity and tone shift |
| **Offers Aggressiveness** | 10% | Aggressiveness of detected promotions and offers |

Weights live in `THREAT_WEIGHTS` in `config.py` and must sum to 1.0 (enforced by a test).

A score of **7–10** signals a competitor making aggressive moves worth immediate attention. **4–6** is watch-list territory. **1–3** indicates low activity or positive differentiation for Moneris.

---

## Local Development

The live demo at [moneris-competitive-intel.streamlit.app](https://moneris-competitive-intel.streamlit.app) is the easiest way to use this. If you want to run it yourself or extend it, follow these steps.

**Requirements:** Python 3.11+, an [Anthropic API key](https://console.anthropic.com/), a free [Supabase](https://supabase.com) project

```bash
# 1. Clone the repository
git clone https://github.com/AnanyaChenat483/moneris-competitive-intelligence.git
cd moneris-competitive-intelligence

# 2. Create and activate a virtual environment
python -m venv venv
source venv/bin/activate        # macOS / Linux
.\venv\Scripts\activate         # Windows

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create the Supabase tables
#    Go to app.supabase.com > your project > SQL Editor
#    Paste the contents of schema.sql and click Run

# 5. Add your credentials
cp .env.example .env
# Open .env and fill in:
#   ANTHROPIC_API_KEY=sk-ant-...
#   SUPABASE_URL=https://your-project-ref.supabase.co
#   SUPABASE_KEY=your_service_role_key

# 6. Run the dashboard
streamlit run app.py
```

The app seeds historical event data automatically on first run. Click **Run Full Scan** in the sidebar to populate live data.

---

## Scheduled Scans

Competitors are scanned concurrently (`SCAN_MAX_WORKERS` in `scanner.py`, default 4); progress messages are tagged `[Competitor]` and delivered on the calling thread so the Streamlit live log keeps working.

`.github/workflows/weekly-scan.yml` runs `python run_scan_cli.py` every Monday (and on demand via *Run workflow*). Add `ANTHROPIC_API_KEY`, `SUPABASE_URL` and `SUPABASE_KEY` as repository secrets to enable it; the same workflow runs the test suite on every run. The sidebar also has an **Export data (CSV)** panel for website changes, product insights, offers and news.

---

## Tests

```bash
pip install pytest
pytest -q
```

Tests cover pure logic only (news dedup, HTML extraction, retry behaviour, config invariants) and need no API keys or network.

---

## Project Structure

```
moneris-competitive-intelligence/
├── app.py                        # Streamlit dashboard (all eight tabs)
├── scanner.py                    # Scan orchestration — website -> reviews -> news -> scoring
├── analyzer.py                   # Claude API calls — all AI analysis and synthesis
├── database.py                   # Supabase persistence layer
├── scraper.py                    # Website scraper (requests + BeautifulSoup)
├── play_reviews.py               # Google Play Store review fetcher
├── run_scan_cli.py               # Headless scan entry point (cron / CI)
├── export_utils.py               # CSV export helpers
├── http_utils.py                 # GET with retry/backoff
├── news_client.py                # Google News RSS client
├── social_client.py              # LinkedIn (Google News proxy) + YouTube RSS client
├── seed_data.py                  # Historical event and website changes seed data
├── config.py                     # Competitor URLs, app IDs, weights, model config
├── schema.sql                    # Supabase table definitions (run once in SQL Editor)
├── migrate_sqlite_to_supabase.py # One-time migration utility
├── .env.example                  # Credentials template
└── requirements.txt
```

