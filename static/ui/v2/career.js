(() => {
  const box = document.getElementById('career-content');
  const tab = box.dataset.tab;
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const empty = text => `<p class="v2-muted">${esc(text)}</p>`;
  const request = async (url, options = {}) => {
    const response = await fetch(url, {credentials:'same-origin', ...options, headers:{'Content-Type':'application/json', ...(options.headers || {})}});
    const data = await response.json();
    if (!response.ok || data.error) throw new Error(data.error || 'تعذر تحميل البيانات');
    return data;
  };
  const post = (url, body) => request(url, {method:'POST', body:JSON.stringify(body)});
  const fail = e => { box.innerHTML = `<h2>تعذر تحميل البيانات</h2><p role="alert">${esc(e.message)}</p><button type="button" id="career-retry">إعادة المحاولة</button>`; document.getElementById('career-retry').onclick = load; };
  const milestone = m => `<div class="career-row"><div><strong>${esc(m.title_ar || m.title_en)}</strong><p>${esc(m.description_ar || m.description_en || '')}</p></div><button type="button" data-milestone="${esc(m.id)}" data-status="${esc(m.status)}">${m.status === 'completed' ? 'منجز ✓' : 'تعليم كمُنجز'}</button></div>`;
  function renderHub(data) {
    const gaps = data.gaps?.top_priority_gaps || [];
    const roadmap = data.roadmap || {};
    const tasks = roadmap.milestones || [];
    if (tab === 'overview') {
      const next = tasks.find(m => m.status !== 'completed');
      box.innerHTML = `<h2>نظرة عامة</h2><p>الدور المستهدف: <strong>${esc(data.target_role)}</strong></p><p>الجاهزية: <strong>${esc(data.readiness?.readiness_score ?? '—')}%</strong></p><p>آخر تحديث للتحليل: ${esc(data.generated_at || 'غير متاح')}</p><h3>أهم الفجوات</h3>${gaps.length ? `<ol>${gaps.slice(0,3).map(g => `<li>${esc(g.name)}</li>`).join('')}</ol>` : empty('لا توجد فجوات معروضة حالياً.') }<h3>الخطوة التالية</h3>${next ? `<p>${esc(next.title_ar || next.title_en)}</p>` : empty('لا توجد مهمة تالية في الخطة.') }<div class="career-links">${[['skills','المهارات'],['roadmap','خطة الطريق'],['paths','المسارات'],['market','السوق'],['salary','الرواتب']].map(([key,label]) => `<a href="?tab=${key}">${label} ←</a>`).join('')}</div>`;
    } else if (tab === 'roadmap') {
      box.innerHTML = `<h2>خطة الطريق</h2>${tasks.length ? [1,2,3].map(n => { const group = tasks.filter(m => Number(m.horizon) === n); return group.length ? `<h3>${['14 يوماً','45 يوماً','90 يوماً'][n-1]}</h3>${group.map(milestone).join('')}` : ''; }).join('') + tasks.filter(m => ![1,2,3].includes(Number(m.horizon))).map(milestone).join('') : empty('لا توجد مهام في خطة الطريق حالياً.')}<p id="career-action-status" role="status"></p>`;
      box.querySelectorAll('[data-milestone]').forEach(button => button.onclick = async () => { button.disabled = true; const status = document.getElementById('career-action-status'); status.textContent = 'جارٍ حفظ المهمة...'; try { await post(`/api/career/roadmap/milestones/${encodeURIComponent(button.dataset.milestone)}/status`, {status:button.dataset.status === 'completed' ? 'todo' : 'completed'}); const fresh = await request('/api/career/roadmap'); renderHub({...data, roadmap:fresh.roadmap}); document.getElementById('career-action-status').textContent = 'حُفظت حالة المهمة.'; } catch(e) { status.textContent = `تعذر الحفظ: ${e.message}`; button.disabled = false; } });
    } else {
      const paths = Object.values(data.pathways || {}).filter(p => p && typeof p === 'object' && p.target_role);
      box.innerHTML = `<h2>المسارات البديلة</h2>${paths.length ? paths.map(p => `<div class="career-row"><div><strong>${esc(p.target_role)}</strong><p>الجاهزية: ${esc(p.readiness_score ?? '—')}% · ${esc(p.strategic_rationale_ar || p.description_ar || '')}</p></div><button type="button" data-role="${esc(p.target_role)}">محاكاة الدور</button></div>`).join('') : empty('لا توجد مسارات بديلة متاحة حالياً.')}<form id="career-sim"><label>محاكاة مسمى آخر <input name="role" required maxlength="150"></label><button type="submit">محاكاة</button></form><div id="career-sim-result" role="status">أدخل مسمى لعرض نتيجة المحاكاة.</div>`;
      const form = document.getElementById('career-sim');
      const simulate = async role => { const result = document.getElementById('career-sim-result'); result.textContent = 'جارٍ إجراء المحاكاة...'; try { const data = await post('/api/career/simulate-role', {target_role:role}); const sim = data.simulation || {}; result.innerHTML = `<h3>${esc(role)}</h3><p>الجاهزية: ${esc(sim.readiness_score ?? 'غير متاحة')}% · ${esc(sim.fit_band || '')}</p><p>${esc(sim.judgment_ar || sim.judgment || '')}</p>${(sim.fastest_3_steps || sim.fastest_steps || []).map(s => `<p>${esc(s.title_ar || s.action_ar || s.title_en || s.action_en)}</p>`).join('')}`; } catch(e) { result.textContent = `تعذرت المحاكاة: ${e.message}`; } };
      form.onsubmit = e => { e.preventDefault(); simulate(form.elements.role.value.trim()); };
      box.querySelectorAll('[data-role]').forEach(b => b.onclick = () => { form.elements.role.value = b.dataset.role; simulate(b.dataset.role); });
    }
  }
  function renderMarket(data) {
    const report = data.report || {}, sample = report.sample || {}, skills = report.skill_demand || [];
    if (tab === 'skills') {
      box.innerHTML = `<h2>المهارات المطلوبة في السوق</h2><p>مرتبة بعدد الإعلانات في العينة (${esc(sample.jobs ?? 0)}). «غير موثقة» لا تعني بالضرورة أنك لا تملكها.</p>${skills.length ? skills.map((s,i) => `<div class="career-row"><div><strong>${esc(s.skill)}</strong><p>${s.not_evidenced === true ? 'ناقصة / غير موثقة' : s.not_evidenced === false ? 'لديّ' : 'الحالة غير معروفة'} · ${esc(s.jobs)} إعلان (${esc(s.percent)}%)</p></div>${s.not_evidenced === true ? `<button type="button" data-skill="${i}">أضف إلى خطتي</button>` : ''}</div>`).join('') : empty('لا توجد مهارات في عينة السوق الحالية.')}<p id="career-action-status" role="status"></p>`;
      box.querySelectorAll('[data-skill]').forEach(b => b.onclick = async () => { const status = document.getElementById('career-action-status'); b.disabled = true; status.textContent = 'جارٍ الحفظ...'; try { await post('/api/recommendations/choices', {kind:'skill', name:skills[Number(b.dataset.skill)].skill, status:'accepted', cv_id:data.cv_id, positions:sample.positions || [], locations:sample.locations || [], days:sample.days || 90}); b.textContent = 'أُضيفت للخطة'; status.textContent = 'حُفظ الاختيار ضمن تفضيلات خطتك؛ لا يثبت امتلاك المهارة.'; } catch(e) { b.disabled = false; status.textContent = `تعذر الحفظ: ${e.message}`; } });
    } else {
      box.innerHTML = `<h2>طلب السوق</h2><p>عينة الإعلانات المحفوظة: ${esc(sample.jobs ?? 0)} خلال ${esc(sample.days ?? 90)} يوماً. هذه عينة وليست إحصاءً شاملاً للسوق.</p><h3>الأدوار المرصودة</h3>${sample.matched_positions?.length ? `<ul>${sample.matched_positions.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : empty('لا توجد أدوار مرصودة في العينة.') }<h3>المهارات الأكثر طلباً</h3>${skills.length ? `<ul>${skills.slice(0,10).map(s => `<li>${esc(s.skill)}: ${esc(s.jobs)} إعلان (${esc(s.percent)}%)</li>`).join('')}</ul>` : empty('لا توجد مهارات مرصودة.') }<h3>الاتجاهات</h3>${empty('لا يقدم تقرير السوق الحالي مقارنة زمنية للاتجاهات.')}<p>آخر رصد: ${esc(sample.last_seen || 'غير متاح')}</p>`;
    }
  }
  function renderSalary() {
    box.innerHTML = `<h2>الرواتب</h2><form id="career-salary"><label>اسم الشركة <input name="company" required></label><button type="submit">استعلام</button></form><div id="career-salary-result" role="status">أدخل اسم شركة للاستعلام عن المؤشر المرجعي.</div>`;
    const form = document.getElementById('career-salary'); form.onsubmit = async e => { e.preventDefault(); const result = document.getElementById('career-salary-result'); result.textContent = 'جارٍ الاستعلام...'; try { const data = await request('/api/salary?company=' + encodeURIComponent(form.elements.company.value.trim())); result.innerHTML = data.matches?.length ? `<p>البيانات مؤشرات مرجعية؛ لا تتضمن نطاق رواتب أو مبالغ. المصدر المسجل: ${esc(data.metadata?.source || 'غير متاح')}؛ لا يمكن التحقق منه من هذه البيانات.</p>${data.matches.map(m => `<h3>${esc(m.company)} — ${esc(m.city)}</h3>${Object.entries(m.categories || {}).map(([name,v]) => `<p>${esc(name)}: المؤشر ${esc(v.index)}، العدد ${esc(v.count)}</p>`).join('')}`).join('')}` : empty('لا توجد بيانات لهذه الشركة.'); } catch(e) { result.textContent = `تعذر الاستعلام: ${e.message}`; } };
  }
  async function load() { box.innerHTML = '<p>جارٍ تحميل البيانات...</p>'; try { if (tab === 'salary') renderSalary(); else if (tab === 'skills' || tab === 'market') renderMarket(await post('/api/market/insights', {})); else renderHub(await request('/api/career/hub')); } catch(e) { fail(e); } }
  load();
})();
