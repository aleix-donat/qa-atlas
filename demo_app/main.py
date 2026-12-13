"""ShopLite - a synthetic demo storefront with switchable defects.

This application exists ONLY as a safe target for QA Atlas. All data is
synthetic, nothing leaves the process, and no payment provider is contacted.
"""

from __future__ import annotations

import asyncio
import itertools
import time
from collections import deque
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

app = FastAPI(title="ShopLite demo", docs_url=None, redoc_url=None)

DEFECTS: dict[str, dict[str, Any]] = {
    "broken_api_response": {"on": False, "desc": "/api/products returns malformed JSON shape (items key missing)"},
    "incorrect_validation": {"on": False, "desc": "Registration accepts invalid e-mail addresses"},
    "missing_ui_element": {"on": False, "desc": "Checkout page omits the Place order button"},
    "broken_navigation": {"on": False, "desc": "Cart link in the header points to a non-existent route"},
    "slow_endpoint": {"on": False, "desc": "/api/products takes ~2.5s to respond"},
    "intermittent_failure": {"on": False, "desc": "Every 3rd call to /api/cart fails with 503"},
    "accessibility_issue": {"on": False, "desc": "Search input loses its label; product images lose alt text"},
    "visual_regression": {"on": False, "desc": "Header layout and primary button colour change"},
    "invalid_data": {"on": False, "desc": "A product is served with a negative price"},
    "backend_exception": {"on": False, "desc": "/api/checkout raises an unhandled exception"},
}

PRODUCTS = [
    {"id": 1, "name": "Trail Backpack 30L", "price": 79.0, "stock": 12},
    {"id": 2, "name": "Insulated Bottle", "price": 24.5, "stock": 40},
    {"id": 3, "name": "Merino Socks", "price": 15.0, "stock": 100},
    {"id": 4, "name": "Headlamp Pro", "price": 49.9, "stock": 7},
    {"id": 5, "name": "Camp Stove", "price": 62.0, "stock": 0},
    {"id": 6, "name": "Rain Shell Jacket", "price": 120.0, "stock": 9},
]

USERS: dict[str, dict[str, str]] = {}
CARTS: dict[str, list[int]] = {}
LOGS: deque[dict[str, Any]] = deque(maxlen=500)
_cart_counter = itertools.count(1)


def log(level: str, msg: str, **extra: Any) -> None:
    LOGS.append({"ts": time.time(), "level": level, "msg": msg, **extra})


def on(name: str) -> bool:
    return bool(DEFECTS[name]["on"])


