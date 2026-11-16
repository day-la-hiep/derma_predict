# Trích tri thức Bộ Y tế và phạm vi cập nhật

## Phạm vi

Hardening dữ liệu chỉ áp dụng document `742d810f-a1c1-4096-9029-0297d51745e1` (Hướng dẫn chẩn đoán và điều trị da liễu, 330 trang). Các nguồn khác không tự chạy prompt mới; PrimeKG/DermO giữ nguyên để link node. Agent v3 đã có thay đổi retrieval dùng primary trước rồi mới fallback mentioned; đây là contract retrieval chung, không làm lại nhãn các sách khác.

## Luồng Bộ Y tế

1. Full run: ingest → toc → chunks → graph → index → graph_index. Graph và index vốn là hai nhánh phụ thuộc chunks; riêng lần chạy BYT phải có disease tags từ graph trước khi index. UI chạy index BYT trước graph sẽ báo lỗi cần hoàn thành tags.
2. Mỗi lô graph có target theo TOC và tối đa một chunk đệm trước/sau. Chunk đệm chỉ giải ngữ cảnh, không được cung cấp evidence hoặc nhãn cho target khác. Không thay đổi ranh giới chunk chỉ để thêm context.
3. Prompt xác định chủ thể từng mệnh đề, phạm vi phủ định và bệnh dùng để so sánh; thiếu thông tin không tương đương phủ định. Đoạn không rõ không được suy từ kiến thức LLM.
4. Quan hệ negative và câu trích có dấu hiệu so sánh được verifier riêng kiểm lại theo nguồn. Chỉ `supported` đi tiếp; kết quả khác lưu `graph/verification_rejected.json`. Đây vẫn là LLM kiểm LLM, không thay bác sĩ duyệt.
5. Câu evidence phải có nguyên văn ở target. Disease primary/mentioned có tên gốc, tên chuẩn và evidence target. Primary là nội dung chính, không phải mọi tên bệnh trong câu chẩn đoán phân biệt. ID chỉ có khi map node PrimeKG; tên chưa map vẫn giữ trong sidecar/payload, không tạo ID giả.
6. `graph/chunk_diseases.json` được sinh cùng graph và nạp vào Qdrant ở index; không dùng script tagging theo tiêu đề cũ để ghi đè nhãn BYT mới. `reviewed_by_extractor` là máy đã phân loại, không phải người/bác sĩ duyệt.
7. Cùng bệnh–phenotype có cả positive/negative trong BYT: hai phía để unlinked, chưa nạp; người duyệt reject phía sai rồi reapply graph để giải quyết. Không tự ưu tiên positive hoặc xoá negative trên toàn KG.
8. Nguồn này đã xác định trang PDF 317–330 là tài liệu tham khảo; profile noise_pages loại các trang đó khỏi nội dung được chunk. Không áp cùng range cho sách khác.

## Chạy và bảo toàn dữ liệu

Từ `knowledge_service/`:

```bash
.venv/bin/python -m app.scripts.refresh_byt_source
.venv/bin/python -u -m app.scripts.refresh_byt_source --apply --directory ../tmp/source_archives/byt_refresh_20261115
```

Không `--apply` chỉ in kế hoạch. Có `--apply`: tạo snapshot Qdrant, export cạnh DOC và copy artifact trước khi chạy; kiểm kích thước bản sao. Resume cùng directory bỏ qua các stage đã hoàn tất trong results.json; không dùng directory này cho một phiên bản pipeline khác mà không kiểm lại.

Backup của lần này: bucket tài liệu, prefix `archive/byt_refresh_20261115/`; manifest và export cạnh ở `tmp/source_archives/byt_refresh_20261115/`. Bản gốc các tài liệu khác vẫn ở `document/<id>/`, điểm Qdrant và cạnh DOC của họ không bị xoá. MinIO có bản copy PDF/pages/TOC/chunks/triples/index chính; figures và cache LLM ở vị trí gốc, không di chuyển.

Stage chạy force theo yêu cầu full pipeline và ban đầu để `pending_review`. Sau đó người dùng đã yêu cầu approve luôn: chạy lại command cùng directory với `--apply --approve` để xác nhận bằng service approve, ghi `operator_approval.json`; **không phải bác sĩ duyệt**, không sửa approved_at thủ công. Chưa có runner rollback tự động: dùng manifest/MinIO artifact và snapshot Qdrant nếu cần phục hồi; việc khôi phục dữ liệu phải được yêu cầu riêng.

## Giới hạn

- Prompt/verifier chỉ giảm rủi ro, không chứng minh mọi quan hệ đúng; các quan hệ có điều kiện/thể bệnh vẫn cần rà.
- Linker còn dùng từ điển + lexical candidates; có thể giữ tên bệnh nhưng không map ID, nhất là thuật ngữ tiếng Việt.
- Các cạnh sai/không chắc của sách khác đã được gỡ khỏi graph sách v3 đang hoạt động; bản trước lọc nằm trong backup và có thể restore cùng toàn bộ collection.
- Primary/mentioned vẫn là hai tập nhãn riêng. Agent v3 hiện truy vấn primary trước, thiếu mới lấy mentioned và giữ role trong evidence annotation; vì vậy chunk chỉ có primary không còn bị bỏ qua ở retrieval từng bệnh. Đây chỉ là thay đổi thứ tự truy vấn, không xác nhận nhãn đúng hoặc chữa lỗi chủ thể của các nguồn khác. Smoke E2E trước đây không kiểm chứng flow reflect mới.
- Script `tag_chunk_diseases` hiện giữ nguyên primary/mentioned BYT có `disease_tag_status=reviewed_by_extractor`; không dùng bản script cũ để ghi đè nhãn sau refresh. Có regression test cho TOC sai nhưng nhãn mới đúng.

