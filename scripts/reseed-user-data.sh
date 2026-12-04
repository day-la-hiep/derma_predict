#!/bin/sh
# Xoá dữ liệu người dùng rồi nạp lại seed demo:
#   - Postgres: toàn bộ bảng của database identity, consultation, clinical
#   - Qdrant:   dọn các điểm ca bệnh từ phiên bản cũ nếu collection còn tồn tại
#   - Neo4j:    graph bệnh nhân trong Neo4j (container kb-business)
#   - Postgres knowledge: graph_unmapped_terms
#   - Postgres ai: checkpoint hội thoại và bộ nhớ bệnh nhân của agent (schema langgraph)
#   - MinIO:    ảnh đính kèm tin nhắn (bucket derma-attachments)
# Sau khi dọn sạch, nạp lại:
#   - identity:      tài khoản + 4 hồ sơ (identity_service/.../db/seed/V2__seed_demo.sql, là migration Flyway nên không sửa nội dung),
#                    lễ tân + doctor-2 (db/seed/V4__seed_receptionist_doctor.sql), bác sĩ thứ ba + 7 bệnh nhân (scripts/seed/identity_booking.sql)
#   - consultation:  scripts/seed/consultation.sql  (hội thoại AI, tin nhắn, kênh theo dõi sau khám)
#   - clinical:      scripts/seed/clinical.sql      (đợt bệnh, giả thuyết, dữ kiện, lịch hẹn đủ trạng thái, lần khám, báo cáo kết luận)
#                    scripts/seed/clinical_booking.sql (lịch theo ca tính từ hôm nay: đủ trạng thái cho lễ tân, bác sĩ, hồ sơ bệnh nhân)
#   - Neo4j: gọi POST /internal/cases/reindex của knowledge để dựng từ báo cáo kết luận mẫu (cần knowledge đang chạy)
#   - Neo4j (graph theo dõi fact): scripts/seed/patient_facts.json qua POST /internal/patient-facts/apply của knowledge (cần knowledge đang chạy; fact theo vai trò graph core, `graph_id` ghi sẵn trong file, fact chưa chuẩn hoá được lưu trong graph_unmapped_terms)
# Giữ nguyên schema, flyway_schema_history, bảng tài liệu trong database knowledge, chunk sách trong Qdrant, đồ thị sách/DermO trong Neo4j, bucket sách (derma-documents, derma-books).
# Cần `make infra` và các service đã chạy Flyway ít nhất một lần.
# Dùng: ./scripts/reseed-user-data.sh [--yes]   (--yes bỏ bước hỏi xác nhận)
# Biến môi trường (có mặc định): POSTGRES_CONTAINER, NEO4J_CONTAINER, QDRANT_URL, QDRANT_API_KEY (mặc định đọc từ knowledge_service/.env), QDRANT_FINALIZE_REPORT_COLLECTION, MINIO_ENDPOINT/MINIO_ACCESS_KEY/MINIO_SECRET_KEY/MINIO_BUCKET, KNOWLEDGE_URL, INTERNAL_API_KEY (mặc định đọc từ knowledge_service/.env).
set -e
cd "$(dirname "$0")/.."
CONTAINER="${POSTGRES_CONTAINER:-derma-postgres}"
NEO4J_CONTAINER="${NEO4J_CONTAINER:-derma-neo4j-kb-business}"
QDRANT_URL="${QDRANT_URL:-http://localhost:6333}"
QDRANT_COLLECTION="${QDRANT_FINALIZE_REPORT_COLLECTION:-derma_finalize_reports}"
SEED=identity_service/src/main/resources/db/seed/V2__seed_demo.sql

# key Qdrant nằm trong .env của knowledge (đã gitignore); không in ra màn hình
if [ -z "${QDRANT_API_KEY+x}" ] && [ -f knowledge_service/.env ]; then
  QDRANT_API_KEY=$(grep -E '^QDRANT_API_KEY=' knowledge_service/.env | cut -d= -f2- | tr -d "\"'" || true)
fi

# mật khẩu Neo4j: dữ liệu có sẵn giữ mật khẩu lúc khởi tạo (NEO4J_PASSWORD trong .env của knowledge), không phải NEO4J_AUTH của compose
if [ -z "${NEO4J_PASSWORD+x}" ] && [ -f knowledge_service/.env ]; then
  NEO4J_PASSWORD=$(grep -E '^NEO4J_PASSWORD=' knowledge_service/.env | cut -d= -f2- | tr -d "\"'" || true)
fi
cypher() {
  docker exec -e NEO4J_USERNAME="${NEO4J_USERNAME:-neo4j}" -e NEO4J_PASSWORD="${NEO4J_PASSWORD:-}" "$NEO4J_CONTAINER" cypher-shell "$@"
}

if [ "$1" != "--yes" ]; then
  printf "Sẽ XOÁ toàn bộ dữ liệu người dùng: database identity/consultation/clinical, bộ nhớ và checkpoint của agent (database ai), ca bệnh trong Qdrant (%s), đồ thị bệnh nhân trong Neo4j, ảnh đính kèm trong MinIO; rồi nạp lại seed. Tiếp tục? [y/N] " "$QDRANT_COLLECTION"
  read -r answer
  [ "$answer" = "y" ] || { echo "Đã huỷ."; exit 1; }
