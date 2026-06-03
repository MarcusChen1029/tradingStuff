from fastapi import FastAPI

app = FastAPI(title="Trading ML Studio")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
