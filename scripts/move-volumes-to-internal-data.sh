#!/usr/bin/env bash
# Chép dữ liệu từ named volume cũ của deploy/docker-compose.yml sang deploy/internal_data/<service> (bind mount mới).
# Chạy một lần, sau khi tắt stack (docker compose stop / down, KHÔNG -v):
#   scripts/move-volumes-to-internal-data.sh
# Giữ container RabbitMQ đã dừng để lấy tên node trước khi Compose tạo lại.

set -euo pipefail
cd "$(dirname "$0")/../deploy"
TARGET="$(pwd)/internal_data"

# volume cũ -> thư mục mới (tương đối với deploy/internal_data)
MAPPINGS=(
  "derma-hospital_derma-postgres_data:postgres"
  "derma-hospital_derma-redis_data:redis"
  "derma-hospital_derma-rabbitmq_data:rabbitmq"
  "derma-hospital_derma-qdrant_data:qdrant"
  "derma-neo4j-kb-business-data:neo4j-kb"
  "derma-hospital_derma-minio_data:minio"
)

for pair in "${MAPPINGS[@]}"; do
  volume="${pair%%:*}"
  running=$(docker ps --format '{{.Names}}' --filter "volume=$volume" | tr '\n' ' ')
  [[ -z "$running" ]] || { echo "Container đang dùng volume $volume: $running— tắt stack trước (docker compose stop)." >&2; exit 1; }
done

if docker volume inspect derma-hospital_derma-rabbitmq_data >/dev/null 2>&1 &&
   [[ ! -f "$TARGET/rabbitmq/node.env" ]]; then
  # Mnesia lưu tên node cũ trong dữ liệu và hostname mặc định là id của container.
  rabbit_node="${RABBITMQ_NODENAME:-}"
  if [[ -z "$rabbit_node" ]]; then
    rabbit_node=$(docker inspect derma-rabbitmq --format '{{range .Config.Env}}{{println .}}{{end}}' 2>/dev/null |
      sed -n 's/^RABBITMQ_NODENAME=//p') || true
  fi
  if [[ -z "$rabbit_node" ]]; then
    rabbit_host=$(docker inspect derma-rabbitmq --format '{{.Config.Hostname}}' 2>/dev/null) || {
      echo "Cần container derma-rabbitmq cũ để xác định tên node. Nếu đã xoá, chạy lại với biến môi trường RABBITMQ_NODENAME lấy từ bản cũ." >&2
      exit 1
    }
    rabbit_node="rabbit@$rabbit_host"
  fi
fi

for pair in "${MAPPINGS[@]}"; do
  volume="${pair%%:*}"; dir="$TARGET/${pair#*:}"
  if ! docker volume inspect "$volume" >/dev/null 2>&1; then
    echo "bỏ qua $volume: không có volume này"
    continue
  fi
  if [[ -d "$dir" && -n "$(docker run --rm -v "$dir:/to:ro" alpine ls -A /to)" ]]; then
    # đã có dữ liệu ở chỗ mới: không ghi đè để tránh trộn hai bản
    echo "bỏ qua $volume: $dir đã có dữ liệu"
    continue
  fi
  mkdir -p "$(dirname "$dir")"
  staging_dir=$(mktemp -d "${dir}.copy.XXXXXXXX")
  echo "==> $volume -> ${dir#"$TARGET"/}"
  # cp -a giữ chủ sở hữu/quyền (postgres, neo4j chạy bằng uid riêng trong container)
  docker run --rm -v "$volume:/from:ro" -v "$staging_dir:/to" alpine sh -c "cp -a /from/. /to/"
  if [[ "${pair#*:}" == rabbitmq && -n "${rabbit_node:-}" ]]; then
    printf 'RABBITMQ_NODENAME=%s\n' "$rabbit_node" > "$staging_dir/node.env"
    unset rabbit_node
  fi
  mv -T "$staging_dir" "$dir"
done

if [[ -n "${rabbit_node:-}" ]]; then
  printf 'RABBITMQ_NODENAME=%s\n' "$rabbit_node" > "$TARGET/rabbitmq/node.env"
fi

echo "Xong. Khởi động lại: cd deploy && docker compose up -d (hoặc make infra)."
