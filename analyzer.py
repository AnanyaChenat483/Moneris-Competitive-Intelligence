"""Claude-powered analysis for all three data layers plus synthesis features."""

import json
import os
import re

import anthropic
from dotenv import load_dotenv

from config import (
    CLAUDE_MODEL,
    COMPARISON_DIMENSIONS,
    MONERIS_GAP_LABEL,
    MONERIS_PRODUCT_AREAS,
    OFFER_AGGRESSIVENESS_LEVELS,
    OFFER_DURATIONS,
    OFFER_MONERIS_GAP_VALUES,
    OFFER_TARGET_SEGMENTS,
    OFFER_TYPES,
    SEGMENTS_AFFECTED,
    SOCIAL_CAMPAIGN_FOCUS_OPTIONS,
    SOCIAL_TONE_SHIFT_OPTIONS,
    TARGET_COMPANY,
    TARGET_COMPANY_CONTEXT,
)

load_dotenv()


_CLIENT_TIMEOUT_SECONDS = 120
_CLIENT_MAX_RETRIES = 4  # SDK retries 429/5xx/connection errors with backoff
_client_cache: dict[str, anthropic.Anthropic] = {}


def get_client() -> anthropic.Anthropic:
    """Return a shared Anthropic client configured from the ANTHROPIC_API_KEY env var.

    The client is reused across calls (one scan makes dozens) and keyed by API
    key so changing the key at runtime still takes effect.
    """
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY not set. Copy .env.example to .env and add your key."
        )
    if api_key not in _client_cache:
        _client_cache.clear()
        _client_cache[api_key] = anthropic.Anthropic(
            api_key=api_key,
            timeout=_CLIENT_TIMEOUT_SECONDS,
            max_retries=_CLIENT_MAX_RETRIES,
        )
    return _client_cache[api_key]


def _create(schema: dict, prompt: str, max_tokens: int = 1500) -> dict:
    """Call Claude with a JSON-schema-constrained response and return parsed JSON."""
    client = get_client()
    response = client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=max_tokens,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": prompt}],
        output_config={
            "format": {
                "type": "json_schema",
                "schema": schema,
            }
        },
    )
    for block in response.content:
        if block.type == "text":
            return json.loads(block.text)
    raise RuntimeError("Claude response did not contain a text block.")


def _clamp(value, lo, hi):
    return max(lo, min(hi, value))


# ---------------------------------------------------------------------------
# Layer 1: Website change analysis
# ---------------------------------------------------------------------------

_WEBSITE_CHANGE_SCHEMA = {
    "type": "object",
    "properties": {
        "change_type": {
            "type": "string",
            "enum": ["pricing", "feature", "policy", "UX"],
            "description": "The category that best describes this change.",
        },
        "description": {
            "type": "string",
            "description": "A concise, plain-English summary (1-3 sentences) of what changed on the page.",
        },
        "customer_impact_score": {
            "type": "integer",
            "description": (
                "How much this change matters to customers evaluating payment "
                "providers, on a scale of 1 (negligible) to 10 (major). Must be "
                "an integer between 1 and 10 inclusive."
            ),
        },
        "revenue_sensitivity": {
            "type": "string",
            "enum": ["high", "medium", "low"],
            "description": "How directly this change could affect Moneris's revenue if merchants react to it.",
        },
        "segment_affected": {
            "type": "string",
            "enum": SEGMENTS_AFFECTED,
            "description": (
                "The Moneris customer segment most affected by this change. Choose exactly "
                "one of: SMB (small and medium businesses), LAKA (Large and Key Accounts — "
                "enterprise/high volume merchants), Partners (third parties who resell, embed, "
                "or distribute the competitor's payments product to their own customers — "
                "channel/reseller programs, ISV integrations, white-label arrangements, "
                "distribution partnerships, or API partner programs), or Developers (the "
                "competitor's own direct-merchant API/SDK for merchants integrating payments "
                "into their own app or site)."
            ),
        },
    },
    "required": ["change_type", "description", "customer_impact_score", "revenue_sensitivity", "segment_affected"],
    "additionalProperties": False,
}


