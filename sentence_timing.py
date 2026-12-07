"""Map known narration sentences to approximate ASR word timing without changing text."""
import difflib
import re


def normalize(text):
    return re.sub(r'[^가-힣a-z0-9]','',text.lower())


def align_sentences(text,segments,duration):
    sentences=[s.strip() for s in re.split(r'(?<=[.!?。！？])\s+|\n+',text.strip()) if s.strip()]
    expected=''.join(normalize(s) for s in sentences)
    observed='';times=[]
    for segment in segments:
        for word in segment.get('words',[]):
            token=normalize(word['word'])
            for _ in token:
                times.append((word['start'],word['end']))
            observed+=token
    if not expected or not observed: return None
    match=difflib.SequenceMatcher(None,expected,observed,autojunk=False)
    if match.ratio()<.65: return None
    mapped={}
    for block in match.get_matching_blocks():
        for k in range(block.size): mapped[block.a+k]=times[block.b+k]
    result=[];offset=0;previous=0
    for sentence in sentences:
        end=offset+len(normalize(sentence));points=[mapped[k] for k in range(offset,end) if k in mapped]
        if not points: return None
        start=max(previous,min(points[0][0],duration))
        finish=min(duration,max(points[-1][1],start+.05))
        result.append(dict(text=sentence,start=start,end=finish))
        previous=finish;offset=end
    result[0]['start']=0;result[-1]['end']=duration
    return result
