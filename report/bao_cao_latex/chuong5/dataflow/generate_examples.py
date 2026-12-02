"""Sinh ví dụ giả lập bằng các hàm biến đổi hiện tại, không gọi LLM hoặc cơ sở dữ liệu."""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT / 'ai_service'), str(ROOT / 'shared')]
from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime
from derma_shared.core_prediction import CorePrediction
from app.context.agent_context import AgentContext
from app.tools.v3.extract_slots import Slots
from app.graph.v3.intake import build_facts, link_groups
from app.graph.v3.core_predict import build_presentations
from app.graph.v3.gather import build_presentation_query
from app.graph.v3.label import build_evidence
from app.graph.v3.deliberate import Reflection, get_askable, build_reflect_context, check_reflection
from app.graph.v3.conclude import finalize
from app.tools.v3.red_flag_rules import check_red_flags, get_urgency
from app.state.v3.facts import merge_facts

OUT = Path(__file__).parent
outputs = {}

def compact_json(value, level=0):
    inline = json.dumps(value, ensure_ascii=False)
    if len(inline) <= 125 or not isinstance(value, (dict, list)):
        return inline
    indent = '  ' * (level + 1)
    if isinstance(value, dict):
        lines = [indent + json.dumps(k, ensure_ascii=False) + ': ' + compact_json(v, level + 1) for k, v in value.items()]
        return '{\n' + ',\n'.join(lines) + '\n' + '  ' * level + '}'
    return '[\n' + ',\n'.join(indent + compact_json(v, level + 1) for v in value) + '\n' + '  ' * level + ']'

def show(name, data, text=False):
    outputs[name] = data
    content = data if text else compact_json(data)
    source = OUT / f'{name}.txt'
    source.write_text(content + '\n')
    highlighted = subprocess.check_output(['pygmentize', '-l', 'text' if text else 'json', '-f', 'latex', '-O', 'commandprefix=PY', str(source)], text=True)
    header = r'\begin{Verbatim}[commandchars=\\\{\},frame=single,framesep=5pt,breaklines=true,breakanywhere=true,fontsize=\fontsize{10pt}{12pt}\selectfont]'
    (OUT / f'{name}.tex').write_text(header + '\n' + highlighted.split('\n', 1)[1])

def select(record, *fields):
    return {field: record[field] for field in fields}

# Các câu trả lời LLM và nguồn tri thức dưới đây đều là dữ liệu giả lập.
slots = Slots.model_validate({'items': [
    {'slot': 'morphology', 'text': 'dát', 'text_en': 'macule', 'presentation_key': 1, 'ref': 1},
    {'slot': 'color', 'text': 'đỏ', 'text_en': 'red', 'presentation_key': 1, 'ref': 1},
    {'slot': 'location', 'text': 'tay', 'text_en': 'upper limb', 'presentation_key': 1, 'ref': 1},
]})
show('01_input', 'Tin nhắn m1: Có một dát đỏ ở tay.\nẢnh đính kèm: không có.\nDữ kiện đã biết: chưa có.\nCâu vừa hỏi: chưa có.', True)
show('02_slots', {'items': [select(s.model_dump(), 'slot', 'text', 'assertion', 'presentation_key', 'ref') for s in slots.items]})
facts = build_facts(slots.items, ['m1'], [])
# Giả lập kết quả tra mã, không khẳng định các mã này có trong dữ liệu triển khai.
for fact, node_id in zip(facts, ['Lesion:demo_macule', 'Color:demo_red', 'BodySite:demo_arm'], strict=True):
    fact.graph_id = node_id
presentations = build_presentations(facts, 'm1')
show('03_group', {'presentation_id': presentations[0].presentation_id, 'components': [select(c.model_dump(), 'role', 'text', 'present', 'graph_id', 'source_ref') for c in presentations[0].components]})
flags = check_red_flags(facts, [])
show('04_safety', {'urgency': get_urgency(flags), 'red_flags': flags})
query, entities = build_presentation_query(presentations[0])
show('05_query', {'graph_match': {'presentations': [p.presentation_id for p in presentations]}, 'hybrid_search': {'query': query, 'entities': [e.model_dump() for e in entities]}})
# Không dùng tên bệnh, số trang hoặc trích dẫn sách thật trong ví dụ giả lập.
quote = 'Nội dung căn cứ giả lập dùng để minh họa liên kết dữ liệu.'
prediction = CorePrediction.model_validate({'candidates': [{
    'disease_id': 'disease:demo_A', 'name': 'Bệnh minh họa A',
    'match': {'patient_presentation_id': 'm1:1', 'graph_presentation_id': 'presentation:demo_A',
              'graph_presentation_name': 'Mẫu minh họa A', 'coverage': 'partial',
              'missing': ['ngứa'], 'contradicted': [], 'contextual': False,
              'matched': [c.model_dump() for c in presentations[0].components],
              'evidence': {'id': 'quote_demo', 'document_id': 'book_demo', 'title': 'Tài liệu giả lập',
                           'original_page': 1, 'quote': quote}}}]})
show('06_candidate', {'candidates': [{'disease_id': prediction.candidates[0].disease_id, 'name': prediction.candidates[0].name,
    'match': select(prediction.candidates[0].match.model_dump(), 'patient_presentation_id', 'graph_presentation_id', 'coverage', 'missing', 'contradicted')}]})
