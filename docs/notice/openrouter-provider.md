# Ghim nhà cung cấp OpenRouter (ai_service)

- `OPENROUTER_PROVIDERS` (`ai_service/.env`, vd `Google,CoreWeave`) gửi `provider: {order, allow_fallbacks: false}` cho **chỉ `AGENT_MODEL`** (`app/common/llm.py`). Model khác (triage `gemma-3-12b-it`, rerank, embedding bên knowledge) vẫn để OpenRouter tự chọn: ghim sang nhà cung cấp không phục vụ model đó thì mọi lời gọi trả 404.
- Không bật `require_parameters`: langchain gửi kèm `parallel_tool_calls` khi structured output dùng `function_calling` (vd triage), Google / CoreWeave không khai báo tham số này nên OpenRouter loại hết endpoint (404).
- Graph nuốt lỗi LLM rồi chạy tiếp (ranking rỗng, lượt vẫn kết thúc bình thường). Đổi cấu hình provider thì kiểm `llm_errors` trong trace của runner đánh giá hoặc log `LLM ✖`.
- Lý do ghim: không ghim thì tốc độ dao động ~4 lần giữa các lần chạy. Đo 2026-11-22 (structured output, ~550 token): Google ~123 token/s, CoreWeave ~112, DeepInfra 38–61. Danh sách nhà cung cấp của model có thể đổi: tra `https://openrouter.ai/api/v1/models/<model>/endpoints` trước khi đổi model.
- Model triage (`AGENT_TRIAGE_MODEL`) để trống từ 2026-11-22 → dùng `AGENT_MODEL` đã ghim. `gemma-3-12b-it` chỉ có 1 endpoint (DeepInfra) hỗ trợ tools mà triage cần (`function_calling`), endpoint đó hay trả 429 và triage âm thầm rơi sang graph tiền chẩn đoán.
- Reranker mặc định `mongodb/rerank-2.5-lite` (rẻ hơn qwen3-reranker-8b ~10 lần); ngưỡng `FACT_RELEVANCE_MIN` / `SYMPTOM_RELEVANCE_MIN` = 0.42 đo cho model này (`tools/v3/guideline_search.py`), đổi reranker thì đo lại. Lite chấm đoạn tiếng Việt kém hơn tiếng Anh (AUC 0.69 so với 0.74).

## Đã bỏ Gemini (2026-11-26)
- 25–26/11 từng chạy tạm bằng Gemini khi OpenRouter trả `400 Request path cannot be relayed`; 26/11 OpenRouter chạy lại nên đã gỡ provider `gemini:`/`google_genai` khỏi code và env.
- Collection `*_gemini` trong Qdrant đã xoá 26/11 (số point bằng collection OpenRouter, không mất dữ liệu).
