from fastapi import FastAPI

app = FastAPI(title="Server Inventory")


@app.get("/")
async def home():
    return {"message": "Hello!"}


@app.get("/hello/{name}")
async def hello(name: str):
    return {"message": f"Hello {name}!"}
