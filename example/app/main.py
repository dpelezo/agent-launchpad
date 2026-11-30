"""The API. For now it only reports that it is up; the agent arrives in #3."""

from fastapi import FastAPI

app = FastAPI(title="launchpad example agent")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check for the host and for `docker compose`."""
    return {"status": "ok"}
