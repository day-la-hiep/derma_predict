# Chuyển dữ liệu hạ tầng sang máy khác

Dành cho người hoặc agent thực hiện từng bước. Dữ liệu nằm ở `deploy/internal_data/<service>` (bind mount của
`docker-compose.yml`). Các thư mục con thuộc UID của container (postgres `70`, neo4j `7474`, root...), nên user thường
**không đọc được** và trình nén của file manager sẽ báo lỗi permission. Mọi bước nén/giải nén dưới đây đều chạy `tar`
trong container `alpine` bằng root: không cần sudo, owner được giữ nguyên.

Quy tắc cho agent:
- Không chạy `docker compose down -v`, không xoá `internal_data/`, không ghi đè thư mục dữ liệu đã có. Gặp những trường
  hợp đó thì dừng lại và hỏi người dùng.
- Mỗi bước đều có lệnh kiểm tra. Nếu kiểm tra không đạt, dừng và báo nguyên văn lỗi.

## 1. Máy nguồn: đóng gói

```bash
cd deploy
uname -m                               # ghi lại kiến trúc CPU (x86_64 / aarch64)
docker compose down                    # dừng hẳn, KHÔNG -v: nén lúc Postgres/Qdrant đang ghi sẽ ra bản hỏng
docker compose ps -q | wc -l           # kiểm tra: phải là 0
docker run --rm -v "$PWD:/deploy:ro" -v "$PWD:/out" alpine \
  tar -czf /out/internal_data.tar.gz -C /deploy internal_data
ls -lh internal_data.tar.gz
```

Mang sang máy mới, ngoài file nén:
- `internal_data.tar.gz`
- `ai_service/.env`, `knowledge_service/.env` (key LLM, Qdrant, mật khẩu Neo4j; đã gitignore nên không có trong repo).

## 2. Máy đích: điều kiện

- Docker + Docker Compose v2. `uname -m` **phải giống** máy nguồn. Khác kiến trúc thì không copy thư mục Postgres được;
  dừng lại và hỏi người dùng (cần chuyển bằng `pg_dumpall`).
- Các port 5432, 6379, 5672, 15672, 6333, 6334, 9000, 9001, 17475, 17688 phải còn trống.
- **Máy đích là Windows:** làm mục 2.1 trước, sau đó mọi lệnh ở mục 3, 4 chạy trong terminal Ubuntu (WSL).

### 2.1. Chuẩn bị máy Windows

Docker trên Windows chạy trong máy ảo Linux. Dữ liệu và repo phải nằm trong ổ của WSL; đặt trên `C:\` (NTFS) thì
Postgres lỗi `wrong ownership`, Neo4j/Qdrant chạy rất chậm.

1. PowerShell (Run as Administrator), xong thì khởi động lại máy:
   ```powershell
   wsl --install -d Ubuntu
   wsl --set-default-version 2
   ```
   Mở Ubuntu lần đầu để tạo user Linux. Kiểm tra: `wsl -l -v` thấy `Ubuntu` với `VERSION 2`.
2. Cài Docker Desktop, trong Settings:
   - General: bật *Use the WSL 2 based engine*.
   - Resources → WSL integration: bật cho `Ubuntu`.
   - Kiểm tra trong terminal Ubuntu: `docker version` và `docker compose version` đều chạy được.
3. (Nên làm) Cấp đủ RAM cho WSL: tạo `C:\Users\<tên>\.wslconfig` rồi chạy `wsl --shutdown` trong PowerShell.
   ```ini
   [wsl2]
   memory=8GB
   ```
4. Trong terminal Ubuntu, clone repo vào home của WSL bằng git của Ubuntu:
   ```bash
   sudo apt update && sudo apt install -y git make
   git config --global core.autocrlf input
   cd ~ && git clone <url-repo> Derma_Hospital
   ```
   - **Không** clone bằng Git for Windows hay đặt repo ở `/mnt/c/...`: CRLF làm hỏng script `.sh` và entrypoint
     RabbitMQ trong compose (lỗi `$'\r': command not found`).
   - Kiểm tra: `pwd` trong repo bắt đầu bằng `/home/`, `file deploy/docker-compose.yml` không có chữ `CRLF`.
5. Đưa file từ Windows vào WSL. File ở `C:\Users\<tên>\Downloads` thấy được tại `/mnt/c/Users/<tên>/Downloads`:
   ```bash
   cp /mnt/c/Users/<tên>/Downloads/internal_data.tar.gz ~/Derma_Hospital/deploy/
   cp /mnt/c/Users/<tên>/Downloads/ai.env ~/Derma_Hospital/ai_service/.env
   cp /mnt/c/Users/<tên>/Downloads/knowledge.env ~/Derma_Hospital/knowledge_service/.env
   ```
   Explorer mở thư mục WSL được qua `\\wsl$\Ubuntu\home\<user-linux>\Derma_Hospital`. Có thể kéo thả, nhưng
   **giải nén vẫn phải theo lệnh ở mục 3**, không dùng 7-Zip/WinRAR (mất owner Linux).
6. Công cụ để chạy các service (cài trong Ubuntu, không cài bản Windows):
   ```bash
   sudo apt install -y openjdk-21-jdk                       # 4 service Spring + gateway (./mvnw)
   curl -LsSf https://astral.sh/uv/install.sh | sh          # knowledge_service, ai_service
   curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash - && sudo apt install -y nodejs   # fe/
   ```
   Kiểm tra: `java -version` ra 21, `uv --version`, `node --version`.
7. Trình duyệt Windows vào thẳng `http://localhost:3010` (FE), `:15672` (RabbitMQ), `:9001` (MinIO), `:17475`
   (Neo4j): WSL2 tự chuyển tiếp port localhost. Nếu không vào được, kiểm tra Windows Firewall hoặc tắt VPN.

