const form = document.querySelector('#form');
const url = document.querySelector('#url');
const status = document.querySelector('#status');
const download = document.querySelector('#download');
const submit = document.querySelector('#submit');
const token = document.querySelector('meta[name="luma-token"]').content;
document.querySelector('#paste').addEventListener('click', async () => {
  try { url.value = await navigator.clipboard.readText(); url.focus(); }
  catch { status.textContent = 'Paste your link above'; url.focus(); }
});
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
form.addEventListener('submit', async e => {
  e.preventDefault(); download.hidden = true; status.className = 'status'; status.textContent = 'Connecting…'; submit.disabled = true;
  try {
    const response = await fetch('/api/jobs', {method:'POST', headers:{'Content-Type':'application/json','X-Luma-Token':token}, body:JSON.stringify({url:url.value,format:form.elements.format.value})});
    const result = await response.json(); if (!response.ok) throw new Error(result.error || 'Could not start download');
    const deadline = Date.now() + 6 * 60 * 1000;
    for (;;) {
      if (Date.now() > deadline) throw new Error('Conversion timed out. Try again.');
      await sleep(1200);
      const check = await fetch(`/api/jobs/${result.id}`); if (!check.ok) throw new Error('Connection lost. Try again');
      const job = await check.json(); status.textContent = ({'Connecting to YouTube':'Connecting…', 'Downloading from YouTube':'Downloading…', 'Preparing your file':'Preparing…', 'Your file is ready':'Ready to download'})[job.message] || job.message;
      if (job.state === 'error') throw new Error(job.message);
      if (job.state === 'done') { download.href = `/api/jobs/${result.id}/file`; download.hidden = false; download.click(); break; }
    }
  } catch (error) { status.className = 'status error'; status.textContent = error.message || 'Something went wrong. Try again'; }
  finally { submit.disabled = false; }
});
