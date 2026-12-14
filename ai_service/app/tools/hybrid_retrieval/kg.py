from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from app.common.llm import get_model

_EXTRACT_SYSTEM = (
    "Trích xuất các thực thể y khoa DA LIỄU (tên bệnh, triệu chứng, thuốc) được nhắc "
    "tới trong câu hỏi của người dùng. Ghi mỗi thực thể bằng tên tiếng Việt chuẩn trong sách "
    "giáo khoa da liễu (vd 'nổi mề đay' -> 'mày đay', 'da tôi đỏ và ngứa' -> 2 thực thể "
    "'dát đỏ' và 'ngứa'). CHỈ trích xuất thực thể RÕ RÀNG có trong câu hỏi — không suy đoán, "
    "không bổ sung thực thể không được nhắc tới. Nếu câu hỏi không chứa thực thể y khoa nào, "
    "trả về danh sách rỗng."
)


class ExtractedEntity(BaseModel):
    text: str = Field(description="Tên tiếng Việt chuẩn của bệnh/triệu chứng/thuốc")
    type: Literal["disease", "symptom", "drug", "other"]


class ExtractedEntities(BaseModel):
    entities: list[ExtractedEntity] = Field(
        default_factory=lambda: list[ExtractedEntity]()
    )


async def extract_entities(query: str) -> list[ExtractedEntity]:
    # "function_calling" bắt buộc: chế độ json_schema strict làm OpenRouter trả `choices=None`, SDK openai crash lúc parse.
    model = get_model().with_structured_output(
        ExtractedEntities, method="function_calling"
    )
    result = await model.ainvoke(
        [SystemMessage(content=_EXTRACT_SYSTEM), HumanMessage(content=query)]
    )
    assert isinstance(result, ExtractedEntities)
    return list(result.entities)
