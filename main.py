"""Шим обратной совместимости: `uvicorn main:app` продолжает работать.

Актуальная точка входа — app.main:app.
"""

from app.main import app

__all__ = ["app"]

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8080)