Lưu ý Windows:
- Máy chip ARM (Snapdragon): `uname -m` trong WSL ra `aarch64`, khác máy nguồn `x86_64`, nên không copy được thư mục
  Postgres (xem mục 2).
- Port 5432/6379 có thể bị Postgres/Redis cài sẵn trên Windows chiếm: tắt service đó trong `services.msc`.
- Tắt WSL (`wsl --shutdown`) khi container đang chạy cũng như rút điện: chạy `docker compose stop` trước.

## 3. Máy đích: giải nén và chạy

```bash
cd <repo>/deploy
ls -A internal_data 2>/dev/null        # kiểm tra: phải trống hoặc không tồn tại; có dữ liệu thì dừng, hỏi người dùng
docker run --rm -v "$PWD:/deploy" -v "$PWD/internal_data.tar.gz:/in.tar.gz:ro" alpine \
  tar -xzpf /in.tar.gz -C /deploy
ls -ln internal_data                   # kiểm tra: postgres thuộc 70, neo4j-kb thuộc 7474
docker compose up -d --wait            # kiểm tra: mọi container healthy
```

Chép 2 file `.env` vào `ai_service/` và `knowledge_service/`. **Không** chạy `make services-db`, `make knowledge-migrate`
hay `make reseed-users`: dữ liệu đã có sẵn, reseed sẽ xoá dữ liệu người dùng.

## 4. Kiểm tra dữ liệu

```bash
docker exec derma-postgres psql -U postgres -c '\l'                       # có 5 database identity/consultation/clinical/knowledge/ai
curl -s -H 'api-key: derma_qdrant_2026' localhost:6333/collections        # có collection như máy cũ
```

Sau đó chạy các service (`make gateway`, `make identity`, ... xem CLAUDE.md mục 2), đăng nhập `admin-1` / `Derma@2026`,
mở `/admin/documents` và xem tài liệu, chunk có còn không.

## 5. Sự cố hay gặp

| Triệu chứng | Nguyên nhân | Cách xử lý |
|---|---|---|
| Postgres `permission denied` / `data directory has wrong ownership` | giải nén không bằng root, hoặc repo nằm trên NTFS | giải nén lại theo mục 3; Windows: chuyển repo vào WSL |
| Postgres `database files are incompatible` | khác major version hoặc khác kiến trúc CPU | giữ nguyên image trong compose; khác CPU thì dùng `pg_dumpall` |
| Neo4j sai mật khẩu | mật khẩu nằm trong dữ liệu cũ, `NEO4J_AUTH` không áp lại | dùng `NEO4J_PASSWORD` trong `knowledge_service/.env` cũ |
| RabbitMQ không lên | tên node cũ trong Mnesia | dời `internal_data/rabbitmq` đi (chỉ chứa hàng đợi tạm) rồi `up` lại |
| `port is already allocated` | máy đích đã chạy Postgres/Redis... | tắt dịch vụ đó hoặc đổi port trong compose |
