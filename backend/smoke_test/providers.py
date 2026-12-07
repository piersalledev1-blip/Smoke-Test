from __future__ import annotations
from typing import Any
import asyncio
import ipaddress
import json
import os
import socket
import httpx
import keyring
from urllib.parse import urlparse

PROVIDER_URLS = {
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "nvidia": "https://integrate.api.nvidia.com/v1/chat/completions",
}
RETRYABLE = {408, 425, 429, 500, 502, 503, 504}

class ProviderFailure(Exception):
    def __init__(self, provider: str, message: str, retryable: bool=True, attempts: list[dict[str, Any]] | None=None):
        super().__init__(message)
        self.provider=provider
        self.retryable=retryable
        self.attempts=attempts or []


BLOCKED_METADATA_HOSTS = {"metadata", "metadata.google.internal", "instance-data"}


def _is_public_address(address: str) -> bool:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(parsed, ipaddress.IPv6Address) and parsed.ipv4_mapped:
        parsed = parsed.ipv4_mapped
    return parsed.is_global


def _loopback_test_mode() -> bool:
    return os.getenv("SMOKE_TEST_ALLOW_CUSTOM_HTTP", "0") == "1"


async def ensure_safe_outbound_url(url: str, *, resolve: bool = True, label: str = "Provider URL", provider: str = "custom") -> str:
    """Validate a user-supplied provider URL to prevent SSRF and cleartext exposure.

    HTTPS is required. Plain HTTP is accepted only for an explicitly enabled
    loopback test server. When ``resolve`` is set, every DNS answer must be a
    public address, which blocks private, loopback, link-local and metadata
    targets before a request is made.
    """
    raw = str(url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ProviderFailure(provider, label + " must be a valid HTTPS URL.", False)
    if parsed.username or parsed.password:
        raise ProviderFailure(provider, label + " must not contain embedded credentials.", False)
    host = parsed.hostname.lower()
    if host in BLOCKED_METADATA_HOSTS or host.endswith(".metadata.google.internal"):
        raise ProviderFailure(provider, label + " must not target a cloud metadata service.", False)
    if parsed.scheme == "http" and not (_loopback_test_mode() and host in {"localhost", "127.0.0.1", "::1"}):
        raise ProviderFailure(provider, label + " must use HTTPS. Cleartext HTTP is allowed only for an explicitly enabled loopback test server.", False)
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and not _is_public_address(str(literal)):
        if not (_loopback_test_mode() and literal.is_loopback):
            raise ProviderFailure(provider, label + " points at a private, loopback, or link-local address.", False)
    if resolve:
        try:
            records = await asyncio.to_thread(
                socket.getaddrinfo, host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM
            )
        except OSError:
            raise ProviderFailure(provider, label + " host could not be resolved.", False)
        addresses = {item[4][0] for item in records}
        if not addresses or any(not _is_public_address(address) for address in addresses):
            if not (_loopback_test_mode() and addresses and all(ipaddress.ip_address(address).is_loopback for address in addresses)):
                raise ProviderFailure(provider, label + " resolves to a private, loopback, or link-local address.", False)
    return raw


MODEL_LIST_URLS = {
    "openrouter": "https://openrouter.ai/api/v1/models",
    "nvidia": "https://integrate.api.nvidia.com/v1/models",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/models",
}

async def verify_provider_key(provider: str, api_key: str, transport=None, custom_config: dict[str, Any] | None=None) -> dict[str, Any]:
    """Authenticate a temporary key against the provider's model catalogue.

    This function never writes to keyring or returns the submitted credential.
    """
    custom = provider == "custom"
    if provider not in MODEL_LIST_URLS and not custom:
        raise ProviderFailure(provider, "Unsupported provider.", False)
    if custom:
        cfg = custom_config or {}
        base = str(cfg.get("base_url", "")).strip().rstrip("/")
        if not base:
            raise ProviderFailure(provider, "Custom provider needs a valid HTTPS base URL.", False)
        model_url = str(cfg.get("models_url", "")).strip() or base + "/models"
        auth_header = str(cfg.get("auth_header", "Authorization")).strip() or "Authorization"
        auth_prefix = str(cfg.get("auth_prefix", "Bearer")).strip()
        await ensure_safe_outbound_url(base, resolve=transport is None, label="Custom provider base URL")
        await ensure_safe_outbound_url(model_url, resolve=transport is None, label="Custom model catalogue URL")
    key = api_key.strip()
    if len(key) < 8 or len(key) > 500:
        raise ProviderFailure(provider, "API key must contain between 8 and 500 characters.", False)
    timeout = httpx.Timeout(18.0, connect=8.0)
    try:
        async with httpx.AsyncClient(timeout=timeout, transport=transport) as client:
            url = model_url if custom else MODEL_LIST_URLS[provider]
            headers = {"Accept": "application/json"}
            if custom:
                headers[auth_header] = (auth_prefix + " " if auth_prefix else "") + key
                response = await client.get(url, headers=headers)
                if response.status_code == 401:
                    raise ProviderFailure(provider, "The API key was rejected. Check that the key is correct.", False)
                if response.status_code == 403:
                    raise ProviderFailure(provider, "The key is valid but does not have permission to list models.", False)
                if response.status_code == 429:
                    raise ProviderFailure(provider, "The provider rate limit was reached. Wait and try again.", True)
                if response.status_code >= 500:
                    raise ProviderFailure(provider, "The provider service is temporarily unavailable.", True)
                if response.status_code >= 400:
                    raise ProviderFailure(provider, "Custom provider returned HTTP " + str(response.status_code) + ".", False)
                try:
                    payload = response.json()
                except (ValueError, TypeError):
                    raise ProviderFailure(provider, "The provider returned an unreadable model catalogue.", False)
                entries = payload.get("data") if isinstance(payload, dict) else None
                if not isinstance(entries, list) or any(not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip() for item in entries):
                    raise ProviderFailure(provider, "Custom provider must expose an OpenAI-compatible /models catalogue containing data[].id.", False)
                names = [item["id"].strip() for item in entries]
                return {"ok": True, "provider": provider, "model_count": len(names), "models": names[:100], "message": "Custom provider connection verified."}
            if provider == "gemini":
                headers["x-goog-api-key"] = key
                entries = []
                page_token = None
                for _ in range(20):
                    params = {"pageSize": 100}
                    if page_token:
                        params["pageToken"] = page_token
                    response = await client.get(url, headers=headers, params=params)
                    if response.status_code == 401:
                        raise ProviderFailure(provider, "The API key was rejected. Check that the key is correct.", False)
                    if response.status_code == 403:
                        raise ProviderFailure(provider, "The key is valid but does not have permission to list models.", False)
                    if response.status_code == 429:
                        raise ProviderFailure(provider, "Provider rate limit reached. Wait and try again.", True)
                    if response.status_code >= 500:
                        raise ProviderFailure(provider, "Provider service is temporarily unavailable.", True)
                    if response.status_code >= 400:
                        raise ProviderFailure(provider, "Provider verification failed with HTTP " + str(response.status_code) + ".", False)
                    try:
                        payload = response.json()
                    except (ValueError, TypeError):
                        raise ProviderFailure(provider, "The provider returned an unreadable response.", False)
                    page_entries = payload.get("models") if isinstance(payload, dict) else None
                    if not isinstance(page_entries, list):
                        raise ProviderFailure(provider, "The provider returned an unexpected model catalogue.", False)
                    if any(not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item.get("name").strip() for item in page_entries):
                        raise ProviderFailure(provider, "The provider returned an unexpected model catalogue.", False)
                    entries.extend(page_entries)
                    page_token = payload.get("nextPageToken") if isinstance(payload, dict) else None
                    if not page_token:
                        break
                if page_token:
                    raise ProviderFailure(provider, "The provider model catalogue is too large to verify completely.", False)
                names = [item["name"].strip().removeprefix("models/") for item in entries]
                return {"ok": True, "provider": provider, "model_count": len(names), "models": names[:100], "message": "Provider connection verified."}
            headers["Authorization"] = "Bearer " + key
            if provider == "openrouter":
                # The model catalogue is public; /key is the authenticated credential check.
                auth_response = await client.get("https://openrouter.ai/api/v1/key", headers=headers)
                if auth_response.status_code == 401:
                    raise ProviderFailure(provider, "The API key was rejected. Check that the key is correct.", False)
                if auth_response.status_code == 403:
                    raise ProviderFailure(provider, "The key is valid but does not have permission to access this account.", False)
                if auth_response.status_code == 429:
                    raise ProviderFailure(provider, "Provider rate limit reached. Wait and try again.", True)
                if auth_response.status_code >= 500:
                    raise ProviderFailure(provider, "Provider service is temporarily unavailable.", True)
                if auth_response.status_code >= 400:
                    raise ProviderFailure(provider, "Provider verification failed with HTTP " + str(auth_response.status_code) + ".", False)
                try:
                    auth_payload = auth_response.json()
                except (ValueError, TypeError):
                    raise ProviderFailure(provider, "The provider returned an unreadable authentication response.", False)
                auth_data = auth_payload.get("data") if isinstance(auth_payload, dict) else None
                if not isinstance(auth_data, dict) or not any(field in auth_data for field in ("label", "usage", "limit", "is_free_tier", "expires_at")):
                    raise ProviderFailure(provider, "The provider returned an unexpected authentication response.", False)
            response = await client.get(url, headers=headers)
        if response.status_code == 401:
            raise ProviderFailure(provider, "The API key was rejected. Check that the key is correct.", False)
        if response.status_code == 403:
            raise ProviderFailure(provider, "The key is valid but does not have permission to list models.", False)
        if response.status_code == 429:
            raise ProviderFailure(provider, "Provider rate limit reached. Wait and try again.", True)
        if response.status_code >= 500:
            raise ProviderFailure(provider, "Provider service is temporarily unavailable.", True)
        if response.status_code >= 400:
            raise ProviderFailure(provider, "Provider verification failed with HTTP " + str(response.status_code) + ".", False)
        try:
            payload = response.json()
        except (ValueError, TypeError):
            raise ProviderFailure(provider, "The provider returned an unreadable response.", False)
        if provider in ("openrouter", "nvidia"):
            entries = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(entries, list):
                raise ProviderFailure(provider, "The provider returned an unexpected model catalogue.", False)
            if any(not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item.get("id").strip() for item in entries):
                raise ProviderFailure(provider, "The provider returned an unexpected model catalogue.", False)
            names = [item["id"].strip() for item in entries]
        else:
            entries = payload.get("models") if isinstance(payload, dict) else None
            if not isinstance(entries, list):
                raise ProviderFailure(provider, "The provider returned an unexpected model catalogue.", False)
            if any(not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item.get("name").strip() for item in entries):
                raise ProviderFailure(provider, "The provider returned an unexpected model catalogue.", False)
            names = [item["name"].strip() for item in entries]
        return {"ok": True, "provider": provider, "model_count": len(names), "models": names[:100], "message": "Provider connection verified."}
    except ProviderFailure:
        raise
    except httpx.TimeoutException:
        raise ProviderFailure(provider, "Provider verification timed out. No key was saved.", True)
    except httpx.HTTPError:
        raise ProviderFailure(provider, "Could not reach the provider. No key was saved.", True)
    except Exception:
        raise ProviderFailure(provider, "Provider verification could not be completed. No key was saved.", True)

def read_secret(provider: str, agent: str="shared") -> str | None:
    try:
        backend=keyring.get_keyring()
        if getattr(backend,"priority",0)<=0:
            return None
        usernames=[agent+":"+provider]
        if agent!="shared":
            usernames.append("shared:"+provider)
        usernames.append(provider)  # legacy shared credential compatibility
        for username in usernames:
            value=keyring.get_password("smoke-test",username)
            verified=keyring.get_password("smoke-test-verification",username)
            if value and verified=="verified":
                return value
    except Exception:
        return None
    return None

async def call_provider(provider: str, model: str, messages: list[dict[str,Any]], max_tokens: int=700, agent: str="shared", tools: list[dict[str,Any]] | None=None, tool_choice: str | dict[str,Any] | None=None, reasoning_effort: str | None=None) -> dict[str,Any]:
    key=read_secret(provider,agent)
    if not key:
        raise ProviderFailure(provider,"No secure credential is configured.",False)
    timeout=httpx.Timeout(55.0,connect=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            if provider=="gemini":
                system="\n".join(m["content"] for m in messages if m.get("role")=="system")
                contents=[]
                for message in messages:
                    role=message.get("role")
                    if role=="system": continue
                    if role=="tool":
                        try: tool_response=json.loads(message.get("content","{}"))
                        except (ValueError,TypeError): tool_response={"result":message.get("content","")}
                        contents.append({"role":"user","parts":[{"functionResponse":{"name":message.get("name","tool"),"response":tool_response}}]})
                    elif role=="assistant" and message.get("tool_calls"):
                        parts=[]
                        if message.get("content"): parts.append({"text":message["content"]})
                        for call in message["tool_calls"]:
                            fn=call.get("function",{})
                            try: args=json.loads(fn.get("arguments","{}"))
                            except (ValueError,TypeError): args={}
                            parts.append({"functionCall":{"name":fn.get("name"),"args":args}})
                        contents.append({"role":"model","parts":parts})
                    else:
                        raw_content=message.get("content","") or ""
                        parts=[]
                        if isinstance(raw_content,str):
                            parts=[{"text":raw_content}]
                        elif isinstance(raw_content,list):
                            for item in raw_content:
                                if not isinstance(item,dict): continue
                                if item.get("type")=="text" and isinstance(item.get("text"),str):
                                    parts.append({"text":item["text"]})
                                elif item.get("type")=="image_url":
                                    image_url=item.get("image_url",{}).get("url","") if isinstance(item.get("image_url"),dict) else ""
                                    if isinstance(image_url,str) and image_url.startswith("data:") and ";base64," in image_url:
                                        header,data=image_url.split(",",1)
                                        mime=header[5:].split(";",1)[0]
                                        if mime in {"image/png","image/jpeg","image/webp"}:
                                            parts.append({"inlineData":{"mimeType":mime,"data":data}})
                        contents.append({"role":"model" if role=="assistant" else "user","parts":parts})
                body={"contents":contents,"generationConfig":{"maxOutputTokens":max_tokens}}
                if system: body["systemInstruction"]={"parts":[{"text":system}]}
                if tools:
                    declarations=[]
                    for tool in tools:
                        fn=tool.get("function",{})
                        schema=json.loads(json.dumps(fn.get("parameters",{"type":"object","properties":{}})))
                        def gemini_schema(value):
                            if isinstance(value,dict):
                                value.pop("additionalProperties",None)
                                for child in value.values(): gemini_schema(child)
                            elif isinstance(value,list):
                                for child in value: gemini_schema(child)
                        gemini_schema(schema)
                        declarations.append({"name":fn.get("name"),"description":fn.get("description",""),"parameters":schema})
                    body["tools"]=[{"functionDeclarations":declarations}]
                    body["toolConfig"]={"functionCallingConfig":{"mode":"ANY" if tool_choice=="required" else "AUTO"}}
                response=await client.post("https://generativelanguage.googleapis.com/v1beta/models/"+model+":generateContent",headers={"x-goog-api-key":key,"Content-Type":"application/json"},json=body)
                if response.status_code>=400:
                    raise ProviderFailure(provider,"Provider request failed with HTTP "+str(response.status_code)+".",response.status_code in RETRYABLE)
                try:
                    data=response.json()
                except (ValueError,TypeError):
                    raise ProviderFailure(provider,"The provider returned an unreadable response.",False)
                parts=data.get("candidates",[{}])[0].get("content",{}).get("parts",[])
                text="".join(p.get("text","") for p in parts)
                calls=[]
                for part in parts:
                    fn=part.get("functionCall") if isinstance(part,dict) else None
                    if isinstance(fn,dict) and isinstance(fn.get("name"),str):
                        calls.append({"id":"gemini-"+str(len(calls)+1),"type":"function","function":{"name":fn["name"],"arguments":__import__("json").dumps(fn.get("args",{}))}})
                usage=data.get("usageMetadata",{})
                return {"text":text,"tool_calls":calls,"provider":provider,"model":model,"usage":{"input_tokens":usage.get("promptTokenCount"),"output_tokens":usage.get("candidatesTokenCount")}}
            if provider == "custom":
                from .main import connect
                with connect() as db:
                    row=db.execute("SELECT value_json FROM settings WHERE key=?", ("custom_provider",)).fetchone()
                cfg=__import__("json").loads(row["value_json"]) if row else {}
                base=str(cfg.get("base_url", "")).rstrip("/")
                header=str(cfg.get("auth_header", "Authorization"))
                prefix=str(cfg.get("auth_prefix", "Bearer"))
                if not base: raise ProviderFailure(provider,"Custom provider is not configured.",False)
                await ensure_safe_outbound_url(base,label="Custom provider base URL")
                headers={header: (prefix+" " if prefix else "")+key, "Content-Type":"application/json"}
                endpoint=base+"/chat/completions"
                await ensure_safe_outbound_url(endpoint,resolve=False,label="Custom provider endpoint")
            else:
                if provider not in PROVIDER_URLS:
                    raise ProviderFailure(provider,"Unsupported provider.",False)
                headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"}
                endpoint=PROVIDER_URLS[provider]
            request_body={"model":model,"messages":messages,"max_tokens":max_tokens}
            if reasoning_effort in {"none","low","medium","high"}:
                request_body["reasoning_effort"]=reasoning_effort
            if tools:
                request_body["tools"]=tools
                request_body["tool_choice"]=tool_choice or "auto"
            response=await client.post(endpoint,headers=headers,json=request_body)
            if response.status_code>=400:
                raise ProviderFailure(provider,"Provider request failed with HTTP "+str(response.status_code)+".",response.status_code in RETRYABLE)
            try:
                data=response.json()
            except (ValueError,TypeError):
                raise ProviderFailure(provider,"The provider returned an unreadable response.",False)
            choice=data.get("choices",[{}])[0]
            message=choice.get("message",{})
            text=message.get("content","")
            if isinstance(text,list):
                text="".join(x.get("text","") for x in text if isinstance(x,dict))
            usage=data.get("usage",{})
            return {"text":text,"tool_calls":message.get("tool_calls",[]) or [],"provider":provider,"model":model,"usage":{"input_tokens":usage.get("prompt_tokens"),"output_tokens":usage.get("completion_tokens")}}
        except httpx.TimeoutException as exc:
            raise ProviderFailure(provider,"Provider request timed out.",True)
        except httpx.HTTPError as exc:
            raise ProviderFailure(provider,"Provider connection failed.",True)

async def invoke_agent(role: str, messages: list[dict[str,Any]], routes: dict[str,Any], max_tokens: int=700, tools: list[dict[str,Any]] | None=None, tool_choice: str | dict[str,Any] | None=None) -> dict[str,Any]:
    route=routes.get(role)
    if not route:
        raise ProviderFailure("router","No routing configuration exists for this agent.",False)
    chain=[route.get("primary",{})]+route.get("backups",[])
    attempts=[]
    for entry in chain:
        provider=entry.get("provider")
        model=entry.get("model")
        if provider not in ("openrouter","nvidia","gemini","custom") or not model:
            attempts.append({"provider":provider,"status":"invalid_route"})
            continue
        try:
            if tools:
                result=await call_provider(provider,model,messages,max_tokens,route.get("credential_agent",role),tools,tool_choice)
            else:
                result=await call_provider(provider,model,messages,max_tokens,route.get("credential_agent",role))
            result["agent"]=role
            result["fallbacks_used"]=len(attempts)
            result["attempts"]=attempts
            return result
        except ProviderFailure as exc:
            attempts.append({"provider":provider,"model":model,"status":"failed","retryable":exc.retryable,"reason":str(exc)[:250]})
            # This loop performs route failover, not a retry of the same route.
            # A backup may use another provider and another verified credential,
            # so try it even when this provider's failure is not retryable.
    raise ProviderFailure("router","No configured provider completed the request. Attempts: "+str(attempts)[:1200],False,attempts=attempts)
