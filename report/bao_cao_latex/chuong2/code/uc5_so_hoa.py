# Biểu đồ lớp chi tiết 2.4.5 - Số hóa giáo trình vào Knowledge Base
# Nguồn: hinh/knowledge_service_so_hoa_giao_trinh.jpg
# Chữ ký hàm giữ nguyên như biểu đồ; thân hàm chỉ ghi chú luồng xử lý.
# File minh hoạ: DocumentController, DocumentService,
# DocumentIngestPipelineService, FileStoreService.


class DocumentController:
    def __init__(self):
        # Nhận DocumentService và DocumentIngestPipelineService do FastAPI inject.
        # Không giữ trạng thái, chỉ kiểm tra request rồi điều phối.
        pass

    def create_document(self, file: UploadFile, title: str, engine: str) -> dict:
        # Nhận file PDF, tiêu đề và engine xử lý.
        # Kiểm tra file bắt đầu bằng %PDF và không quá 500 MB.
        # Gọi DocumentService.create_document, tạo 4 bước not_started.
        # Trả về JSON tài liệu vừa tạo.
        pass

    def list_documents(self) -> dict:
        # Không nhận tham số.
        # Gọi DocumentService.list_documents().
        # Trả về JSON danh sách tài liệu kèm trạng thái các bước.
        pass

    def get_document(self, document_id: str) -> dict:
        # Nhận id tài liệu.
        # Gọi DocumentService.get_document(document_id).
        # Trả về JSON chi tiết tài liệu và tiến độ từng bước.
        pass

    def run_stage(self, document_id: str, stage_id: str, options: dict, force: bool) -> dict:
        # Nhận id tài liệu, id bước, tham số chạy và cờ chạy lại.
        # Kiểm tra thứ tự bước, gọi PipelineService.start_stage.
        # Ghi trạng thái running rồi publish message lên RabbitMQ.
        # Trả về JSON tài liệu sau khi đổi trạng thái.
        pass

    def cancel_stage(self, document_id: str, stage_id: str) -> dict:
        # Nhận id tài liệu và id bước đang chạy.
        # Gọi PipelineService.cancel_stage, gửi tín hiệu dừng qua Redis.
        # Trả về JSON tài liệu với bước chuyển cancelled.
        pass

    def approve_stage(self, document_id: str, stage_id: str) -> dict:
        # Nhận id tài liệu và id bước đã xem kết quả.
        # Gọi PipelineService.approve để chuyển bước sang approved.
        # Trả về JSON tài liệu sau khi duyệt.
        pass

    def update_toc(self, document_id: str, body: dict) -> dict:
        # Nhận id tài liệu và cây mục lục người duyệt sửa.
        # Lưu bản sửa vào DocumentOverride (không ghi đè kết quả máy).
        # Trả về JSON tài liệu sau khi cập nhật.
        pass

    def list_chunks(self, document_id: str, q: str, node: str, page: int, page_size: int) -> dict:
        # Nhận id tài liệu, từ khoá, mục lục và tham số phân trang.
        # Gọi DocumentService.list_chunks để lọc đoạn theo mục.
        # Trả về JSON danh sách chunk kèm tổng số bản ghi.
        pass


class DocumentService:
    def __init__(self):
        # Nhận DocumentRepository do FastAPI inject.
        # Không giữ trạng thái nghiệp vụ.
        pass

    def create_document(self, upload: UploadFile, title: str, engine: str) -> dict:
        # Nhận file upload, tiêu đề và engine.
        # Lưu file vào MinIO dưới document/<id>/, ghi bản ghi Document.
        # Tạo 4 DocumentStage ở trạng thái not_started.
        # Trả về JSON tài liệu vừa tạo.
        pass

    def list_documents(self) -> dict:
        # Không nhận tham số.
        # Đọc toàn bộ Document kèm trạng thái các bước.
        # Trả về JSON danh sách cho trang quản trị.
        pass

    def get_document(self, document_id: str) -> dict:
        # Nhận id tài liệu.
        # Đọc Document, các DocumentStage và override liên quan.
        # Trả về JSON chi tiết để giao diện hiển thị tiến độ.
        pass

    def get_toc(self, document_id: str) -> dict:
        # Nhận id tài liệu.
        # Đọc toc.json trong MinIO, ghép override người duyệt đã sửa.
        # Trả về JSON cây mục lục.
        pass

    def update_toc(self, document_id: str, body: dict) -> None:
        # Nhận id tài liệu và cây mục lục mới.
        # Ghi DocumentOverride cho bước toc.
        # Không trả dữ liệu.
        pass

    def list_chunks(self, document_id: str, q: str, node: str, page: int, page_size: int) -> dict:
        # Nhận id tài liệu, từ khoá, mục lục và phân trang.
        # Đọc chunks.jsonl, lọc theo mục và từ khoá.
        # Trả về JSON danh sách chunk của trang hiện tại.
        pass


