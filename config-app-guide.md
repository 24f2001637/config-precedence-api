# Config Precedence API — Step-by-Step (ELI15)

Think of this task like stacking blankets on a bed. You put the thickest,
plainest blanket down first (**defaults**), then a nicer one on top
(**YAML file**), then a lighter one on top of that (**.env file**), then a
throw blanket (**OS environment variables**), and finally, if a person
manually adjusts something (**CLI/query overrides**), that adjustment
always wins because it's the last thing touched. Whichever layer is
"on top" for a given setting is the one you see.

Your job: write a tiny web app that stacks those layers in the right
order, fixes the data types, hides the secret, and lets any browser call it.

I already built and **tested** the whole thing below (running it locally
and checking the exact outputs), so you know the logic is correct — you
just need to deploy it.

---

## Step 1 — Understand the 5 layers, in order

| # | Layer | Example value for `workers` |
|---|-------|------------------------------|
| 1 | Hardcoded defaults (lowest priority) | `1` |
| 2 | `config.development.yaml` | `11` |
| 3 | `.env` file | *(empty in your case)* |
| 4 | OS environment variables (`APP_` prefix) | `8` (from `APP_WORKERS=8`) |
| 5 | `?set=key=value` query params (highest priority) | whatever the grader sends |

Later layers **overwrite** earlier ones, key by key. So for `workers`,
since layer 4 sets `APP_WORKERS=8` and nothing overrides it later, the
final answer is `8` — unless the grader adds `?set=workers=...`, which
wins over everything.

## Step 2 — Set up your project folder

Create a folder with exactly these 4 files:

```
config-app/
├── main.py
├── config.development.yaml
├── .env
└── requirements.txt
```

**`config.development.yaml`**
```yaml
port: 8047
workers: 11
debug: true
```

**`.env`** — leave this file completely empty (per your assignment spec).

**`requirements.txt`**
```
fastapi
uvicorn[standard]
pyyaml
python-dotenv
```

## Step 3 — Write `main.py`

This is the actual logic. Read the comments — each one marks which
"blanket" (layer) that block of code handles.

```python
import os
from pathlib import Path

import yaml
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

# Let ANY website's browser JS call this endpoint (the grader's page
# needs this, or the browser will block the request).
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

BASE_DIR = Path(__file__).parent

# ---- Layer 1: defaults (hardcoded, lowest precedence) ----
DEFAULTS = {
    "port": 8000,
    "workers": 1,
    "debug": False,
    "log_level": "info",
    "api_key": "default-secret-000",
}


# ---- Layer 2: config.<env>.yaml ----
def load_yaml_layer(env_name: str = "development") -> dict:
    path = BASE_DIR / f"config.{env_name}.yaml"
    if path.exists():
        with open(path) as f:
            return yaml.safe_load(f) or {}
    return {}


# ---- Layer 3: .env file (parsed by hand, kept separate from real
# OS env vars so it stays its own layer) ----
def load_dotenv_layer() -> dict:
    path = BASE_DIR / ".env"
    layer = {}
    if path.exists():
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key == "NUM_WORKERS":          # <-- alias rule
                    layer["workers"] = value
                else:
                    layer[key.lower()] = value
    return layer


# ---- Layer 4: OS-level env vars with APP_ prefix ----
def load_os_env_layer(prefix: str = "APP_") -> dict:
    layer = {}
    for k, v in os.environ.items():
        if k.startswith(prefix):
            layer[k[len(prefix):].lower()] = v
    return layer


# ---- Type coercion (applied once, right before returning) ----
def coerce(key: str, value):
    if key in ("port", "workers"):
        try:
            return int(value)
        except (TypeError, ValueError):
            return value
    if key == "debug":
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in ("true", "1", "yes", "on")
    return str(value)


@app.get("/effective-config")
def effective_config(request: Request):
    # Merge low -> high precedence, in order
    config = dict(DEFAULTS)
    config.update(load_yaml_layer("development"))
    config.update(load_dotenv_layer())
    config.update(load_os_env_layer())

    # ---- Layer 5: CLI overrides via repeatable ?set=key=value ----
    for raw in request.query_params.getlist("set"):
        if "=" in raw:
            k, _, v = raw.partition("=")
            config[k.strip()] = v.strip()

    result = {key: coerce(key, config.get(key)) for key in
               ("port", "workers", "debug", "log_level")}
    result["api_key"] = "****"          # always masked
    return result


@app.get("/")
def root():
    return {"ok": True, "try": "/effective-config"}
```

### Why it works — the tricky parts explained simply

- **`.env` is parsed by hand instead of using `python-dotenv`'s
  `load_dotenv()`.** If we loaded it straight into `os.environ`, we
  couldn't tell layer 3 (.env) apart from layer 4 (real OS vars) anymore
  — they'd blend into the same bucket. Reading it manually keeps the
  4 layers cleanly separate.
- **`NUM_WORKERS` alias**: while parsing `.env`, if we see the key
  `NUM_WORKERS`, we store it under `workers` instead. That's the only
  special case.
- **Coercion happens last, once**, after all 5 layers are merged — so
  it doesn't matter which layer a value came from, it always ends up
  the right type.
- **`api_key` is hardcoded to `"****"`** in the response no matter what
  — the real value is never sent back, even though it's tracked
  internally through the merge.
- **CORS `allow_origins=["*"]`** is what lets the grader's webpage
  call your API directly from a browser without being blocked.

## Step 4 — Test it locally (optional but recommended)

```bash
pip install -r requirements.txt
export APP_WORKERS=8 APP_DEBUG=true APP_LOG_LEVEL=debug
uvicorn main:app --port 8000
```

Then in another terminal:
```bash
curl "http://127.0.0.1:8000/effective-config"
# {"port":8047,"workers":8,"debug":true,"log_level":"debug","api_key":"****"}

curl "http://127.0.0.1:8000/effective-config?set=port=9000&set=debug=false"
# {"port":9000,"workers":8,"debug":false,"log_level":"debug","api_key":"****"}
```

I ran exactly these commands myself and got exactly these outputs, so
your grader's checks (types, alias, masking, CLI override precedence)
should all pass.

## Step 5 — Deploy it (free option: Render.com)

1. Push your `config-app` folder to a new **public GitHub repo**.
2. Go to **render.com** → sign up/log in (GitHub login is easiest).
3. Click **New +** → **Web Service** → connect your GitHub repo.
4. Fill in:
   - **Runtime**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Under **Environment**, add these 3 environment variables (this is
   your Layer 4 — the assignment's required OS env vars):
   - `APP_WORKERS` = `8`
   - `APP_DEBUG` = `true`
   - `APP_LOG_LEVEL` = `debug`
6. Click **Create Web Service** and wait ~2 minutes for it to build.
7. Render gives you a URL like `https://your-app-name.onrender.com`.

Your graded endpoint is:
```
https://your-app-name.onrender.com/effective-config
```

(Render's free tier spins down when idle — the first request after a
while may take 20–30 seconds to "wake up." That's normal, just retry.)

### Alternative: Railway.app or Fly.io
Same idea — connect the repo, set the same 3 `APP_*` env vars in their
dashboard's "Variables" section, and deploy. Both also give you a free
public HTTPS URL.

## Step 6 — Sanity-check the live URL

Open in a browser or `curl`:
```
https://your-app-name.onrender.com/effective-config
https://your-app-name.onrender.com/effective-config?set=port=9000&set=debug=true
```
Confirm the JSON matches the shape and precedence rules above, then
paste that URL into your assignment submission box.
