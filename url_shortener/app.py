from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import RedirectResponse

from url_shortener.config import get_base_url, get_redis_url
from url_shortener.redis_client import RedisClient
from url_shortener.repository import CodeGenerationError, LinkRepository
from url_shortener.schemas import LinkCreate, LinkCreated, LinkDetails


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    redis_client = RedisClient(get_redis_url())
    app.state.redis_client = redis_client
    try:
        app.state.link_repository = LinkRepository(redis_client)
        app.state.base_url = get_base_url()
        yield
    finally:
        await redis_client.aclose()


app = FastAPI(title="URL Shortener", lifespan=lifespan)


@app.post("/links", status_code=status.HTTP_201_CREATED, response_model=LinkCreated)
async def create_link(link: LinkCreate, request: Request) -> LinkCreated:
    try:
        code = await request.app.state.link_repository.create(str(link.url))
    except CodeGenerationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to allocate a short code",
        ) from error
    return LinkCreated(code=code, short_url=f"{request.app.state.base_url}/{code}")


@app.get("/links/{code}", response_model=LinkDetails)
async def get_link(code: str, request: Request) -> LinkDetails:
    url = await request.app.state.link_repository.get_url(code)
    if url is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    return LinkDetails(code=code, url=url)


@app.get(
    "/{code}",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    response_class=RedirectResponse,
)
async def redirect_link(code: str, request: Request) -> RedirectResponse:
    url = await request.app.state.link_repository.get_url(code)
    if url is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Link not found")
    return RedirectResponse(url=url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
