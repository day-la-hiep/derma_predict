# Thiết Kế Database

## 1. Thiết Kế Class

> *Sơ đồ lớp (Class Diagram) thể hiện mối quan hệ giữa các thực thể hệ thống: Người dùng, Hội thoại, Hồ sơ báo cáo kết luận và Pipeline tài liệu.*

```mermaid
classDiagram
    direction TB

    %% User & Profiles
    class User {
        +id: varchar
        +username: varchar
        +full_name: varchar
    }
    class Admin
    class Doctor {
        +description: text
    }
    class PatientProfile {
        +full_name: varchar
        +dob: date
        +gender: varchar
    }

    User <|-- Admin
    User <|-- Doctor
    User o-- PatientProfile

    %% Communication & Consultation
    class Conversation {
        +title: varchar
        +model: varchar
    }
    class Message {
        +sender: varchar
        +message_type: varchar
        +content: text
        +status: varchar
    }
    PatientProfile o-- Conversation
    Conversation o-- Message

    %% Files
    class File {
        +file_name: varchar
        +storage_key: varchar
    }
    class MessageFile
    Message o-- MessageFile
    File o-- MessageFile

    %% Finalize Reports
    class FinalizeReport {
        +diagnosis: text
        +notes: text
    }
    class PatientImage {
        +body_site: varchar
        +description: text
    }
    FinalizeReport o-- PatientImage
    File o-- PatientImage
    PatientProfile o-- FinalizeReport
    Doctor o-- FinalizeReport

    %% Document Pipeline
    class Document {
        +title: varchar
        +type: varchar
    }
    class DocumentFigure
    class DocumentStage {
        +stage_id: varchar
        +state: varchar
    }
    class DocumentStageOverride {
        +data: jsonb
    }

    Document o-- DocumentFigure
    Document o-- DocumentStage
    DocumentStage o-- DocumentStageOverride
    Doctor o-- Document
```

---

## 2. Thiết Kế CSDL

### 2.1. Sơ Đồ Cơ Sở Dữ Liệu

*(Tham khảo chi tiết tại liên kết DBDiagram đính kèm tài liệu)*

---

### 2.2. Giải Thích Bảng

#### 2.2.1. Nhóm Người Dùng

##### `users` — Tài khoản
Field chung của mọi loại tài khoản. Vai trò bác sĩ / quản trị là bảng con 1-1 (`doctors`, `admins`), bệnh nhân là `patient_profiles`. Chưa có API đăng ký / đăng nhập.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `id` | varchar(64) PK | Không | Mã tài khoản, DB sinh. |
| `username` | varchar(64) | Không, Unique | Tên đăng nhập. |
| `full_name` | varchar(255) | Không | Họ tên đầy đủ. |
| `dob` | date | Không | Ngày sinh. |
| `gender` | varchar(16) | Không | `male` \| `female`. |
| `password_hash` | varchar(255) | Có | Hash mật khẩu. NULL = tài khoản mẫu chưa đặt mật khẩu, chưa đăng nhập được. |
| `created_at` | timestamptz | Không | Thời điểm tạo tài khoản. |

##### `patient_profiles` — Hồ sơ bệnh nhân
Một tài khoản quản lý được nhiều hồ sơ (bản thân, người nhà). Hội thoại, báo cáo kết luận và dữ kiện lâm sàng đều gắn vào hồ sơ này, không gắn thẳng vào `users`.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `id` | varchar(64) PK | Không | Mã hồ sơ. |
| `user_id` | varchar(64) FK → users.id | Không | Tài khoản quản lý hồ sơ. `ON DELETE CASCADE`. Có index. |
| `full_name` | varchar(255) | Không | Họ tên người bệnh (có thể khác chủ tài khoản). |
| `dob` | date | Không | Ngày sinh người bệnh. |
| `gender` | varchar(16) | Không | `male` \| `female`. |
| `created_at` | timestamptz | Không | Thời điểm tạo hồ sơ. |

