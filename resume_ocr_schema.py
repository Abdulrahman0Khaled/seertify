"""Provider-neutral OCR output. Extracted text is never verified career evidence."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator


class OCRPage(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    page_number: int = Field(ge=1, le=15)
    # The provider can explicitly report an unreadable page as empty. The
    # application validator below rejects it instead of saving a partial CV.
    text: str = Field(max_length=20_000)


class OCRResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    pages: list[OCRPage] = Field(min_length=1, max_length=15)
    warnings: list[Annotated[str, Field(max_length=320)]] = Field(max_length=8)

    @model_validator(mode="after")
    def validate_text(self):
        if any(not page.text.strip() or "\x00" in page.text for page in self.pages):
            raise ValueError("OCR page has no usable text")
        if sum(len(page.text) for page in self.pages) > 100_000:
            raise ValueError("OCR output exceeds the aggregate text limit")
        return self


def validate_ocr_response(data, requested_pages):
    result = OCRResponse.model_validate(data).model_dump()
    actual = [page["page_number"] for page in result["pages"]]
    if len(actual) != len(set(actual)) or set(actual) != set(requested_pages):
        raise ValueError("OCR response page coverage differs from the requested pages")
    result["pages"].sort(key=lambda page: page["page_number"])
    return result
