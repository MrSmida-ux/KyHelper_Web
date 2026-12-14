#!/usr/bin/env python3
"""附加到现有 Unity WebSocket，只读收集收发帧的长度与有限帧头。

通过 Runtime.queryObjects 找到游戏 WebSocket，不覆盖发送函数、不发送数据。
接收方向使用 addEventListener；发送方向仅包装 send 作被动观测，参数原样传递。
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

INSTALL = r"""function(){
  window.__kyWsEvents=window.__kyWsEvents||[];
  const push=e=>{e.ts=Date.now();window.__kyWsEvents.push(e);
    if(window.__kyWsEvents.length>=600)window.__kyWsEvents.shift();};
  const snapshot=(d,dir)=>{
    const rec={dir};
    try{
      if(typeof d==='string'){rec.kind='text';rec.bytes=d.length;rec.text=d.slice(0,1000)}
      else if(d instanceof ArrayBuffer){rec.kind='binary';rec.bytes=d.byteLength;
        const n=Math.min(128,d.byteLength);
        rec.hex=Array.from(new Uint8Array(d.slice(0,n))).map(x=>x.toString(16).padStart(2,'0')).join('');}
      else if(ArrayBuffer.isView(d)){rec.kind='binary';rec.bytes=d.byteLength;
        const n=Math.min(128,d.byteLength);
        rec.hex=Array.from(new Uint8Array(d.buffer,d.byteOffset,n)).map(x=>x.toString(16).padStart(2,'0')).join('');}
      else if(d&&typeof d.size==='number'){rec.kind='blob';rec.bytes=d.size;}
      else rec.kind=Object.prototype.toString.call(d);
    }catch(e){rec.error=String(e).slice(0,120)}
    return rec;
  };
  const out=[];
  for(const s of Array.from(this)){
    out.push({url:String(s.url).split('?')[0],state:s.readyState});
    if(s.readyState!==1 || s.__kyWsHook) continue;
    s.__kyWsHook=true;
    s.addEventListener('message',ev=>push(snapshot(ev.data,'recv')));
    const send=s.send;
    s.send=function(data){try{push(snapshot(data,'sent'))}catch(e){}
      return send.apply(this,arguments);};
  }
  return out;
}"""

DRAIN = r"""(()=>{const a=window.__kyWsEvents||[];const b=a.splice(0,a.length);return b})()"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--seconds", type=float, default=90)
    args = ap.parse_args()
    pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{args.port}/json/list", timeout=5))
    page = next(t for t in pages if t.get("type") == "page" and "cloud_game" in t.get("url", ""))
    cdp = CDP(page["webSocketDebuggerUrl"], timeout=10)
    tree = cdp.call("Target.getTargets", {}, timeout=6).get("targetInfos", [])
    target = next(t for t in tree if t.get("type") == "iframe"
                  and "game_webgl.html" in t.get("url", "")
                  and "player" not in t.get("url", ""))
    sid = cdp.call("Target.attachToTarget", {"targetId": target["targetId"], "flatten": True},
                   timeout=6)["sessionId"]
    cdp.call("Runtime.enable", session_id=sid, timeout=6)
    time.sleep(0.5)
    contexts = []
    for ev in cdp.take_events("Runtime.executionContextCreated", limit=100):
        c = ev.get("params", {}).get("context", {})
        if c.get("origin", "").endswith("cloudfront.net"):
            contexts.append(c["id"])
    installed = []
    for cid in contexts:
        try:
            r = cdp.call("Runtime.evaluate", {"expression": "WebSocket.prototype",
                                              "contextId": cid, "returnByValue": False},
                         session_id=sid, timeout=6)
            oid = r.get("result", {}).get("objectId")
            if not oid:
                continue
            q = cdp.call("Runtime.queryObjects", {"prototypeObjectId": oid},
                         session_id=sid, timeout=6)
            arr = q.get("objects", {}).get("objectId")
            if not arr:
                continue
            r = cdp.call("Runtime.callFunctionOn", {"objectId": arr,
                                                    "functionDeclaration": INSTALL,
                                                    "returnByValue": True},
                         session_id=sid, timeout=8)
            value = r.get("result", {}).get("value") or []
            if value:
                installed.append({"context": cid, "sockets": value})
        except Exception as e:
            print("CTX_ERR", cid, str(e)[:140])
    print("INSTALLED", json.dumps(installed, ensure_ascii=False))
    outdir = ROOT / "logs" / "net-evidence"
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"ws_{datetime.now():%Y%m%d_%H%M%S}.jsonl"
    print("EVIDENCE", path)
    total = 0
    end = time.time() + args.seconds
    with path.open("a", encoding="utf-8") as f:
        while time.time() < end:
            for cid in contexts:
                try:
                    r = cdp.call("Runtime.evaluate", {"expression": DRAIN, "contextId": cid,
                                                      "returnByValue": True},
                                 session_id=sid, timeout=5)
                    events = r.get("result", {}).get("value") or []
                except Exception:
                    continue
                for event in events:
                    total += 1
                    f.write(json.dumps({"context": cid, **event}, ensure_ascii=False) + "\n")
                    print("FRAME", json.dumps(event, ensure_ascii=False)[:800])
            f.flush()
            time.sleep(0.4)
    print("DONE", total)
    cdp.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
