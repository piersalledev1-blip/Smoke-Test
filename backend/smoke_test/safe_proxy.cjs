// Per-session HTTP/CONNECT proxy. Upstream DNS is resolved once, every
// returned address is validated, and the socket connects to that pinned IP.
// Only standard web ports are allowed for public hosts. A local source server
// is the sole loopback exception and must match its exact HTTP origin.
const net=require("node:net"),dns=require("node:dns").promises;

function n4(ip){return ip.split(".").reduce((n,p)=>((n<<8)|Number(p))>>>0,0)>>>0}
function in4(ip,base,bits){const mask=bits===0?0:(0xffffffff<<(32-bits))>>>0;return(n4(ip)&mask)===(n4(base)&mask)}
function publicAddress(ip){
  const version=net.isIP(ip);
  if(version===4){
    const blocks=[["0.0.0.0",8],["10.0.0.0",8],["100.64.0.0",10],["127.0.0.0",8],["169.254.0.0",16],["172.16.0.0",12],["192.0.0.0",24],["192.0.2.0",24],["192.168.0.0",16],["198.18.0.0",15],["198.51.100.0",24],["203.0.113.0",24],["224.0.0.0",4],["240.0.0.0",4]];
    return !blocks.some(([base,bits])=>in4(ip,base,bits));
  }
  if(version===6){
    const value=ip.toLowerCase();
    if(value.startsWith("::ffff:")){const mapped=value.slice(7);if(net.isIP(mapped)===4)return publicAddress(mapped)}
    // Only globally routable unicast IPv6 (2000::/3) is accepted.
    return value.startsWith("2")||value.startsWith("3");
  }
  return false;
}
function normalizeHost(host){return host.replace(/^\[|\]$/g,"").toLowerCase()}
function localOrigin(){
  try {
    const raw=process.env.SMOKE_TEST_LOCAL_ORIGIN||"";
    const url=new URL(raw);
    if(url.protocol!=="http:"||!["localhost","127.0.0.1","::1"].includes(normalizeHost(url.hostname)))return null;
    return url.origin;
  } catch(_){return null}
}
function localAllowed(host,port,scheme){
  if(scheme!=="http:")return false;
  const allowed=localOrigin();
  if(!allowed)return false;
  try{return new URL(allowed).origin===new URL("http://"+(net.isIP(host)===6?"["+host+"]":host)+":"+port).origin}catch(_){return false}
}
async function resolvePinned(host,port,scheme){
  const name=normalizeHost(host);
  if(localAllowed(name,port,scheme)){
    return {address:name,family:net.isIP(name)||4,local:true};
  }
  if(!((scheme==="https:"&&port===443)||(scheme==="http:"&&port===80)))throw new Error("Non-standard upstream ports are blocked.");
  if(net.isIP(name)){
    if(!publicAddress(name))throw new Error("Blocked non-public upstream address.");
    return {address:name,family:net.isIP(name),local:false};
  }
  let records;
  try{records=await dns.lookup(name,{all:true,verbatim:true})}catch(_){throw new Error("Upstream host could not be resolved.")}
  if(!records.length||records.some(record=>!publicAddress(record.address)))throw new Error("Upstream host resolves to a non-public address.");
  return {address:records[0].address,family:records[0].family,local:false};
}
function splitAuthority(authority,defaultPort){
  const value=authority.trim();
  const match=/^\[([^\]]+)\](?::(\d+))?$/.exec(value)||/^([^:]+)(?::(\d+))?$/.exec(value);
  if(!match)throw new Error("Invalid proxy target.");
  return {host:match[1],port:Number(match[2]||defaultPort)};
}
function upstreamSocket(pinned,port){
  return new Promise((resolve,reject)=>{
    const socket=net.connect({host:pinned.address,port,family:pinned.family});
    socket.once("connect",()=>resolve(socket));
    socket.once("error",reject);
  });
}
async function createPinnedProxy(){
  const server=net.createServer(socket=>{
    socket.on("error",()=>socket.destroy());
    let buffered=Buffer.alloc(0),handled=false;
    const handle=async chunk=>{
      buffered=Buffer.concat([buffered,chunk]);
      const end=buffered.indexOf("\r\n");
      if(end<0){if(buffered.length>64*1024)socket.destroy();return}
      if(handled)return;
      handled=true;
      socket.removeAllListeners("data");
      const requestLine=buffered.subarray(0,end).toString("latin1");
      const rest=buffered.subarray(end+2);
      try{
        if(requestLine.startsWith("CONNECT ")){
          const authority=requestLine.slice(8).split(" ")[0];
          const {host,port}=splitAuthority(authority,443);
          const pinned=await resolvePinned(host,port,"https:");
          const upstream=await upstreamSocket(pinned,port);
          socket.write("HTTP/1.1 200 Connection Established\r\n\r\n");
          socket.pipe(upstream);upstream.pipe(socket);
          socket.on("close",()=>upstream.destroy());upstream.on("close",()=>socket.destroy());upstream.on("error",()=>socket.destroy());
          return;
        }
        const match=/^([A-Z]+)\s+(https?:\/\/[^\s]+)\s+HTTP\/\d\.\d$/i.exec(requestLine);
        if(!match)throw new Error("Unsupported proxy request.");
        const [,method,rawUrl]=match,url=new URL(rawUrl);
        const {host,port}=splitAuthority(url.host,url.protocol==="https:"?443:80);
        if(port===443&&url.protocol!=="https:"||port===80&&url.protocol!=="http:")throw new Error("Invalid upstream scheme and port.");
        const pinned=await resolvePinned(host,port,url.protocol);
        const upstream=await upstreamSocket(pinned,port);
        const restText=rest.toString("latin1");
        upstream.write(method+" "+(url.pathname||"/")+url.search+" HTTP/1.1\r\n"+restText);
        socket.pipe(upstream);upstream.pipe(socket);
        socket.on("close",()=>upstream.destroy());upstream.on("close",()=>socket.destroy());upstream.on("error",()=>socket.destroy());
      }catch(_){
        try{socket.end("HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n")}catch(__){}
      }
    };
    socket.on("data",chunk=>{handle(chunk).catch(()=>socket.destroy())});
  });
  await new Promise((resolve,reject)=>{server.once("error",reject);server.listen(0,"127.0.0.1",resolve)});
  const port=server.address().port;
  return {server:"http://127.0.0.1:"+port,close:()=>new Promise(resolve=>server.close(()=>resolve()))};
}
module.exports={createPinnedProxy,publicAddress};
