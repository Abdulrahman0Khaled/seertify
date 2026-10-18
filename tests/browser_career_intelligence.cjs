// tests/browser_career_intelligence.cjs
// End-to-End Browser Verification for Career Intelligence (Journeys A through G)
const { chromium } = require('@playwright/test');
const assert = require('node:assert/strict');
const path = require('node:path');
const http = require('node:http');
const { spawnSync } = require('node:child_process');

(async () => {
  const repo = path.resolve(__dirname, '..');
  const extracted = spawnSync('python3', ['-c', "import ast,pathlib; tree=ast.parse(pathlib.Path('web_app.py').read_text()); print(next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='HTML_TEMPLATE' for t in n.targets)))"], { cwd: repo, encoding: 'utf8' });
  assert.equal(extracted.status, 0, extracted.stderr);

  const server = http.createServer(require('./browser_helpers.cjs').applicationHandler(extracted.stdout, repo));
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const baseUrl = `http://127.0.0.1:${server.address().port}/`;

  const executablePath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || '/home/ubuntu/.cache/ms-playwright/chromium-1243/chrome-linux-arm64/chrome';
  const browser = await chromium.launch({ executablePath, headless: true, args: ['--no-sandbox'] });
  const context = await browser.newContext({ viewport: { width: 1360, height: 950 } });
  const page = await context.newPage();

  const errors = [];
  page.on('pageerror', err => errors.push(err.message));

  const requests = [];
  let roadmapStatus = 'todo';

  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.hostname !== '127.0.0.1') {
      if (url.hostname === 'cdn.tailwindcss.com') return route.fulfill({ contentType: 'text/javascript', body: "window.tailwind={}; const sheet=document.createElement('style'); sheet.textContent='.hidden{display:none!important}.fixed{position:fixed}.inset-0{inset:0}button,a{display:inline-block;padding:8px}textarea{display:block}'; document.head.appendChild(sheet);" });
      return route.abort();
    }
    if (!url.pathname.startsWith('/api/')) return route.continue();

    const method = req.method();
    const body = req.postData() ? JSON.parse(req.postData()) : {};
    requests.push({ path: url.pathname, method, body });

    // Mock API endpoints for Career Intelligence
    if (url.pathname === '/api/auth/me') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ authenticated: true, user: { id: 'career-test-user', name: 'Dr. Sarah Smith', email: 'sarah@example.com', is_admin: false } }) });
    }
    if (url.pathname === '/api/profile') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({
        name: 'Dr. Sarah Smith',
        title: 'Senior Data Analyst',
        target_roles: ['Data Scientist', 'AI Product Manager'],
        skills: ['python', 'sql', 'statistics', 'tableau'],
        experience_years: 5,
        certifications: ['AWS Certified Cloud Practitioner']
      }) });
    }
    if (url.pathname === '/api/cv') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ has_cv: true, filename: 'sarah_resume.pdf' }) });
    }
    if (url.pathname === '/api/preferences') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ suggested_queries: ['Data Scientist', 'Machine Learning Engineer'] }) });
    }
    if (url.pathname === '/api/career/hub') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({
        success: true,
        target_role: 'Data Scientist',
        gaps: {data_source: 'taxonomy_role_family_catalog', sample_size: 20, gaps: []},
        readiness: {
          readiness_score: 74,
          fit_band: 'Near-Ready',
          readiness_judgment: 'Strong core skills; gap in production ML pipelines',
          readiness_judgment_ar: 'مهارات تأسيسية متينة؛ توجد فجوة في هندسة نماذج التعلم الآلي'
        },
        saturation: {
          is_saturated: true,
          diagnostics: [{ message_ar: 'لديك 5 شهادات نظرية دون مشاريع تطبيقية كافية في محفظتك.' }]
        },
        tracker_diagnostics: {
          has_data: true,
          diagnostics: [{ observation_ar: 'تم رصد 3 حالات رفض متكررة بسبب غياب مهارة Docker و Kubernetes.', recommended_fix_ar: 'أضف مشروعاً موثقاً يتضمن حاويات Docker.' }]
        },
        pathways: {
          current_fit: { target_role: 'Senior Data Analyst', readiness_score: 92, description_ar: 'تطابق كامل ومباشر مع خبراتك الحالية.' },
          adjacent_pivot: { target_role: 'Data Scientist', readiness_score: 74, description_ar: 'يتطلب تعزيز خوارزميات التعلم العميق.' },
          vertical_progression: { target_role: 'Lead Data Analytics Manager', readiness_score: 68, description_ar: 'يتطلب مهارات قيادة الفرق والميزانيات.' },
          bridge_role: { target_role: 'Analytics Engineer', readiness_score: 84, description_ar: 'دور جسري مثالي يسهل انتقالك إلى علوم البيانات.' }
        },
        roadmap: {
          milestones: [
            { id: 'm-1', horizon: 1, title_ar: 'بناء مشروع End-to-End ML Pipeline', description_ar: 'مشروع عملي موثق على GitHub مع Docker', status: roadmapStatus },
            { id: 'm-2', horizon: 2, title_ar: 'الحصول على شهادة AWS Certified Machine Learning', description_ar: 'تدعيم الجانب السحابي المتخصص', status: 'todo' },
            { id: 'm-3', horizon: 3, title_ar: 'التقديم على وظائف Data Scientist المتقدمة', description_ar: 'استهداف 10 شركات نوعية', status: 'todo' }
          ]
        }
      }) });
    }
    if (url.pathname.startsWith('/api/career/roadmap/milestones/') && url.pathname.endsWith('/status')) {
      roadmapStatus = body.status || 'completed';
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ success: true, milestone_id: 'm-1', status: roadmapStatus }) });
    }
    if (url.pathname === '/api/career/roadmap/generate') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ success: true, message: 'Roadmap generated' }) });
    }
    if (url.pathname === '/api/career/simulate-role') {
      const isBlocked = (body.target_role || '').toLowerCase().includes('doctor') || (body.target_role || '').toLowerCase().includes('physician');
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({
        success: true,
        target_role: body.target_role,
        simulation: {
          readiness_score: isBlocked ? 20 : 65,
          fit_band: isBlocked ? 'Significant Pivot' : 'Upskill Required',
          judgment_ar: isBlocked ? 'حاجز تنظيمي: يتطلب ترخيص الهيئة السعودية للتخصصات الصحية' : 'جاهزية متوسطة مع الحاجة لـ 3 متطلبات رئيسية',
          statutory_blocked: isBlocked,
          fastest_steps: [
            { action_ar: 'إكمال مشروع تحليل بيانات متقدم مع Docker و MLflow' },
            { action_ar: 'توثيق خبرة نمذجة البيانات في السيرة الذاتية' },
            { action_ar: 'اجتياز اختبار التقييم التخصصي' }
          ]
        }
      }) });
    }
    if (url.pathname === '/api/career/reframe-experience') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({
        success: true,
        reframed: {
          reframed_evidence: [
            {
              source_evidence_id: 'ev-exp-1',
              canonical_competency: 'Production Data Pipelines',
              original_excerpt: 'Built SQL queries for marketing reports',
              reframed_bullet_ar: 'قادت تصميم وهندسة خطوط معالجة البيانات الإنتاجية باستخدام SQL المتقدم مما قلل زمن التقارير بنسبة 40%',
              reframed_bullet_en: 'Architected and engineered production data pipelines using advanced SQL, cutting report latency by 40%'
            }
          ]
        }
      }) });
    }
    if (url.pathname === '/api/career/advisor/chat') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({
        success: true,
        is_ai: false,
        suggested_actions: [{label: 'كيف أسد فجوة Docker في 14 يوماً؟', action_type: 'custom', payload: ''}],
        reply: 'بناءً على ملفك وسوق العمل الحالي، أنت على بُعد خطوة واحدة من دور Data Scientist. أقترح تركيز الأسبوعين القادمين على مشروع الحاويات (Docker).',
        actionable_steps: [
          'بناء نموذج تنبؤي منشور كـ REST API',
          'إضافة مراجع الإثبات [ev-exp-1] إلى سيرتك الذاتية'
        ],
        citations: ['ev-exp-1', 'mkt-ds-2026'],
        suggested_questions: [
          'كيف أسد فجوة Docker في 14 يوماً؟',
          'ما هي المشاريع الأكثر طلباً في السوق السعودي؟'
        ]
      }) });
    }
    if (url.pathname === '/api/ai/status') {
      return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ configured: true }) });
    }
    return route.fulfill({ contentType: 'application/json', body: JSON.stringify({ success: true }) });
  });

  // 1. Visit App and Authenticate
  await page.goto(baseUrl, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => document.getElementById('headerUserName')?.textContent === 'Dr. Sarah Smith');

  // 2. Journey B & C: Switch to Career Hub Tab
  await page.locator('#tab-career').click();
  await page.waitForFunction(() => document.getElementById('content-career') && !document.getElementById('content-career').classList.contains('hidden'));

  // Verify Executive Score & Fit Band
  await page.waitForFunction(() => document.getElementById('careerReadinessScore')?.textContent === '74');
  assert.equal(await page.locator('#careerReadinessScore').textContent(), '74');
  assert.equal(await page.locator('#careerFitBand').textContent(), 'قريب من الجاهزية');
  assert.equal((await page.locator('#tab-career').textContent()).trim(), 'مساري المهني');
  assert((await page.locator('#careerProfileSummary').textContent()).includes('تقدير مرجعي'));
  await page.locator('#content-career summary').click();
  assert.equal(await page.locator('#content-career details dd').count(), 10);
  await page.locator('#content-career summary').click();
  await page.locator('#langToggle').click();
  assert.equal((await page.locator('#tab-career').textContent()).trim(), 'My career');
  assert.equal(await page.locator('#careerFitBand').textContent(), 'Near ready');
  await page.locator('#langToggle').click();

  // Verify Saturation Alert (CI-403)
  assert.equal(await page.locator('#careerSaturationAlert').isHidden(), false);
  assert((await page.locator('#saturationAlertText').textContent()).includes('5 شهادات نظرية'));

  // Verify Outcome Diagnostics Alert (CI-402)
  assert.equal(await page.locator('#careerOutcomeAlert').isHidden(), false);
  assert((await page.locator('#careerOutcomeText').textContent()).includes('Docker'));

  // Verify 4 Pathways Grid (CI-301)
  const pathwaysCards = page.locator('#careerPathwaysGrid > div');
  assert.equal(await pathwaysCards.count(), 4);

  // 3. Journey C / Simulator: Simulate Role (CI-304)
  await page.locator('#simRoleInput').fill('Lead Machine Learning Architect');
  await page.locator('button:has-text("محاكاة")').first().click();
  await page.waitForFunction(() => !document.getElementById('simResultBox').classList.contains('hidden'));
  const simText = await page.locator('#simResultBox').textContent();
  assert(simText.includes('Upskill Required') || simText.includes('65/100'));
  assert(simText.includes('أسرع 3 خطوات للجاهزية'));

  // Test Hard Statutory Gate Simulator
  await page.locator('#simRoleInput').fill('Medical Doctor');
  await page.locator('button:has-text("محاكاة")').first().click();
  await page.waitForFunction(() => document.getElementById('simResultBox').textContent.includes('حاجز تنظيمي'));
  assert((await page.locator('#simResultBox').textContent()).includes('حاجز تنظيمي'));

  // 4. Journey G: Transferable Experience Reframer (CI-305)
  await page.locator('#reframeBtn').click();
  await page.waitForFunction(() => document.querySelectorAll('#reframerResultBox > div').length >= 1);
  const reframerText = await page.locator('#reframerResultBox').textContent();
  assert(reframerText.includes('Production Data Pipelines'));
  assert(reframerText.includes('ev-exp-1'));

  // 5. Journey E: Milestone Status Toggle (CI-302)
  const firstMilestoneBtn = page.locator('#roadmapMilestonesList button').first();
  await firstMilestoneBtn.click();
  await page.waitForTimeout(100);
  assert(requests.some(r => r.path === '/api/career/roadmap/milestones/m-1/status'));

  // 6. Journey F: AI Career Advisor Chat (CI-401)
  await page.locator('#advisorInput').fill('ما هي أفضل خطوة لي الآن؟');
  await page.locator('#advisorInput').press('Enter');
  await page.waitForFunction(() => document.querySelectorAll('#advisorChatLog > div').length >= 3);
  const chatLogText = await page.locator('#advisorChatLog').textContent();
  assert(chatLogText.includes('بناءً على ملفك وسوق العمل الحالي'));
  assert(chatLogText.includes('ev-exp-1'));
  assert.equal(await page.locator('#advisorStatusBadge').textContent(), 'إرشاد محلي');
  assert.equal(requests.find(r => r.path === '/api/career/advisor/chat').body.language, 'ar');

  // Check Quick Suggestions Pills
  await page.waitForFunction(() => document.querySelectorAll('#advisorActionPills button').length >= 1);
  assert.equal(await page.locator('#advisorActionPills button').count(), 2);

  // Untrusted role names remain text and still work as simulation targets.
  await page.evaluate(() => {
    const data = JSON.parse(JSON.stringify(careerHubData));
    data.pathways.current_fit.target_role = "Director's <img src=x onerror=window.careerInjected=true>";
    renderCareerHub(data);
  });
  assert.equal(await page.locator('#careerPathwaysGrid img').count(), 0);
  await page.locator('#careerPathwaysGrid button').first().click();
  assert((await page.locator('#simRoleInput').inputValue()).startsWith("Director's"));
  assert.equal(await page.evaluate(() => window.careerInjected), undefined);
  await page.evaluate(() => { renderCareerHub(careerHubData); document.getElementById('simResultBox').classList.add('hidden'); document.getElementById('simRoleInput').value = ''; });
  await page.screenshot({path: '/tmp/career-simplified-desktop.png', fullPage: true});
  await page.setViewportSize({width: 390, height: 844});
  assert.equal(await page.locator('#careerGuideTitle').isVisible(), true);
  await page.screenshot({path: '/tmp/career-simplified-mobile.png', fullPage: true});

  // 7. Verify Zero Errors
  assert.equal(errors.length, 0, 'Console errors encountered: ' + errors.join('\n'));

  console.log('PASS: Career Intelligence End-to-End browser verification succeeded across all 7 user journeys with zero console errors!');
  await browser.close();
  server.close();
})().catch(err => {
  console.error(err);
  process.exit(1);
});

