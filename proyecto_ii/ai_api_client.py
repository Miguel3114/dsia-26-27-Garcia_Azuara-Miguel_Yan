import logging
import os
import time
from dataclasses import dataclass
from typing import Callable, Protocol

from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger("ai_api_client")

DEFAULT_HF_MODEL = "openai/gpt-oss-20b"
DEFAULT_NVIDIA_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"


@dataclass
class AIResponse:
    provider: str
    text: str


class AIClientError(RuntimeError):
    """Error controlado del borde de IA."""


class AIClient(Protocol):
    """Contrato común: cambiar de proveedor no toca la API ni el pipeline."""
    name: str
    model: str | None

    def complete(self, prompt: str) -> AIResponse: ...


class MockClient:
    """Respuesta fija, sin red ni clave: tests, CI y valor por defecto."""
    name = "mock"

    def __init__(self, model: str | None = None):
        self.model = None

    def complete(self, prompt: str) -> AIResponse:
        return AIResponse(provider=self.name, text="[mock] Resumen generado sin IA externa")


class HFClient:
    """chat_completion de Hugging Face Inference Providers."""
    name = "hf"

    def __init__(self, model: str | None = None):
        token = os.getenv("HF_TOKEN")
        if not token:
            raise AIClientError("Falta HF_TOKEN en el entorno")
        from huggingface_hub import InferenceClient
        self.client = InferenceClient(api_key=token, provider="auto", timeout=15)
        self.model = model or os.getenv("HF_MODEL", DEFAULT_HF_MODEL)

    def complete(self, prompt: str) -> AIResponse:
        return _call_with_retry(self.name, lambda: self.client.chat_completion(
            messages=[{"role": "user", "content": prompt}], model=self.model, max_tokens=200))


class NvidiaClient:
    """Nemotron de NVIDIA (build.nvidia.com), API compatible con OpenAI."""
    name = "nvidia"

    def __init__(self, model: str | None = None):
        api_key = os.getenv("NVIDIA_API_KEY")
        if not api_key:
            raise AIClientError("Falta NVIDIA_API_KEY en el entorno")
        from openai import OpenAI
        # max_retries=0: el reintento es el de _call_with_retry.
        self.client = OpenAI(base_url="https://integrate.api.nvidia.com/v1", api_key=api_key, timeout=60, max_retries=0)
        self.model = model or os.getenv("NVIDIA_MODEL", DEFAULT_NVIDIA_MODEL)

    def complete(self, prompt: str) -> AIResponse:
        return _call_with_retry(self.name, lambda: self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=512,
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},  # sin razonamiento
        ))


CLIENTS: dict[str, type] = {"mock": MockClient, "hf": HFClient, "nvidia": NvidiaClient}


def get_client(provider: str, model: str | None = None) -> AIClient:
    """Crea el cliente del proveedor indicado (mock | hf | nvidia)."""
    try:
        client_class = CLIENTS[provider.lower().strip()]
    except KeyError:
        raise AIClientError(f"Proveedor no soportado: {provider}") from None
    return client_class(model)


def complete(provider: str, prompt: str, model: str | None = None) -> AIResponse:
    """Atajo para la CLI del Proyecto II: crea el cliente y completa el prompt."""
    return get_client(provider, model).complete(prompt)


def _call_with_retry(name: str, call: Callable) -> AIResponse:
    """Un único reintento ante 429, 502-504 o timeout; el resto se convierte en AIClientError."""
    for attempt in range(2):
        try:
            result = call()
            return AIResponse(provider=name, text=result.choices[0].message.content or "")
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            # "Timeout" en el nombre cubre openai.APITimeoutError, que no hereda de TimeoutError.
            transient = isinstance(exc, TimeoutError) or "Timeout" in type(exc).__name__ or status in (429, 502, 503, 504)
            if transient and attempt == 0:
                logger.warning("%s_retry attempt=1 status=%s", name, status)
                time.sleep(0.2)
                continue
            if status == 402:
                raise AIClientError(f"{name.upper()} 402: no hay créditos disponibles") from exc
            raise AIClientError(f"Error en {name} ({status or type(exc).__name__})") from exc
    raise AIClientError(f"Error en {name}")