def analyze_website_change(competitor: str, page_type: str, url: str, old_text: str,
                             new_text: str, diff_text: str) -> dict:
    """Classify a detected website change and score its customer impact."""
    prompt = f"""You are a competitive intelligence analyst for {TARGET_COMPANY}.

About {TARGET_COMPANY}:
{TARGET_COMPANY_CONTEXT}

A competitor's webpage has changed.

Competitor: {competitor}
Page type: {page_type}
URL: {url}

PREVIOUS CONTENT:
---
{old_text}
---

NEW CONTENT:
---
{new_text}
---

DIFF (lines starting with "-" were removed, lines starting with "+" were added):
---
{diff_text}
---

Classify this change and assess its significance for {TARGET_COMPANY}.

For segment_affected, choose exactly one of {TARGET_COMPANY}'s four internal customer segments:
- SMB: small and medium businesses
- LAKA: Large and Key Accounts — enterprise/high volume merchants
- Partners: third parties who resell, embed, or distribute the competitor's payments
  product to their own customers, rather than using it directly as a merchant. Use
  Partners when the change involves any of: channel partner or reseller programs,
  ISV (independent software vendor) integrations, white-label arrangements, distribution
  partnerships, or API partner programs aimed at other businesses building on top of
  the platform to serve their own end customers.
- Developers: the competitor's direct-merchant API/SDK/documentation — i.e. a merchant
  integrating payments into its own app or site, not a third party building a product
  to resell. If the change is about enabling *other companies* to embed or resell the
  platform, classify it as Partners even if it's phrased as an "API" or "integration"
  offering."""

    result = _create(_WEBSITE_CHANGE_SCHEMA, prompt)
    result["customer_impact_score"] = int(_clamp(result["customer_impact_score"], 1, 10))
    return result


# ---------------------------------------------------------------------------
# Feature 5: Product Intelligence — map a product_updates change to the
# Moneris product area it threatens, or the gap it reveals.
# ---------------------------------------------------------------------------

_PRODUCT_INTELLIGENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "competitor_move": {
            "type": "string",
            "description": "One concise sentence describing what the competitor launched or changed.",
        },
        "moneris_product": {
            "type": "string",
            "enum": MONERIS_PRODUCT_AREAS,
            "description": (
                f"The single Moneris product area most at risk from this change, or "
                f"'{MONERIS_GAP_LABEL}' if Moneris has no comparable offering at all — "
                f"this is the only signal for whether the change is a product gap, so use "
                f"it whenever Moneris has no roughly comparable capability."
            ),
        },
        "threat_level": {
            "type": "string",
            "enum": ["High", "Medium", "Low"],
            "description": "How much competitive pressure this specific change puts on Moneris.",
        },
        "recommended_action": {
            "type": "string",
            "description": (
                "One full sentence of concrete, actionable guidance for the relevant Moneris "
                "product team. Must never be empty, whitespace, or punctuation-only — always "
                "write a real recommendation, even for a Low-threat or routine change (e.g. "
                "'Monitor for further updates' is acceptable, an empty string is not)."
            ),
        },
    },
    "required": ["competitor_move", "moneris_product", "threat_level", "recommended_action"],
    "additionalProperties": False,
}


def analyze_product_intelligence(competitor: str, page_label: str, url: str,
                                   change_type: str, description: str) -> dict:
    """Map a detected product-update change to the Moneris product area it threatens or a gap it reveals."""
    prompt = f"""You are a product strategy analyst for {TARGET_COMPANY}.

About {TARGET_COMPANY}:
{TARGET_COMPANY_CONTEXT}

{TARGET_COMPANY}'s relevant product lines:
- Moneris Go Terminal / Go Retail POS / Go Restaurant POS — in-person point-of-sale hardware and software
- Moneris Online / Total Commerce — online/ecommerce payment acceptance
- Moneris MCP Server / Developer tools — API and developer integration tooling, including agentic/AI commerce
- PAYD / Tap to Pay — mobile and tap-to-pay payment acceptance
- Moneris Data & Insights — merchant analytics and reporting
- Moneris Payment Facilitation — embedded payments / ISV and platform payment facilitation
- {TARGET_COMPANY} currently has no buy-now-pay-later (BNPL), embedded finance, or
  stablecoin/crypto settlement product.

A competitor product update was detected:

Competitor: {competitor}
Source: {page_label} ({url})
Change type: {change_type}
What changed: {description}

Map this change to the single most relevant {TARGET_COMPANY} product area using this mapping:
- POS/terminal changes -> Moneris Go Terminal / Go Retail POS / Go Restaurant POS
- Online/ecommerce changes -> Moneris Online / Total Commerce
- Developer/API changes -> Moneris MCP Server / Developer tools
- BNPL/financing changes -> {TARGET_COMPANY} has no BNPL -> flag as a gap
- Mobile payments -> PAYD / Tap to Pay
- Analytics/reporting changes -> Moneris Data & Insights
- Embedded payments/ISV -> Moneris Payment Facilitation
- Agentic commerce/AI -> Moneris MCP Server
- Anything else with no {TARGET_COMPANY} equivalent (e.g. stablecoins, crypto settlement,
  embedded finance) -> flag as a gap

Assess the competitive threat this poses to {TARGET_COMPANY} and recommend one concrete,
complete-sentence action for the relevant Moneris product team. recommended_action must
never be blank or punctuation-only — if the change is minor, say so and recommend
monitoring it, rather than leaving the field empty."""

    result = _create(_PRODUCT_INTELLIGENCE_SCHEMA, prompt)
    if _is_blank(result.get("recommended_action")):
        result["recommended_action"] = _fallback_recommended_action(
            result["moneris_product"], result["threat_level"]
        )
    return result


