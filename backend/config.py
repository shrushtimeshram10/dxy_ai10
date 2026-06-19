from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    openai_api_key: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    finnhub_api_key: str = ""
    twelve_data_api_key: str = ""
    alpha_vantage_api_key: str = ""
    database_url: str = "sqlite+aiosqlite:///./dxy_alerts.db"
    alert_score_threshold: int = 75
    price_refresh_seconds: int = 60
    news_refresh_seconds: int = 300
    # AI rate limiting — prevents burning Gemini free-tier quota
    ai_score_on_refresh: bool = False       # False = only rule-based scoring on auto-refresh
    ai_max_scores_per_refresh: int = 3      # max new AI scores per refresh when enabled
    ai_score_cache_ttl_seconds: int = 3600  # cache news scores for 1 hour
    ai_analysis_fresh_ttl_seconds: int = 1800   # 30 min — serve cached analysis, no API call
    ai_analysis_stale_ttl_seconds: int = 3600   # 60 min — serve stale + background revalidate
    ai_quota_cooldown_seconds: int = 900    # pause LLM calls for 15 min after 429
    ai_min_call_interval_seconds: float = 3.0
    ai_max_retries: int = 1
    ai_max_calls_per_hour: int = 15         # hard cap on Gemini calls per hour

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