##### `doctors` — Vai trò bác sĩ
Quan hệ 1-1 với `users`: PK đồng thời là FK nên một user chỉ có tối đa một dòng bác sĩ. Các bảng khác trỏ vào `doctors.user_id` (không phải `users.id`) để DB chặn việc gán người không phải bác sĩ.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `user_id` | varchar(64) PK, FK → users.id | Không | Tài khoản được cấp vai trò bác sĩ. `ON DELETE CASCADE`. |
| `description` | text | Không | Giới thiệu chuyên môn của bác sĩ. |

##### `admins` — Vai trò quản trị
Quan hệ 1-1 với `users`, đánh dấu tài khoản quản trị (khu `/admin/documents`). Chưa có field riêng.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `user_id` | varchar(64) PK, FK → users.id | Không | Tài khoản quản trị. `ON DELETE CASCADE`. |

---

#### 2.2.2. Nhóm Hội Thoại & Tư Vấn

##### `conversations` — Cuộc hội thoại
Một cuộc chat của một hồ sơ bệnh nhân. Chủ tài khoản suy ra qua `patient_profiles.user_id`, không lưu lặp ở đây.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `id` | varchar(64) PK | Không | Mã hội thoại. |
| `patient_profile_id` | varchar(64) FK → patient_profiles.id | Không | Hồ sơ bệnh nhân sở hữu hội thoại. |
| `title` | varchar(255) | Không, mặc định `''` | Tiêu đề hiển thị trong danh sách chat. |
| `model` | varchar(32) | Không | Id ngắn của model trong `AGENT_MODEL_CHOICES` (không phải chuỗi `provider:model`); worker tự map sang model thật khi chạy lượt, nên đổi danh sách model không cần migration. |
| `created_at` | timestamptz | Không | Thời điểm tạo. |
| `updated_at` | timestamptz | Không | Lần cập nhật gần nhất (tự cập nhật khi sửa). |

##### `messages` — Tin nhắn
Một luồng chung cho AI, bệnh nhân và bác sĩ, phân biệt bằng `sender`.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `id` | varchar(64) PK | Không | Mã tin nhắn. |
| `conversation_id` | varchar(64) FK → conversations.id | Không | Hội thoại chứa tin. |
| `sender` | varchar(20) | Không | Người gửi: `patient` \| `ai` \| `doctor`. |
| `message_type` | varchar(32) | Không, mặc định `text` | Loại tin: `text`, `attached` (có đính kèm). `video_call`, `consultation_*` chỉ còn ở dữ liệu cũ. Là cột riêng để lọc / đếm theo loại. |
| `video_call_id` | varchar(64) | Có | Dữ liệu lịch sử của tính năng gọi video đã bỏ; không còn FK, tin mới không ghi. |
| `consultation_session_id` | varchar(64) | Có | Dữ liệu lịch sử của phiên tư vấn đã bỏ; không còn FK, tin mới không ghi. |
| `content` | text | Không, mặc định `''` | Nội dung chữ. |
| `status` | varchar(20) | Không | Trạng thái xử lý: `queued` \| `done` \| `question` (còn khai báo `pending` \| `streaming`). `question` = agent đang chờ người dùng trả lời. |
| `metadata` | jsonb | Có | Dữ liệu phụ (ORM đặt tên attribute là `extra` vì metadata trùng tên reserved của SQLAlchemy).<br>- **Tin AI:** `reasoning[]` (các bước lập luận), `choice` (câu hỏi lại), `sources[]` (nguồn trích dẫn).<br>- **Tin người dùng:** `attached_files`, `is_option_response`. |
| `created_at` | timestamptz | Không | Thời điểm tạo tin. |

##### `message_files` — Tệp đính kèm của tin nhắn (n-n)
Bảng nối giữa tin nhắn và file. Một tin có thể đính kèm nhiều file, một file có thể được dùng lại ở nhiều chỗ.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `message_id` | varchar(64) PK, FK → messages.id | Không | Tin nhắn. `ON DELETE CASCADE`. |
| `file_id` | varchar(64) PK, FK → files.id | Không | File đính kèm. `ON DELETE CASCADE`. |

---

#### 2.2.3. Nhóm Bệnh Án