def _is_blank(text: str) -> bool:
    """True if text has no actual letters/digits — catches the '' / ':' empty-response failure mode."""
    return not re.search(r"[A-Za-z0-9]", text or "")


def _fallback_recommended_action(moneris_product: str, threat_level: str) -> str:
    """Deterministic recommendation used when Claude returns a blank recommended_action."""
    level = (threat_level or "Medium").lower()
    if moneris_product == MONERIS_GAP_LABEL:
        return (
            f"Evaluate whether Moneris should build or partner to close this gap, given "
            f"the {level} threat level."
        )
    return (
        f"Have the {moneris_product} team review this change and assess a response, "
        f"given the {level} threat level."
    )


# ---------------------------------------------------------------------------
# Feature 6: Social Channels — synthesize LinkedIn + YouTube signal per competitor
# ---------------------------------------------------------------------------

_SOCIAL_INTELLIGENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "messaging_theme": {
            "type": "string",
            "description": "One or two sentences on what the competitor is talking about right now across their social presence.",
        },
        "campaign_focus": {
            "type": "string",
            "enum": SOCIAL_CAMPAIGN_FOCUS_OPTIONS,
            "description": "The single dominant focus of their current social activity.",
        },
        "target_segment_signals": {
            "type": "array",
            "items": {"type": "string", "enum": SEGMENTS_AFFECTED},
            "description": "Which of Moneris's four segments (SMB, LAKA, Partners, Developers) this social activity appears aimed at. Can include more than one.",
            "minItems": 1,
        },
        "tone_shift": {
            "type": "string",
            "enum": SOCIAL_TONE_SHIFT_OPTIONS,
            "description": "Whether their tone/posture reads as more aggressive, stable, or retreating versus a typical baseline.",
        },
        "moneris_opportunity": {
            "type": "string",
            "description": "One sentence on the narrative gap Moneris can own given what this competitor is (and isn't) saying.",
        },
    },
    "required": ["messaging_theme", "campaign_focus", "target_segment_signals", "tone_shift", "moneris_opportunity"],
    "additionalProperties": False,
}


def analyze_social_intelligence(competitor: str, linkedin_items: list[dict], youtube_items: list[dict]) -> dict:
    """Synthesize raw LinkedIn (Google News proxy) and YouTube signal into the 5 Social Channels fields."""
    linkedin_lines = "\n".join(f"- {i['headline']}" for i in linkedin_items) or "(no results)"
    youtube_lines = "\n".join(f"- {i['title']}" for i in youtube_items) or "(no results)"

    prompt = f"""You are a competitive intelligence analyst for {TARGET_COMPANY}.

About {TARGET_COMPANY}:
{TARGET_COMPANY_CONTEXT}

You are analyzing {competitor}'s recent social media presence to infer their current
market posture. Two raw signal sources were collected:

LINKEDIN (via a Google News search scoped to site:linkedin.com/posts mentioning
{competitor} — this is a noisy proxy, NOT a direct feed of {competitor}'s own posts.
It mixes official company content with unrelated personal posts by employees or third
parties who merely mention {competitor}. Filter for content that plausibly reflects
{competitor}'s own messaging, campaigns, or product narrative; ignore personal chatter,
job postings, and unrelated mentions):
{linkedin_lines}

YOUTUBE (real recent uploads from {competitor}'s official YouTube channel):
{youtube_lines}

Based on this signal, describe {competitor}'s current messaging theme, the dominant
focus of their activity, which Moneris customer segment(s) it targets, whether their
tone reads as more aggressive/stable/retreating, and one sentence on the narrative gap
{TARGET_COMPANY} can own. If the signal is too thin or too noisy to support a confident
read, say so plainly in messaging_theme rather than inventing specifics."""

    return _create(_SOCIAL_INTELLIGENCE_SCHEMA, prompt)


