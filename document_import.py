"""Parse exported Markdown as data; document contents never execute."""
import re
import uuid


def block(text, heading):
    match = re.search(r'^###\s+' + re.escape(heading) + r'\s*\n(.*?)(?=^###\s|\Z)', text, re.M | re.S)
    if not match:
        return ''
    code = re.search(r'```[^\n]*\n(.*?)```', match[1], re.S)
    return code[1].strip() if code else match[1].strip()


def parse_document(text):
    title = block(text, '쇼츠 제목')
    narration = block(text, '쇼츠 내용')
    if not title or not narration:
        raise ValueError('쇼츠 제목과 쇼츠 내용 섹션이 필요합니다.')
    pieces = re.split(r'\[\d+:\d{2}\]\s*', narration)
    prompts = [x.strip().strip('"') for x in block(text, '이미지 프롬프트').split('\n\n') if x.strip()]
    scenes = []
    if len(pieces) > 1 and pieces[0].strip():
        scenes.append(('인트로', pieces[0].strip().strip('"'), ''))
    bodies = pieces[1:] if len(pieces) > 1 else pieces
    outro = ''
    for i, paragraph in enumerate(bodies):
        if i == len(bodies)-1:
            # The export uses a separate quoted closing line after the last body.
            lines = paragraph.strip().split('\n\n')
            if len(lines) > 1 and lines[-1].strip().startswith('"'):
                outro = lines.pop().strip().strip('"')
                paragraph = '\n\n'.join(lines)
        scenes.append((f'본문 {i+1}', paragraph.strip(), prompts[i] if i < len(prompts) else ''))
    if outro:
        scenes.append(('아웃트로', outro, ''))
    url = re.search(r'https?://[^\s\])]+', block(text, '기사 링크'))
    return dict(id=str(uuid.uuid4()), title=title, team='콘텐츠팀', source=url[0] if url else '',
                state='draft', version=0, hashtags=block(text, '해시태그'), import_note='첨부 문서 원고 · 사실 검수 전',
                scenes=[dict(id=str(uuid.uuid4()), title=t, subtitle=s, speech=s,
                             prompt=pr, duration=24, image=None, audio=None) for t, s, pr in scenes])
