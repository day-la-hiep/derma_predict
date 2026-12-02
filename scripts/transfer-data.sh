#!/usr/bin/env bash
#   scripts/transfer-data.sh pack             # đóng gói các thư mục bind mount sau khi dừng hạ tầng
#   scripts/transfer-data.sh export|restore   # backup named volume của Compose cũ
# Prod: VOL_PREFIX=derma-hospital-prod_ BACKUP_DIR=... scripts/transfer-data.sh export

set -euo pipefail
cd "$(dirname "$0")"  # scripts/

VOL_PREFIX="${VOL_PREFIX:-derma-hospital_derma-}"
BACKUP_DIR="$(realpath -m "${BACKUP_DIR:-./backup}")"
SERVICES=(postgres minio qdrant neo4j)

check_stopped() {
  local running
  running=$(docker ps --format '{{.Names}}' --filter "volume=${VOL_PREFIX}${1}_data" | tr '\n' ' ')
  [[ -z "$running" ]] || { echo "Container đang dùng volume ${VOL_PREFIX}${1}_data: $running— tắt stack trước (docker compose down, không -v)." >&2; exit 1; }
}

case "${1:-}" in
  pack)
    deploy_dir="$(cd ../deploy && pwd -P)"
    data_dir="$deploy_dir/internal_data"
    mounts=(postgres redis rabbitmq qdrant neo4j-kb minio)
    archive_paths=()
    for mount in "${mounts[@]}"; do
      [[ -d "$data_dir/$mount" ]] || { echo "Thiếu $data_dir/$mount" >&2; exit 1; }
      running=$(docker ps --filter "volume=$data_dir/$mount" --format '{{.Names}}')
      if [[ -n "$running" ]]; then
        echo "$running đang dùng $data_dir/$mount. Dừng stack trước khi đóng gói." >&2
        exit 1
      fi
      archive_paths+=("internal_data/$mount")
    done

    mkdir -p "$BACKUP_DIR"
    archive="$BACKUP_DIR/internal_data-$(date +%Y%m%d-%H%M%S).tar.gz"
    temporary_archive=$(mktemp "$BACKUP_DIR/.internal_data.XXXXXXXX")
    trap 'rm -f -- "$temporary_archive"' EXIT
    docker run --rm --mount "type=bind,source=$data_dir,target=/snapshot/internal_data,readonly" alpine \
      tar -czf - -C /snapshot "${archive_paths[@]}" > "$temporary_archive"
    ln -- "$temporary_archive" "$archive"
    ls -lh "$archive"
    ;;
  export)
    mkdir -p "$BACKUP_DIR"
    for s in "${SERVICES[@]}"; do
      docker volume inspect "${VOL_PREFIX}${s}_data" >/dev/null || { echo "Không có volume ${VOL_PREFIX}${s}_data (sai VOL_PREFIX?)" >&2; exit 1; }
      check_stopped "$s"
    done
    for s in "${SERVICES[@]}"; do
      echo "==> export $s"
      docker run --rm -v "${VOL_PREFIX}${s}_data:/data:ro" -v "$BACKUP_DIR:/out" alpine \
        tar czf "/out/${s}.tar.gz" -C /data .
    done
    ls -lh "$BACKUP_DIR"
    ;;
  restore)
    for s in "${SERVICES[@]}"; do
      [[ -f "$BACKUP_DIR/${s}.tar.gz" ]] || { echo "Thiếu $BACKUP_DIR/${s}.tar.gz" >&2; exit 1; }
      docker volume create "${VOL_PREFIX}${s}_data" >/dev/null
      check_stopped "$s"
    done
    echo "!! Sẽ GHI ĐÈ toàn bộ dữ liệu trong volume ${SERVICES[*]} (prefix ${VOL_PREFIX})."
    read -r -p "Gõ 'yes' để tiếp tục: " ok
    [[ "$ok" == "yes" ]] || exit 1
    for s in "${SERVICES[@]}"; do
      echo "==> restore $s"
      docker run --rm -v "${VOL_PREFIX}${s}_data:/data" -v "$BACKUP_DIR:/in:ro" alpine \
        sh -c "find /data -mindepth 1 -delete && tar xzf /in/${s}.tar.gz -C /data"
    done
    echo "Xong. Bật lại: docker compose up -d (không chạy migrate/init-db)."
    ;;
  *)
    echo "Dùng: $0 pack|export|restore" >&2; exit 1 ;;
esac
