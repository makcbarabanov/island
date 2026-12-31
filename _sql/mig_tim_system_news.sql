-- START 2027 / Tim advice system news, separate from the ordinary bell notifications.
CREATE TABLE IF NOT EXISTS tim_system_news (
    id BIGSERIAL PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    published_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS tim_system_news_reads (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    news_id BIGINT NOT NULL REFERENCES tim_system_news(id) ON DELETE CASCADE,
    read_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, news_id)
);
