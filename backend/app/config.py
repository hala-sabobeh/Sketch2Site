from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent

MODELS: dict[str, list[str]] = {
    "vision": ["nvidia/nemotron-3.5-super-vl:free", "openrouter/free", "qwen/qwen3.7-flash"],
    "chat": ["nvidia/nemotron-3.5-super-vl:free", "nvidia/nemotron-3-ultra-550b-a55b:free", "deepseek/deepseek-v4-flash"],
}

OLLAMA_MODELS: dict[str, list[str]] = {
    "vision": ["qwen2.5vl:3b"],
    "chat": ["qwen2.5:7b"],
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    provider: str = "openrouter"
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    ollama_base_url: str = "http://localhost:11434/v1"

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'sketch2site.db').as_posix()}"
    sites_dir: Path = BACKEND_DIR / "data" / "sites"

    public_host: str = "localhost"
    public_port: int = 8000

    llm_timeout_s: float = 60.0
    llm_max_retries: int = 3
    chat_timeout_s: float = 240.0
    ai_enabled: bool = True
    edit_pace_s: float = 0.35
    disable_reasoning: bool = True
    debug_endpoints: bool = False

    frontend_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def ai_available(self) -> bool:
        if not self.ai_enabled:
            return False
        if self.provider == "openrouter":
            return bool(self.openrouter_api_key)
        return True

    def models_for(self, task: str) -> list[str]:
        table = OLLAMA_MODELS if self.provider == "ollama" else MODELS
        return table[task]


settings = Settings()
