from __future__ import annotations
from typing import Any
import json
import httpx
import keyring

PROVIDER_URLS = {
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "nvidia": "https://integrate.api.nvidia.com/v1/chat/completions",
}
RETRYABLE = {408, 425, 429, 500, 502, 503, 504}

class ProviderFailure(Exception):
    def __init__(self, provider: str, message: str, retryable: bool=True):
        super().__init__(message)
        self.provider=provider
        self.retryable=retryable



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
        if not base.startswith(("https://", "http://")):
            raise ProviderFailure(provider, "Custom provider needs a valid HTTP or HTTPS base URL.", False)
        model_url = str(cfg.get("models_url", "")).strip() or base + "/models"
        auth_header = str(cfg.get("auth_header", "Authorization")).strip() or "Authorization"
        auth_prefix = str(cfg.get("auth_prefix", "Bearer")).strip()
        if not model_url.startswith(("https://", "http://")):
            raise ProviderFailure(provider, "Custom model catalogue URL must use HTTP or HTTPS.", False)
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

async def call_provider(provider: str, model: str, messages: list[dict[str,Any]], max_tokens: int=700, agent: str="shared", tools: list[dict[str,Any]] | None=None, tool_choice: str | dict[str,Any] | None=None) -> dict[str,Any]:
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
                        contents.append({"role":"model" if role=="assistant" else "user","parts":[{"text":message.get("content","") or ""}]})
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
                data=response.json()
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
                headers={header: (prefix+" " if prefix else "")+key, "Content-Type":"application/json"}
                endpoint=base+"/chat/completions"
            else:
                if provider not in PROVIDER_URLS:
                    raise ProviderFailure(provider,"Unsupported provider.",False)
                headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"}
                endpoint=PROVIDER_URLS[provider]
            request_body={"model":model,"messages":messages,"max_tokens":max_tokens}
            if tools:
                request_body["tools"]=tools
                request_body["tool_choice"]=tool_choice or "auto"
            response=await client.post(endpoint,headers=headers,json=request_body)
            if response.status_code>=400:
                raise ProviderFailure(provider,"Provider request failed with HTTP "+str(response.status_code)+".",response.status_code in RETRYABLE)
            data=response.json()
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
            attempts.append({"provider":provider,"model":model,"status":"failed","reason":str(exc)[:250]})
            if not exc.retryable:
                continue
    raise ProviderFailure("router","No configured provider completed the request. Attempts: "+str(attempts)[:1200],False)
