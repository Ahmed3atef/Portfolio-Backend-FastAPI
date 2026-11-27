from fastapi.templating import Jinja2Templates

from app.config import settings
from app.paths import TEMPLATES_DIR

# Jinja2Templates enables autoescaping for .html templates.
templates = Jinja2Templates(directory=TEMPLATES_DIR)


def static(path: str) -> str:
    return f"/static/{path.lstrip('/')}"


def admin_url(path: str = "") -> str:
    return f"{settings.admin_path}/{path.lstrip('/')}"


templates.env.globals.update(
    static=static,
    admin_url=admin_url,
    frontend_url=settings.frontend_url,
)
