import uvicorn

if __name__ == "__main__":
    # 8020, not 8000 — port 8000 is taken by an unrelated service on this host.
    uvicorn.run("app.main:app", host="0.0.0.0", port=8020, reload=True)
