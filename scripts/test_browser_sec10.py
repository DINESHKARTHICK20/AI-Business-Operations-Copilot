#!/usr/bin/env python3
"""
Real Chromium Browser Automated Verification for SEC-10 (Strictly Isolated)
AI Business Operations Copilot
"""

import asyncio
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.isolated_test_env import (
    activate_isolated_mysql_env,
    assert_isolated_engine,
    cleanup_isolated_users,
    cleanup_new_rate_limit_keys,
    isolated_frontend_server,
    sanitize_test_base_url,
    snapshot_rate_limit_keys,
)

activate_isolated_mysql_env(verify_live=True, verbose=True)

from sqlalchemy import text
from backend.database import engine, is_mysql_mode

assert is_mysql_mode(), "ISOLATION ABORT: Isolated MySQL mode required on bizops_test."
assert_isolated_engine(engine)

EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def find_browser():
    for p in EDGE_PATHS:
        if os.path.exists(p):
            return p
    raise RuntimeError("No Chromium/Edge browser binary found.")


async def run_browser_verification():
    assert_isolated_engine(engine)
    pre_rate_keys = snapshot_rate_limit_keys(engine)
    created_user_ids = []
    browser_bin = find_browser()
    print(f"[browser] Using Chromium browser: {browser_bin}")

    temp_dir = tempfile.mkdtemp(prefix="bizops_browser_")
    debug_port = 9222

    with isolated_frontend_server(frontend_port=5184, backend_port=8106) as raw_base_url:
        target_url = sanitize_test_base_url(raw_base_url)
        cmd = [
            browser_bin,
            "--headless=new",
            f"--remote-debugging-port={debug_port}",
            f"--user-data-dir={temp_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-fre",
            "--inprivate",
            "--disable-features=msFirstRunExperience,msEdgeWelcomePage",
            "--disable-background-networking",
            "--disable-sync",
            "--disable-translate",
            f"{target_url}/",
        ]

        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"[browser] Launched headless Chromium (PID {proc.pid}) on port {debug_port} against {target_url}...")

        import websockets

        try:
            ws_url = None
            for _ in range(25):
                await asyncio.sleep(0.4)
                try:
                    req = urllib.request.Request(f"http://127.0.0.1:{debug_port}/json")
                    with urllib.request.urlopen(req, timeout=1) as resp:
                        data = json.loads(resp.read().decode())
                        if data:
                            for target in data:
                                if target.get("type") == "page" and "5184" in target.get("url", ""):
                                    ws_url = target.get("webSocketDebuggerUrl")
                                    break
                            if not ws_url:
                                for target in data:
                                    if target.get("type") == "page":
                                        ws_url = target.get("webSocketDebuggerUrl")
                                        break
                            if ws_url:
                                break
                except Exception:
                    pass

            if not ws_url:
                raise RuntimeError("Failed to connect to Chromium CDP endpoint within timeout.")

            print(f"[browser] CDP WebSocket target found: {ws_url}")

            console_logs = []
            csp_violations = []
            network_errors = []
            msg_id = 0

            async with websockets.connect(ws_url) as ws:
                async def send(method, params=None):
                    nonlocal msg_id
                    msg_id += 1
                    payload = {"id": msg_id, "method": method, "params": params or {}}
                    await ws.send(json.dumps(payload))
                    return msg_id

                async def wait_for_response(req_id, timeout=10.0):
                    start = time.time()
                    while time.time() - start < timeout:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                            msg = json.loads(raw)
                            method = msg.get("method", "")
                            if method == "Console.messageAdded":
                                t = msg.get("params", {}).get("message", {}).get("text", "")
                                console_logs.append(t)
                                if "content security policy" in t.lower() or "csp" in t.lower() or "violation" in t.lower():
                                    csp_violations.append(t)
                            elif method == "Log.entryAdded":
                                entry = msg.get("params", {}).get("entry", {})
                                log_text = entry.get("text", "")
                                console_logs.append(log_text)
                                if "content security policy" in log_text.lower() or "csp" in log_text.lower() or "violation" in log_text.lower():
                                    csp_violations.append(log_text)
                            elif method == "Network.loadingFailed":
                                err = msg.get("params", {}).get("errorText", "")
                                if "blocked" in err.lower():
                                    network_errors.append(err)

                            if msg.get("id") == req_id:
                                return msg.get("result", {})
                        except asyncio.TimeoutError:
                            pass
                    return {}

                async def eval_js(expression):
                    rid = await send("Runtime.evaluate", {
                        "expression": expression,
                        "returnByValue": True,
                        "awaitPromise": True,
                    })
                    res = await wait_for_response(rid)
                    return res.get("result", {}).get("value")

                await send("Page.enable")
                await send("Console.enable")
                await send("Log.enable")
                await send("Network.enable")
                await asyncio.sleep(0.5)

                print(f"[browser] Navigating to {target_url}/...")
                nav_id = await send("Page.navigate", {"url": f"{target_url}/"})
                await wait_for_response(nav_id, timeout=8.0)

                title = ""
                for _ in range(20):
                    await asyncio.sleep(0.5)
                    title = await eval_js("document.title")
                    if title and "AI Business Operations Copilot" in str(title):
                        break
                print(f"[browser] Page title: '{title}'")
                assert "AI Business Operations Copilot" in str(title), f"Unexpected title: {title}"

                disp_email = f"sec10_br_{secrets.token_hex(6)}@disposable.local"
                disp_pw = f"K9#vQ4${secrets.token_urlsafe(12)}!7"

                print("[browser] Registering & logging into isolated disposable account...")
                reg_uid = await eval_js(f"""
                    (async () => {{
                        const csrf = (await (await fetch('/api/auth/csrf')).json()).csrf_token;
                        const regRes = await fetch('/api/auth/register', {{
                            method: 'POST',
                            headers: {{ 'Content-Type': 'application/json', 'X-CSRF-Token': csrf }},
                            body: JSON.stringify({{ name: 'Browser Operator', email: '{disp_email}', password: '{disp_pw}', company: 'Omega Corp' }})
                        }});
                        const regData = await regRes.json();
                        const loginCsrf = (await (await fetch('/api/auth/csrf')).json()).csrf_token;
                        await fetch('/api/auth/login', {{
                            method: 'POST',
                            headers: {{ 'Content-Type': 'application/json', 'X-CSRF-Token': loginCsrf }},
                            body: JSON.stringify({{ email: '{disp_email}', password: '{disp_pw}' }})
                        }});
                        return regData?.user?.id || null;
                    }})()
                """)
                if reg_uid:
                    created_user_ids.append(int(reg_uid))
                await send("Page.navigate", {"url": f"{target_url}/dashboard"})
                await asyncio.sleep(2.0)

                dashboard_loaded = await eval_js("""
                    Boolean(
                        document.querySelector('main') ||
                        document.body.innerText.includes('Monthly Revenue') ||
                        document.body.innerText.includes('Active Customers')
                    )
                """)
                print(f"[browser] Dashboard loaded successfully: {dashboard_loaded}")

                for tab in ("Customers", "Inventory", "Invoices", "Employees", "Profit Analyzer", "AI Copilot", "Settings"):
                    res = await eval_js(f"""
                        (() => {{
                            const links = Array.from(document.querySelectorAll('button, a, nav *'));
                            const target = links.find(el => el.textContent && el.textContent.trim() === '{tab}');
                            if (target) {{
                                target.click();
                                return true;
                            }}
                            return false;
                        }})()
                    """)
                    await asyncio.sleep(0.8)
                    page_text = await eval_js(f"document.body.innerText.includes('{tab}')")
                    print(f"          Tab '{tab}' clicked: {res}, verified on screen: {page_text}")

                print("-" * 60)
                print(f"[browser] Total console messages recorded: {len(console_logs)}")
                print(f"[browser] Content Security Policy (CSP) violations: {len(csp_violations)}")
                print(f"[browser] Network errors/blocks: {len(network_errors)}")
                print("-" * 60)

                assert len(csp_violations) == 0, f"Found {len(csp_violations)} CSP violations in browser!"
                print("[browser] SUCCESS: Zero CSP violations detected!")
        finally:
            try:
                proc.kill()
                proc.wait(timeout=2)
            except Exception:
                pass
            cleanup_isolated_users(engine, created_user_ids)
            cleanup_new_rate_limit_keys(engine, pre_rate_keys)


if __name__ == "__main__":
    asyncio.run(run_browser_verification())
