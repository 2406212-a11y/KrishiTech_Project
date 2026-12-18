"""Provider adapter framework (ARCHITECTURE.md §2, INTEGRATIONS.md).

Every external service sits behind a small interface with a *mock* implementation that is clearly
labelled `is_simulated=True`. Real implementations are added in the phase that builds each feature;
until then selecting a real mode fails loudly with ProviderNotConfigured instead of pretending.
"""

from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import boto3
import httpx
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import Settings, get_settings


class ProviderNotConfigured(RuntimeError):
    def __init__(self, provider: str, mode: str, phase: str) -> None:
        super().__init__(f"{provider} mode '{mode}' is not implemented yet (planned for {phase}).")
        self.provider, self.mode, self.phase = provider, mode, phase


class ProviderRequestError(RuntimeError):
    def __init__(self, provider: str, message: str, *, status_code: int | None = None) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider, self.status_code = provider, status_code


def _request_with_retry(
    provider: str,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 12.0,
    max_retries: int = 2,
) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.request(method, url, headers=headers, params=params, json=json_body)
            if resp.status_code in (401, 403):
                raise ProviderRequestError(
                    provider, f"Invalid or unauthorized {provider} credentials.", status_code=resp.status_code
                )
            if resp.status_code == 429 or resp.status_code >= 500:
                last_exc = ProviderRequestError(
                    provider, f"HTTP {resp.status_code} from {provider}.", status_code=resp.status_code
                )
            elif resp.status_code >= 400:
                raise ProviderRequestError(
                    provider,
                    f"Unexpected HTTP {resp.status_code} from {provider}.",
                    status_code=resp.status_code,
                )
            else:
                return resp
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = ProviderRequestError(provider, f"Request failed: {type(exc).__name__}")
        if attempt < max_retries:
            time.sleep(0.5 * (2**attempt))
    assert last_exc is not None
    raise last_exc


@dataclass(frozen=True)
class Simulated:
    """Base for results: every value says whether it is simulated and where it came from."""

    is_simulated: bool
    source: str
    retrieved_at: datetime = field(default_factory=lambda: datetime.now(UTC))


# ---------------------------------------------------------------- WhatsApp (Phase 8 for cloud)
@dataclass(frozen=True)
class SentMessage(Simulated):
    to: str = ""
    provider_message_id: str = ""


class WhatsAppSender(Protocol):
    def send_text(self, to_e164: str, body: str) -> SentMessage: ...


class MockWhatsApp:
    sent: list[tuple[str, str]] = []

    def send_text(self, to_e164: str, body: str) -> SentMessage:
        MockWhatsApp.sent.append((to_e164, body))
        mid = "sim-" + hashlib.sha256(f"{to_e164}{body}{len(MockWhatsApp.sent)}".encode()).hexdigest()[:16]
        return SentMessage(is_simulated=True, source="whatsapp-mock", to=to_e164, provider_message_id=mid)


class CloudWhatsApp:
    def __init__(
        self,
        *,
        api_version: str,
        access_token: str,
        phone_number_id: str,
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
    ) -> None:
        self.api_version = api_version
        self.access_token = access_token
        self.phone_number_id = phone_number_id
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def send_text(self, to_e164: str, body: str) -> SentMessage:
        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        headers = {"Authorization": f"Bearer {self.access_token}", "Content-Type": "application/json"}
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": to_e164.lstrip("+"),
            "type": "text",
            "text": {"preview_url": False, "body": body},
        }
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.post(url, headers=headers, json=payload)
                if resp.status_code in (401, 403):
                    raise ProviderRequestError(
                        "WhatsApp",
                        "Invalid or unauthorized Meta Cloud API access token.",
                        status_code=resp.status_code,
                    )
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_exc = ProviderRequestError(
                        "WhatsApp",
                        f"HTTP {resp.status_code} from Meta Graph API.",
                        status_code=resp.status_code,
                    )
                elif resp.status_code >= 400:
                    raise ProviderRequestError(
                        "WhatsApp",
                        f"Unexpected HTTP {resp.status_code} from Meta Graph API.",
                        status_code=resp.status_code,
                    )
                else:
                    data = resp.json()
                    msgs = data.get("messages") or []
                    wamid = str(msgs[0].get("id") or "") if msgs else ""
                    return SentMessage(
                        is_simulated=False,
                        source="whatsapp_cloud",
                        to=to_e164,
                        provider_message_id=wamid,
                    )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = ProviderRequestError("WhatsApp", f"Request failed: {type(exc).__name__}")
            if attempt < self.max_retries:
                time.sleep(0.5 * (2**attempt))

        assert last_exc is not None
        raise last_exc


