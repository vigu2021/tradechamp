from fastapi import FastAPI

app = FastAPI(title="Tradechamp")


@app.get("/health")
def health() -> dict[str, str]:
    """Report that the API is up."""
    return {"status": "ok"}
