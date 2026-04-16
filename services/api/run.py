"""Entry point script to run the API server."""

from uvicorn_config import uvicorn_options
import uvicorn

if __name__ == "__main__":
    uvicorn.run(**uvicorn_options)
