# -*- coding: utf-8 -*-
"""用 Edge headless + CDP 驱动 Web 前端，验证交互并截图。

不依赖 playwright/selenium：直接用 websocket-client 说 CDP 协议。
"""

import base64
import json
import os
import subprocess
import time
import urllib.request

import websocket

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = "http://127.0.0.1:8000/"
PORT = 9333
OUT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "docs", "screenshots"))
os.makedirs(OUT_DIR, exist_ok=True)

profile = os.path.join(os.environ.get("TEMP", "."), "edge-cdp-agrigraph")

proc = subprocess.Popen(
    [
        EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
        "--remote-allow-origins=*", f"--remote-debugging-port={PORT}",
        f"--user-data-dir={profile}", "--window-size=1440,900", URL,
    ],
    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
)


def find_target():
    for _ in range(80):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=2) as r:
                for t in json.load(r):
                    if t.get("type") == "page" and "127.0.0.1:8000" in t.get("url", ""):
                        return t["webSocketDebuggerUrl"]
        except Exception:
            pass
        time.sleep(0.4)
    return None


ws_url = find_target()
if not ws_url:
    proc.kill()
    raise SystemExit("无法连接 DevTools")

ws = websocket.create_connection(ws_url, timeout=120, suppress_origin=True)
mid = 0


def send(method, params=None):
    global mid
    mid += 1
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == mid:
            if "error" in msg:
                raise RuntimeError(f"{method}: {msg['error']}")
            return msg.get("result", {})


def ev(expr, await_promise=False):
    r = send("Runtime.evaluate", {
        "expression": expr, "awaitPromise": await_promise,
        "returnByValue": True, "userGesture": True,
    })
    res = r.get("result", {})
    if res.get("subtype") == "error":
        raise RuntimeError(res.get("description", "JS error"))
    return res.get("value")


def shot(name):
    data = send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
    path = os.path.join(OUT_DIR, name)
    with open(path, "wb") as f:
        f.write(base64.b64decode(data["data"]))
    print(f"[shot] {path} ({os.path.getsize(path)} bytes)")


try:
    send("Page.enable")
    send("Runtime.enable")
    send("Emulation.setDeviceMetricsOverride",
         {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})

    # 捕获后续 JS 异常
    ev("window.__errs=[];window.addEventListener('error',e=>window.__errs.push(String(e.message)));"
       "window.addEventListener('unhandledrejection',e=>window.__errs.push(String(e.reason)))")

    # 等 boot 完成（图例 19 类 + 状态芯片加载出来）
    for _ in range(60):
        if ev("document.querySelectorAll('#legend .lg').length") == 19 and \
           ev("document.querySelectorAll('#statusChips .chip').length") >= 3:
            break
        time.sleep(0.25)

    print("boot ok, chips:", ev("document.querySelectorAll('#statusChips .chip').length"))
    print("chips text:", ev("document.querySelector('#statusChips').innerText.replace(/\\n/g,' | ')"))
    print("kg stats:", ev("document.querySelector('#statEnt').textContent + ' / ' + document.querySelector('#statTri').textContent"))

    # 1) 登录
    print("login:", ev(
        "(async()=>{document.getElementById('loginUser').value='admin';"
        "document.getElementById('loginPass').value='123456';"
        "await doLogin();return state.user + '/' + state.role;})()", True))
    time.sleep(0.8)
    print("conversations:", ev("state.conversations.length"))

    # 2) 提问（SSE）
    t0 = time.time()
    ev("(async()=>{document.getElementById('input').value="
       "'番茄晚疫病用什么药？安全间隔期多久？';await sendMessage();return 'done';})()", True)
    print(f"chat finished in {time.time()-t0:.1f}s")
    print("messages:", ev("document.querySelectorAll('#messages .msg').length"))
    print("panels(sources/kg/citation):", ev("document.querySelectorAll('#messages details.panel').length"))
    print("sources count:", ev("(document.querySelectorAll('#messages details.panel')[0]||{}).innerText.split('\\n')[0]"))
    print("subgraph nodes from state:", ev("state.lastSubgraph ? state.lastSubgraph.nodes.length : -1"))
    print("banner:", (ev("(document.querySelector('#messages .banner')||{innerText:''}).innerText") or "")[:160].replace("\n", " "))
    shot("web-chat.png")

    # 3) 图谱页：实体搜索 → 子图
    ev("switchView('graph')")
    time.sleep(0.5)
    print("entities found:", ev(
        "(async()=>{document.getElementById('entQuery').value='晚疫病';"
        "await searchEntities();return document.querySelectorAll('#entResults .entity-item').length;})()", True))
    print("canvas nodes:", ev(
        "(async()=>{document.querySelector('#entResults .entity-item').click();"
        "await loadSelectedSubgraph();return graph.nodes.length;})()", True))
    time.sleep(0.6)
    print("subgraph stat:", ev("document.querySelector('#statSub').textContent"))
    shot("web-graph.png")

    # 4) 知识库页
    ev("switchView('kb')")
    time.sleep(1.2)
    print("kb docs rows:", ev("document.querySelectorAll('#docTableWrap tbody tr').length"))
    print("kb stats:", (ev("document.querySelector('#kbStats').innerText") or "")[:120])
    ev("(async()=>{document.getElementById('kbQuery').value='晚疫病';await kbSearch();return 1;})()", True)
    time.sleep(0.4)
    print("kb search hits:", ev("document.querySelectorAll('#kbResults .src-item').length"))
    shot("web-kb.png")

    print("console errors:", ev("(window.__errs||[]).length"))
except Exception as exc:
    print("FAILED:", type(exc).__name__, exc)
    try:
        shot("web-error.png")
    except Exception:
        pass
finally:
    try:
        ws.close()
    except Exception:
        pass
    time.sleep(0.3)
    proc.kill()
