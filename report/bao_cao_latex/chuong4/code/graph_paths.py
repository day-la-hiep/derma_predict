# Đường đi từ node giá trị v tới bệnh d (ngoài DiseaseLesion). Mỗi mẫu gán r = cạnh tới v (mang polarity),
# hop = cạnh tới d (cùng mang câu trích). Graph có thêm loại node hay quan hệ tới bệnh: thêm một dòng.
_PATHS: dict[str, str] = {
    "site": "MATCH (d:Disease)-[r:HAS_SITE]->(v:BodySite) WITH d, v, r, r AS hop",
    "symptom": "MATCH (d:Disease)-[r:HAS_SYMPTOM]->(v:Symptom) WITH d, v, r, r AS hop",
    # phân bố, hoặc đặc điểm sách nêu không gắn tổn thương nào
    "descriptor": "MATCH (d:Disease)-[r:HAS_DESCRIPTOR]->(v:Descriptor) WITH d, v, r, r AS hop",
    "pathogen": "MATCH (d:Disease)-[r:CAUSED_BY]->(v:Pathogen) WITH d, v, r, r AS hop",
    "trigger": "MATCH (d:Disease)-[r:TRIGGERED_BY]->(v) WITH d, v, r, r AS hop",
}
