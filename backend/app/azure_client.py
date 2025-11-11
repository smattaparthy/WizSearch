import httpx
from app.settings import settings


async def azure_chat(
    messages: list,
    *,
    reasoning: bool = False,
    temperature: float = 0.4
) -> str:
    """
    Call Azure OpenAI for chat completion.

    Args:
        messages: List of message dicts with 'role' and 'content'
        reasoning: If True, use the reasoning model (gpt-5)
        temperature: Temperature for the model

    Returns:
        The assistant's response text
    """
    deployment = (
        settings.azure_deployment_reasoning if reasoning
        else settings.azure_deployment_chat
    )

    url = (
        f"{settings.azure_openai_endpoint.rstrip('/')}"
        f"/openai/deployments/{deployment}/chat/completions"
        f"?api-version={settings.azure_openai_api_version}"
    )

    headers = {"api-key": settings.azure_openai_api_key}

    payload = {
        "messages": messages,
        "temperature": temperature,
        "stream": False
    }

    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(url, headers=headers, json=payload)
        r.raise_for_status()
        data = r.json()

    return data["choices"][0]["message"]["content"]


async def azure_transcribe_audio(audio_bytes: bytes, filename: str) -> str:
    """
    Transcribe audio using Azure OpenAI audio deployment.

    Args:
        audio_bytes: The audio file bytes
        filename: Original filename

    Returns:
        Transcribed text
    """
    url = (
        f"{settings.azure_openai_endpoint.rstrip('/')}"
        f"/openai/deployments/{settings.azure_deployment_audio}/audio/transcriptions"
        f"?api-version={settings.azure_openai_api_version}"
    )

    headers = {"api-key": settings.azure_openai_api_key}
    files = {"file": (filename, audio_bytes)}

    async with httpx.AsyncClient(timeout=600) as client:
        r = await client.post(url, headers=headers, files=files)
        r.raise_for_status()
        data = r.json()

    return data.get("text", "")
