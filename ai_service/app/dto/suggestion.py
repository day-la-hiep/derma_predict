from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class SuggestionInput(BaseModel):
    """Dữ kiện bệnh nhân tự nhập; các danh sách là id nút trên đồ thị."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: str = Field(min_length=1, max_length=64)
    # lời tóm tắt lựa chọn để hiện thành tin của bệnh nhân
    message: str = Field(min_length=1, max_length=1500)
    file_keys: list[str] = Field(default_factory=list, max_length=3)
    age: int | None = Field(default=None, ge=0, le=120)
    sex: Literal["", "Nam", "Nữ"] = ""
    sites: list[str] = Field(default_factory=list, max_length=20)
    lesions: list[str] = Field(default_factory=list, max_length=20)
    colors: list[str] = Field(default_factory=list, max_length=20)
    symptoms: list[str] = Field(default_factory=list, max_length=20)
    surfaces: list[str] = Field(default_factory=list, max_length=20)
    shapes: list[str] = Field(default_factory=list, max_length=20)
    borders: list[str] = Field(default_factory=list, max_length=20)
    distribution: list[str] = Field(default_factory=list, max_length=20)
    exposures: list[str] = Field(default_factory=list, max_length=20)
    states: list[str] = Field(default_factory=list, max_length=10)
    occupation: str = Field(default="", max_length=100)
    region: str = Field(default="", max_length=100)
    duration: str = Field(default="", max_length=20)
    duration_unit: str = Field(default="ngày", max_length=10)
    course: str = Field(default="", max_length=100)
    treatments: str = Field(default="", max_length=500)
    response: str = Field(default="", max_length=500)
    contact: Literal["yes", "no", "unknown"] = "unknown"
    contact_who: str = Field(default="", max_length=200)
    family: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=1000)
    # tiền sử, dị ứng, thuốc lấy từ hồ sơ của người bệnh, không bắt nhập lại
    background: str = Field(default="", max_length=1000)


class SuggestionReason(BaseModel):
    disease_id: str
    explanation: str


class SuggestionReasons(BaseModel):
    diseases: list[SuggestionReason]
    advice: list[str] = Field(default_factory=list)