# ---------------------------------------------------------------- Weather (Phase 6 for live)
@dataclass(frozen=True)
class DailyWeather:
    day: date
    temp_max_c: float
    temp_min_c: float
    rain_mm: float


@dataclass(frozen=True)
class Forecast(Simulated):
    lat: float = 0.0
    lng: float = 0.0
    days: tuple[DailyWeather, ...] = ()


class WeatherProvider(Protocol):
    def forecast(self, lat: float, lng: float, days: int = 7) -> Forecast: ...


class MockWeather:
    def forecast(self, lat: float, lng: float, days: int = 7) -> Forecast:
        today = date.today()
        out = tuple(
            DailyWeather(
                today + timedelta(days=i),
                round(30 + 2 * math.sin(i), 1),
                round(22 + math.cos(i), 1),
                round(max(0.0, 6 * math.sin(i / 2)), 1),
            )
            for i in range(days)
        )
        return Forecast(is_simulated=True, source="weather-mock", lat=lat, lng=lng, days=out)


class LiveOpenMeteoWeather:
    def forecast(self, lat: float, lng: float, days: int = 7) -> Forecast:
        resp = _request_with_retry(
            "Open-Meteo",
            "GET",
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lng,
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum",
                "forecast_days": days,
                "timezone": "Asia/Kolkata",
            },
            timeout=10.0,
            max_retries=2,
        )
        d_data = resp.json().get("daily") or {}
        times = d_data.get("time") or []
        tmax = d_data.get("temperature_2m_max") or []
        tmin = d_data.get("temperature_2m_min") or []
        rain = d_data.get("precipitation_sum") or []
        out = tuple(
            DailyWeather(
                date.fromisoformat(times[i]),
                float(tmax[i]),
                float(tmin[i]),
                float(rain[i]),
            )
            for i in range(min(len(times), len(tmax), len(tmin), len(rain)))
        )
        return Forecast(is_simulated=False, source="open-meteo", lat=lat, lng=lng, days=out)


# ---------------------------------------------------------------- data.gov.in (external dependency)
@dataclass(frozen=True)
class PriceRecords(Simulated):
    records: tuple[dict[str, Any], ...] = ()
    total: int = 0


