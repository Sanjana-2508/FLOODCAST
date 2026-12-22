
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .routers import stations, coverage, predictions
from .routers import india_hydrology
from .routers import karnataka_discharge
from .routers import basins
from .routers import india_weather
from .routers import pachegaon_experimental
from .routers import pachegaon_rainfall
from .routers import exploration

app = FastAPI(
    title="FLOODCAST API",
    description=(
        "GIS-Based River Station Registry "
        "and Flood Intelligence Backend"
    ),
    version="1.0.0",
)


# Allow frontend applications to communicate with the backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Register API routers
app.include_router(stations.router)
app.include_router(coverage.router)
app.include_router(predictions.router)
app.include_router(india_hydrology.router)
app.include_router(karnataka_discharge.router)
app.include_router(basins.router)
app.include_router(india_weather.router)
app.include_router(pachegaon_experimental.router)
app.include_router(pachegaon_rainfall.router)
app.include_router(exploration.router)

# Root endpoint
@app.get("/")
def home():
    return {
        "message": "Welcome to FLOODCAST API",
        "status": "running",
    }


# Health check endpoint
@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "FLOODCAST",
        "version": "1.0.0",
    }
