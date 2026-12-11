#!/bin/sh
# Xoá dữ liệu người dùng rồi nạp lại seed demo:
#   - Postgres: toàn bộ bảng của database identity, consultation, clinical, encounter
#   - Qdrant:   dọn các điểm ca bệnh từ phiên bản cũ nếu collection còn tồn tại
#   - Postgres ai: checkpoint hội thoại và bộ nhớ bệnh nhân của agent (schema langgraph)
#   - MinIO:    ảnh đính kèm tin nhắn (bucket derma-attachments)
# Sau khi dọn sạch, nạp lại:
#   - identity:      tài khoản + 4 hồ sơ (identity_service/.../db/seed/V2__seed_demo.sql, là migration Flyway nên không sửa nội dung),
#                    lễ tân + doctor-2 (db/seed/V4__seed_receptionist_doctor.sql), bác sĩ thứ ba + 7 bệnh nhân (scripts/seed/identity_booking.sql)
#   - consultation:  scripts/seed/consultation.sql  (hội thoại AI và tin nhắn; database của conversation_service)
#   - clinical:      scripts/seed/clinical.sql      (lịch hẹn đủ trạng thái)
#                    scripts/seed/clinical_booking.sql (lịch theo ca tính từ hôm nay: đủ trạng thái cho lễ tân, bác sĩ, hồ sơ bệnh nhân)
#   - encounter:     scripts/seed/encounter.sql     (lần khám, nháp tổn thương / xét nghiệm, phiếu kết luận; khớp appointments.encounter_id)
#   - identity:      dữ kiện mẫu scripts/seed/patient_facts.json ghi vào patient_profiles (long_term_facts)
# Giữ nguyên schema, flyway_schema_history, ca khám clinic_shifts (cấu hình do migration V15 nạp), bảng tài liệu trong database knowledge, chunk sách trong Qdrant, đồ thị sách/DermO trong Neo4j, bucket sách (derma-documents, derma-books).
# Cần `make infra` và các service đã chạy Flyway ít nhất một lần.
# Dùng: ./scripts/reseed-user-data.sh [--yes]   (--yes bỏ bước hỏi xác nhận)
# Biến môi trường (có mặc định): POSTGRES_CONTAINER, QDRANT_URL, QDRANT_API_KEY (mặc định đọc từ knowledge_service/.env), QDRANT_FINAL_REPORT_COLLECTION, MINIO_ENDPOINT/MINIO_ACCESS_KEY/MINIO_SECRET_KEY/MINIO_BUCKET.
set -e
cd "$(dirname "$0")/.."
CONTAINER="${POSTGRES_CONTAINER:-derma-postgres}"
QDRANT_URL="${QDRANT_URL:-http://localhost:6333}"
QDRANT_COLLECTION="${QDRANT_FINAL_REPORT_COLLECTION:-derma_finalize_reports}"
SEED=identity_service/src/main/resources/db/seed/V2__seed_demo.sql

# key Qdrant nằm trong .env của knowledge (đã gitignore); không in ra màn hình
if [ -z "${QDRANT_API_KEY+x}" ] && [ -f knowledge_service/.env ]; then
  QDRANT_API_KEY=$(grep -E '^QDRANT_API_KEY=' knowledge_service/.env | cut -d= -f2- | tr -d "\"'" || true)
fi


if [ "$1" != "--yes" ]; then
  printf "Sẽ XOÁ toàn bộ dữ liệu người dùng: database identity/consultation/clinical/encounter, bộ nhớ và checkpoint của agent (database ai), ca bệnh cũ trong Qdrant (%s), ảnh đính kèm trong MinIO; rồi nạp lại seed. Tiếp tục? [y/N] " "$QDRANT_COLLECTION"
  read -r answer
  [ "$answer" = "y" ] || { echo "Đã huỷ."; exit 1; }
fi

# dừng sớm nếu database chưa được service tạo bảng (Flyway chưa chạy)
for db in identity consultation clinical encounter; do
  docker exec "$CONTAINER" psql -U postgres -d "$db" -tAc "SELECT 1 FROM flyway_schema_history LIMIT 1" | grep -q 1 \
    || { echo "database $db chưa có flyway_schema_history: chạy service tương ứng một lần trước."; exit 1; }
done

for db in identity consultation clinical encounter; do
  tables=$(docker exec "$CONTAINER" psql -U postgres -d "$db" -tAc \
    "SELECT string_agg(quote_ident(tablename), ',') FROM pg_tables WHERE schemaname='public' AND tablename NOT IN ('flyway_schema_history', 'clinic_shifts')")
  echo "==> truncate $db: $tables"
  docker exec "$CONTAINER" psql -U postgres -d "$db" -v ON_ERROR_STOP=1 -c "TRUNCATE $tables RESTART IDENTITY CASCADE"
done