fi

# dừng sớm nếu database chưa được service tạo bảng (Flyway chưa chạy)
for db in identity consultation clinical; do
  docker exec "$CONTAINER" psql -U postgres -d "$db" -tAc "SELECT 1 FROM flyway_schema_history LIMIT 1" | grep -q 1 \
    || { echo "database $db chưa có flyway_schema_history: chạy service tương ứng một lần trước."; exit 1; }
done

cypher "RETURN 1 AS ok" >/dev/null
docker exec "$CONTAINER" psql -U postgres -d knowledge -tAc "SELECT to_regclass('public.graph_unmapped_terms')" | grep -q graph_unmapped_terms \
  || { echo "Chạy make knowledge-migrate trước khi reseed."; exit 1; }

for db in identity consultation clinical; do
  tables=$(docker exec "$CONTAINER" psql -U postgres -d "$db" -tAc \
    "SELECT string_agg(quote_ident(tablename), ',') FROM pg_tables WHERE schemaname='public' AND tablename <> 'flyway_schema_history'")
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

# Qdrant cũ: xoá điểm nếu collection còn tồn tại. Bộ lọc luôn đúng vì mọi điểm đều có case_id khác "__none__".
echo "==> Qdrant: xoá điểm trong $QDRANT_COLLECTION"
status=$(curl -s -o /tmp/reseed-qdrant.out -w '%{http_code}' -X POST "$QDRANT_URL/collections/$QDRANT_COLLECTION/points/delete?wait=true" \
  -H "api-key: ${QDRANT_API_KEY:-}" -H 'content-type: application/json' \
  -d '{"filter":{"must_not":[{"key":"case_id","match":{"value":"__none__"}}]}}')
if [ "$status" != "200" ] && [ "$status" != "404" ]; then
  echo "Qdrant trả HTTP $status: $(cat /tmp/reseed-qdrant.out)" >&2
  exit 1
fi

echo "==> kb-business: xoá graph bệnh nhân"
cypher \
  "MATCH (n:Patient|PtPresentation|PtTriggerEvent) DETACH DELETE n"
docker exec "$CONTAINER" psql -U postgres -d knowledge -v ON_ERROR_STOP=1 -c "TRUNCATE graph_unmapped_terms"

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

KNOWLEDGE_URL="${KNOWLEDGE_URL:-http://localhost:3054}"
if [ -z "${INTERNAL_API_KEY+x}" ] && [ -f knowledge_service/.env ]; then
  INTERNAL_API_KEY=$(grep -E '^INTERNAL_API_KEY=' knowledge_service/.env | cut -d= -f2- | tr -d "\"'" || true)
fi
echo "==> knowledge: nạp fact mẫu vào graph theo dõi (scripts/seed/patient_facts.json)"
if curl -sf -m 5 -o /dev/null "$KNOWLEDGE_URL/openapi.json"; then
  KNOWLEDGE_URL="$KNOWLEDGE_URL" INTERNAL_API_KEY="${INTERNAL_API_KEY:-derma-internal-key-change-in-production}" python3 - <<'PY'
import json, os, urllib.request

for item in json.load(open("scripts/seed/patient_facts.json", encoding="utf-8")):
    request = urllib.request.Request(
        os.environ["KNOWLEDGE_URL"] + "/internal/patient-facts/apply", data=json.dumps(item).encode(), method="POST",
        headers={"X-Internal-Key": os.environ["INTERNAL_API_KEY"], "content-type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=300) as response:
        result = json.load(response)["data"]
    print(f"  {item['patient_id']}: ghi {result['applied']}/{len(item['facts'])} fact, chưa map {result['unmapped']}", "- bỏ: " + str(result["skipped"]) if result["skipped"] else "")
PY
else
  echo "knowledge ($KNOWLEDGE_URL) chưa chạy: fact mẫu chưa vào graph theo dõi; bật knowledge rồi chạy lại bước này (xem scripts/seed/patient_facts.json)." >&2
fi

echo "==> knowledge: đồng bộ báo cáo mẫu vào đồ thị bệnh nhân"
if curl -sf -m 5 -o /dev/null "$KNOWLEDGE_URL/docs" || curl -sf -m 5 -o /dev/null "$KNOWLEDGE_URL/openapi.json"; then
  if curl -sS -m 600 -X POST "$KNOWLEDGE_URL/internal/cases/reindex" -H "X-Internal-Key: ${INTERNAL_API_KEY:-derma-internal-key-change-in-production}"; then
    echo
  else
    echo "Reindex lỗi: chạy lại bằng 'make reindex-cases' khi knowledge sẵn sàng." >&2
  fi
else
  echo "knowledge ($KNOWLEDGE_URL) chưa chạy: chạy 'make reindex-cases' sau khi bật knowledge để đồng bộ đồ thị bệnh nhân." >&2
fi


echo "Xong: user-1, doctor-1, admin-1 (mật khẩu Derma@2026), 4 hồ sơ bệnh nhân và dữ liệu mẫu (7 hội thoại AI, 8 đợt bệnh, 7 lịch hẹn ở mọi trạng thái, 3 báo cáo kết luận, 4 kênh theo dõi)."
