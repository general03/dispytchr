from pydantic import BaseModel, Field


class SubmissionRequest(BaseModel):
    email: str = Field(description="Email address of the contact, as typed by the visitor.")
    newsletter_consent: bool = Field(
        default=False,
        strict=True,
        description="True only if the visitor ticked the newsletter opt-in box.",
    )
    website: str = Field(default="", description="Honeypot: leave empty.")