echo "==> nạp seed identity"
docker exec -i "$CONTAINER" psql -U postgres -d identity -v ON_ERROR_STOP=1 < "$SEED"
# lễ tân + doctor-2 (seed Flyway V4) và bệnh nhân / bác sĩ cho luồng đặt lịch
docker exec -i "$CONTAINER" psql -U postgres -d identity -v ON_ERROR_STOP=1 < identity_service/src/main/resources/db/seed/V4__seed_receptionist_doctor.sql
docker exec -i "$CONTAINER" psql -U postgres -d identity -v ON_ERROR_STOP=1 < scripts/seed/identity_booking.sql
# V2/V4 là migration Flyway giữ nguyên hash mật khẩu cũ: áp V5 để mọi tài khoản mẫu dùng mật khẩu mới
docker exec -i "$CONTAINER" psql -U postgres -d identity -v ON_ERROR_STOP=1 < identity_service/src/main/resources/db/seed/V5__seed_stronger_password.sql

echo "==> nạp seed consultation"
docker exec -i "$CONTAINER" psql -U postgres -d consultation -v ON_ERROR_STOP=1 < scripts/seed/consultation.sql
echo "==> nạp seed clinical"
docker exec -i "$CONTAINER" psql -U postgres -d clinical -v ON_ERROR_STOP=1 < scripts/seed/clinical.sql
docker exec -i "$CONTAINER" psql -U postgres -d clinical -v ON_ERROR_STOP=1 < scripts/seed/clinical_booking.sql
echo "==> nạp seed encounter"
docker exec -i "$CONTAINER" psql -U postgres -d encounter -v ON_ERROR_STOP=1 < scripts/seed/encounter.sql

# Qdrant cũ: xoá điểm nếu collection còn tồn tại. Bộ lọc luôn đúng vì mọi điểm đều có case_id khác "__none__".
echo "==> Qdrant: xoá điểm trong $QDRANT_COLLECTION"
status=$(curl -s -o /tmp/reseed-qdrant.out -w '%{http_code}' -X POST "$QDRANT_URL/collections/$QDRANT_COLLECTION/points/delete?wait=true" \
  -H "api-key: ${QDRANT_API_KEY:-}" -H 'content-type: application/json' \
  -d '{"filter":{"must_not":[{"key":"case_id","match":{"value":"__none__"}}]}}')
if [ "$status" != "200" ] && [ "$status" != "404" ]; then
  echo "Qdrant trả HTTP $status: $(cat /tmp/reseed-qdrant.out)" >&2
  exit 1
fi

# agent: checkpoint theo hội thoại và bộ nhớ theo bệnh nhân; giữ bảng *_migrations để service không chạy lại migration
echo "==> Postgres ai: xoá checkpoint và bộ nhớ agent"
# Bảng store chỉ có khi service đã khởi tạo bộ nhớ dài hạn.
docker exec -i "$CONTAINER" psql -U postgres -d ai -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
TRUNCATE langgraph.checkpoint_blobs, langgraph.checkpoint_writes, langgraph.checkpoints;
DO $$
BEGIN
  IF to_regclass('langgraph.store') IS NOT NULL THEN
    TRUNCATE langgraph.store;
  END IF;
END
$$;
COMMIT;
SQL

# MinIO: chỉ bucket ảnh đính kèm, xoá bằng S3 API (object nằm dạng thư mục xl.meta nên không rm tay được); bucket sách không đụng tới
echo "==> MinIO: xoá ảnh đính kèm trong ${MINIO_BUCKET:-derma-attachments}"
MINIO_BUCKET="${MINIO_BUCKET:-derma-attachments}" knowledge_service/.venv/bin/python -c '
import os
from minio import Minio
from minio.deleteobjects import DeleteObject

client = Minio(os.environ.get("MINIO_ENDPOINT", "localhost:9000"), os.environ.get("MINIO_ACCESS_KEY", "minio"), os.environ.get("MINIO_SECRET_KEY", "minio123"), secure=False)
bucket = os.environ["MINIO_BUCKET"]
names = [DeleteObject(o.object_name) for o in client.list_objects(bucket, recursive=True)]
errors = list(client.remove_objects(bucket, names))
if errors:
    raise SystemExit(f"MinIO không xoá được {len(errors)} đối tượng: {errors[0]}")
print(f"đã xoá {len(names)} ảnh")
'

echo "==> identity: nạp dữ kiện mẫu vào hồ sơ"
(cd knowledge_service && uv run python ../scripts/migrate-patient-facts.py --seed ../scripts/seed/patient_facts.json --apply)

echo "Xong: user-1, doctor-1, admin-1 (mật khẩu Derma@2026), hồ sơ bệnh nhân, 7 hội thoại AI, lịch hẹn ở mọi trạng thái (gồm lịch theo ca hôm nay), báo cáo kết luận và dữ kiện mẫu trong hồ sơ."
