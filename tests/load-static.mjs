import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
import {performance} from 'node:perf_hooks';
import {resolve,sep} from 'node:path';
import assert from 'node:assert/strict';
const root=resolve('prototype');
const paths=['index.html','destinations.html','destination.html','planner.html','journey.html','glass.css'];
const assets=new Map(await Promise.all(paths.map(async p=>[p,await readFile(resolve(root,p))])));
const server=createServer((req,res)=>{const p=new URL(req.url,'http://localhost').pathname.slice(1)||'index.html';const b=assets.get(p);res.writeHead(b?200:404);res.end(b||'Not found')});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
try {
for(const n of [100,200]){
 const start=performance.now(),cpu=process.cpuUsage(),rss=process.memoryUsage().rss;
 const results=await Promise.all(Array.from({length:n},async (_,i)=>{const t=performance.now();try{const p=paths[i%paths.length];const response=await fetch('http://127.0.0.1:'+server.address().port+'/'+p);const b=Buffer.from(await response.arrayBuffer());return {ms:performance.now()-t,ok:response.ok&&b.equals(assets.get(p))}}catch{return {ms:performance.now()-t,ok:false}}}));
 const times=results.map(x=>x.ms).sort((a,b)=>a-b);const errors=results.filter(x=>!x.ok).length;
 console.log(JSON.stringify({scenario:'isolated static HTTP burst',concurrency:n,errors,p95_ms:Math.round(times[Math.ceil(n*.95)-1]),elapsed_ms:Math.round(performance.now()-start),cpu_ms:(process.cpuUsage(cpu).user+process.cpuUsage(cpu).system)/1000,rss_before_mb:rss/1048576,rss_after_mb:process.memoryUsage().rss/1048576}));
 assert.equal(errors,0);
}
const planner=assets.get('planner.html').toString();const script=planner.match(/<script>([\s\S]*?)<\/script>/)[1];const kb=script.slice(script.indexOf('const kb='),script.indexOf('const $='));const title=script.slice(script.indexOf('const title='),script.indexOf("document.querySelectorAll('.examples"));
const generate=script.slice(script.indexOf('function generate('),script.indexOf("$('form').onsubmit"));
const fn=new Function(kb+title+generate+';return generate')();
for(const n of [100,200]){const times=[];const start=performance.now();for(let i=0;i<n;i++){const t=performance.now();const trip=fn('3N Hanoi + 1N Ha Long Bay + 3N Da Nang for 2 adults');assert.equal(trip.rows.length,8);times.push(performance.now()-t)}times.sort((a,b)=>a-b);console.log(JSON.stringify({scenario:'client planner CPU microbenchmark, sequential isolated calls',calls:n,errors:0,p95_ms:times[Math.ceil(n*.95)-1],elapsed_ms:performance.now()-start}));}
assert.throws(()=>fn('61N Hanoi'));
} finally {server.closeAllConnections();await new Promise(r=>server.close(r))}