class MarketPriceSource(Protocol):
    def latest(
        self,
        state: str,
        *,
        district: str | None = None,
        market: str | None = None,
        commodity: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> PriceRecords: ...


class MockDataGov:
    def latest(
        self,
        state: str,
        *,
        district: str | None = None,
        market: str | None = None,
        commodity: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> PriceRecords:
        rec = {
            "state": state,
            "district": district or "North Goa",
            "market": market or "Mapusa APMC",
            "commodity": commodity or "Okra",
            "variety": "Other",
            "grade": "FAQ",
            "arrival_date": date.today().strftime("%d/%m/%Y"),
            "min_price": "1800",
            "max_price": "2400",
            "modal_price": "2100",
        }
        return PriceRecords(is_simulated=True, source="datagov-mock", records=(rec,), total=1)


class LiveDataGov:
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.data.gov.in",
        resource_id: str = "9ef84268-d588-465a-a308-a864a43d0070",
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.resource_id = resource_id
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

    def latest(
        self,
        state: str,
        *,
        district: str | None = None,
        market: str | None = None,
        commodity: str | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> PriceRecords:
        params: dict[str, Any] = {
            "api-key": self.api_key,
            "format": "json",
            "offset": offset,
            "limit": limit,
            "filters[state]": state,
        }
        if district:
            params["filters[district]"] = district
        if market:
            params["filters[market]"] = market
        if commodity:
            params["filters[commodity]"] = commodity

        url = f"{self.base_url}/resource/{self.resource_id}"
        last_exc: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    resp = client.get(url, params=params)
                if resp.status_code in (401, 403):
                    raise ProviderRequestError(
                        "data.gov.in",
                        "Invalid or unauthorized data.gov.in API key.",
                        status_code=resp.status_code,
                    )
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_exc = ProviderRequestError(
                        "data.gov.in",
                        f"HTTP {resp.status_code} from data.gov.in.",
                        status_code=resp.status_code,
                    )
                elif resp.status_code >= 400:
                    raise ProviderRequestError(
                        "data.gov.in",
                        f"Unexpected HTTP {resp.status_code} from data.gov.in.",
                        status_code=resp.status_code,
                    )
                else:
                    payload = resp.json()
                    records = tuple(payload.get("records") or ())
                    total = int(payload.get("total", len(records)))
                    return PriceRecords(
                        is_simulated=False,
                        source="datagov_api",
                        records=records,
                        total=total,
                    )
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = ProviderRequestError("data.gov.in", f"Request failed: {type(exc).__name__}")
            if attempt < self.max_retries:
                time.sleep(0.5 * (2**attempt))

        assert last_exc is not None
        raise last_exc


# ---------------------------------------------------------------- LLM and embeddings (Phase 7 for real)
@dataclass(frozen=True)
class Completion(Simulated):
    text: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


class LLMProvider(Protocol):
    def complete(self, system: str, messages: list[dict[str, str]], max_tokens: int = 512) -> Completion: ...


class MockLLM:
    def complete(self, system: str, messages: list[dict[str, str]], max_tokens: int = 512) -> Completion:
        last = messages[-1]["content"] if messages else ""
        return Completion(
            is_simulated=True,
            source="llm-mock",
            text=f"[Simulated assistant reply] I received: {last[:120]}",
            input_tokens=len(last.split()),
            output_tokens=12,
        )


class AnthropicLLM:
    def __init__(self, *, api_key: str, model: str, api_version: str) -> None:
        self.api_key = api_key
        self.model = model
        self.api_version = api_version

    def complete(self, system: str, messages: list[dict[str, str]], max_tokens: int = 512) -> Completion:
        resp = _request_with_retry(
            "Anthropic",
            "POST",
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": self.api_version,
                "content-type": "application/json",
            },
            json_body={
                "model": self.model,
                "max_tokens": max_tokens,
                "system": system,
                "messages": messages,
            },
            timeout=25.0,
            max_retries=2,
        )
        data = resp.json()
        blocks = data.get("content") or []
        text = "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict))
        usage = data.get("usage") or {}
        return Completion(
            is_simulated=False,
            source="anthropic",
            text=text,
            input_tokens=int(usage.get("input_tokens", 0)),
            output_tokens=int(usage.get("output_tokens", 0)),
        )


class GeminiLLM:
    def __init__(self, *, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    def complete(self, system: str, messages: list[dict[str, str]], max_tokens: int = 512) -> Completion:
        contents = [
            {
                "role": "model" if m.get("role") == "assistant" else "user",
                "parts": [{"text": str(m.get("content", ""))}],
            }
            for m in messages
        ]
        resp = _request_with_retry(
            "Gemini",
            "POST",
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
            json_body={
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": contents,
                "generationConfig": {"maxOutputTokens": max_tokens},
            },
            timeout=25.0,
            max_retries=2,
        )
        data = resp.json()
        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        text = "".join(str(part.get("text", "")) for part in parts if isinstance(part, dict))
        usage = data.get("usageMetadata") or {}
        return Completion(
            is_simulated=False,
            source="gemini",
            text=text,
            input_tokens=int(usage.get("promptTokenCount", 0)),
            output_tokens=int(usage.get("candidatesTokenCount", 0)),
        )


@dataclass(frozen=True)
class Embeddings(Simulated):
    vectors: tuple[tuple[float, ...], ...] = ()


class EmbeddingProvider(Protocol):
    def embed(self, texts: list[str]) -> Embeddings: ...


class MockEmbeddings:
    """Deterministic hash-based vectors (dimension from EMBEDDINGS_DIM is not needed for the mock: 16)."""

    def embed(self, texts: list[str]) -> Embeddings:
        def vec(t: str) -> tuple[float, ...]:
            h = hashlib.sha256(t.lower().encode()).digest()
            raw = [b / 255 - 0.5 for b in h[:16]]
            norm = math.sqrt(sum(x * x for x in raw)) or 1.0
            return tuple(round(x / norm, 6) for x in raw)

        return Embeddings(is_simulated=True, source="embeddings-mock", vectors=tuple(vec(t) for t in texts))


class VoyageEmbeddings:
    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        output_dimension: int,
        base_url: str = "https://ai.mongodb.com/v1",
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.output_dimension = output_dimension
        self.base_url = base_url.rstrip("/")

    def embed(self, texts: list[str]) -> Embeddings:
        resp = _request_with_retry(
            "Voyage",
            "POST",
            f"{self.base_url}/embeddings",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            json_body={
                "model": self.model,
                "input": texts,
                "output_dimension": self.output_dimension,
            },
            timeout=20.0,
            max_retries=2,
        )
        data = resp.json().get("data") or []
        vecs = tuple(tuple(float(x) for x in item.get("embedding", [])) for item in data)
        return Embeddings(is_simulated=False, source="voyage", vectors=vecs)


@dataclass(frozen=True)
class NewsArticle:
    title: str
    url: str
    source_name: str
    published_at: str
    description: str = ""


@dataclass(frozen=True)
class NewsFeed(Simulated):
    articles: tuple[NewsArticle, ...] = ()


class NewsProvider(Protocol):
    def search(
        self, query: str, *, lang: str = "en", country: str = "in", max_results: int = 5
    ) -> NewsFeed: ...


class MockGNews:
    def search(self, query: str, *, lang: str = "en", country: str = "in", max_results: int = 5) -> NewsFeed:
        return NewsFeed(
            is_simulated=True,
            source="gnews-mock",
            articles=(
                NewsArticle(
                    title=f"[Simulated news] Update for {query}",
                    url="https://example.invalid/simulated-news",
                    source_name="KrishiTech Mock",
                    published_at=datetime.now(UTC).isoformat(),
                ),
            ),
        )


class LiveGNews:
    def __init__(self, *, api_key: str) -> None:
        self.api_key = api_key

    def search(self, query: str, *, lang: str = "en", country: str = "in", max_results: int = 5) -> NewsFeed:
        resp = _request_with_retry(
            "GNews",
            "GET",
            "https://gnews.io/api/v4/search",
            headers={"X-Api-Key": self.api_key},
            params={"q": query, "lang": lang, "country": country, "max": max_results},
            timeout=10.0,
            max_retries=2,
        )
        items = resp.json().get("articles") or []
        articles = tuple(
            NewsArticle(
                title=str(a.get("title") or ""),
                url=str(a.get("url") or ""),
                source_name=str((a.get("source") or {}).get("name") or ""),
                published_at=str(a.get("publishedAt") or ""),
                description=str(a.get("description") or a.get("title") or ""),
            )
            for a in items
        )
        return NewsFeed(is_simulated=False, source="gnews", articles=articles)


@dataclass(frozen=True)
class TtsAudio(Simulated):
    audio_base64: str = ""
    language_code: str = "en-IN"


class SarvamTtsProvider:
    _LANG_MAP = {"en": "en-IN", "hi": "hi-IN", "mr": "mr-IN"}

    def __init__(self, *, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    def synthesize(self, text: str, language: str) -> TtsAudio:
        lang_code = self._LANG_MAP.get(language, "en-IN")
        resp = _request_with_retry(
            "Sarvam",
            "POST",
            "https://api.sarvam.ai/text-to-speech",
            headers={"api-subscription-key": self.api_key, "Content-Type": "application/json"},
            json_body={"text": text[:2500], "language_code": lang_code, "model": self.model},
            timeout=15.0,
            max_retries=2,
        )
        audios = resp.json().get("audios") or []
        audio_b64 = str(audios[0]) if audios else ""
        return TtsAudio(is_simulated=False, source="sarvam", audio_base64=audio_b64, language_code=lang_code)


# ---------------------------------------------------------------- TTS (server side, Phase 8)
class TTSDisabled(RuntimeError):
    pass


# ---------------------------------------------------------------- object storage
class ObjectStorage(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...


class LocalStorage:
    """Development storage on disk. Keys are confined to the base directory."""

    def __init__(self, base: str) -> None:
        self.base = Path(base).resolve()

    def _path(self, key: str) -> Path:
        p = (self.base / key).resolve()
        if not p.is_relative_to(self.base):
            raise ValueError("storage key escapes the storage directory")
        return p

    def put(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


class R2Storage:
    """Private object storage behind the existing authenticated media routes."""

    def __init__(self, settings: Settings) -> None:
        self.bucket = settings.r2_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=f"https://{settings.r2_account_id}.r2.cloudflarestorage.com",
            region_name="auto",
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key.get_secret_value(),
            config=Config(
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def get(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in {"404", "NoSuchKey", "NotFound"}:
                raise FileNotFoundError(key) from exc
            raise
        with response["Body"] as body:
            return body.read()

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
        except ClientError as exc:
            if exc.response["Error"]["Code"] in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise
        return True


# ---------------------------------------------------------------- factory
def whatsapp(s: Settings | None = None) -> WhatsAppSender:
    s = s or get_settings()
    if s.whatsapp_mode == "mock":
        return MockWhatsApp()
    token = s.whatsapp_access_token.get_secret_value().strip()
    if not s.whatsapp_api_version.strip() or not token or not s.whatsapp_phone_number_id.strip():
        raise ProviderNotConfigured(
            "WhatsApp",
            s.whatsapp_mode,
            "WHATSAPP_API_VERSION, WHATSAPP_ACCESS_TOKEN, and WHATSAPP_PHONE_NUMBER_ID required",
        )
    return CloudWhatsApp(
        api_version=s.whatsapp_api_version.strip(),
        access_token=token,
        phone_number_id=s.whatsapp_phone_number_id.strip(),
        timeout_seconds=s.whatsapp_timeout_seconds,
        max_retries=s.whatsapp_max_retries,
    )


def weather(s: Settings | None = None) -> WeatherProvider:
    s = s or get_settings()
    if s.weather_mode == "mock":
        return MockWeather()
    return LiveOpenMeteoWeather()


def market_prices(s: Settings | None = None) -> MarketPriceSource | None:
    """None when DATAGOV_MODE=off: historical and manual imports are the fallback (INTEGRATIONS §3)."""
    s = s or get_settings()
    if s.datagov_mode == "off":
        return None
    if s.datagov_mode == "mock":
        return MockDataGov()
    api_key = s.datagov_api_key.get_secret_value().strip()
    if not api_key or not s.datagov_resource_id.strip():
        raise ProviderNotConfigured(
            "data.gov.in",
            s.datagov_mode,
            "DATAGOV_API_KEY and DATAGOV_RESOURCE_ID required after scripts/verify_datagov.py passes",
        )
    return LiveDataGov(
        api_key=api_key,
        base_url=s.datagov_base_url,
        resource_id=s.datagov_resource_id,
        timeout_seconds=s.datagov_timeout_seconds,
        max_retries=s.datagov_max_retries,
    )


def llm(s: Settings | None = None) -> LLMProvider:
    s = s or get_settings()
    if s.llm_mode == "mock":
        return MockLLM()
    if s.llm_mode == "gemini":
        key = s.gemini_api_key.get_secret_value().strip()
        if not key:
            raise ProviderNotConfigured("LLM", s.llm_mode, "GEMINI_API_KEY required")
        return GeminiLLM(api_key=key, model=s.gemini_model)
    key = s.anthropic_api_key.get_secret_value().strip()
    if not key:
        raise ProviderNotConfigured("LLM", s.llm_mode, "ANTHROPIC_API_KEY required")
    return AnthropicLLM(api_key=key, model=s.llm_model, api_version=s.anthropic_version)


def embeddings(s: Settings | None = None) -> EmbeddingProvider:
    s = s or get_settings()
    if s.embeddings_mode == "mock":
        return MockEmbeddings()
    key = s.voyage_api_key.get_secret_value().strip()
    if not key:
        raise ProviderNotConfigured("Embeddings", s.embeddings_mode, "VOYAGE_API_KEY required")
    return VoyageEmbeddings(
        api_key=key,
        model=s.embeddings_model,
        output_dimension=s.embeddings_dim,
        base_url=s.voyage_base_url,
    )


def news(s: Settings | None = None) -> NewsProvider:
    s = s or get_settings()
    if s.news_mode == "mock":
        return MockGNews()
    key = s.gnews_api_key.get_secret_value().strip()
    if not key:
        raise ProviderNotConfigured("GNews", s.news_mode, "GNEWS_API_KEY required")
    return LiveGNews(api_key=key)


def tts(s: Settings | None = None) -> SarvamTtsProvider:
    s = s or get_settings()
    key = s.sarvam_api_key.get_secret_value().strip()
    if s.tts_server_mode != "sarvam" or not key:
        raise ProviderNotConfigured("Server TTS", s.tts_server_mode, "SARVAM_API_KEY required")
    return SarvamTtsProvider(api_key=key, model=s.sarvam_tts_model)


def storage(s: Settings | None = None) -> ObjectStorage:
    s = s or get_settings()
    if s.storage_mode == "local":
        return LocalStorage(s.storage_local_dir)
    return R2Storage(s)


def tts_server_enabled(s: Settings | None = None) -> bool:
    s = s or get_settings()
    if s.tts_server_mode == "off":
        return False
    raise ProviderNotConfigured("Server TTS", s.tts_server_mode, "Phase 8")
