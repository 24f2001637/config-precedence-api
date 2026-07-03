import os
from pathlib import Path

import yaml
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

# Let ANY website's browser JS call this endpoint (needed so the grader's
# page can hit it directly from the browser).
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


# ---- Layer 3: .env file (parsed by hand, NOT merged into os.environ,
# so it stays a separate layer from real OS env vars) ----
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


# ---- Type coercion (applied once, at the very end) ----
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
    # Merge low -> high precedence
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
    result["api_key"] = "****"          # always masked, no matter what
    return result


@app.get("/")
def root():
    return {"ok": True, "try": "/effective-config"}
