// Toàn bộ đường dẫn API.
export const endpoints = {
  conversations: "/conversations",
  messages: (conversationId: string) => `/conversations/${conversationId}/messages`,
  sendMessage: (conversationId: string) => `/conversations/${conversationId}/messages`,
  /** SSE của hội thoại hỏi đáp AI */
  streamMessage: (conversationId: string) => `/conversations/${conversationId}/stream`,
  /** dừng turn agent đang chạy; phần đã trả lời được giữ lại */
  cancelTurn: (conversationId: string) => `/conversations/${conversationId}/cancel`,
  /** lưu văn bản soạn sẵn (canvas) của một tin nhắn */
  document: (messageId: string) => `/conversations/messages/${messageId}/document`,
  /** cải thiện prompt hiện hành */
  improvePrompt: "/conversations/improve-prompt",
  /** upload ảnh đính kèm — gọi TRƯỚC sendMessage, gắn response vào `attachments` */
  uploadAttachment: "/uploads",
} as const;
