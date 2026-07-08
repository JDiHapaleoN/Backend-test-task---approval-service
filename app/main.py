from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routes import router as api_router

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Backend microservice for content approval requests and workflow decisions.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# Set up CORS middleware (optional but highly recommended)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """
    Catch any unhandled exception, log it, and format it cleanly so no sensitive
    tracebacks or payloads leak in the HTTP response.
    """
    # Import log to log details internally
    import logging
    logger = logging.getLogger("approval-service")
    logger.exception(f"Unhandled error occurred: {exc}")
    
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred. Please contact support."},
    )

# Include the API routes
app.include_router(api_router, prefix=settings.API_V1_STR)


# Simple root redirect or welcome message
@app.get("/")
async def root():
    return {
        "message": f"Welcome to the {settings.PROJECT_NAME} API. Access documentation at /docs",
        "docs": "/docs",
        "health": f"{settings.API_V1_STR}/health"
    }