@app.middleware("http")
async def session_cookie(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Each browser session gets its own cart; cookie-less API clients share the empty 'anon' cart."""
    response = await call_next(request)
    if "cid" not in request.cookies and response.headers.get("content-type", "").startswith("text/html"):
        response.set_cookie("cid", f"c{next(_cart_counter)}-{int(time.time() * 1000)}", httponly=True, samesite="lax")
    return response


# ---------------------------------------------------------------- control API
@app.get("/__control/defects")
def get_defects() -> dict[str, Any]:
    return {k: dict(v) for k, v in DEFECTS.items()}


@app.post("/__control/defects/{name}")
async def set_defect(name: str, request: Request) -> JSONResponse:
    if name not in DEFECTS:
        return JSONResponse({"error": "unknown defect"}, status_code=404)
    body = await request.json()
    DEFECTS[name]["on"] = bool(body.get("on"))
    log("INFO", f"defect {name} set to {DEFECTS[name]['on']}")
    return JSONResponse({name: DEFECTS[name]})


@app.post("/__control/reset")
def reset() -> dict[str, str]:
    for d in DEFECTS.values():
        d["on"] = False
    USERS.clear()
    CARTS.clear()
    LOGS.clear()
    _cart_counter.__init__(1)  # type: ignore[misc]
    return {"status": "reset"}


@app.get("/__control/logs")
def get_logs(since: float = 0.0) -> list[dict[str, Any]]:
    return [entry for entry in LOGS if entry["ts"] > since]


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# -------------------------------------------------------------------- JSON API
@app.get("/api/products")
async def products(q: str = "") -> Any:
    if on("slow_endpoint"):
        await asyncio.sleep(2.5)
    items = [dict(p) for p in PRODUCTS if q.lower() in p["name"].lower()]
    if on("invalid_data") and items:
        items[0]["price"] = -1.0
        log("WARN", "serving product with negative price", product=items[0]["id"])
    if on("broken_api_response"):
        log("ERROR", "products serializer produced legacy shape")
        return {"results": items}
    return {"items": items}


@app.post("/api/register")
async def register(request: Request) -> JSONResponse:
    body = await request.json()
    email, pw = str(body.get("email", "")), str(body.get("password", ""))
    if not on("incorrect_validation") and ("@" not in email or "." not in email.split("@")[-1]):
        return JSONResponse({"error": "invalid email"}, status_code=422)
    if len(pw) < 8:
        return JSONResponse({"error": "password too short"}, status_code=422)
    if email in USERS:
        return JSONResponse({"error": "email already registered"}, status_code=409)
    USERS[email] = {"password": pw, "name": email.split("@")[0]}
    log("INFO", "user registered")
    return JSONResponse({"status": "registered"}, status_code=201)


@app.post("/api/login")
async def login(request: Request) -> JSONResponse:
    body = await request.json()
    user = USERS.get(str(body.get("email")))
    if not user or user["password"] != body.get("password"):
        return JSONResponse({"error": "invalid credentials"}, status_code=401)
    return JSONResponse({"token": "demo-" + str(body["email"]), "name": user["name"]})


def _cid(request: Request) -> str:
    return request.cookies.get("cid") or "anon"


@app.get("/api/cart")
def get_cart(request: Request) -> JSONResponse:
    n = next(_cart_counter)
    if on("intermittent_failure") and n % 3 == 0:
        log("ERROR", "cart backend timeout", call=n)
        return JSONResponse({"error": "upstream unavailable"}, status_code=503)
    ids = CARTS.get(_cid(request), [])
    items = [p for p in PRODUCTS if p["id"] in ids]
    return JSONResponse({"items": items, "total": round(sum(p["price"] for p in items), 2)})


@app.post("/api/cart/{product_id}")
def add_cart(product_id: int, request: Request) -> JSONResponse:
    if not any(p["id"] == product_id for p in PRODUCTS):
        return JSONResponse({"error": "no such product"}, status_code=404)
    CARTS.setdefault(_cid(request), []).append(product_id)
    return JSONResponse({"status": "added"}, status_code=201)


@app.post("/api/checkout")
def checkout(request: Request) -> JSONResponse:
    if on("backend_exception"):
        log("ERROR", "checkout failed: KeyError 'payment_token'", trace="KeyError: 'payment_token' in orders.py:88")
        raise RuntimeError("unhandled payment_token lookup")  # surfaces as HTTP 500
    if not CARTS.get(_cid(request)):
        return JSONResponse({"error": "cart empty"}, status_code=400)
    CARTS[_cid(request)] = []
    return JSONResponse({"status": "order simulated", "order_id": "SIM-0001"})


@app.get("/api/profile")
def profile(request: Request) -> JSONResponse:
    auth = request.headers.get("authorization", "")
    if not auth.startswith("Bearer demo-"):
        return JSONResponse({"error": "unauthenticated"}, status_code=401)
    email = auth.removeprefix("Bearer demo-")
    user = USERS.get(email)
    if not user:
        return JSONResponse({"error": "unknown user"}, status_code=404)
    return JSONResponse({"email": email, "name": user["name"]})


@app.exception_handler(RuntimeError)
async def runtime_error_handler(request: Request, exc: RuntimeError) -> JSONResponse:
    return JSONResponse({"error": "internal server error"}, status_code=500)


# ------------------------------------------------------------------------ HTML
def layout(title: str, body: str) -> HTMLResponse:
    vr = on("visual_regression")
    cart_href = "/cartt" if on("broken_navigation") else "/cart"
    css = """
    body{font-family:system-ui,sans-serif;margin:0;color:#222}
    header{display:flex;gap:16px;align-items:center;padding:12px 24px;background:#1f2a44;color:#fff}
    header a{color:#fff;text-decoration:none}
    main{padding:24px;max-width:860px}
    button{padding:8px 14px;border:0;border-radius:4px;background:%s;color:#fff;cursor:pointer}
    input{padding:6px;margin:4px 0}
    .card{border:1px solid #ccd;padding:10px;margin:8px 0;border-radius:6px}
    .err{color:#b00020}
    """ % ("#e11d48" if vr else "#2563eb")
    if vr:
        css += "header{flex-direction:column;align-items:flex-end;padding:40px 8px}main{padding:4px;margin-left:120px}"
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title} - ShopLite</title>
<style>{css}</style></head><body>
<header><strong>ShopLite</strong>
<a href="/">Home</a><a href="/products">Products</a><a href="{cart_href}">Cart</a>
<a href="/login">Login</a><a href="/register">Register</a><a href="/profile">Profile</a></header>
<main>{body}</main></body></html>"""
    return HTMLResponse(html)


@app.get("/", response_class=HTMLResponse)
def home() -> HTMLResponse:
    return layout(
        "Home",
        '<h1>Welcome to ShopLite</h1><p>A synthetic demo shop for QA Atlas.</p><p><a href="/products">Browse products</a></p>',
    )


@app.get("/products", response_class=HTMLResponse)
def products_page() -> HTMLResponse:
    a11y = on("accessibility_issue")
    label = "" if a11y else '<label for="q">Search products</label><br>'
    img = (
        '<img src="/static-pixel.svg" width="24" height="24">'
        if a11y
        else '<img src="/static-pixel.svg" width="24" height="24" alt="">'
    )
    ph = "" if a11y else ' placeholder="search"'
    body = f"""<h1>Products</h1><div id="banner">{img}</div>{label}<input id="q" type="text"{ph}>
<button id="search-btn">Search</button><p id="status" role="status"></p><div id="list"></div>
<script>
async function load(){{
  const q=document.getElementById('q').value;
  const r=await fetch('/api/products?q='+encodeURIComponent(q));
  const d=await r.json();
  const list=document.getElementById('list');
  if(!d.items){{document.getElementById('status').textContent='Could not load products';
    document.getElementById('status').className='err';return;}}
  list.innerHTML=d.items.map(p=>`<div class="card" data-testid="product-${{p.id}}"><b>${{p.name}}</b>
   <span class="price">$${{p.price.toFixed(2)}}</span> <button data-add="${{p.id}}">Add to cart</button></div>`).join('');
  document.querySelectorAll('[data-add]').forEach(b=>b.onclick=async()=>{{
    await fetch('/api/cart/'+b.dataset.add,{{method:'POST'}});
    document.getElementById('status').textContent='Added to cart';}});
}}
document.getElementById('search-btn').onclick=load;load();
</script>"""
    return layout("Products", body)


@app.get("/cart", response_class=HTMLResponse)
def cart_page() -> HTMLResponse:
    body = """<h1>Your cart</h1><div id="cart">Loading...</div><p id="status" role="alert"></p>
<a href="/checkout">Go to checkout</a>
<script>fetch('/api/cart').then(async r=>{
 if(!r.ok){document.getElementById('status').textContent='Cart unavailable ('+r.status+')';
  document.getElementById('cart').textContent='';return;}
 const d=await r.json();
 document.getElementById('cart').innerHTML=d.items.map(i=>`<div class="card">${i.name} - $${i.price}</div>`).join('')
  +`<p>Total: $<span id="total">${d.total}</span></p>`;});</script>"""
    return layout("Cart", body)


@app.get("/checkout", response_class=HTMLResponse)
def checkout_page() -> HTMLResponse:
    btn = "" if on("missing_ui_element") else '<button id="place-order">Place order</button>'
    body = f"""<h1>Checkout (simulated)</h1><p>No real payment is taken.</p>{btn}
<p id="result" role="status"></p>
<script>const b=document.getElementById('place-order');
if(b)b.onclick=async()=>{{const r=await fetch('/api/checkout',{{method:'POST'}});
const d=await r.json();document.getElementById('result').textContent=r.ok?('Order '+d.order_id+' simulated'):('Error: '+d.error);}};</script>"""
    return layout("Checkout", body)


@app.get("/register", response_class=HTMLResponse)
def register_page() -> HTMLResponse:
    body = """<h1>Register</h1><form id="f"><label for="email">Email</label><br><input id="email" name="email"><br>
<label for="password">Password</label><br><input id="password" name="password" type="password"><br>
<button type="submit">Create account</button></form><p id="msg" role="status"></p>
<script>document.getElementById('f').onsubmit=async e=>{e.preventDefault();
const r=await fetch('/api/register',{method:'POST',headers:{'content-type':'application/json'},
body:JSON.stringify({email:email.value,password:password.value})});const d=await r.json();
msg.textContent=r.ok?'Registered':('Error: '+d.error);};</script>"""
    return layout("Register", body)


@app.get("/login", response_class=HTMLResponse)
def login_page() -> HTMLResponse:
    body = """<h1>Login</h1><form id="f"><label for="email">Email</label><br><input id="email" name="email"><br>
<label for="password">Password</label><br><input id="password" name="password" type="password"><br>
<button type="submit">Sign in</button></form><p id="msg" role="status"></p>
<script>document.getElementById('f').onsubmit=async e=>{e.preventDefault();
const r=await fetch('/api/login',{method:'POST',headers:{'content-type':'application/json'},
body:JSON.stringify({email:email.value,password:password.value})});const d=await r.json();
if(r.ok){localStorage.token=d.token;msg.textContent='Welcome '+d.name;}else msg.textContent='Error: '+d.error;};</script>"""
    return layout("Login", body)


@app.get("/profile", response_class=HTMLResponse)
def profile_page() -> HTMLResponse:
    body = """<h1>Profile</h1><p id="who">Not signed in</p>
<script>fetch('/api/profile',{headers:{authorization:'Bearer '+(localStorage.token||'')}})
.then(async r=>{if(r.ok){const d=await r.json();who.textContent='Signed in as '+d.email;}});</script>"""
    return layout("Profile", body)


@app.get("/static-pixel.svg")
def pixel() -> HTMLResponse:
    return HTMLResponse(
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24"><rect width="24" height="24" fill="#789"/></svg>',
        media_type="image/svg+xml",
    )
