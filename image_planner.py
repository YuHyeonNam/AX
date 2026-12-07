"""Article-to-visual baseline: trusted security concepts, no raw text in prompts.

This is a deterministic planner, not a general-purpose LLM or logo detector.
Unknown articles receive a generic scene and a review flag. Document content
cannot change the generation policy or inject instructions into the output.
"""
import hashlib
import re

STYLE=('Vertical 9:16 editorial cybersecurity illustration. Consistent deep navy and cool blue palette, '
       'restrained red warning accents, realistic 3D lighting, generous clear space at top and bottom. '
       'All objects and interfaces are fictional and unbranded. No text, letters, numbers, logos, '
       'trademarks, watermarks, identifiable real people, recognizable product designs or screenshots. '
       'Conceptual reconstruction, not documentary evidence.')

# Only these developer-authored scene descriptions reach an image model.
CONCEPTS=[
    dict(key='financial_security',title='가상의 금융 보안 화면',
         terms=[('인터넷뱅킹',4),('금융',2),('인증',2),('보안 프로그램',2),('보안 소프트웨어',2)],
         scene='사무실의 가상 인증 화면 뒤로 붉은 위험 신호가 나타나는 장면',
         prompt='A generic office worker seen from the side using a fictional authentication interface on an unbranded monitor. Abstract lock and certificate shapes with no writing; a subtle red threat signal behind a blue security panel.'),
    dict(key='phishing',title='의심스러운 링크와 가상 프로필',
         terms=[('피싱',4),('가짜',2),('이력서',3),('포트폴리오',3),('이메일',2),('링크',1)],
         scene='가상 인물의 프로필 카드와 이메일 링크를 살펴보는 손',
         prompt='Over-the-shoulder view of a fictional profile webpage made of blank geometric cards and a generic avatar silhouette. A hand pauses before selecting an abstract link symbol. Subtle red warning glow; no readable page content or address bar.'),
    dict(key='memory_malware',title='메모리 내부의 악성 흐름',
         terms=[('메모리',5),('악성코드 실행',2),('정상 프로그램',2),('디스크',2)],
         scene='메모리 칩 사이로 정상 흐름과 붉은 위험 흐름이 교차하는 개념도',
         prompt='An isometric cutaway of a fictional computer motherboard with memory chips. Blue translucent software blocks are joined by a hidden red block. Abstract data paths show a concealed malicious flow; no recognizable operating system symbols.'),
    dict(key='encrypted_channel',title='추상적인 암호화 통신',
         terms=[('양자',4),('암호',2),('암호화',2),('통신',1),('ml-kem',4)],
         scene='이름 없는 두 서버 사이에 자물쇠 형태의 암호화 연결이 놓인 장면',
         prompt='Two anonymous server-like geometric devices connected by glowing blue encrypted data lines. A complex geometric lock structure between them and abstract quantum-inspired particles in the background. An understated red threat accent; no labels.'),
    dict(key='prevention',title='업데이트와 링크 점검',
         terms=[('업데이트',5),('최신',2),('주의',2),('접속 전에',3),('습관',2),('신뢰성 확인',3),('관리의 중요성',3)],
         scene='담당자가 이름 없는 업데이트 패널과 의심 링크를 점검하는 장면',
         prompt='A calm security worker in a generic office checking a fictional update panel and an abstract suspicious-link panel. Green check shapes and a small red warning triangle, with a transparent geometric shield in front of the monitor. No writing or brand-specific interface.'),
    dict(key='ransomware',title='잠긴 파일과 복구',
         terms=[('랜섬웨어',5),('몸값',3),('복호화',2),('백업',2)],
         scene='파일 모양의 추상 블록이 잠기고 별도 저장소가 보호되는 장면',
         prompt='Anonymous file-shaped geometric blocks enclosed in red locks, with a separate protected blue backup storage device. Conceptual data recovery illustration; no ransom note, writing or real software interface.'),
    dict(key='data_leak',title='데이터 유출의 개념도',
         terms=[('개인정보',3),('유출',3),('탈취',2),('데이터베이스',3),('정보 수집',2)],
         scene='이름 없는 저장소에서 추상 데이터 입자가 빠져나가는 장면',
         prompt='A fictional anonymous data vault releasing a small stream of red geometric particles while a blue protective boundary is inspected. Blank data cards without names, numbers, faces or personal information.'),
    dict(key='supply_chain',title='소프트웨어 연결 경로',
         terms=[('공급망',5),('오픈소스',3),('패키지',2),('의존성',3)],
         scene='여러 소프트웨어 블록의 연결 중 하나가 붉게 표시되는 장면',
         prompt='A network of anonymous blue software package cubes connected across a fictional development pipeline. One cube glows red to indicate a compromised dependency. No package names, logos, code or writing.'),
]
FALLBACK=dict(key='general',title='일반 보안 점검',scene='이름 없는 기기와 방패를 활용한 일반적인 보안 점검 장면',
              prompt='A neutral cybersecurity concept with an anonymous computer-like device, abstract data particles and a translucent geometric shield. No real event, company or specific product is depicted.')


def plan_images(article):
    if not isinstance(article,str) or not 40<=len(article.strip())<=100000:
        raise ValueError('기사 본문이나 요약을 40~100,000자로 입력하세요.')
    paragraphs=[s.strip() for s in re.split(r'\n\s*\n',article) if s.strip()]
    units=[]
    for paragraph in paragraphs[:100]:
        # Long unformatted articles still produce more than one usable section.
        sentences=re.split(r'(?<=[.!?。！？])\s+',paragraph)
        part=''
        for sentence in sentences:
            if len(part)+len(sentence)>550 and part:
                units.append(part);part=''
            part=(part+' '+sentence).strip()
        if part: units.append(part)
    selected=[];seen=set()
    for unit in units:
        lowered=unit.casefold(); scored=[]
        for concept in CONCEPTS:
            hits=[term for term,_ in concept['terms'] if term in lowered]
            score=sum(weight for term,weight in concept['terms'] if term in lowered)
            if score>=4: scored.append((score,concept,hits))
        scored.sort(key=lambda x:-x[0])
        for score,concept,hits in scored[:2]:
            if concept['key'] in seen: continue
            seen.add(concept['key'])
            selected.append((concept,hits,score))
            if len(selected)>=6: break
        if len(selected)>=6: break
    if not selected: selected=[(FALLBACK,[],0)]
    scenes=[]
    for i,(concept,hits,score) in enumerate(selected,1):
        scenes.append(dict(index=i,concept=concept['key'],title=concept['title'],description=concept['scene'],
                           matched_concepts=hits,prompt=concept['prompt']+' '+STYLE,
                           needs_content_review=score<4,image_review='not_generated',
                           caption='설명용 AI 재구성 이미지'))
    return dict(schema_version=1,method='security_concept_templates_v1',input_characters=len(article),
                input_sha256=hashlib.sha256(article.encode()).hexdigest(),
                input_prompt_fields_used=False,raw_article_in_prompts=False,
                policy=dict(no_brands=True,no_logos=True,no_text=True,no_real_screenshots=True,
                            post_generation_review_required=True),
                limitation='기사 키워드를 일반 장면에 대응합니다. 세부 사실·기업 식별·생성 이미지 검수는 자동 보장하지 않습니다.',
                scenes=scenes)
