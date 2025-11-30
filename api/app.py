from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from datetime import datetime, timedelta, timezone
from jose import jwt, JWTError
import os
import redis
import json
import logging

JWT_SECRET = os.getenv("JWT_SECRET", "devsecret")
ACCESS_EXPIRE = int(os.getenv("ACCESS_TOKEN_EXPIRE_SECONDS", "60"))
REFRESH_EXPIRE = int(os.getenv("REFRESH_TOKEN_EXPIRE_SECONDS", "900"))
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
LOG_CHANNEL = os.getenv("LOG_CHANNEL", "logs:api")
LOG_MAX_ENTRIES = int(os.getenv("LOG_MAX_ENTRIES", "1000"))

r = redis.from_url(REDIS_URL, decode_responses=True)

app = FastAPI()

# Logger só pra stdout
logger = logging.getLogger("api")
logger.setLevel(logging.INFO)
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(asctime)s - %(levelname)s - %(message)s"))
logger.addHandler(handler)


# ===== Helpers de LOG =====

def log_event(event_type: str, **kwargs):
    event = {
        "type": event_type,
        "ts": datetime.now(timezone.utc).isoformat(),
        **kwargs
    }
    line = json.dumps(event)
    # guarda no Redis
    r.lpush(LOG_CHANNEL, line)
    r.ltrim(LOG_CHANNEL, 0, LOG_MAX_ENTRIES - 1)
    logger.info(line)


# ===== Helpers de MÉTRICAS =====

def inc_invalid_token(reason: str):
    # contador total por motivo
    key_total = f"metrics:invalid_tokens_total:{reason}"
    r.incr(key_total)

    # contador por minuto (tokens inválidos por minuto)
    bucket = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
    key_min = f"metrics:invalid_tokens_per_minute:{reason}:{bucket}"
    r.incr(key_min)


def inc_bruteforce():
    r.incr("metrics:bruteforce_attempts_total")


def inc_blocked_request(block_type: str):
    r.incr(f"metrics:blocked_requests_total:{block_type}")


# ===== JWT / Blacklist =====

def create_token(sub: str, token_type: str, expires_in: int):
    now = datetime.now(timezone.utc)
    exp = now + timedelta(seconds=expires_in)
    payload = {
        "sub": sub,
        "type": token_type,
        "exp": exp,
        "iat": now,
    }
    # jti simples: sub + timestamp (para blacklist)
    jti = f"{sub}-{int(now.timestamp())}-{token_type}"
    payload["jti"] = jti
    token = jwt.encode(payload, JWT_SECRET, algorithm="HS256")
    return token, jti


def blacklist_jti(jti: str, expires_in: int):
    r.setex(f"blacklist:{jti}", expires_in, "1")


def is_blacklisted(jti: str) -> bool:
    return r.exists(f"blacklist:{jti}") == 1


def decode_token(token: str, expected_type: str):
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        if payload.get("type") != expected_type:
            inc_invalid_token("wrong_type")
            raise JWTError("wrong token type")

        if is_blacklisted(payload.get("jti")):
            inc_invalid_token("blacklisted")
            inc_blocked_request("token_replay")
            log_event("token_blacklisted", jti=payload.get("jti"), sub=payload.get("sub"))
            raise HTTPException(status_code=401, detail="Token na blacklist (possível replay).")

        return payload
    except JWTError as e:
        inc_invalid_token(type(e).__name__)
        log_event("invalid_token", reason=str(e))
        raise HTTPException(status_code=401, detail="Token inválido ou expirado.")


# ===== Endpoints =====

@app.post("/login")
async def login(request: Request, form_data: OAuth2PasswordRequestForm = Depends()):
    client_ip = request.headers.get("X-Real-IP") or request.client.host

    # Demo: usuário fixo
    if not (form_data.username == "admin" and form_data.password == "admin123"):
        inc_bruteforce()
        log_event("failed_login", ip=client_ip, username=form_data.username)
        raise HTTPException(status_code=401, detail="Credenciais inválidas.")

    access_token, access_jti = create_token(form_data.username, "access", ACCESS_EXPIRE)
    refresh_token, refresh_jti = create_token(form_data.username, "refresh", REFRESH_EXPIRE)

    # registra refresh válido
    r.setex(f"refresh:{refresh_jti}", REFRESH_EXPIRE, "1")

    log_event("success_login", ip=client_ip, username=form_data.username,
              access_jti=access_jti, refresh_jti=refresh_jti)

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer"
    }


@app.post("/refresh")
async def refresh_token_endpoint(token: str):
    payload = decode_token(token, "refresh")
    jti = payload["jti"]
    sub = payload["sub"]

    # refresh não existente ou já usado
    if not r.exists(f"refresh:{jti}"):
        inc_invalid_token("invalid_refresh_reuse")
        inc_blocked_request("refresh_reuse")
        log_event("refresh_reuse_blocked", jti=jti, sub=sub)
        raise HTTPException(status_code=401, detail="Refresh token inválido ou reutilizado.")

    # invalidar refresh atual
    r.delete(f"refresh:{jti}")
    blacklist_jti(jti, REFRESH_EXPIRE)

    new_access, new_access_jti = create_token(sub, "access", ACCESS_EXPIRE)
    new_refresh, new_refresh_jti = create_token(sub, "refresh", REFRESH_EXPIRE)
    r.setex(f"refresh:{new_refresh_jti}", REFRESH_EXPIRE, "1")

    log_event("refresh_success", old_jti=jti, new_access_jti=new_access_jti,
              new_refresh_jti=new_refresh_jti, sub=sub)

    return {
        "access_token": new_access,
        "refresh_token": new_refresh,
        "token_type": "bearer"
    }


@app.post("/logout")
async def logout(access_token: str, refresh_token: str | None = None):
    invalidated = []

    for token, ttype in [(access_token, "access"), (refresh_token, "refresh")]:
        if not token:
            continue
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
            if payload.get("type") == ttype:
                jti = payload.get("jti")
                exp = int(payload.get("exp", datetime.now(timezone.utc).timestamp()))
                now_ts = int(datetime.now(timezone.utc).timestamp())
                ttl = max(0, exp - now_ts)
                blacklist_jti(jti, ttl)
                invalidated.append(jti)
        except JWTError:
            inc_invalid_token("logout_invalid_token")
            log_event("logout_invalid_token", token_type=ttype)

    log_event("logout", invalidated_jtis=invalidated)

    return {"detail": "Logout realizado, tokens invalidados."}


def get_current_user(token: str):
    payload = decode_token(token, "access")
    return payload["sub"]


@app.get("/protected")
async def protected(token: str):
    user = get_current_user(token)
    log_event("access_protected", user=user)
    return {"message": f"Olá, {user}. Recurso protegido."}


# Endpoint para consultar logs recentes
@app.get("/logs")
async def get_logs(limit: int = 50):
    raw_entries = r.lrange(LOG_CHANNEL, 0, limit - 1)
    return [json.loads(e) for e in raw_entries]


# Endpoint para consultar métricas simples
@app.get("/metrics")
async def get_metrics():
    keys = r.keys("metrics:*")
    data = {}
    for key in keys:
        data[key] = int(r.get(key))
    return data
