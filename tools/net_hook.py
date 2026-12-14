#!/usr/bin/env python3
"""在已运行的 Unity WebGL 子窗口安装只读 fetch/XHR 观察并收集事件。

包装函数只观察请求与响应，不改变 URL、请求体、响应内容或调用时序；不读取
Cookie/请求头。URL 只保留 origin+path，JSON 字段在 JS 端先脱敏，事件缓存在
页面内存中并由 Python 定期取走。不会自动点击游戏。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.cdp import CDP  # noqa: E402

INSTALL = r"""(() => {
  const f=document.getElementById('unityPlayer');
  if(!f || !f.contentWindow) return {ok:false,hint:'unityPlayer not found'};
  const w=f.contentWindow;
  if(w.__kyNetInstalled) return {ok:true,reused:true};
  const events=[];
  const KEY=/token|jwt|cookie|authorization|password|passwd|secret|session|account|user_?id|player_?id|role_?id|guid|device/i;
  const clean=u=>{try{const x=new URL(u,w.location.href);return x.origin+x.pathname}catch(e){return ''}};
  const scrub=(v,key='',depth=0)=>{
    if(depth>7) return '<max-depth>';
    if(KEY.test(key)) return '<redacted>';
    if(Array.isArray(v)) return v.slice(0,30).map(x=>scrub(x,key,depth+1));
    if(v && typeof v==='object'){
      const o={}; for(const [k,x] of Object.entries(v).slice(0,120)) o[k]=scrub(x,k,depth+1); return o;
    }
    if(typeof v==='string'){
      if(v.length>20000) return v.slice(0,20000)+'...<truncated>';
      if(v.split('.').length===3 && v.length>80) return '<jwt-like-redacted>';
      return v;
    }
    return v;
  };
  const parseText=text=>{
    if(typeof text!=='string' || !text) return null;
    try{return scrub(JSON.parse(text))}catch(e){return {text_preview:text.slice(0,300)}}
  };
  const push=e=>{e.ts=Date.now(); if(events.length>=300) events.shift(); events.push(e)};
  const originalFetch=w.fetch;
  if(typeof originalFetch==='function'){
    w.fetch=function(input,init){
      const url=clean(typeof input==='string'?input:(input&&input.url));
      const method=((init&&init.method)||(input&&input.method)||'GET').toUpperCase();
      let request=null;
      try{if(init&&typeof init.body==='string') request=parseText(init.body)}catch(e){}
      const started=performance.now();
      return originalFetch.apply(this,arguments).then(resp=>{
        try{
          const rec={kind:'fetch',url,method,status:resp.status,
                     duration_ms:Math.round(performance.now()-started),request};
          const ct=resp.headers&&resp.headers.get('content-type')||'';
          if(/json|text|protobuf|octet-stream/i.test(ct)){
            resp.clone().text().then(text=>{
              rec.response_bytes=text.length;
              rec.response=/json/i.test(ct)?parseText(text):{preview:text.slice(0,160)};
              push(rec);
            }).catch(err=>{rec.read_error=String(err).slice(0,120);push(rec)});
          }else push(rec);
        }catch(err){push({kind:'fetch',url,method,observe_error:String(err).slice(0,120)})}
        return resp;
      },err=>{
        push({kind:'fetch',url,method,error:String(err).slice(0,200),
              duration_ms:Math.round(performance.now()-started),request});
        throw err;
      });
    };
  }
  const XHR=w.XMLHttpRequest;
  if(XHR && XHR.prototype){
    const open=XHR.prototype.open, send=XHR.prototype.send;
    XHR.prototype.open=function(method,url){
      this.__kyMeta={kind:'xhr',method:String(method||'GET').toUpperCase(),url:clean(url)};
      return open.apply(this,arguments);
    };
    XHR.prototype.send=function(body){
      const meta=this.__kyMeta||(this.__kyMeta={kind:'xhr',method:'',url:''});
      try{if(typeof body==='string') meta.request=parseText(body)}catch(e){}
      this.addEventListener('loadend',()=>{
        let response=null;
        try{response=parseText(this.responseText)}catch(e){response={binary_or_unreadable:true}}
        push({...meta,status:this.status,response});
      },{once:true});
      return send.apply(this,arguments);
    };
  }
  w.__kyDrainNetEvents=()=>events.splice(0,events.length);
  w.__kyNetInstalled=true;
  return {ok:true,fetch:typeof originalFetch==='function',xhr:!!XHR};
})()"""

DRAIN = "(()=>{const f=document.getElementById('unityPlayer');return f&&f.contentWindow&&f.contentWindow.__kyDrainNetEvents?f.contentWindow.__kyDrainNetEvents():[]})()"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--seconds", type=float, default=60)
    args = ap.parse_args()
    with urllib.request.urlopen(f"http://127.0.0.1:{args.port}/json/list", timeout=5) as r:
        pages = json.load(r)
    page = next(t for t in pages if t.get("type") == "page" and "cloud_game" in t.get("url", ""))
    cdp = CDP(page["webSocketDebuggerUrl"], timeout=10)
    targets = cdp.call("Target.getTargets", {}, timeout=6).get("targetInfos", [])
    target = next(t for t in targets if t.get("type") == "iframe"
                  and "game_webgl.html" in t.get("url", "")
                  and "player" not in t.get("url", ""))
    sid = cdp.call("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True},
                   timeout=6)["sessionId"]
    installed = cdp.evaluate(INSTALL, session_id=sid, timeout=10)
    print("INSTALL", json.dumps(installed, ensure_ascii=False))
    if not (installed or {}).get("ok"):
        return 2
    outdir = ROOT / "logs" / "net-evidence"
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"hook_{datetime.now():%Y%m%d_%H%M%S}.jsonl"
    print("EVIDENCE", path)
    end = time.time() + args.seconds
    total = 0
    with path.open("a", encoding="utf-8") as f:
        while time.time() < end:
            try:
                events = cdp.evaluate(DRAIN, session_id=sid, timeout=5) or []
            except Exception as e:
                print("DRAIN_ERROR", type(e).__name__, str(e)[:160])
                break
            for event in events:
                total += 1
                event["python_ts"] = round(time.time(), 3)
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
                url = event.get("url", "")
                if not any(x in url for x in (".js", ".wasm", ".data", "cdn")):
                    print("EVENT", json.dumps(event, ensure_ascii=False)[:1600])
            f.flush()
            time.sleep(0.5)
    print("DONE events", total)
    cdp.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
