from __future__ import annotations
import os
from typing import Any
import httpx

class LayaUnavailable(RuntimeError):
    pass

async def laya_status() -> dict[str,Any]:
    base=os.getenv("SMOKE_TEST_LAYA_OLLAMA_URL","http://127.0.0.1:11434").rstrip("/")
    model=os.getenv("SMOKE_TEST_LAYA_MODEL","laya:latest")
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            response=await client.get(base+"/api/tags")
            response.raise_for_status()
            models=[x.get("name","") for x in response.json().get("models",[])]
        installed=any(name==model or name.startswith(model.split(":")[0]+":") for name in models)
        return {"service":"ollama","connected":True,"model":model,"model_available":installed,"decision_endpoint":os.getenv("SMOKE_TEST_LAYA_DECISION_URL","http://127.0.0.1:11434/v1/systemone"),"enabled":False,"reason":"The decision endpoint contract has not yet been validated."}
    except Exception:
        return {"service":"ollama","connected":False,"model":model,"model_available":False,"enabled":False,"reason":"Local Ollama service is not running."}

async def request_decision(state: str, questions: str) -> dict[str,Any]:
    status=await laya_status()
    if not status.get("connected") or not status.get("model_available"):
        raise LayaUnavailable(status.get("reason","Laya is unavailable."))
    if not os.getenv("SMOKE_TEST_ENABLE_LAYA","").lower()=="true":
        raise LayaUnavailable("Laya decision calls remain disabled until the custom endpoint response contract is validated.")
    endpoint=os.getenv("SMOKE_TEST_LAYA_DECISION_URL","http://127.0.0.1:11434/v1/systemone")
    async with httpx.AsyncClient(timeout=45.0) as client:
        response=await client.post(endpoint,data={"state":state,"questions":questions})
        response.raise_for_status()
        try:
            data=response.json()
        except ValueError:
            data={"raw_response":response.text[:4000]}
        return {"status":"received","response":data}
