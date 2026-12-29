from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.translate import router as translate_router
from app.api.verify import router as verify_router
from app.api.formalize import router as formalize_router




from contextlib import asynccontextmanager
import asyncio
from app.services import lean_worker
from app.services.formalizer import Formalizer


@asynccontextmanager
async def lifespan(app):
    app.state.engine = Formalizer()
    try:
        await asyncio.to_thread(lean_worker.warmup, app.state.engine.lean_validator.workspace_dir)
        yield
    finally:
        lean_worker.close()
        del app.state.engine


app = FastAPI(title="Lean Proof Platform API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(verify_router)
app.include_router(translate_router)
app.include_router(formalize_router)


@app.get("/health")
def healthcheck() -> dict[str, str]:
    return {"status": "ok"}