# ---------------------------------------------------------------------------
# Feature 7: Offers & Promotions classification
# ---------------------------------------------------------------------------

_OFFER_SCHEMA = {
    "type": "object",
    "properties": {
        "offer_type": {
            "type": "string",
            "enum": OFFER_TYPES,
            "description": "The single category that best describes this offer or promotion.",
        },
        "target_segment": {
            "type": "string",
            "enum": OFFER_TARGET_SEGMENTS,
            "description": "Who this offer is aimed at.",
        },
        "aggressiveness": {
            "type": "string",
            "enum": OFFER_AGGRESSIVENESS_LEVELS,
            "description": "How aggressive/competitive this offer is (e.g. a large discount or long free period is High).",
        },
        "duration": {
            "type": "string",
            "enum": OFFER_DURATIONS,
            "description": "Whether the offer is explicitly time-limited or appears to be a standing/ongoing offer.",
        },
        "moneris_gap": {
            "type": "string",
            "enum": OFFER_MONERIS_GAP_VALUES,
            "description": (
                f"Whether {TARGET_COMPANY} currently matches this offer: 'Yes' if {TARGET_COMPANY} "
                f"has an equivalent, 'No' if it has nothing comparable, 'Partial' if it has something "
                f"similar but weaker/narrower."
            ),
        },
        "description": {
            "type": "string",
            "description": "One concise sentence describing the offer or promotion itself.",
        },
    },
    "required": ["offer_type", "target_segment", "aggressiveness", "duration", "moneris_gap", "description"],
    "additionalProperties": False,
}


def analyze_offer_change(competitor: str, page_label: str, url: str, diff_text: str) -> dict:
    """Classify a detected change on a competitor's pricing/promo page as an offer or promotion."""
    prompt = f"""You are a pricing and promotions analyst for {TARGET_COMPANY}.

About {TARGET_COMPANY}:
{TARGET_COMPANY_CONTEXT}

{TARGET_COMPANY} currently has no buy-now-pay-later (BNPL) product, no free hardware
giveaway program, and no cashback program; it does offer interchange-plus and blended
pricing, terminal lease/bundle options, and standard SMB onboarding support.

A change was detected on {competitor}'s pricing/promotions page.

Source: {page_label} ({url})
DIFF (lines starting with "-" were removed, lines starting with "+" were added):
---
{diff_text}
---

Classify the offer or promotion this change represents. If the diff doesn't describe an
actual promotional offer (e.g. it's just wording or layout changes with no discount,
trial, waiver, or incentive), still fill in every field as best you can based on
whatever pricing/promotional content is present — pick the closest offer_type and note
in description that no new incentive was found."""

    return _create(_OFFER_SCHEMA, prompt)


# ---------------------------------------------------------------------------
# Layer 2: Customer review sentiment analysis (Google Play Store)
# ---------------------------------------------------------------------------

_REVIEW_SENTIMENT_SCHEMA = {
    "type": "object",
    "properties": {
        "sentiment": {
            "type": "string",
            "enum": ["negative", "neutral", "positive"],
            "description": "Overall sentiment of the app reviews toward this competitor.",
        },
        "themes": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Short recurring themes, e.g. 'slow payouts', 'poor support', 'app crashes'.",
        },
        "severity_score": {
            "type": "number",
            "description": (
                "Competitive threat score from 1 to 10: 1 = competitor has very happy "
                "customers (strong threat to Moneris), 10 = widespread complaints "
                "(clear opening for Moneris to win those customers)."
            ),
        },
        "top_complaints": {
            "type": "array",
            "items": {"type": "string"},
            "description": "The most significant recurring complaints, as short phrases.",
        },
        "top_praise": {
            "type": "array",
            "items": {"type": "string"},
            "description": "The most significant positive recurring comments, as short phrases.",
        },
        "moneris_opportunity": {
            "type": "string",
            "description": f"One sentence on what this review sentiment means as a specific opportunity for {TARGET_COMPANY}.",
        },
    },
    "required": ["sentiment", "themes", "severity_score", "top_complaints", "top_praise", "moneris_opportunity"],
    "additionalProperties": False,
}


