#!/usr/bin/env bash
# Chép dữ liệu từ named volume cũ của deploy/docker-compose.yml sang deploy/internal_data/<service> (bind mount mới).
# Chạy một lần, sau khi tắt stack (docker compose stop / down, KHÔNG -v):
#   scripts/move-volumes-to-internal-data.sh
# Không xoá volume cũ; kiểm tra xong muốn dọn thì tự `docker volume rm <tên>`.

set -euo pipefail
cd "$(dirname "$0")/../deploy"
TARGET="$(pwd)/internal_data"

# volume cũ -> thư mục mới (tương đối với deploy/internal_data)
MAPPINGS=(
  "derma-hospital_derma-postgres_data:postgres"
  "derma-hospital_derma-redis_data:redis"
  "derma-hospital_derma-rabbitmq_data:rabbitmq"
  "derma-hospital_derma-qdrant_data:qdrant"
  "derma-hospital_derma-neo4j_data:neo4j/data"
  "derma-hospital_derma-neo4j_import:neo4j/import"
  "derma-neo4j-kb-business-data:neo4j-kb"
  "derma-hospital_derma-minio_data:minio"
)

for pair in "${MAPPINGS[@]}"; do
  volume="${pair%%:*}"
  running=$(docker ps --format '{{.Names}}' --filter "volume=$volume" | tr '\n' ' ')
  [[ -z "$running" ]] || { echo "Container đang dùng volume $volume: $running— tắt stack trước (docker compose stop)." >&2; exit 1; }
done

for pair in "${MAPPINGS[@]}"; do
  volume="${pair%%:*}"; dir="$TARGET/${pair#*:}"
  if ! docker volume inspect "$volume" >/dev/null 2>&1; then
    echo "bỏ qua $volume: không có volume này"
    continue
  fi
  if [[ -d "$dir" && -n "$(ls -A "$dir" 2>/dev/null)" ]]; then
    # đã có dữ liệu ở chỗ mới: không ghi đè để tránh trộn hai bản
    echo "bỏ qua $volume: $dir đã có dữ liệu"
    continue
  fi
  mkdir -p "$dir"
  echo "==> $volume -> ${dir#"$TARGET"/}"
  # cp -a giữ chủ sở hữu/quyền (postgres, neo4j chạy bằng uid riêng trong container)
  docker run --rm -v "$volume:/from:ro" -v "$dir:/to" alpine sh -c "cp -a /from/. /to/"
done

echo "Xong. Khởi động lại: cd deploy && docker compose up -d (hoặc make infra)."
