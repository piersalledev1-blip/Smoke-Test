import { invoke } from "@tauri-apps/api/core";
export type RunStatus = "queued" | "running" | "completed" | "completed_with_issues" | "failed" | "blocked";
export type RunRecord = {id:string;input_type:string;target:string;status:RunStatus;created_at:string;updated_at:string;summary?:string;findings_count?:number;report?:Record<string,unknown>};
export type Health = {status:string;version:string;browser_worker:boolean;keyring:boolean};
export type RunEvent = {id:number;occurred_at:string;phase:string;message:string;details:Record<string,unknown>};
const isDesktop=window.location.protocol==="tauri:"||window.location.hostname==="tauri.localhost";
const API=isDesktop?"http://127.0.0.1:8000/api":"/api";
async function request<T>(path:string,init?:RequestInit):Promise<T>{
 const response=await fetch(API+path,{...init,headers:{...(init?.body instanceof FormData?{}:{"Content-Type":"application/json"}),...init?.headers}});
 if(!response.ok){const data=await response.json().catch(()=>({detail:response.statusText}));throw new Error(data.detail||data.message||("Request failed ("+response.status+")"));}
 return response.json() as Promise<T>;
}
export async function restartLocalBackend(){return invoke("restart_backend");}
export const api={
 evidenceUrl:(runId:string,filename:string)=>API+"/runs/"+encodeURIComponent(runId)+"/evidence/"+encodeURIComponent(filename),
 localCopyUrl:(runId:string)=>API+"/runs/"+encodeURIComponent(runId)+"/local-copy/index.html",
 health:()=>request<Health>("/health"),
 runs:()=>request<RunRecord[]>("/runs"),
 run:(id:string)=>request<RunRecord>("/runs/"+id),
 runEvents:(id:string)=>request<RunEvent[]>("/runs/"+id+"/events"),
 repairRun:(id:string)=>request<RunRecord>("/runs/"+id+"/repair",{method:"POST"}),
 deleteRunImages:(id:string)=>request<any>("/runs/"+id+"/images",{method:"DELETE"}),
 deleteAllRunImages:()=>request<any>("/runs/images",{method:"DELETE"}),
 clearRuns:()=>request<any>("/runs",{method:"DELETE"}),
 createUrlRun:(url:string,instructions="")=>request<RunRecord>("/runs",{method:"POST",body:JSON.stringify({input_type:"url",target:url,mode:"visual",instructions})}),
 createLocalProject:(path:string)=>request<RunRecord>("/local-project",{method:"POST",body:JSON.stringify({path})}),
 upload:(file:File,inputType:"project"|"apk")=>{const body=new FormData();body.append("file",file);body.append("input_type",inputType);return request<RunRecord>("/uploads",{method:"POST",body});},
 settings:()=>request<any>("/settings"),
 usage:()=>request<any>("/usage"),
 orchestratorStatus:()=>request<any>("/orchestrator/status"),
 androidStatus:()=>request<any>("/android/status"),
 startAndroidAppium:()=>request<any>("/android/appium/start",{method:"POST"}),
 startAndroidEmulator:()=>request<any>("/android/emulator/start",{method:"POST"}),
 preflight:()=>request<any>("/settings/preflight"),
 saveSettings:(data:unknown)=>request<any>("/settings",{method:"PUT",body:JSON.stringify(data)}),
 verifyKey:(agent:string,provider:string,apiKey:string)=>request<any>("/providers/verify",{method:"POST",body:JSON.stringify({agent,provider,api_key:apiKey})}),
 verifyAgentTools:(agent:string)=>request<any>("/agents/"+agent+"/verify-tools",{method:"POST"}),
 saveKey:(agent:string,provider:string,apiKey:string)=>request<any>("/settings/keys",{method:"POST",body:JSON.stringify({agent,provider,api_key:apiKey})}),
 deleteKey:(agent:string,provider:string)=>request<any>("/settings/keys/"+agent+"/"+provider,{method:"DELETE"}),
 testProvider:(agent:string,provider:string,model:string)=>request<any>("/providers/test",{method:"POST",body:JSON.stringify({agent,provider,model})})
};
