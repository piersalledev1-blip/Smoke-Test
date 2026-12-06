from __future__ import annotations
import json, os
from typing import Any
import httpx

class LayaUnavailable(RuntimeError):
    pass

def _config() -> tuple[str, str, str]:
    base=os.getenv("SMOKE_TEST_LAYA_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    model=os.getenv("SMOKE_TEST_LAYA_MODEL", "laya:latest")
    endpoint=os.getenv("SMOKE_TEST_LAYA_DECISION_URL", base+"/v1/systemone")
    return base, model, endpoint

def _allowed_actions(state: str) -> list[str]:
    try:
        payload=json.loads(state)
    except (ValueError, TypeError):
        raise LayaUnavailable("Laya decision state must be valid JSON containing allowed_actions.") from None
    actions=payload.get("allowed_actions") if isinstance(payload,dict) else None
    if not isinstance(actions,list) or not actions or len(actions)>12:
        raise LayaUnavailable("Laya decision state must include between 1 and 12 allowed actions.")
    cleaned=[]
    for action in actions:
        if not isinstance(action,str) or not action.strip() or len(action)>80:
            raise LayaUnavailable("Laya decision state contains an invalid allowed action.")
        action=action.strip()
        if action not in cleaned:
            cleaned.append(action)
    if len(cleaned)<2:
        raise LayaUnavailable("Laya System One decisions require at least two allowed actions.")
    return cleaned


def _systemone_decision(payload: Any, allowed: list[str]) -> dict[str, Any]:
    if not isinstance(payload,dict) or payload.get("error"):
        raise LayaUnavailable("Laya returned an invalid System One response.")
    answers=payload.get("answers")
    answer=answers.get("action") if isinstance(answers,dict) else None
    action=answer.get("choice") if isinstance(answer,dict) else None
    if not isinstance(action,str) or action not in allowed:
        raise LayaUnavailable("Laya returned an action outside the permitted choices.")
    probabilities=answer.get("probabilities",{})
    if not isinstance(probabilities,dict):
        probabilities={}
    confidence=answer.get("confidence") if isinstance(answer,dict) else None
    if not isinstance(confidence,(int,float)) or not 0 <= float(confidence) <= 1:
        confidence=probabilities.get(action) if isinstance(probabilities,dict) else None
    if not isinstance(confidence,(int,float)) or not 0 <= float(confidence) <= 1:
        raise LayaUnavailable("Laya returned a decision without valid confidence data.")
    confidence=round(float(confidence),4)
    reason=(f"Laya System One selected '{action}' with {confidence:.0%} confidence. "
            "The local decision endpoint returns typed choices and probabilities, not free-text reasoning.")
    return {"action":action,"reason":reason,"confidence":confidence,
            "probabilities":{key:round(float(value),6) for key,value in probabilities.items()
                             if key in allowed and isinstance(value,(int,float)) and 0 <= float(value) <= 1}}

async def _model_inventory() -> tuple[bool, str, str, str]:
    base, model, endpoint=_config()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response=await client.get(base+"/api/tags")
            response.raise_for_status()
            models=[item.get("name", "") for item in response.json().get("models", [])]
        installed=any(name == model for name in models)
        return True, model, endpoint, "" if installed else "Laya model is not installed in the configured local model service."
    except Exception:
        return False, model, endpoint, "Local Ollama service is not responding."

async def _call_laya(endpoint: str, state: str, questions: str,
                     transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    allowed=_allowed_actions(state)
    criteria={action:(f"Permitted action '{action}'. Choose this only when it best follows the state, "
                      "constraints, and decision instructions.") for action in allowed}
    instructions=(str(questions).strip()+" Choose exactly one action from the supplied criteria. "
                  "Do not invent or return any other action.")[:4000]
    _,model,_=_config()
    request_payload={"model":model,"state":state,"questions":{
        "action":{"type":"choice","instructions":instructions,"criteria":criteria}
    }}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0,connect=3.0),transport=transport) as client:
            response=await client.post(endpoint,json=request_payload)
        if response.status_code >= 400:
            detail=""
            try:
                body=response.json()
                detail=str(body.get("error","")) if isinstance(body,dict) else ""
            except (ValueError,TypeError):
                detail=""
            raise LayaUnavailable(f"Laya System One endpoint returned HTTP {response.status_code}"+
                                   (f": {detail[:220]}" if detail else "."))
        try:
            payload=response.json()
        except ValueError:
            raise LayaUnavailable("Laya returned a non-JSON System One response.") from None
        return _systemone_decision(payload,allowed)
    except LayaUnavailable:
        raise
    except httpx.TimeoutException:
        raise LayaUnavailable("Laya System One decision timed out.") from None
    except Exception as exc:
        raise LayaUnavailable("Could not reach Laya's System One endpoint: "+type(exc).__name__) from None

async def laya_status() -> dict[str, Any]:
    connected, model, endpoint, inventory_error=await _model_inventory()
    base, _, _=_config()
    if not connected:
        return {"service":"ollama", "connected":False, "model":model, "model_available":False, "decision_ready":False, "enabled":False, "decision_endpoint":endpoint, "reason":inventory_error}
    if inventory_error:
        return {"service":"ollama", "connected":True, "model":model, "model_available":False, "decision_ready":False, "enabled":False, "decision_endpoint":endpoint, "reason":inventory_error}
    probe_state=json.dumps({"stage":"connectivity_check", "allowed_actions":["ready","stop"], "rule":"This is only a health check. Choose ready if the local System One decision model responds correctly; otherwise choose stop."})
    try:
        decision=await _call_laya(endpoint, probe_state, "Is the Laya System One decision endpoint operational and responding with a valid typed decision? Choose ready only if it is.")
        if decision.get("action") != "ready" or not isinstance(decision.get("reason"), str):
            raise LayaUnavailable("Laya health check returned an invalid decision.")
        return {"service":"ollama", "connected":True, "model":model, "model_available":True, "decision_ready":True, "enabled":True, "decision_endpoint":endpoint, "reason":"Laya decision endpoint passed its live decision check."}
    except LayaUnavailable as exc:
        return {"service":"ollama", "connected":True, "model":model, "model_available":True, "decision_ready":False, "enabled":False, "decision_endpoint":endpoint, "reason":str(exc)}

async def request_decision(state: str, questions: str) -> dict[str, Any]:
    connected, model, endpoint, error=await _model_inventory()
    if not connected or error:
        raise LayaUnavailable(error or "Laya is unavailable.")
    decision=await _call_laya(endpoint, state, questions)
    return {"status":"received", "model":model, "response":decision}
