from pydantic import BaseModel


class SendRequest(BaseModel):
    phone: str
    text: str


class SendResponse(BaseModel):
    ok: bool
    user_id: int
    chat_id: int
    message_id: int | None = None


class ContactResponse(BaseModel):
    found: bool
    user_id: int
    name: str | None = None
    phone: int | None = None
    link: str | None = None


class CodeRequest(BaseModel):
    code: str


class PasswordRequest(BaseModel):
    password: str