class DocumentIngestPipelineService:
    def __init__(self):
        # Nhận DocumentRepository do FastAPI inject.
        # Không giữ trạng thái giữa các lần chạy.
        pass

    def start_stage(self, document_id: str, stage_id: str, options: dict, force: bool) -> dict:
        # Nhận id tài liệu, bước, tham số và cờ chạy lại.
        # Kiểm tra bước trước đã approved, dọn trạng thái cũ nếu force.
        # Ghi running rồi publish yêu cầu chạy lên RabbitMQ.
        # Trả về JSON tài liệu sau khi đổi trạng thái.
        pass

    def cancel_stage(self, document_id: str, stage_id: str) -> dict:
        # Nhận id tài liệu và bước đang chạy.
        # Ghi tín hiệu huỷ vào Redis cho worker.
        # Trả về JSON tài liệu với bước chuyển cancelled.
        pass

    def execute(self, document_id: str, stage_id: str, options: dict, cancel: Event) -> dict:
        # Nhận id tài liệu, bước, tham số và cờ huỷ.
        # Gọi DocumentStageRunner chạy ingest/toc/chunks/index.
        # Ghi kết quả, log và progress vào DocumentStage.
        # Trả về dict tóm tắt của bước.
        pass

    def approve(self, document_id: str, stage_id: str) -> dict:
        # Nhận id tài liệu và bước cần duyệt.
        # Chuyển bước sang approved, đánh dấu các bước sau là stale.
        # Trả về JSON tài liệu sau khi duyệt.
        pass

    def reapply(self, document_id: str, stage_id: str) -> dict:
        # Nhận id tài liệu và bước cần áp lại.
        # Xoá kết quả cũ của bước và các bước phụ thuộc.
        # Trả về JSON tài liệu ở trạng thái not_started.
        pass

    def update_toc(self, document_id: str, body: dict) -> dict:
        # Nhận id tài liệu và cây mục lục mới.
        # Lưu override và đánh dấu bước chunks/index là stale.
        # Trả về JSON tài liệu sau khi cập nhật.
        pass


class FileStoreService:
    def __init__(self):
        # Nhận DocumentRepository và DocumentOverrideRepository.
        # Không giữ trạng thái, chỉ thao tác file trên MinIO.
        pass

    def put_file(self, name: str, path: Path) -> None:
        # Nhận tên object và đường dẫn file tạm.
        # Upload file lên MinIO trong bucket tài liệu.
        # Không trả dữ liệu.
        pass

    def put_bytes(self, name: str, data: bytes) -> None:
        # Nhận tên object và nội dung bytes.
        # Ghi trực tiếp lên MinIO (dùng cho JSONL, JSON).
        # Không trả dữ liệu.
        pass

    def local_copy(self, name: str, dest: Path) -> Path:
        # Nhận tên object và đường dẫn đích.
        # Tải object từ MinIO về thư mục tạm.
        # Trả về đường dẫn file đã tải.
        pass

    def read_json(self, name: str, default: Any) -> dict:
        # Nhận tên object JSON và giá trị mặc định.
        # Đọc object từ MinIO, trả default nếu chưa có.
        # Trả về dict đã parse.
        pass

    def write_json(self, name: str, data: dict) -> None:
        # Nhận tên object và dict cần ghi.
        # Serialize JSON rồi upload lên MinIO.
        # Không trả dữ liệu.
        pass
