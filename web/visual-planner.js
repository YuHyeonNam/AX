function drawVisualPlanner(){
  const host=document.querySelector('#visual-planner');
  if(!host||!p)return;
  const plan=p.image_plan;
  host.innerHTML=`<h2>기사에서 이미지 장면 추출</h2>
    <p class="muted">기업·제품 이름을 이미지에 전달하지 않고, 기사 키워드에 맞는 가상의 장면을 구성합니다. 기존 이미지 프롬프트는 읽지 않습니다.</p>
    <label for="article-body">기사 본문 또는 요약</label>
    <textarea id="article-body" rows="7" maxlength="100000" placeholder="기사 본문이나 요약을 붙여 넣으세요. 비워 두면 현재 화면 자막을 사용합니다.">${esc(p.article_text||'')}</textarea>
    <div class="toolbar"><button id="plan-images" class="primary">브랜드 없는 장면 추출</button>${p.image_plan_file?`<a href="/data/${esc(p.image_plan_file)}" download>장면 계획 JSON</a>`:''}</div>
    <p class="muted">장면 설명을 만드는 단계입니다. 이미지 생성과 로고 검사는 아직 연결되지 않았습니다. 생성 후 이미지 검수가 필요합니다.</p>
    ${plan?`<p class="muted">${plan.scenes.length}개 장면 · 입력 ${plan.input_characters.toLocaleString()}자 · ${plan.input_origin==='article_text'?'기사 본문/요약 사용':'현재 화면 자막 사용'} · 원문 고유명사와 기존 이미지 프롬프트 미전달</p>
      ${plan.scenes.map(s=>`<div class="job"><b>${String(s.index).padStart(2,'0')} · ${esc(s.title)}</b><div>${esc(s.description)}</div>
      <div class="muted">${s.needs_content_review?'주제를 찾지 못해 일반 장면을 제안했습니다. 내용 검수 필요':'인식한 개념: '+esc(s.matched_concepts.join(', '))}</div>
      <details><summary>자동 생성 지시문 확인</summary><p>${esc(s.prompt)}</p></details></div>`).join('')}`:''}`;
  document.querySelector('#article-body').oninput=e=>{p.article_text=e.target.value;dirty=true;document.querySelector('#plan-images').textContent='이 본문으로 장면 다시 추출'};
  document.querySelector('#plan-images').onclick=async()=>{
    const button=document.querySelector('#plan-images');button.disabled=true;
    try{await save();p=await api('image-plan',{id:p.id,version:p.version});dirty=false;draw();await refresh();toast('기사에서 장면 계획을 만들었습니다. 기존 이미지는 유지됩니다.')}
    catch(e){toast(e.message)}finally{if(document.querySelector('#plan-images'))document.querySelector('#plan-images').disabled=false}
  };
}
