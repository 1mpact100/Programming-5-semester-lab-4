from pydantic import BaseModel, HttpUrl


class LinkCreate(BaseModel):
    url: HttpUrl


class LinkCreated(BaseModel):
    code: str
    short_url: HttpUrl


class LinkDetails(BaseModel):
    code: str
    url: HttpUrl
