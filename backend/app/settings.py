from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Azure AI Foundry
    azure_openai_endpoint: str
    azure_openai_api_key: str
    azure_openai_api_version: str = "2025-02-01-preview"
    azure_deployment_chat: str = "gpt-5-mini"
    azure_deployment_reasoning: str = "gpt-5"
    azure_deployment_audio: str = "gpt-4o-transcribe-diarize"

    # Database
    database_url: str = "postgresql+psycopg2://wiz:wiz@db:5432/wizsearch"

    # Services
    qdrant_url: str = "http://qdrant:6333"
    embedding_url: str = "http://embeddings:8001/embed"

    # Security
    jwt_secret: str = "your-jwt-secret-change-in-production"

    class Config:
        env_file = ".env"
        case_sensitive = False


settings = Settings()
