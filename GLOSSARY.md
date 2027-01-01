# GLOSSARY.md — DailySummary Domain Glossary

This document defines the core domain concepts, entities, and architectural vocabulary for the `DailySummary` automated briefing system.

## Domain Concepts

### 1. Briefing & Reports
- **Daily Briefing:** The complete morning message sent to the user via Telegram, containing a deterministic sequence of sections (School Menu, Weather & Allergy, News Sections, S&P 500 Deep-Dive).
- **Briefing Table (`default_briefing_table`):** The single ordered declaration of what the briefing contains — one `BriefingEntry` per delivered message, in delivery order. Section titles, benchmark step names and the presence of a section all resolve here; the benchmark's step ordering is derived from it, so a section cannot appear in one and be missing from the other.
- **Briefing Entry (`BriefingEntry`):** One row of the briefing table: a `kind` (`school_menu`, `environmental`, `news`, `market_outlook`) selecting the phase that produces it, a title, an optional telemetry `step_name` (empty for the market outlook, whose duration is counted inside its parent news section), and — for news rows — the `SectionSpec` the row's title and step name are read from.
- **Briefing Composer (`BriefingComposer`):** Deep module turning the table into delivered sections and telemetry. Runs the school-menu, environmental and news phases in that order, applies the sent-URL anti-repetition window, and lays the results out in table order behind `compose(target_date) -> Briefing`.
- **Briefing (`Briefing`):** The composed result: ordered `SectionPayload` items, per-step durations, the derived step ordering, and the total run duration.
- **Section (`NewsSection`):** A single self-contained briefing card with a header title, body content (Telegram HTML format), structured stories, and execution duration.

### 2. Environmental Briefing (Weather & Allergy)
- **Environmental Engine (`EnvironmentalEngine`):** Deep module coordinating concurrent retrieval of meteorological data and allergen telemetry behind a single interface.
- **Forecast Period (`ForecastPeriod`):** Structured metrics for a single weather period (`name`, `short_forecast`, `temperature`, `temperature_unit`, `precipitation_probability`, `wind_direction`, `wind_speed`).
- **Weather Forecast (`WeatherForecast`):** Normalized weather report with location breadcrumbs (`📍 City, State`), ordered forecast periods, and provider source attribution (NWS or `wttr.in` fallback).
- **Pollen Forecast (`PollenForecast`):** Allergy metrics encompassing index value, category label (`Low` to `High`), active species triggers, forward-looking narrative outlook, and staleness detection.
- **Environmental Briefing (`EnvironmentalBriefing`):** Complete domain aggregate combining weather, allergy data, formatted Telegram HTML (`☀️ Weather & Allergy - <zip>`), and duration benchmarks.

### 3. News Ingestion & Synthesis
- **RSS Record (`RSSRecord`):** Raw parsed item from an RSS feed channel, containing `title`, `link`, and `description`.
- **Candidate Pool:** The broader set of pre-filtered and scored records retrieved across a section's feeds before cross-section deduplication and trimming to the story limit.
- **Candidate Scoring (`score_rss_record`):** Heuristic evaluation weighing recency, source index priority, topic keyword impact, soft news penalties, and cross-feed repetition.
- **Section Spec (`SectionSpec`):** Declarative configuration for a news section, defining its title, telemetry step name, RSS feed endpoints, ranking category (`general`, `market`, `sp500`), story limits, and whether specialized market outlook analysis is required.
- **Global Deduplication (`apply_global_section_dedupe`):** Cross-section normalization and similarity matching eliminating duplicate stories (by URL key or high-overlap headline title) across section boundaries. Takes candidate records and returns the survivors — it runs before summarization, so it never sees summaries. Ties go to the higher-priority section (Global → US → Market → others → S&P 500).
- **Story Summary (`StorySummary`):** An individual news story paired with its model-generated 1–2 sentence summary and rendered `<a href="...">` Telegram HTML.
- **Market Outlook (`MarketOutlook`):** A directional macroeconomic equity assessment synthesized by a dedicated LLM pass for the S&P 500 deep-dive section.
- **News Section Engine (`NewsSectionEngine`):** Deep module encapsulating the complete multi-stage news lifecycle: parallel feed ingestion, candidate scoring, global deduplication, parallel LLM summarization, market outlook fallback, Telegram HTML rendering, and step duration telemetry.

### 4. Summarization Subsystem
- **Briefing Summarizer (`BriefingSummarizer`):** Deep typed completion engine presenting high-level domain operations (`summarize_stories`, `assess_market_outlook`, `summarize_test_report`) while concealing prompt templates, reasoning tag removal, and fallback cascades.
- **Summarizer Backend (`SummarizerBackend`):** Low-level adapter seam for text generation backends (Antigravity CLI, Google GenAI SDK, In-Memory test fake).
- **Output Validator (`OutputValidator`):** Contract engine enforcing $N$-in / $N$-out line cardinality, stripping `<thought>` blocks, filtering raw URL dump hallucinations with fallback to descriptions, and performing single-pass HTML sanitization to avoid double-escaping.

### 5. Delivery, Scheduling & Persistence Subsystem
- **Briefing Publisher (`BriefingPublisher`):** Deep delivery coordinator managing schedule holding (`05:45` release gate), channel rate-limiting (2s inter-message pacing), and atomic persistence commits.
- **Briefing Journal (`BriefingJournal`):** Crash-resilient file-backed persistence engine executing atomic single-pass read-modify-writes (`NamedTemporaryFile` + `replace()`) for dispatches, benchmarks, and 30-day retention cleanup.
- **Sent URL Store (`SentUrlStore`):** Query port providing fast lookup of dispatched story URLs over the 14-day anti-repetition window directly from structured `source_urls` JSON fields (with legacy regex fallback).
- **Delivery Result (`DeliveryResult`):** Outcome summary reporting delivered sections, dry-run state, persistence acknowledgement, and schedule wait metrics.