## Kết quả refresh 2026-11-15

### Kiểm tra dữ liệu live 2026-11-16

- Qdrant `derma_document_chunks_v4` hiện có 361 point và tất cả thuộc BYT; primary ID ở 225 chunk, mentioned ID ở 99, có ít nhất một ID ở 272.
- Neo4j hiện có 684 cạnh `source='DOC'`, toàn bộ `document_id` là BYT. Bộ KG gốc vẫn nguyên: 3.461.809 cạnh có nguồn `KG`. Vì vậy phần document-derived trong Qdrant/Neo4j đã giới hạn BYT; toàn bộ Neo4j không chỉ có BYT vì còn PrimeKG/DermO.
- Runtime `KG_EDGE_SOURCES=['KG']`; API disease-profile psoriasis hiện trả 2 positive (`Arthritis`, `Arthralgia`), 0 negative, không có Nail pits. Cặp psoriasis–Nail pits không có cạnh trực tiếp trong Neo4j hiện tại. Claim Nail pits trái dấu trong trace E2E 15/11 thuộc snapshot trước đó và không còn đúng với dữ liệu live này.
- Cần retest E2E psoriasis trên collection hiện tại; report 15/11 dùng collection 4.901 point và không đại diện snapshot BYT-only hiện nay.

- Sáu stage đã chạy và được xác nhận qua service theo yêu cầu người vận hành; `operator_approval.json` không đại diện bác sĩ duyệt.
- Graph: 1.621 triple, 799 linked, 822 unlinked, 0 lỗi gọi LLM; 732 evidence không khớp nguyên văn bị loại. Graph index ghi 684 cạnh (20 negative), bỏ 91 self-loop và gộp 24 cạnh trùng. Verifier loại 8 mục.
- Qdrant: 361 point BYT và 4.901 point tổng. Nhãn có mặt ở 361/361 chunk; 225 chunk có primary ID, 99 chunk có mentioned ID. Neo4j DOC: BYT 684 cạnh; Andrews 7.731 và ĐH Y Dược TP.HCM 273, giữ nguyên.
- Toàn collection hiện có primary ID ở 829/4.901 chunk, mentioned ID ở 4.130/4.901 và ít nhất một nhãn ở 4.337/4.901. Trong BYT, psoriasis có 5 primary và 9 mentioned chunk; PRP có 3 primary, không có mentioned. Đây là độ phủ ID, không phải độ chính xác nhãn.
- E2E cũ qua Docker demo stack lỗi và không kiểm tra KB hiện tại. Retest mới qua Next API proxy → gateway → consultation → AI → knowledge hoàn tất 2 lượt psoriasis trên profile trống (109,4 s và 55,5 s); mỗi lượt có tool results, token delta, `message.done` và disclaimer. Trace dùng BYT chunk `c00177` có primary `disease:5083`. Lượt 1 psoriasis đứng trên PRP ở fuse 0,50/0,49; lượt 2 PRP lại cao hơn ở fuse 0,60/0,47 sau khi thêm Nail pits, nhưng reflect xếp psoriasis confidence cao và hỏi đau khớp. Hai lượt đều dừng ở ask, chưa test final clinical persistence. `/chats` vẫn trả 500 do lỗi resolve font module Turbopack; API proxy hoạt động. Report tại `tmp/log/chunk-disease-e2e-clean/`; lượt đầu profile cũ có history được lưu riêng ở `tmp/log/chunk-disease-e2e/`, không dùng kết luận ranking.

## Chỉ giữ sách Bộ Y tế trong dữ liệu v3 đang hoạt động

Theo yêu cầu sau đợt E2E, đã lọc stack v3 chính (`localhost:6333`/`localhost:7687`), không phải Docker demo worktree. Trước khi lọc, backup ba collection sách bằng snapshot, export 8.688 cạnh `DOC`, và 2.437 giá trị `book_mentions`; snapshot được kiểm tra size/SHA-256 và lưu local + MinIO prefix `archive/v3_byt_only_20261115/`. Có hướng dẫn/script restore tại `tmp/source_archives/v3_byt_only_20261115/RESTORE.md` và `restore.py`.

Sau lọc, Qdrant v4 chỉ còn 361 chunk Bộ Y tế; Qdrant v2 còn 378 chunk cũ của chính tài liệu Bộ Y tế; collection legacy từ nguồn khác rỗng. Neo4j chỉ còn 684 cạnh `source='DOC'` của Bộ Y tế; 3.461.809 cạnh nền PrimeKG/DermO được giữ, không còn node DOC-only. `book_mentions` được tính lại theo 361 chunk BYT (160 bệnh có số liệu, tổng 432 lượt). PDF, pages, chunks và metadata các sách khác trong MinIO/Postgres vẫn được giữ; chỉ dữ liệu sách trong Qdrant/graph hoạt động bị lọc.
