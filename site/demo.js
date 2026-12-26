const screenView = document.querySelector('.screen');
const screens = [screenView.innerHTML,
  '<div class="bar">T3BERRY &nbsp; / &nbsp; local<strong>Active</strong></div><div><div class="thread">Check the release build<small>Busy &nbsp; / &nbsp; Mobile</small></div><div class="thread">Fix the login page<small>Finished &nbsp; / &nbsp; Web</small></div><div class="thread">Update the changelog<small>Waiting &nbsp; / &nbsp; Docs</small></div></div><div class="soft"><span>Back</span><b>Open</b><span>Refresh</span></div>',
  '<div class="bar">T3BERRY &nbsp; / &nbsp; local<strong>Reply / Fix the login page</strong></div><div class="conversation"><small>VOICE DRAFT</small>Check the layout in landscape mode and send me a summary of what changed.<small>READY TO EDIT</small></div><div class="soft"><span>Back</span><b>Send</b><span>Dictate</span></div>'];
const buttons = document.querySelectorAll('figcaption button');
buttons.forEach((button,i) => button.addEventListener('click', () => {
  buttons.forEach(b => b.setAttribute('aria-pressed',String(b===button)));
  screenView.innerHTML=screens[i];
}));
const copy = document.querySelector('[data-copy]');
copy.addEventListener('click', async () => {
  const code = copy.previousElementSibling;
  try { await navigator.clipboard.writeText(code.textContent); copy.textContent='Copied'; }
  catch { const range=document.createRange(); range.selectNodeContents(code); const sel=window.getSelection(); sel.removeAllRanges(); sel.addRange(range); copy.textContent='Selected'; }
  setTimeout(() => copy.textContent='Copy',2000);
});
