-- Per-game model evaluation capture. Mirrors the SQLite table in
-- tracker/database.py so --cloud runs accumulate the same dataset.
--
-- WHY THIS EXISTS SEPARATELY FROM odds_snapshots: that table records only
-- games that became picks, a sample selected on |p_final - anchor| — the
-- exact quantity BLEND_WEIGHTS controls. Fitting w on it would estimate how
-- much to trust the model using only cases where we already trusted it.
CREATE TABLE IF NOT EXISTS model_evaluations (
    id                 BIGSERIAL PRIMARY KEY,
    sport              TEXT NOT NULL,
    event              TEXT NOT NULL,
    game_date          TEXT NOT NULL,
    home_team          TEXT NOT NULL,
    away_team          TEXT NOT NULL,
    commence_time      TEXT NOT NULL,
    anchor_home        DOUBLE PRECISION NOT NULL,
    alpha_raw_home     DOUBLE PRECISION,
    alpha_cal_home     DOUBLE PRECISION,
    p_final_home       DOUBLE PRECISION NOT NULL,
    blend_weight       DOUBLE PRECISION NOT NULL,
    calibration_method TEXT,
    calibration_a      DOUBLE PRECISION,
    calibration_b      DOUBLE PRECISION,
    became_pick        INTEGER NOT NULL DEFAULT 0,
    home_win           INTEGER,
    graded_at          TEXT,
    captured_at        TEXT NOT NULL,
    -- Market's last price before first pitch; compared against p_final_home.
    closing_anchor_home  DOUBLE PRECISION,
    closing_captured_at  TEXT,
    UNIQUE (event, game_date)
);

CREATE INDEX IF NOT EXISTS idx_model_evaluations_ungraded
    ON model_evaluations (game_date) WHERE home_win IS NULL;
