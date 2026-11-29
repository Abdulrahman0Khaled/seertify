// Use the same title picker as a user rather than writing to its backing field.
async function chooseCustomRoles(page, text) {
  if (await page.locator('#clearRolesBtn').isVisible()) await page.locator('#clearRolesBtn').click();
  if (await page.locator('#rolesDropdownTrigger').getAttribute('aria-expanded') !== 'true') await page.locator('#rolesDropdownTrigger').click();
  await page.locator('#roleSearchInput').fill(text.replace(/\n/g, ', '));
  await page.locator('#addCustomRoleBtn').click();
  await page.locator('#rolesDoneBtn').click();
}

async function dismissOnboarding(page) {
  await page.evaluate(() => {
    try {
      localStorage.setItem('sft.tour.v1', 'done');
      localStorage.setItem('tour', 'done');
    } catch (_) {}
    const tour = document.getElementById('sftTour');
    if (tour) {
      tour.classList.remove('on');
      tour.style.display = 'none';
    }
  }).catch(() => {});
  const dialog = page.locator('#sftOnb[open]');
  if (await dialog.isVisible()) {
    await dialog.locator('[data-act="skip"]').click();
    await dialog.waitFor({state: 'hidden'});
  }
  const tour = page.locator('#sftTour.on');
  if (await tour.isVisible()) {
    await page.locator('#sftTour .sft-skip').click();
    await tour.waitFor({state: 'hidden'});
  }
}

async function finishNewResume(page) {
  await page.locator('[data-builder-start="questions"]').click();
  await page.locator('[data-builder-step="1"]').click();
  await page.locator('[data-builder-path="document.basics.name"]').fill('Synthetic Candidate');
  await page.locator('[data-builder-step="10"]').click();
  await page.locator('#builderFinish').click();
  await page.locator('#builderDialog').waitFor({state: 'hidden'});
}

async function startWorkspaceFixture() {
  const {spawn} = require('node:child_process');
  const {createInterface} = require('node:readline');
  const server = spawn(process.env.RESUME_BROWSER_PYTHON || 'python3',
    [require.resolve('./fixtures/mobile_ui_server.py')], {stdio: ['ignore', 'pipe', 'pipe']});
  let stderr = '';
  server.stderr.on('data', chunk => { stderr = (stderr + chunk).slice(-8000); });
  const close = () => server.kill();
  process.once('exit', close);
  server.once('close', () => process.removeListener('exit', close));
  const lines = createInterface({input: server.stdout});
  try {
    const url = await new Promise((resolve, reject) => {
      server.once('error', reject);
      server.once('close', code => reject(new Error(`Fixture exited (${code}): ${stderr.trim()}`)));
      lines.once('line', line => {
        try { resolve(JSON.parse(line).url); } catch (error) { reject(error); }
      });
    });
    return {url, close};
  } catch (error) {
    close();
    throw error;
  } finally {
    lines.close();
    server.stdout.resume();
  }
}

module.exports = {chooseCustomRoles, dismissOnboarding, finishNewResume, startWorkspaceFixture};
