from __future__ import annotations
from typing import Any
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
            if value:
                return value
    except Exception:
        return None
    return None

async def call_provider(provider: str, model: str, messages: list[dict[str,str]], max_tokens: int=700, agent: str="shared") -> dict[str,Any]:
    key=read_secret(provider,agent)
    if not key:
        raise ProviderFailure(provider,"No secure credential is configured.",False)
    timeout=httpx.Timeout(55.0,connect=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            if provider=="gemini":
                system="\n".join(m["content"] for m in messages if m.get("role")=="system")
                contents=[{"role":"model" if m.get("role")=="assistant" else "user","parts":[{"text":m.get("content","")}]} for m in messages if m.get("role")!="system"]
                body={"contents":contents,"generationConfig":{"maxOutputTokens":max_tokens}}
                if system: body["systemInstruction"]={"parts":[{"text":system}]}
                response=await client.post("https://generativelanguage.googleapis.com/v1beta/models/"+model+":generateContent",headers={"x-goog-api-key":key,"Content-Type":"application/json"},json=body)
                if response.status_code>=400:
                    raise ProviderFailure(provider,"HTTP "+str(response.status_code)+": "+response.text[:400],response.status_code in RETRYABLE)
                data=response.json()
                parts=data.get("candidates",[{}])[0].get("content",{}).get("parts",[])
                text="".join(p.get("text","") for p in parts)
                usage=data.get("usageMetadata",{})
                return {"text":text,"provider":provider,"model":model,"usage":{"input_tokens":usage.get("promptTokenCount"),"output_tokens":usage.get("candidatesTokenCount")}}
            if provider not in PROVIDER_URLS:
                raise ProviderFailure(provider,"Unsupported provider.",False)
            response=await client.post(PROVIDER_URLS[provider],headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"},json={"model":model,"messages":messages,"max_tokens":max_tokens})
            if response.status_code>=400:
                raise ProviderFailure(provider,"HTTP "+str(response.status_code)+": "+response.text[:400],response.status_code in RETRYABLE)
            data=response.json()
            choice=data.get("choices",[{}])[0]
            text=choice.get("message",{}).get("content","")
            if isinstance(text,list):
                text="".join(x.get("text","") for x in text if isinstance(x,dict))
            usage=data.get("usage",{})
            return {"text":text,"provider":provider,"model":model,"usage":{"input_tokens":usage.get("prompt_tokens"),"output_tokens":usage.get("completion_tokens")}}
        except httpx.TimeoutException as exc:
            raise ProviderFailure(provider,"Provider timed out: "+str(exc)[:200],True)
        except httpx.HTTPError as exc:
            raise ProviderFailure(provider,"Provider connection failed: "+str(exc)[:200],True)

async def invoke_agent(role: str, messages: list[dict[str,str]], routes: dict[str,Any], max_tokens: int=700) -> dict[str,Any]:
    route=routes.get(role)
    if not route:
        raise ProviderFailure("router","No routing configuration exists for this agent.",False)
    chain=[route.get("primary",{})]+route.get("backups",[])
    attempts=[]
    for entry in chain:
        provider=entry.get("provider")
        model=entry.get("model")
        if provider not in ("openrouter","nvidia","gemini") or not model:
            attempts.append({"provider":provider,"status":"invalid_route"})
            continue
        try:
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
