-- create_tables.sql
-- Schema for the call center analytics database.
-- Data flow: raw_calls (CSV as-is) → clean_calls (cleaned/typed) → calls/call_quality/call_features (analytics)

-- ── Stage 1: Raw ingestion ────────────────────────────────────────────────────
-- Every column from the CSV stored as text/loose types — no transformations.
CREATE TABLE IF NOT EXISTS raw_calls (
    contact_id                  BIGINT PRIMARY KEY,
    -- conversations (source text only)
    agent_conversation          TEXT,
    customer_conversation       TEXT,
    full_conversation           TEXT,
    -- timing
    contact_start               TEXT,
    date_acw_warehoused         TEXT,
    date_contact_warehoused     TEXT,
    last_update_time            TEXT,
    -- durations (raw strings)
    abandon_seconds             TEXT,
    acw_seconds                 TEXT,
    agent_seconds               TEXT,
    conf_seconds                TEXT,
    hold_seconds                TEXT,
    in_queue_seconds            TEXT,
    post_queue_seconds          TEXT,
    pre_queue_seconds           TEXT,
    release_seconds             TEXT,
    total_duration_seconds      TEXT,
    hold_count                  TEXT,
    routing_time                TEXT,
    -- identifiers
    agent_id                    TEXT,
    business_unit_id            TEXT,
    campaign_id                 TEXT,
    master_contact_id           TEXT,
    point_of_contact_id         TEXT,
    skill_id                    TEXT,
    team_id                     TEXT,
    -- flags
    abandoned                   TEXT,
    is_active                   TEXT,
    is_logged                   TEXT,
    is_outbound                 TEXT,
    is_refused                  TEXT,
    is_short_abandon            TEXT,
    is_takeover                 TEXT,
    is_warehoused               TEXT,
    -- categorical
    campaign_name               TEXT,
    first_name                  TEXT,
    last_name                   TEXT,
    media_type_name             TEXT,
    point_of_contact_name       TEXT,
    skill_name                  TEXT,
    state                       TEXT,
    team_name                   TEXT,
    -- other ids / metadata
    callback_time               TEXT,
    digital_contact_state       TEXT,
    digital_contact_state_id    TEXT,
    disposition_notes           TEXT,
    from_addr                   TEXT,
    media_sub_type_id           TEXT,
    media_sub_type_name         TEXT,
    media_type                  TEXT,
    primary_disposition_id      TEXT,
    refuse_reason               TEXT,
    refuse_time                 TEXT,
    secondary_disposition_id    TEXT,
    service_level_flag          TEXT,
    state_id                    TEXT,
    to_addr                     TEXT,
    transfer_indicator_id       TEXT,
    transfer_indicator_name     TEXT,
    loaded_at                   TIMESTAMPTZ DEFAULT NOW()
);

