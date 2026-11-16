.PHONY: infra infra-down services-db services-up services-down services-build test \
        identity consultation clinical gateway knowledge knowledge-worker knowledge-migrate ai frontend \
        identity-test consultation-test clinical-test gateway-test knowledge-test ai-test shared-test \
        reindex-cases tag-chunk-diseases build-kg-terms build-derma-ontology data-export data-restore reseed-users

# ---- hạ tầng (Postgres, Redis, RabbitMQ, Qdrant, Neo4j, MinIO, coturn) ----
infra:
	docker compose -f deploy/docker-compose.yml up -d

infra-down:
	docker compose -f deploy/docker-compose.yml down

# tạo database identity/consultation/clinical/knowledge/ai trong Postgres đang chạy; chạy lại không sao, không đụng database có sẵn
services-db:
	sh scripts/init-service-databases.sh

# xoá dữ liệu người dùng (identity/consultation/clinical + ca bệnh trong Qdrant + đồ thị bệnh nhân trong Neo4j) rồi nạp lại seed demo (tài khoản + dữ liệu mẫu ở scripts/seed/ + reindex Qdrant/Neo4j); hỏi xác nhận, thêm ARGS=--yes để bỏ hỏi
reseed-users:
	sh scripts/reseed-user-data.sh $(ARGS)

# xuất / khôi phục 4 volume (postgres, minio, qdrant, neo4j) vào scripts/backup; tắt stack trước (make infra-down)
data-export:
	$(if $(VOL_PREFIX),VOL_PREFIX=$(VOL_PREFIX)) ./scripts/transfer-data.sh export

data-restore:
	$(if $(VOL_PREFIX),VOL_PREFIX=$(VOL_PREFIX)) ./scripts/transfer-data.sh restore

# ---- chạy từng service trực tiếp (mỗi lệnh một terminal): gateway :3040, identity :3051, consultation :3052, clinical :3053, knowledge :3054, ai :3055 ----
gateway:
	cd gateway_service && ./mvnw -q spring-boot:run

identity:
	cd identity_service && ./mvnw -q spring-boot:run

consultation:
	cd consultation_service && ./mvnw -q spring-boot:run

clinical:
	cd clinical_service && ./mvnw -q spring-boot:run

knowledge:
	cd knowledge_service && uv run python -m app.main

# worker chạy các bước pipeline sách; không chạy thì bấm "Chạy" ở /admin/documents không có tác dụng
knowledge-worker:
	cd knowledge_service && uv run python -u -m app.workers.document_ingest_worker

knowledge-migrate:
	cd knowledge_service && uv run alembic upgrade head

ai:
	cd ai_service && uv run python -m app.main

# FE gọi qua gateway (:3040, mặc định trong next.config.ts); đổi BACKEND_URL trong fe/.env.local. Không gán biến ở đây vì biến process đè .env.local
frontend:
	cd fe && pnpm dev

# nạp lại Qdrant + đồ thị bệnh nhân từ báo cáo kết luận đã chốt ở clinical (knowledge phải đang chạy)
reindex-cases:
	curl -sS -X POST http://localhost:3054/internal/cases/reindex -H "X-Internal-Key: $${INTERNAL_API_KEY:-derma-internal-key-change-in-production}"

# gắn primary/mentioned_disease_ids cho chunk sách trong Qdrant (chạy lại sau mỗi lần index sách); ARGS=--dry-run để chỉ xem thống kê
tag-chunk-diseases:
	cd knowledge_service && uv run python -m app.scripts.tag_chunk_diseases $(ARGS)

# dựng collection tên thuật ngữ (phenotype / DermO / bệnh da liễu) để link theo nghĩa cho agent v3; ARGS=--recreate để dựng lại, --dry-run để chỉ đếm
build-kg-terms:
	cd knowledge_service && uv run python -m app.scripts.build_kg_terms $(ARGS)

# liên kết ICD-11 / DermO / DermLex với PrimeKG qua MONDO (dry-run: xuất crosswalk + tập bệnh da + báo cáo vào data_ingest/derma_ontology/output, chưa ghi Neo4j)
build-derma-ontology:
	cd knowledge_service && uv run python -m app.scripts.build_derma_ontology $(ARGS)

# ---- chạy bằng Docker: 6 service + worker (cần make infra và make services-db trước; OPENROUTER_API_KEY lấy từ .env ở gốc repo) ----
services-build:
	docker compose -f deploy/docker-compose.services.yml --env-file .env build

services-up:
	docker compose -f deploy/docker-compose.services.yml --env-file .env up -d

services-down:
	docker compose -f deploy/docker-compose.services.yml --env-file .env down

# ---- test ----
identity-test:
	cd identity_service && ./mvnw -q -B clean test

consultation-test:
	cd consultation_service && ./mvnw -q -B clean test

clinical-test:
	cd clinical_service && ./mvnw -q -B clean test

gateway-test:
	cd gateway_service && ./mvnw -q -B clean test

knowledge-test:
	cd knowledge_service && uv run python -m unittest discover -s tests -t .

ai-test:
	cd ai_service && uv run python -m unittest discover -s tests -t .

shared-test:
	cd shared && uv run python -m unittest tests.test_shared

# bốn service Spring + shared + ai (knowledge-test chạy riêng: còn 2 test graph_schema lỗi từ trước)
test: identity-test consultation-test clinical-test gateway-test shared-test ai-test