##### `finalize_reports` — Báo cáo kết luận
Báo cáo kết luận do bác sĩ ghi cho một hồ sơ bệnh nhân; một hồ sơ có nhiều báo cáo kết luận. Báo cáo chốt từ buổi khám gắn với một lần khám (`encounter_id`, unique).

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `id` | varchar(64) PK | Không | Mã báo cáo kết luận. |
| `patient_profile_id` | varchar(64) FK → patient_profiles.id | Không | Hồ sơ bệnh nhân. `ON DELETE CASCADE`. Có index. |
| `doctor_id` | varchar(64) FK → doctors.user_id | Có | Bác sĩ ghi báo cáo kết luận. `ON DELETE SET NULL` — bác sĩ bị xoá thì báo cáo kết luận vẫn giữ. |
| `diagnosis` | text | Không | Chẩn đoán của bác sĩ. |
| `notes` | text | Không, mặc định `''` | Ghi chú thêm. |
| `is_reference_case` | boolean | Không, mặc định `false` | Ca bệnh tham khảo: bác sĩ xác nhận dùng làm dữ liệu cho KB / chatbot tra ca tương tự (phải ẩn định danh khi đưa vào KB). |
| `created_at` | timestamptz | Không | Lúc ghi báo cáo kết luận. |

##### `patient_images` — Ảnh bệnh
Ảnh bệnh do bác sĩ gắn vào báo cáo kết luận. Trỏ FK tới `files` thay vì chép file, nên bác sĩ chọn lại được ảnh bệnh nhân đã gửi trong chat mà không tạo bản sao trong MinIO. *(Mới có schema)*.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `id` | varchar(64) PK | Không | Mã ảnh. |
| `finalize_report_id` | varchar(64) FK → finalize_reports.id | Không | Báo cáo kết luận chứa ảnh. `ON DELETE CASCADE`. Có index. |
| `file_id` | varchar(64) FK → files.id | Không | File ảnh trong MinIO. `ON DELETE CASCADE`. |
| `body_site` | varchar(128) | Không, mặc định `''` | Vị trí trên cơ thể. |
| `description` | text | Không, mặc định `''` | Mô tả tổn thương. |
| `confirmed_label` | varchar(128) | Có | Nhãn bác sĩ xác nhận, nên khớp tên lớp của CNN để dùng làm dữ liệu huấn luyện. |
| `captured_at` | timestamptz | Có | Thời điểm chụp ảnh. |

---

#### 2.2.4. Bảng File

##### `files` — Metadata file trong MinIO
Dùng chung cho ảnh đính kèm tin nhắn, ảnh bệnh trong báo cáo kết luận và file của tài liệu. Nội dung file nằm ở MinIO, không nằm trong DB.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `id` | varchar(64) PK | Không | Mã file. |
| `file_name` | varchar(255) | Không | Tên hiển thị (ví dụ tên file gốc người dùng upload). |
| `storage_key` | varchar(512) | Không, Unique | Khoá đầy đủ của object trong bucket MinIO (không phải đường dẫn tương đối trong thư mục của entity). |
| `content_type` | varchar(128) | Có | MIME type, ví dụ `application/pdf`. |
| `size` | bigint | Có | Dung lượng, đơn vị byte. |
| `created_at` | timestamptz | Không | Lúc tạo bản ghi. |

---

#### 2.2.5. Nhóm Tài Liệu (Pipeline số hoá sách)

> Admin upload PDF → qua 4 bước (`ingest` → `toc` → `chunks` → `index`), mỗi bước người duyệt phải approve trước khi bước sau chạy.
> Entity lồng nhau: `Document` → `DocumentStage` → `DocumentStageOverride`.