-- ── Stage 2: Cleaned data ─────────────────────────────────────────────────────
-- Properly typed, deduplicated, nulls handled, text normalised.
-- Also includes all computed/engineered features used by the analytics layer.
CREATE TABLE IF NOT EXISTS clean_calls (
    contact_id                  BIGINT PRIMARY KEY,
    -- conversations
    agent_conversation          TEXT,
    customer_conversation       TEXT,
    full_conversation           TEXT,
    -- timing
    contact_start               TIMESTAMPTZ,
    date_acw_warehoused         TIMESTAMPTZ,
    date_contact_warehoused     TIMESTAMPTZ,
    last_update_time            TIMESTAMPTZ,
    -- durations (typed)
    abandon_seconds             FLOAT,
    acw_seconds                 FLOAT,
    agent_seconds               FLOAT,
    conf_seconds                FLOAT,
    hold_seconds                FLOAT,
    in_queue_seconds            FLOAT,
    post_queue_seconds          FLOAT,
    pre_queue_seconds           FLOAT,
    release_seconds             FLOAT,
    total_duration_seconds      FLOAT,
    hold_count                  INT,
    routing_time                INT,
    -- identifiers (typed)
    agent_id                    BIGINT,
    business_unit_id            BIGINT,
    campaign_id                 BIGINT,
    master_contact_id           BIGINT,
    point_of_contact_id         BIGINT,
    skill_id                    BIGINT,
    team_id                     BIGINT,
    -- boolean flags (typed)
    abandoned                   BOOLEAN,
    is_active                   BOOLEAN,
    is_logged                   BOOLEAN,
    is_outbound                 BOOLEAN,
    is_refused                  BOOLEAN,
    is_short_abandon            BOOLEAN,
    is_takeover                 BOOLEAN,
    is_warehoused               BOOLEAN,
    -- categorical
    campaign_name               VARCHAR(120),
    first_name                  VARCHAR(80),
    last_name                   VARCHAR(80),
    media_type_name             VARCHAR(40),
    point_of_contact_name       VARCHAR(120),
    skill_name                  VARCHAR(120),
    state                       VARCHAR(40),
    team_name                   VARCHAR(80),
    -- other numeric ids
    callback_time               BIGINT,
    digital_contact_state_id    INT,
    from_addr                   BIGINT,
    media_sub_type_id           INT,
    media_type                  INT,
    primary_disposition_id      INT,
    secondary_disposition_id    INT,
    service_level_flag          INT,
    state_id                    INT,
    to_addr                     BIGINT,
    transfer_indicator_id       INT,
    -- ── Computed by cleaning pipeline ────────────────────────────────────────
    -- quality labels (from labelled dataset / ML prediction for live calls)
    quality_label               VARCHAR(10),
    quality_score               FLOAT,
    c1_greeting_pass            BOOLEAN,
    c2_authentication_pass      BOOLEAN,
    c3_offer_assistance_pass    BOOLEAN,
    criteria_pass_rate          FLOAT,
    -- text features
    agent_word_count            INT,
    customer_word_count         INT,
    talk_ratio                  FLOAT,
    has_greeting                SMALLINT,
    has_closing                 SMALLINT,
    has_authentication          SMALLINT,
    silence_count               INT,
    -- duration features
    hold_ratio                  FLOAT,
    acw_ratio                   FLOAT,
    queue_total                 FLOAT,
    -- temporal features
    hour_of_day                 SMALLINT,
    day_of_week                 SMALLINT,
    is_weekend                  SMALLINT,
    -- live call flag
    is_live                     BOOLEAN DEFAULT FALSE,
    cleaned_at                  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_clean_start   ON clean_calls(contact_start);
CREATE INDEX IF NOT EXISTS idx_clean_skill   ON clean_calls(skill_name);
CREATE INDEX IF NOT EXISTS idx_clean_label   ON clean_calls(quality_label);
CREATE INDEX IF NOT EXISTS idx_clean_agent   ON clean_calls(agent_id);

-- ── Stage 3: Analytics tables (sourced from clean_calls) ─────────────────────

CREATE TABLE IF NOT EXISTS calls (
    contact_id            BIGINT PRIMARY KEY,
    contact_start         TIMESTAMPTZ,
    skill_name            VARCHAR(120),
    team_name             VARCHAR(80),
    agent_id              BIGINT,
    total_duration_sec    FLOAT,
    agent_seconds         FLOAT,
    hold_seconds          FLOAT,
    hold_count            INT,
    acw_seconds           FLOAT,
    in_queue_seconds      FLOAT,
    abandoned             BOOLEAN DEFAULT FALSE,
    is_outbound           BOOLEAN DEFAULT FALSE,
    is_live               BOOLEAN DEFAULT FALSE,
    state                 VARCHAR(40),
    created_at            TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS call_quality (
    contact_id              BIGINT PRIMARY KEY REFERENCES calls(contact_id),
    quality_label           VARCHAR(10),
    quality_score           FLOAT,
    c1_greeting_pass        BOOLEAN,
    c2_authentication_pass  BOOLEAN,
    c3_offer_assistance_pass BOOLEAN,
    criteria_pass_rate      FLOAT,
    evaluated_at            TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS call_features (
    contact_id              BIGINT PRIMARY KEY REFERENCES calls(contact_id),
    agent_word_count        INT,
    customer_word_count     INT,
    talk_ratio              FLOAT,
    has_greeting            SMALLINT,
    has_closing             SMALLINT,
    has_authentication      SMALLINT,
    silence_count           INT,
    hold_ratio              FLOAT,
    acw_ratio               FLOAT,
    queue_total             FLOAT,
    hour_of_day             SMALLINT,
    day_of_week             SMALLINT,
    is_weekend              SMALLINT
);

CREATE TABLE IF NOT EXISTS ml_predictions (
    id                  SERIAL PRIMARY KEY,
    contact_id          BIGINT REFERENCES calls(contact_id),
    model_name          VARCHAR(80),
    predicted_label     VARCHAR(10),
    predicted_score     FLOAT,
    confidence          FLOAT,
    predicted_at        TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS customer_insights (
    contact_id              BIGINT PRIMARY KEY REFERENCES calls(contact_id),
    primary_issue           VARCHAR(60),
    sentiment               VARCHAR(10),
    sentiment_score         FLOAT,
    emotion_angry           SMALLINT DEFAULT 0,
    emotion_upset           SMALLINT DEFAULT 0,
    emotion_frustrated      SMALLINT DEFAULT 0,
    emotion_confused        SMALLINT DEFAULT 0,
    emotion_anxious         SMALLINT DEFAULT 0,
    emotion_impatient       SMALLINT DEFAULT 0,
    emotion_satisfied       SMALLINT DEFAULT 0,
    emotion_helpless        SMALLINT DEFAULT 0,
    emotion_resigned        SMALLINT DEFAULT 0,
    emotion_relieved        SMALLINT DEFAULT 0,
    escalation_request      SMALLINT DEFAULT 0,
    repeat_contact          SMALLINT DEFAULT 0,
    resolution_signal       SMALLINT DEFAULT 0,
    urgency_signal          SMALLINT DEFAULT 0,
    cust_word_count         INT,
    cust_question_count     INT,
    cust_talk_ratio         FLOAT,
    cust_interruption       SMALLINT DEFAULT 0,
    cust_profanity          SMALLINT DEFAULT 0,
    ces_proxy               SMALLINT DEFAULT 0,
    enriched_at             TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_insights_issue     ON customer_insights(primary_issue);
CREATE INDEX IF NOT EXISTS idx_insights_sentiment ON customer_insights(sentiment);
CREATE INDEX IF NOT EXISTS idx_calls_contact_start ON calls(contact_start);
CREATE INDEX IF NOT EXISTS idx_calls_skill_name    ON calls(skill_name);
CREATE INDEX IF NOT EXISTS idx_calls_agent_id      ON calls(agent_id);
CREATE INDEX IF NOT EXISTS idx_quality_label       ON call_quality(quality_label);