def analyze_review_sentiment(competitor: str, reviews: list[dict]) -> dict:
    """Analyze Google Play Store reviews for a competitor and surface Moneris opportunities."""
    if not reviews:
        return {
            "sentiment": "neutral",
            "themes": [],
            "severity_score": 5.0,
            "top_complaints": [],
            "top_praise": [],
            "moneris_opportunity": "No app reviews were found for this competitor in this scan.",
        }

    reviews_text = "\n---\n".join(
        f"[{r['rating']}/5 stars | {r['date']}]\n{r['body']}"
        for r in reviews
        if r.get("body")
    )

    prompt = f"""You are a competitive intelligence analyst for {TARGET_COMPANY}.

About {TARGET_COMPANY}:
{TARGET_COMPANY_CONTEXT}

Below are real Google Play Store app reviews of {competitor}'s payment app, showing
star rating (out of 5), date, and review text.

REVIEWS:
---
{reviews_text}
---

Analyze the overall sentiment toward {competitor} expressed in these reviews, identify
recurring themes (both positive and negative), extract the most important complaints
and praise, and assess what this means as a competitive opportunity for {TARGET_COMPANY}.

severity_score scale: 1 = {competitor} has very happy customers (strong competitive threat),
10 = customers are very unhappy (clear opening for {TARGET_COMPANY} to win them)."""

    result = _create(_REVIEW_SENTIMENT_SCHEMA, prompt)
    result["severity_score"] = round(float(_clamp(result["severity_score"], 1, 10)), 1)
    return result


# ---------------------------------------------------------------------------
# Layer 3: News article classification
# ---------------------------------------------------------------------------