chunk = {'chunk_id': 'chunk_demo_01', 'title': 'Tài liệu giả lập', 'section': 'Mục minh họa', 'pages': '1', 'text': quote}
sources = [{'tool': 'hybrid_search', 'call': call, 'data': {'chunks': [chunk]}} for call in ['S2', 'S3']]
logs = [
 {'id': 'S1', 'node': 'gather', 'round': 0, 'tool': 'graph_match', 'purpose': 'so khớp graph', 'input': {'presentations': ['m1:1']}, 'ms': 0},
 {'id': 'S2', 'node': 'gather', 'round': 0, 'tool': 'hybrid_search', 'purpose': 'nhóm m1:1', 'input': {'query': query}, 'ms': 0},
 {'id': 'S3', 'node': 'gather', 'round': 0, 'tool': 'hybrid_search', 'purpose': 'ứng viên', 'input': {'query': 'Bệnh minh họa A'}, 'ms': 0},
]
state = {'messages': [HumanMessage(content='Có một dát đỏ ở tay.', id='m1')], 'facts': [f.model_dump() for f in facts],
         'presentations': [p.model_dump() for p in presentations], 'core_prediction': prediction.model_dump(),
         'sources': sources, 'tool_calls': logs, 'cnn_scores': [], 'conflicts': [], 'asked': [], 'rounds': 0,
         'urgency': get_urgency(flags)}
items = build_evidence(state)
state['evidence'] = [i.model_dump() for i in items]
show('07_evidence', [select(i.model_dump(), 'id', 'source', 'key', 'calls', 'graph_anchor') for i in items])
askable = get_askable(presentations, [], [])
context = build_reflect_context(state, items, askable)
(OUT / 'reflect_context_full.txt').write_text(context + '\n')
# Lược toàn bộ khối văn bản dài, đánh dấu ngay tại chỗ lược.
headings = ['## Nhóm tổn thương của người bệnh', '## Ứng viên graph (mức A)', '## Có thể hỏi (presentation_id: role)', '## Vòng tra thêm: đã dùng 0/2']
parts = context.split('\n## ')
selected = []
for part in parts:
    block = part if part.startswith('## ') else '## ' + part
    if any(block.startswith(h) for h in headings): selected.append(block.strip())
show('08_context', '\n[...]\n'.join(selected), True)
reflection = Reflection.model_validate({'next': 'ask', 'question': {'presentation_id': 'm1:1', 'role': 'WITH_SYMPTOM',
    'ack': 'Mình đã ghi nhận bạn có một dát đỏ ở tay.', 'reason': 'Cảm giác tại vùng này giúp đối chiếu mô tả rõ hơn.',
    'text': 'Vùng dát đỏ có ngứa hoặc rát không?'}, 'ranking': [{'disease_id': 'disease:demo_A', 'cites': ['E1']}],
    'reply_notes': ''})
show('09_decision', reflection.model_dump(exclude_defaults=True))
update, notes = check_reflection(reflection, state, items, askable)
show('10_checked', select(update, 'decision', 'question', 'asked'))
state.update(update)
result = asyncio.run(finalize(state, Runtime(context=AgentContext(user_id='demo', conversation_id='demo'))))
show('11_response', result['messages'][0].content, True)
next_slots = Slots.model_validate({'items': [{'slot': 'symptom', 'text': 'ngứa', 'text_en': 'itch', 'assertion': 'present',
    'existing_group': 1, 'answers_question': True, 'ref': 1}]})
new_facts = build_facts(next_slots.items, ['m2'], [])
link_groups(next_slots.items, new_facts, ['m1:1'])
merged = merge_facts(facts, new_facts)
next_groups = build_presentations(merged, 'm2')
show('12_next_turn', {'message': 'Hơi ngứa.', 'new_fact': select(new_facts[0].model_dump(), 'slot', 'text', 'assertion', 'source_ref', 'presentation_id'),
    'presentation_id': next_groups[0].presentation_id, 'roles_after_merge': [c.role for c in next_groups[0].components]})
# Minh họa nhánh thay thế tại cùng điểm đánh giá; không phải bước sau của nhánh hỏi.
retrieve = Reflection.model_validate({'next': 'retrieve', 'ranking': [], 'reply_notes': '', 'tool_calls': [
    {'tool': 'hybrid_search', 'query': 'Đặc điểm cảm giác tại tổn thương dạng dát', 'entities': [], 'disease_ids': []}]})
retrieval_update, _ = check_reflection(retrieve, state, items, askable)
show('13_retrieve', {'next': retrieve.next, 'tool_calls': retrieval_update['reflection']['tool_calls'],
    'decision': retrieval_update['decision'], 'rounds': retrieval_update['rounds']})
# Nhánh trả lời thay thế, vẫn dùng dữ liệu giả lập đã khai báo ở trên.
answer = Reflection.model_validate({'next': 'answer', 'ranking': [{'disease_id': 'disease:demo_A', 'cites': ['E1']}],
    'reply_notes': 'Đây là nội dung tham khảo giả lập để minh họa cách gắn nguồn [E2].'})
answer_update, _ = check_reflection(answer, state, items, askable)
answer_state = {**state, **answer_update}
answer_result = asyncio.run(finalize(answer_state, Runtime(context=AgentContext(user_id='demo', conversation_id='demo'))))
show('14_answer', answer_result['messages'][0].content, True)
(OUT / 'outputs.json').write_text(json.dumps(outputs, ensure_ascii=False, indent=2) + '\n')
assert len(items) == 2 and len(items[1].calls) == 2
assert update['decision'] == 'ask' and new_facts[0].presentation_id == 'm1:1'
assert next_groups[0].presentation_id == 'm1:1' and len(next_groups[0].components) == 4
print('Generated 14 examples. Verified deduplication, question routing, and cross-turn grouping using current code.')
