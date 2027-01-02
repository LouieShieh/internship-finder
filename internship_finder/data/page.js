const all = [...document.querySelectorAll('li[data-id]')], filters = [...document.querySelectorAll('.filters button')];
const views = [...document.querySelectorAll('.view')], tabs = [...document.querySelectorAll('.tabs button')];
const KEY = 'internship-finder-hidden', VIEW = 'internship-finder-view', born = Date.now();
let off = new Set(), filter = 'all', view = views[0].id;
try {
  off = new Set(JSON.parse(localStorage.getItem(KEY)) || []);
  view = (views.find(one => one.id == localStorage.getItem(VIEW)) || views[0]).id;
} catch (e) {}

function show() {
  for (const item of all) {
    const out = off.has(item.dataset.id);
    item.hidden = filter == 'off' ? !out : out || (filter != 'all' && !(filter in item.dataset));
    const button = item.querySelector('.remove');
    button.textContent = out ? button.dataset.back : button.dataset.away;
  }
  for (const list of document.querySelectorAll('.lead, .rest')) {
    const shown = [...list.children].filter(item => !item.hidden);
    list.hidden = !shown.length;
    [...list.children].forEach(item => item.classList.toggle('first', item == shown[0]));
    if (list.closest('.unread, .low')) list.parentElement.hidden = list.hidden;
  }
  for (const one of views) {
    one.hidden = one.id != view;
    one.querySelector('.none').hidden = !!one.querySelector('li[data-id]:not([hidden])');
  }
  filters.forEach(button => button.setAttribute('aria-pressed', button.value == filter));
  tabs.forEach(button => button.setAttribute('aria-pressed', button.value == view));
}
function turn_to(name) {
  view = name;
  try { localStorage.setItem(VIEW, name); } catch (e) {}
  show();
}

// One role. Its number is in the address, so the back button closes it.
const current = () => document.querySelector('dialog[open]');
function open(item, still) {
  const before = current(), dialog = item.querySelector('dialog');
  if (before == dialog) return;
  if (item.closest('.view').id != view) turn_to(item.closest('.view').id);  // else it couldn't be seen
  if (item.closest('details')) item.closest('details').open = true;
  dialog.classList.toggle('still', !!still);
  dialog.showModal();
  dialog.querySelector('.sheet').scrollTop = 0;
  if (before) { before.classList.add('still'); before.close(); }
  document.documentElement.style.overflow = 'hidden';
}
function follow() {
  const item = /^#\d+$/.test(location.hash) && document.getElementById('no' + location.hash.slice(1));
  if (item) open(item, current());
  else if (current()) { const dialog = current(); dialog.classList.remove('still'); dialog.close(); }
  if (!item) document.documentElement.style.overflow = '';
}
function shut() { history.replaceState(null, '', location.pathname + location.search); follow(); }
function turn(step) {
  const shown = all.filter(item => !item.hidden && !item.closest('.view[hidden], details:not([open])'));
  const at = shown.indexOf(current()?.closest('li'));
  const next = shown[at + step];
  if (at >= 0 && next) { history.replaceState(null, '', '#' + next.id.slice(2)); follow(); }
}

const day = add => {
  const date = new Date();
  date.setDate(date.getDate() + add);
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()].map(n => String(n).padStart(2, '0')).join('/');
};
async function copy(button) {
  const text = button.dataset.row.replace(/\{today(?:\+(\d+))?\}/g, (_, n) => day(+n || 0));
  let done = true;
  try { await navigator.clipboard.writeText(text); } catch (e) {
    const area = document.createElement('textarea');
    area.value = text;
    button.after(area);
    area.select();
    done = document.execCommand('copy');
    area.remove();
  }
  const label = button.dataset.label ||= button.textContent;
  button.textContent = done ? button.dataset.done : button.dataset.failed;
  setTimeout(() => button.textContent = label, 1500);
}

document.addEventListener('click', event => {
  const at = event.target, item = at.closest('li[data-id]');
  if (at.matches('.open')) { location.hash = item.id.slice(2); }
  else if (at.matches('.close') || at.matches('dialog')) shut();
  else if (at.matches('.copy')) copy(at);
  else if (at.matches('.back')) turn(-1);
  else if (at.matches('.on')) turn(1);
  else if (at.matches('.remove')) {
    off.has(item.dataset.id) ? off.delete(item.dataset.id) : off.add(item.dataset.id);
    try { localStorage.setItem(KEY, JSON.stringify([...off])); } catch (e) {}
    shut();
    show();
  } else if (at.matches('.filters button')) { filter = at.value; show(); scrollTo({top: 0}); }
  else if (at.matches('.tabs button')) { turn_to(at.value); scrollTo({top: 0}); }
});
document.addEventListener('cancel', event => { event.preventDefault(); shut(); }, true);
document.addEventListener('keydown', event => {
  if (!current() || event.metaKey || event.ctrlKey || event.altKey) return;
  if (event.key == 'ArrowRight') turn(1);
  if (event.key == 'ArrowLeft') turn(-1);
});
addEventListener('hashchange', follow);
// A tab that stayed open since yesterday gets today's chart when you come back to it.
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && !current() && Date.now() - born > 30 * 60 * 1000) location.reload();
});
show();
follow();