_NEWS_BATCH_SCHEMA = {
    "type": "object",
    "properties": {
        "articles": {
            "type": "array",
            "description": "One classification per input article, in the same order as given.",
            "items": {
                "type": "object",
                "properties": {
                    "impact_type": {
                        "type": "string",
                        "enum": ["pricing_change", "product_launch", "policy_change", "funding", "partnership", "other"],
                    },
                    "relevance_to_moneris": {
                        "type": "integer",
                        "description": (
                            "How relevant this article is to Moneris's competitive position, "
                            "on a scale of 1 (irrelevant) to 10 (highly relevant). Must be an "
                            "integer between 1 and 10 inclusive."
                        ),
                    },
                    "market_impact": {
                        "type": "string",
                        "enum": ["high", "medium", "low"],
                    },
                    "summary": {
                        "type": "string",
                        "description": "A one-line summary of the article.",
                    },
                },
                "required": ["impact_type", "relevance_to_moneris", "market_impact", "summary"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["articles"],
    "additionalProperties": False,
}


def analyze_news_batch(competitor: str, articles: list[dict]) -> list[dict]:
    """Classify a batch of news headlines about a competitor in a single call."""
    if not articles:
        return []

    articles_text = "\n".join(
        f"{i + 1}. \"{a['headline']}\" - source: {a['source']} ({a['source_weight']}-credibility), published: {a['published_at']}"
        for i, a in enumerate(articles)
    )

    prompt = f"""You are a competitive intelligence analyst for {TARGET_COMPANY}.

About {TARGET_COMPANY}:
{TARGET_COMPANY_CONTEXT}

Below are {len(articles)} recent news headlines about {competitor}, a payments
competitor. Classify EACH article. Return exactly {len(articles)} classifications,
in the same order as listed.

ARTICLES:
{articles_text}"""

    result = _create(_NEWS_BATCH_SCHEMA, prompt, max_tokens=2000)
    classifications = result.get("articles", [])

    # Defensive: pad/truncate to match input length so callers can zip safely.
    while len(classifications) < len(articles):
        classifications.append({
            "impact_type": "other",
            "relevance_to_moneris": 1,
            "market_impact": "low",
            "summary": "",
        })
    classifications = classifications[:len(articles)]

    for c in classifications:
        c["relevance_to_moneris"] = int(_clamp(c["relevance_to_moneris"], 1, 10))

    return classifications


# ---------------------------------------------------------------------------
# Feature 1: Moneris comparison card
# ---------------------------------------------------------------------------

_COMPARISON_SCHEMA = {
    "type": "object",
    "properties": {
        "competitor_comparisons": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "competitor": {"type": "string"},
                    "dimensions": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "dimension": {"type": "string"},
                                "rating": {
                                    "type": "string",
                                    "enum": ["green", "yellow", "red"],
                                    "description": (
                                        f"green = {TARGET_COMPANY} has a clear advantage, "
                                        f"yellow = roughly comparable, "
                                        f"red = the competitor has the advantage."
                                    ),
                                },
                                "note": {"type": "string", "description": "One short sentence justifying the rating."},
                            },
                            "required": ["dimension", "rating", "note"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["competitor", "dimensions"],
                "additionalProperties": False,
            },
        },
        "top_threats": {
            "type": "array",
            "items": {"type": "string"},
            "description": f"The top 3 threats to {TARGET_COMPANY} this week, as short sentences.",
        },
        "top_advantages": {
            "type": "array",
            "items": {"type": "string"},
            "description": f"The top 3 {TARGET_COMPANY} advantages to leverage this week, as short sentences.",
        },
    },
    "required": ["competitor_comparisons", "top_threats", "top_advantages"],
    "additionalProperties": False,
}


def generate_comparison_card(competitors: list[str], context_summary: str) -> dict:
    """Generate a Moneris-vs-competitors comparison across COMPARISON_DIMENSIONS.

    Returns a dict with keys: comparison (nested dict competitor -> dimension -> {rating, note}),
    top_threats (list[str]), top_advantages (list[str]).
    """
    dimensions_list = "\n".join(f"- {d}" for d in COMPARISON_DIMENSIONS)
    competitors_list = ", ".join(competitors)

    prompt = f"""You are a competitive intelligence analyst for {TARGET_COMPANY}.

About {TARGET_COMPANY}:
{TARGET_COMPANY_CONTEXT}

Competitors to compare against {TARGET_COMPANY}: {competitors_list}

Dimensions to rate {TARGET_COMPANY} against each competitor on:
{dimensions_list}

For each competitor, rate {TARGET_COMPANY} on each dimension as:
- "green" if {TARGET_COMPANY} has a clear advantage
- "yellow" if roughly comparable
- "red" if the competitor has the advantage

Recent intelligence gathered this week (website changes, app review sentiment, and news):
---
{context_summary}
---

Provide a rating and one-sentence note for every (competitor, dimension) pair, then
summarize the top 3 threats to {TARGET_COMPANY} this week and the top 3 {TARGET_COMPANY}
advantages to leverage this week."""

    result = _create(_COMPARISON_SCHEMA, prompt, max_tokens=4000)

    comparison = {}
    for entry in result.get("competitor_comparisons", []):
        comp_name = entry.get("competitor")
        comparison[comp_name] = {
            dim["dimension"]: {"rating": dim["rating"], "note": dim["note"]}
            for dim in entry.get("dimensions", [])
        }

    return {
        "comparison": comparison,
        "top_threats": result.get("top_threats", []),
        "top_advantages": result.get("top_advantages", []),
    }


# ---------------------------------------------------------------------------
# Feature 2/3: Threat score attribution
# ---------------------------------------------------------------------------

_THREAT_REASON_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {
            "type": "string",
            "description": (
                "One short sentence explaining why this competitor's threat score "
                "changed (or stayed stable) this scan, referencing the most "
                "significant new signal."
            ),
        },
    },
    "required": ["reason"],
    "additionalProperties": False,
}


def explain_threat_score_change(competitor: str, prior_score, new_score: float,
                                  signals_summary: str) -> str:
    """Ask Claude for a one-sentence attribution of why a threat score changed."""
    if prior_score is None:
        delta_text = f"This is the first recorded threat score for {competitor}: {new_score:.1f}/10."
    else:
        delta = new_score - prior_score
        delta_text = (
            f"{competitor}'s threat score moved from {prior_score:.1f} to {new_score:.1f} "
            f"({'+' if delta >= 0 else ''}{delta:.1f})."
        )

    prompt = f"""You are a competitive intelligence analyst for {TARGET_COMPANY}.

{delta_text}

New signals gathered this scan for {competitor}:
---
{signals_summary}
---

In one short sentence, explain why the threat score changed (or stayed about the
same), referencing the most significant new signal. Example style: "Stripe +1.2
this week due to new customer review complaints about fee increases." """

    result = _create(_THREAT_REASON_SCHEMA, prompt, max_tokens=300)
    return result["reason"]
