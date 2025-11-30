import time
import redis
import os

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
r = redis.from_url(REDIS_URL, decode_responses=True)

def main():
    print("Worker iniciado...")
    while True:
        event = r.lpop("events")
        if event:
            print(f"Processando evento: {event}")
            # aqui poderia fazer agregação, persistência em outro lugar, etc
        time.sleep(1)

if __name__ == "__main__":
    main()