##### `documents` — Tài liệu

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `id` | varchar(64) PK | Không | Mã tài liệu; cũng là tên thư mục `document/<id>/` trong MinIO và `document_id` trong payload Qdrant. |
| `title` | varchar(255) | Không | Tiêu đề. |
| `type` | varchar(16) | Không, mặc định `book` | `book` \| `image` \| `video` \| `other`. Hiện chỉ `book` đi qua pipeline. |
| `source_file_id` | varchar(64) FK → files.id | Có | File gốc người dùng upload (`source.pdf`). `ON DELETE SET NULL`. |
| `ingested_file_id` | varchar(64) FK → files.id | Có | Kết quả bước ingest (`pages.jsonl`); chỉ có khi đã qua bước ingest. `ON DELETE SET NULL`. |
| `pdf_pages` | int | Có | Số trang PDF; chỉ có với `type = book`. |
| `profile` | jsonb | Có | Cấu hình xử lý của tài liệu (engine đọc chữ, tham số...), đọc / ghi qua Pydantic (`app/models/document_profile.py::Profile`). |
| `uploaded_by_id` | varchar(64) FK → doctors.user_id | Có | Bác sĩ tải lên (chỉ bác sĩ được tải). `ON DELETE SET NULL`; NULL với tài liệu tạo trước khi có đăng nhập. |
| `created_at` | timestamptz | Không | Lúc tạo. |
| `updated_at` | timestamptz | Không | Lần cập nhật gần nhất (tự cập nhật). |

##### `document_stages` — Trạng thái từng bước
4 dòng cho mỗi tài liệu (`ingest`, `toc`, `chunks`, `index`), tạo cùng lúc với tài liệu. Có khoá `id` riêng để `document_overrides` trỏ tới mà không phải lặp `document_id`.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `id` | varchar(64) PK | Không | Mã dòng bước. |
| `document_id` | varchar(64) FK → documents.id | Không | Tài liệu. `ON DELETE CASCADE`. |
| `stage_id` | varchar(32) | Không | Mã bước: `ingest` \| `toc` \| `chunks` \| `index`. Cặp (`document_id`, `stage_id`) là unique. |
| `state` | varchar(32) | Không, mặc định `not_started` | `not_started` → `running` → `pending_review` → `approved`; ngoài ra `failed`, `cancelled`, và `stale` (bước phía trước chạy lại nên kết quả cũ không còn đúng). |
| `options` | jsonb | Có | Tham số của lần chạy. |
| `progress` | jsonb | Có | Tiến độ khi đang chạy (FE poll để hiển thị). |
| `summary` | jsonb | Có | Tóm tắt kết quả, hiển thị cho người duyệt. |
| `error` | text | Có | Thông báo lỗi khi failed; lỗi người dùng sửa được hiển thị nguyên văn trên UI. |
| `started_at` | timestamptz | Có | Lúc bắt đầu chạy. |
| `finished_at` | timestamptz | Có | Lúc chạy xong / dừng. |
| `approved_at` | timestamptz | Có | Lúc người duyệt approve. |

##### `document_overrides` — Sửa tay của người duyệt
Chỉnh sửa tay của người duyệt lên kết quả một bước, tách khỏi kết quả máy để chạy lại bước không mất công sửa. Thuộc về bước qua `document_stage_id`, tài liệu suy ra từ bước đó. Hiện tối đa 1 dòng / bước.

| Field | Kiểu | Null | Ý nghĩa |
| :--- | :--- | :---: | :--- |
| `document_stage_id` | varchar(64) PK, FK → document_stages.id | Không | Bước được sửa. `ON DELETE CASCADE`. |
| `data` | jsonb | Không, mặc định `{}` | Nội dung sửa tay. Ví dụ bước toc: `{<id mục>: {...}, _deleted, _added, _offset}` (sửa mục, xoá, thêm, lệch số trang). Giá trị `null` khi cập nhật nghĩa là hoàn tác một override. |
| `updated_at` | timestamptz | Không | Lần sửa gần nhất (tự cập nhật). |

---

### 2.2.6. Hành Vi Xoá (ON DELETE) Tóm Tắt

| Quan hệ | Khi xoá bảng cha |
| :--- | :--- |
| `users` → `patient_profiles`, `doctors`, `admins` | **CASCADE** |
| `patient_profiles` → `finalize_reports` | **CASCADE** |
| `messages` / `files` → `message_files` | **CASCADE** |
| `finalize_reports` / `files` → `patient_images` | **CASCADE** |
| `documents` → `document_stages` → `document_overrides` | **CASCADE** |
| `doctors` → `finalize_reports.doctor_id`, `documents.uploaded_by_id` | **SET NULL** *(dữ liệu vẫn giữ)* |
| `files` → `documents.source_file_id` / `ingested_file_id` | **SET NULL** |
