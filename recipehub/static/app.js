'use strict';
/* Recipe Hub front end: list, cooking view (scaling, checkboxes, timers, wake lock), generator. */

const $ = (s, el = document) => el.querySelector(s);
const app = $('#app');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
};

/* ---------------------------------------------------------------- i18n */

function getLang() {
  try { return localStorage.getItem('rh:lang') === 'ru' ? 'ru' : 'en'; } catch { return 'en'; }
}

function setLang(lang) {
  const next = lang === 'ru' ? 'ru' : 'en';
  try { localStorage.setItem('rh:lang', next); } catch { /* private mode */ }
  document.documentElement.lang = next;
  document.querySelectorAll('#lang-toggle button').forEach(btn => {
    btn.classList.toggle('on', btn.dataset.lang === next);
  });
}

const GROUP_LABELS_RU = {
  Breakfast: 'Завтраки',
  Mains: 'Основные',
  Soups: 'Супы',
  Salads: 'Салаты',
  Sides: 'Гарниры',
  Desserts: 'Десерты',
  Baking: 'Выпечка',
  Bread: 'Хлеб',
  Pizza: 'Пицца',
  Snacks: 'Закуски',
  Drinks: 'Напитки',
};

function groupLabel(g) {
  return getLang() === 'ru' ? (GROUP_LABELS_RU[g] || g) : g;
}

const I18N = {
  en: {
    recipes: 'Recipes',
    ask_recipe: 'Ask for a recipe',
    improve_recipe: 'Improve this recipe',
    improve_prompt: 'What would you like to change?',
    improve_example: 'For example, make it dairy-free and keep the same serving size.',
    improve_submit: 'Create improvement draft',
    improve_review: providers => `Review may send the recipe, your request and the draft to ${providers}.`,
    model_runs: label => `Runs on ${label}`,
    model_checks: label => `Checked by ${label}`,
    model_working: label => `Working with ${label}…`,
    model_changed: label => `The model changed to ${label}. Check it and click again.`,
    draft_local: label => `Drafting on this Mac with ${label}. The local model can take a few minutes.`,
    draft_cloud: label => `Drafting with ${label}. This can take a few minutes.`,
    add_recipe: 'Add a recipe',
    add_title: 'Title',
    add_course: 'Course',
    add_none: '(none)',
    add_servings: 'Servings',
    add_ingredients: 'Ingredients',
    add_format: 'One per line: <code>amount unit name (note)</code>, for example <code>150 g All-Purpose Flour (optionally gluten-free)</code>. Use <code>to taste Salt</code> for seasoning and <code>pcs</code> for whole items.',
    add_paste: 'Paste a list',
    add_bulk_go: 'Add these ingredients',
    add_amount: 'Amount',
    add_unit: 'Unit',
    add_name: 'Name',
    add_note: 'Note (optional)',
    add_one_go: 'Add',
    add_method: 'Method',
    add_notes: 'Notes',
    add_hint: 'Spelling and grammar are corrected, steps are split and metric units are applied. Your original is kept.',
    add_go: 'Add recipe',
    add_loading: 'Loading…',
    add_up: 'Move up',
    add_remove: 'Remove',
    add_enter_name: 'Enter a name.',
    add_enter_amount: 'Enter an amount.',
    add_need_ing: 'Add at least one valid ingredient.',
    add_starting: 'Starting…',
    add_st_converting: 'Correcting grammar and checking the recipe…',
    add_st_saving: 'Saving…',
    add_st_translating: 'Translating…',
    add_st_working: 'Working…',
    cook_from_list: 'Cook from my list',
    drafts: 'Drafts',
    settings: 'Settings',
    set_title: 'Settings',
    set_env: 'No settings are saved: the backend comes from .env.',
    set_mode: 'Mode',
    set_local: 'Local: everything runs on Ollama on this Mac.',
    set_local_verify: 'Local + verify: Ollama drafts, the selected provider checks recipe requests and improvements.',
    set_remote: 'Remote: the selected provider does all model work, drafts included.',
    set_provider: 'Provider',
    set_unavailable: 'not installed',
    set_cloud: 'Note text is sent to the cloud service of the selected provider. This app has no login: anyone who can open it can change these settings.',
    set_models: 'Models',
    set_model_default: 'Default',
    set_model_custom: 'Custom',
    set_model_ollama: 'Local (Ollama)',
    set_save: 'Save',
    set_saved: 'Saved.',
    set_pick: 'Choose a mode and a provider.',
    set_now: 'In effect now',
    menu: 'Menu',
    login_title: 'Log in',
    username: 'Username',
    password: 'Password',
    login: 'Log in',
    signup: 'Sign up',
    logout: name => `Log out (${name})`,
    err_401: 'Wrong username or password.',
    err_409: 'This username is taken.',
    err_422: 'Username: 3-32 letters, digits, . _ -; password: 8-128 characters.',
    err_generic: 'Something went wrong. Try again.',
    logging_out: 'Logging out…',
    logout_failed: 'Could not log out. Check your connection and retry.',
    fav_failed: 'Could not save the favorite.',
    fav_add: 'Add to favorites',
    fav_remove: 'Remove from favorites',
    favorites_import_failed: 'Could not import your saved favorites. They stay on this device.',
    retry: 'Retry',
    convert_notes: 'Convert new notes now',
    background_job: 'Background job',
    screen_on: 'Screen on',
    screen_off: 'Screen off',
    search_ph: 'Search recipes, ingredients, tags…',
    sort_az: 'A–Z',
    sort_quickest: 'Quickest',
    sort_recent: 'Recent',
    sort_fav: 'Favorites first',
    favorites: '★ Favorites',
    under_30: '≤ 30 min',
    recently_cooked: 'Recently cooked',
    servings_short: 'servings',
    min: 'min',
    kcal: 'kcal',
    ingredients: 'Ingredients',
    steps: 'Steps',
    notes: 'Notes',
    nutrition: 'Nutrition',
    servings: 'Servings',
    save: 'Save',
    saved: 'Saved',
    cook_mode: 'Cook mode',
    pizza_settings: 'Your pizza settings',
    pizza_size: 'Pizza size',
    pizza_count: 'Number of pizzas',
    toppings: 'Toppings',
    assembly_baking: 'Assembly & baking',
    dough_separate: 'Dough is separate',
    open_dough: 'Open Pizza Dough Recipe',
    thickness: 'Thickness',
    thin: 'Thin',
    regular: 'Regular',
    thick: 'Thick',
    gluten_free: 'Gluten free',
    tr_missing: 'Showing English original',
    tr_stale: 'Translation is outdated',
    tr_now: 'Translate now',
    tr_working: 'Translating…',
  },
  ru: {
    recipes: 'Рецепты',
    ask_recipe: 'Попросить рецепт',
    improve_recipe: 'Улучшить рецепт',
    improve_prompt: 'Что вы хотите изменить?',
    improve_example: 'Например, уберите молочные продукты и сохраните количество порций.',
    improve_submit: 'Создать черновик',
    improve_review: providers => `Для проверки рецепт, запрос и черновик могут быть отправлены в ${providers}.`,
    model_runs: label => `Выполняет ${label}`,
    model_checks: label => `Проверяет ${label}`,
    model_working: label => `Работает ${label}…`,
    model_changed: label => `Модель изменилась на ${label}. Проверьте и нажмите ещё раз.`,
    draft_local: label => `Черновик создаётся на этом Mac: ${label}. Локальной модели может потребоваться несколько минут.`,
    draft_cloud: label => `Черновик создаётся: ${label}. Это может занять несколько минут.`,
    add_recipe: 'Добавить рецепт',
    add_title: 'Название',
    add_course: 'Раздел',
    add_none: '(нет)',
    add_servings: 'Порции',
    add_ingredients: 'Ингредиенты',
    add_format: 'По одному в строке: <code>количество единица название (примечание)</code>, например <code>150 g All-Purpose Flour (optionally gluten-free)</code>. Для специй — <code>to taste Salt</code>, для штучных — <code>pcs</code>.',
    add_paste: 'Вставьте список',
    add_bulk_go: 'Добавить эти ингредиенты',
    add_amount: 'Количество',
    add_unit: 'Единица',
    add_name: 'Название',
    add_note: 'Примечание (необязательно)',
    add_one_go: 'Добавить',
    add_method: 'Приготовление',
    add_notes: 'Заметки',
    add_hint: 'Орфография и грамматика исправляются, шаги разбиваются, единицы переводятся в метрические. Оригинал сохраняется.',
    add_go: 'Добавить рецепт',
    add_loading: 'Загрузка…',
    add_up: 'Вверх',
    add_remove: 'Удалить',
    add_enter_name: 'Введите название.',
    add_enter_amount: 'Введите количество.',
    add_need_ing: 'Добавьте хотя бы один корректный ингредиент.',
    add_starting: 'Запуск…',
    add_st_converting: 'Исправляю грамматику и проверяю рецепт…',
    add_st_saving: 'Сохранение…',
    add_st_translating: 'Перевод…',
    add_st_working: 'Работаю…',
    cook_from_list: 'Из моих продуктов',
    drafts: 'Черновики',
    settings: 'Настройки',
    set_title: 'Настройки',
    set_env: 'Сохранённых настроек нет: бэкенд берётся из .env.',
    set_mode: 'Режим',
    set_local: 'Локально: всё работает на Ollama на этом Mac.',
    set_local_verify: 'Локально + проверка: черновики пишет Ollama, запросы и улучшения рецептов проверяет выбранный провайдер.',
    set_remote: 'Облако: всю работу с моделью, включая черновики, делает выбранный провайдер.',
    set_provider: 'Провайдер',
    set_unavailable: 'не установлен',
    set_cloud: 'Текст заметок отправляется в облачный сервис выбранного провайдера. В приложении нет входа: любой, кто может его открыть, может менять эти настройки.',
    set_models: 'Модели',
    set_model_default: 'По умолчанию',
    set_model_custom: 'Свой вариант',
    set_model_ollama: 'Локальная (Ollama)',
    set_save: 'Сохранить',
    set_saved: 'Сохранено.',
    set_pick: 'Выберите режим и провайдера.',
    set_now: 'Сейчас действует',
    menu: 'Меню',
    login_title: 'Вход',
    username: 'Имя пользователя',
    password: 'Пароль',
    login: 'Войти',
    signup: 'Зарегистрироваться',
    logout: name => `Выйти (${name})`,
    err_401: 'Неверное имя пользователя или пароль.',
    err_409: 'Это имя уже занято.',
    err_422: 'Имя: 3-32 символа (буквы, цифры, . _ -); пароль: 8-128 символов.',
    err_generic: 'Что-то пошло не так. Попробуйте ещё раз.',
    logging_out: 'Выход…',
    logout_failed: 'Не удалось выйти. Проверьте соединение и повторите.',
    fav_failed: 'Не удалось сохранить избранное.',
    fav_add: 'Добавить в избранное',
    fav_remove: 'Убрать из избранного',
    favorites_import_failed: 'Не удалось импортировать избранное с этого устройства. Оно останется здесь.',
    retry: 'Повторить',
    convert_notes: 'Конвертировать заметки',
    background_job: 'Фоновая задача',
    screen_on: 'Экран вкл',
    screen_off: 'Экран выкл',
    search_ph: 'Поиск рецептов, ингредиентов, тегов…',
    sort_az: 'А–Я',
    sort_quickest: 'Быстрее',
    sort_recent: 'Недавние',
    sort_fav: 'Сначала избранные',
    favorites: '★ Избранное',
    under_30: '≤ 30 мин',
    recently_cooked: 'Недавно готовили',
    servings_short: 'порц.',
    min: 'мин',
    kcal: 'ккал',
    ingredients: 'Ингредиенты',
    steps: 'Шаги',
    notes: 'Заметки',
    nutrition: 'Питательная ценность',
    servings: 'Порции',
    save: 'Сохранить',
    saved: 'Сохранено',
    cook_mode: 'Режим готовки',
    pizza_settings: 'Параметры пиццы',
    pizza_size: 'Размер пиццы',
    pizza_count: 'Количество пицц',
    toppings: 'Начинка',
    assembly_baking: 'Сборка и выпечка',
    dough_separate: 'Тесто отдельно',
    open_dough: 'Открыть рецепт теста',
    thickness: 'Толщина',
    thin: 'Тонкое',
    regular: 'Обычное',
    thick: 'Пышное',
    gluten_free: 'Без глютена',
    tr_missing: 'Показан оригинал на английском',
    tr_stale: 'Перевод устарел',
    tr_now: 'Перевести сейчас',
    tr_working: 'Переводим…',
  },
};

function t(key, ...args) {
  const lang = getLang();
  const val = (I18N[lang] && I18N[lang][key]) ?? I18N.en[key] ?? key;
  return typeof val === 'function' ? val(...args) : val;
}

const session = { user: null, epoch: 0 };
const favs = { set: new Set(), confirmed: new Set(), queue: [], busy: false, redraw: () => {} };
function endSession() {
  session.epoch++; session.user = null;
  favs.set = new Set(); favs.confirmed = new Set(); favs.queue = []; favs.busy = false; favs.redraw = () => {};
}

async function api(path, body) {
  const ep = session.epoch;
  const opt = body ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {};
  try {
    const res = await fetch(path, opt);
    if (ep !== session.epoch) return new Promise(() => {});
    if (res.status === 401 && !path.startsWith('/api/auth/')) {
      endSession();
      showLogin();
      return new Promise(() => {});
    }
    if (!res.ok) {
      let msg = res.statusText;
      try { msg = (await res.json()).detail || msg; } catch { /* not json */ }
      if (ep !== session.epoch) return new Promise(() => {});
      const error = new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
      error.status = res.status;
      throw error;
    }
    const data = await res.json();
    if (ep !== session.epoch) return new Promise(() => {});
    return data;
  } catch (e) {
    if (ep !== session.epoch) return new Promise(() => {});
    throw e;
  }
}

function setBar(title, back) {
  $('#bartitle').textContent = title;
  $('#back').hidden = !back;
  document.title = title;
}

/* ---------------------------------------------------------------- amounts */

function roundMetric(x) {
  if (x <= 0) return 0;
  if (x < 1) return Math.max(Math.round(x * 10) / 10, 0.1);
  if (x < 10) return Math.round(x * 2) / 2;
  if (x < 100) return Math.round(x);
  if (x < 1000) return Math.round(x / 5) * 5;
  return Math.round(x / 10) * 10;
}
function fmtCount(x) {
  const r = Math.max(Math.round(x * 4) / 4, 0.25);
  const w = Math.floor(r);
  const f = { 0: '', 0.25: '¼', 0.5: '½', 0.75: '¾' }[r - w];
  return (w ? String(w) : '') + f;
}
const fmtNum = x => String(Math.round(x * 100) / 100);
const spoonDecimals = new Intl.NumberFormat('en', { useGrouping: false, maximumSignificantDigits: 6 });

const PLURAL_UNITS = {
  cup: ['cup', 'cups'],
  slice: ['slice', 'slices'],
  clove: ['clove', 'cloves'],
  sprig: ['sprig', 'sprigs'],
  handful: ['handful', 'handfuls'],
  leaf: ['leaf', 'leaves'],
  pinch: ['pinch', 'pinches'],
};

const PLURAL_UNITS_RU = {
  cup: ['стакан', 'стакана', 'стаканов'],
  slice: ['ломтик', 'ломтика', 'ломтиков'],
  clove: ['зубчик', 'зубчика', 'зубчиков'],
  sprig: ['веточка', 'веточки', 'веточек'],
  handful: ['горсть', 'горсти', 'горстей'],
  leaf: ['лист', 'листа', 'листьев'],
  pinch: ['щепотка', 'щепотки', 'щепоток'],
};

const UNIT_RU = { g: 'г', ml: 'мл', pcs: 'шт.', tbsp: 'ст. л.', tsp: 'ч. л.', 'to taste': 'по вкусу' };

function ruPlural(n, one, few, many) {
  if (Math.abs(n - Math.round(n)) > 1e-6) return few;
  const k = Math.abs(Math.round(n)) % 100;
  const m = k % 10;
  if (k >= 11 && k <= 19) return many;
  if (m === 1) return one;
  if (m >= 2 && m <= 4) return few;
  return many;
}

function amount(it, factor) {
  if (it.quantity == null) return '';
  const q = it.quantity * factor;
  const isRu = getLang() === 'ru';
  if (it.unit === 'g' || it.unit === 'ml') {
    const u = isRu ? UNIT_RU[it.unit] : it.unit;
    return `${fmtNum(roundMetric(q))} ${u}`;
  }
  if (it.unit === 'pcs') return isRu ? `${fmtCount(q)} ${UNIT_RU.pcs}` : `${fmtCount(q)} ×`;
  if (it.unit === 'tbsp' || it.unit === 'tsp') {
    const u = isRu ? UNIT_RU[it.unit] : it.unit;
    const value = it.unit === 'tbsp' && (q <= 0 || !Number.isInteger(q * 4))
      ? spoonDecimals.format(q) : fmtCount(q);
    return `${value} ${u}`;
  }
  if (PLURAL_UNITS[it.unit]) {
    const r = Math.max(Math.round(q * 4) / 4, 0.25);
    if (isRu && PLURAL_UNITS_RU[it.unit]) {
      const [one, few, many] = PLURAL_UNITS_RU[it.unit];
      return `${fmtCount(q)} ${ruPlural(r, one, few, many)}`;
    }
    const [singular, plural] = PLURAL_UNITS[it.unit];
    return `${fmtCount(q)} ${r <= 1 ? singular : plural}`;
  }
  return fmtNum(q);
}

/* ---------------------------------------------------------------- timers in step text */

const TIME_RE = /(\d+(?:[.,]\d+)?)(?:\s*(?:–|—|-|to|bis|до)\s*(\d+(?:[.,]\d+)?))?\s*(hours?|hrs?|h|stunden?|std|часов|часа|час|ч|minutes?|minuten|mins?|минут|минуты|минуту|минута|мин|seconds?|secs?|sekunden|sek|секунд|секунды|секунду|секунда|сек)(?![a-zäöüßа-яё])/gi;
function unitSeconds(u) {
  u = u.toLowerCase();
  if (/^(h|hrs?|hours?|stunden?|std|ч|час|часа|часов)$/.test(u)) return 3600;
  if (/^(secs?|seconds?|sek|sekunden|сек|секунда|секунду|секунды|секунд)$/.test(u)) return 1;
  return 60;
}
function stepHtml(text, label) {
  const h = esc(text).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>');
  return h.replace(TIME_RE, (m, a, b, u) => {
    const mult = unitSeconds(u);
    const sec = Math.round(parseFloat(a.replace(',', '.')) * mult);
    const sec2 = b ? Math.round(parseFloat(b.replace(',', '.')) * mult) : 0;
    const extra = sec2 > sec ? ` data-sec2="${sec2}"` : '';
    return `<button type="button" class="tbtn" data-sec="${sec}"${extra} data-label="${esc(label)}">⏱ ${m}</button>`;
  });
}

const Timers = (() => {
  const el = $('#timers');
  const addBtn = $('#addtimer');
  let list = store.get('rh:timers', []);
  let ctx = null;
  let lastBeep = 0;
  let activeSheet = null;
  let currentLabel = 'Timer';
  const persist = () => store.set('rh:timers', list);
  const left = t => (t.left != null ? t.left : t.end - Date.now());
  const fmt = ms => {
    const s = Math.max(0, Math.ceil(ms / 1000));
    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
    return (h ? `${h}:${String(m).padStart(2, '0')}` : m) + ':' + String(x).padStart(2, '0');
  };
  const fmtDur = sec => {
    if (sec >= 3600 && sec % 3600 === 0) return `${sec / 3600} h`;
    if (sec >= 60 && sec % 60 === 0) return `${sec / 60} min`;
    if (sec >= 60) return `${Math.floor(sec / 60)}m ${sec % 60}s`;
    return `${sec} sec`;
  };
  const pct = t => {
    const tot = t.total || 60000;
    return Math.max(0, Math.min(100, (left(t) / tot) * 100));
  };
  function unlockAudio() {
    try {
      ctx ||= new (window.AudioContext || window.webkitAudioContext)();
      if (ctx.state === 'suspended') ctx.resume();
    } catch { /* no audio */ }
  }
  function beep() {
    if (!ctx) return;
    const t0 = ctx.currentTime;
    for (let k = 0; k < 3; k++) {
      const o = ctx.createOscillator(), g = ctx.createGain(), t = t0 + k * 0.35;
      o.frequency.value = 880;
      o.connect(g); g.connect(ctx.destination);
      g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(0.5, t + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t + 0.25);
      o.start(t); o.stop(t + 0.3);
    }
  }
  function render() {
    el.innerHTML = list.map(t => `
      <div class="timer ${t.ring ? 'ring' : ''} ${t.left != null && !t.ring ? 'paused' : ''}" data-id="${t.id}">
        <div><div class="t">${t.ring ? 'Done!' : fmt(left(t))}</div><div class="l">${esc(t.label)}</div></div>
        ${t.ring ? '<button data-act="m">+1m</button><button data-act="x">OK</button>'
                 : `<button data-act="p" aria-label="${t.left != null ? 'Resume' : 'Pause'}">${t.left != null ? '▶' : '❚❚'}</button><button data-act="sub" aria-label="Minus 1 minute">−1</button><button data-act="m" aria-label="Plus 1 minute">+1</button><button data-act="x" aria-label="Cancel">✕</button>`}
        <div class="timer-bar"><div class="timer-fill" style="width:${pct(t)}%"></div></div>
      </div>`).join('');
  }
  function tick() {
    let changed = false;
    for (const t of list) {
      if (!t.ring && t.left == null && t.end <= Date.now()) { t.ring = true; changed = true; }
    }
    if (changed) { persist(); render(); }
    for (const t of list) {
      if (t.ring) continue;
      const box = el.querySelector(`[data-id="${t.id}"]`);
      if (!box) continue;
      const n = box.querySelector('.t');
      if (n) n.textContent = fmt(left(t));
      const f = box.querySelector('.timer-fill');
      if (f) f.style.width = `${pct(t)}%`;
    }
    if (list.some(t => t.ring) && Date.now() - lastBeep > 1500) {
      lastBeep = Date.now();
      beep();
      if (navigator.vibrate) navigator.vibrate([250, 120, 250]);
    }
  }
  function start(sec, label) {
    if (!sec || sec <= 0) return;
    unlockAudio();
    const ms = Math.round(sec * 1000);
    list.push({ id: Date.now() * 1000 + Math.floor(Math.random() * 1000), label: label || 'Timer', end: Date.now() + ms, left: null, total: ms, ring: false });
    persist(); render();
  }
  function closeSheet() {
    if (activeSheet) { activeSheet.cleanup(); activeSheet = null; }
  }
  function openSheet(html, bind) {
    closeSheet();
    const bg = document.createElement('div');
    bg.className = 'sheet-bg';
    bg.innerHTML = `<div class="sheet" role="dialog" aria-modal="true">${html}</div>`;
    const onKey = e => { if (e.key === 'Escape') closeSheet(); };
    document.addEventListener('keydown', onKey);
    bg.addEventListener('click', e => { if (e.target === bg || e.target.closest('[data-sclose]')) closeSheet(); });
    document.body.appendChild(bg);
    activeSheet = { cleanup: () => { document.removeEventListener('keydown', onKey); bg.remove(); } };
    bind(bg);
  }
  function openRange(sec1, sec2, label) {
    openSheet(`
      <div class="sheet-head"><h3>Start timer</h3><button type="button" class="chip sm" data-sclose aria-label="Close">✕</button></div>
      <p class="muted small" style="margin:0 0 12px">${esc(label)}</p>
      <div class="range-opts">
        <button type="button" class="btn" data-pick="${sec1}">⏱ ${esc(fmtDur(sec1))}</button>
        <button type="button" class="btn ghost" data-pick="${sec2}">⏱ ${esc(fmtDur(sec2))}</button>
      </div>`, bg => {
      bg.addEventListener('click', e => {
        const p = e.target.closest('[data-pick]');
        if (!p) return;
        start(+p.dataset.pick, label);
        closeSheet();
      });
    });
  }
  function openCustom(label = currentLabel) {
    const presets = [1, 3, 5, 10, 15, 20, 30, 45];
    openSheet(`
      <div class="sheet-head"><h3>New timer</h3><button type="button" class="chip sm" data-sclose aria-label="Close">✕</button></div>
      <div class="presets">${presets.map(m => `<button type="button" class="chip sm" data-pm="${m}">${m}m</button>`).join('')}</div>
      <form id="ct-form">
        <div class="tfields">
          <label><span>Minutes</span><input id="ct-m" type="number" inputmode="numeric" min="0" max="999" value="5"></label>
          <label><span>Seconds</span><input id="ct-s" type="number" inputmode="numeric" min="0" max="59" value="0"></label>
        </div>
        <label class="field"><span>Label</span><input id="ct-l" type="text" value="${esc(label)}" placeholder="Timer"></label>
        <button type="submit" class="btn" style="width:100%">Start timer</button>
      </form>`, bg => {
      bg.addEventListener('click', e => {
        const p = e.target.closest('[data-pm]');
        if (!p) return;
        const lbl = $('#ct-l', bg).value.trim() || label;
        start(Number(p.dataset.pm) * 60, lbl);
        closeSheet();
      });
      $('#ct-form', bg).onsubmit = e => {
        e.preventDefault();
        const mins = Math.max(0, parseInt($('#ct-m', bg).value, 10) || 0);
        const secs = Math.max(0, parseInt($('#ct-s', bg).value, 10) || 0);
        const totalSec = mins * 60 + secs;
        if (totalSec <= 0) return;
        start(totalSec, $('#ct-l', bg).value.trim() || 'Timer');
        closeSheet();
      };
    });
  }
  el.addEventListener('click', e => {
    const b = e.target.closest('button');
    if (!b) return;
    unlockAudio();
    const t = list.find(x => String(x.id) === b.closest('.timer').dataset.id);
    if (!t) return;
    const act = b.dataset.act;
    if (act === 'x') list = list.filter(x => x !== t);
    else if (act === 'p') {
      if (t.left != null) { t.end = Date.now() + t.left; t.left = null; } else { t.left = t.end - Date.now(); }
    } else if (act === 'm') {
      if (t.ring) { t.ring = false; t.left = null; t.end = Date.now() + 60000; t.total = 60000; }
      else if (t.left != null) { t.left += 60000; t.total = Math.max(t.total || 0, t.left); }
      else { t.end += 60000; t.total = Math.max(t.total || 0, t.end - Date.now()); }
    } else if (act === 'sub') {
      if (t.left != null) t.left = Math.max(1000, t.left - 60000);
      else t.end = Date.now() + Math.max(1000, (t.end - Date.now()) - 60000);
    }
    persist(); render();
  });
  if (addBtn) addBtn.addEventListener('click', () => openCustom(currentLabel));
  render();
  setInterval(tick, 250);
  return {
    start,
    fromButton(btn) {
      const s1 = +btn.dataset.sec, s2 = +btn.dataset.sec2;
      if (s2 > s1) openRange(s1, s2, btn.dataset.label);
      else start(s1, btn.dataset.label);
    },
    openCustom,
    closeSheet,
    setContext(visible, label) {
      if (addBtn) addBtn.hidden = !visible;
      if (label) currentLabel = label;
    },
  };
})();

/* ---------------------------------------------------------------- keep screen on */

const Wake = (() => {
  const btn = $('#wake');
  const native = 'wakeLock' in navigator;
  // Plain-http pages (e.g. an iPad on the LAN) have no Wake Lock API; fall back to a hidden looping video.
  const canVideo = !native && typeof MediaRecorder !== 'undefined' && !!document.createElement('canvas').captureStream;
  const supported = native || canVideo;
  let lock = null, active = false, forced = false;
  let video = null, videoBlob = null;
  const shouldKeep = () => forced || (active && store.get('rh:wake', true));
  const ui = () => {
    const on = !!lock || (video && !video.paused);
    btn.classList.toggle('on', !!on);
    btn.textContent = on ? t('screen_on') : t('screen_off');
  };
  function recordClip() {
    return new Promise((resolve, reject) => {
      const c = document.createElement('canvas');
      c.width = c.height = 16;
      const g = c.getContext('2d');
      const stream = c.captureStream(10);
      const type = ['video/mp4', 'video/webm'].find((m) => MediaRecorder.isTypeSupported(m));
      const rec = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
      const chunks = [];
      let n = 0;
      const tick = setInterval(() => { g.fillStyle = n++ % 2 ? '#000' : '#010101'; g.fillRect(0, 0, 16, 16); }, 100);
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      rec.onstop = () => { clearInterval(tick); resolve(new Blob(chunks, { type: rec.mimeType || type || 'video/mp4' })); };
      rec.onerror = () => { clearInterval(tick); reject(new Error('record')); };
      rec.start();
      setTimeout(() => rec.state !== 'inactive' && rec.stop(), 1500);
    });
  }
  async function playVideo() {
    if (video && !video.paused) return;
    if (!video) {
      videoBlob = videoBlob || await recordClip();
      video = document.createElement('video');
      video.setAttribute('playsinline', '');
      video.muted = true; video.loop = true;
      video.style.cssText = 'position:fixed;width:1px;height:1px;opacity:0.01;pointer-events:none;left:0;top:0';
      video.src = URL.createObjectURL(videoBlob);
      document.body.appendChild(video);
      video.addEventListener('pause', ui);
      video.addEventListener('play', ui);
    }
    await video.play();
  }
  async function acquire() {
    if (!supported || lock || (video && !video.paused)) return;
    try {
      if (native) {
        lock = await navigator.wakeLock.request('screen');
        lock.addEventListener('release', () => { lock = null; ui(); });
      } else {
        await playVideo();
      }
    } catch { lock = null; }
    ui();
  }
  async function release() {
    if (lock) { try { await lock.release(); } catch { /* ignore */ } }
    lock = null;
    if (video) video.pause();
    ui();
  }
  btn.addEventListener('click', async () => {
    const want = !(lock || (video && !video.paused));
    store.set('rh:wake', want);
    if (want) await acquire(); else await release();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && shouldKeep()) acquire();
  });
  // iOS only lets video.play() start from a user gesture: retry on the first tap if auto-start was refused.
  document.addEventListener('pointerdown', () => { if (canVideo && shouldKeep() && !(video && !video.paused)) acquire(); }, true);
  return {
    on() { active = true; btn.hidden = !supported; if (shouldKeep()) acquire(); else ui(); },
    off() { active = false; forced = false; btn.hidden = true; release(); },
    force(on) { forced = !!on; if (shouldKeep()) acquire(); else release(); },
  };
})();

/* ---------------------------------------------------------------- recipe view */

const NUTRI = [
  ['kcal', 'Energy', 'kcal'], ['protein_g', 'Protein', 'g'], ['fat_g', 'Fat', 'g'], ['saturated_fat_g', '– saturated', 'g'],
  ['carbs_g', 'Carbohydrates', 'g'], ['sugar_g', '– sugars', 'g'], ['fiber_g', 'Fibre', 'g'], ['salt_g', 'Salt', 'g'],
];
const NUTRI_RU = {
  kcal: ['Калорийность', 'ккал'],
  protein_g: ['Белки', 'г'],
  fat_g: ['Жиры', 'г'],
  saturated_fat_g: ['– насыщенные', 'г'],
  carbs_g: ['Углеводы', 'г'],
  sugar_g: ['– сахара', 'г'],
  fiber_g: ['Клетчатка', 'г'],
  salt_g: ['Соль', 'г'],
};
function nutriLabel(k, enLabel, enUnit) {
  if (getLang() === 'ru' && NUTRI_RU[k]) return NUTRI_RU[k];
  return [enLabel, enUnit];
}

async function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.style.cssText = 'position:fixed;opacity:0';
  document.body.appendChild(ta);
  ta.select();
  document.execCommand('copy');
  ta.remove();
}

let closeCookOverlay = null;
function teardownCookMode() {
  if (closeCookOverlay) { closeCookOverlay(); closeCookOverlay = null; }
}

function obsidianUrl(vault, file) {
  const p = new URLSearchParams();
  if (vault) p.set('vault', vault);
  p.set('file', file);
  return 'obsidian://open?' + p.toString();
}

function sourceHtml(r) {
  const bits = [];
  if (r.path && r.vault) {
    const file = r.recipes_subdir ? `${r.recipes_subdir}/${r.path}` : r.path;
    bits.push(`<a href="${esc(obsidianUrl(r.vault, file))}">Edit in Obsidian ↗</a>`);
  }
  if (r.source && r.source !== 'generated') {
    const s = r.source.trim();
    const wiki = s.match(/^\[\[([^\]|]+)(?:\|([^\]]+))?\]\]$/);
    if (wiki) {
      const target = wiki[1].trim();
      const label = (wiki[2] || target.split('/').pop()).trim();
      bits.push(`Original: <a href="${esc(obsidianUrl(r.vault, target))}">${esc(label)} ↗</a>`);
    } else if (/^https?:\/\//i.test(s)) {
      bits.push(`Original: <a href="${esc(s)}" target="_blank" rel="noopener">${esc(s)} ↗</a>`);
    } else {
      bits.push(`Original: ${esc(s)}`);
    }
  }
  return bits.length ? `<div class="rfoot muted small">${bits.join(' · ')}</div>` : '';
}

const GROUP_PRESETS = ['Breakfast', 'Mains', 'Soups', 'Salads', 'Sides', 'Desserts', 'Baking', 'Bread', 'Pizza', 'Snacks', 'Drinks'];
let knownGroups = [];

let groupSheetClose = null;
function openGroupSheet(r, onSaved) {
  if (groupSheetClose) groupSheetClose();
  const existing = [...new Set([...knownGroups, ...GROUP_PRESETS])];
  const bg = document.createElement('div');
  bg.className = 'sheet-bg';
  bg.innerHTML = `<div class="sheet" role="dialog" aria-modal="true">
    <div class="sheet-head"><h3>Recipe group</h3><button type="button" class="chip sm" data-gclose aria-label="Close">✕</button></div>
    <div class="presets">${existing.map(g => `<button type="button" class="chip sm ${r.group === g ? 'active' : ''}" data-gpick="${esc(g)}">${esc(g)}</button>`).join('')}</div>
    <form id="gp-form">
      <label class="field"><span>Custom group</span><input id="gp-in" type="text" value="${esc(r.group || '')}" placeholder="e.g. Weeknight, Pasta…"></label>
      <div class="row">
        <button type="submit" class="btn" style="flex:1">Save</button>
        ${r.group ? '<button type="button" class="btn ghost" id="gp-clear">Remove</button>' : ''}
      </div>
    </form>
  </div>`;
  const close = () => { document.removeEventListener('keydown', onKey); bg.remove(); if (groupSheetClose === close) groupSheetClose = null; };
  groupSheetClose = close;
  const onKey = e => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);
  bg.addEventListener('click', e => { if (e.target === bg || e.target.closest('[data-gclose]')) close(); });
  document.body.appendChild(bg);

  const commit = async val => {
    const g = val.trim();
    try {
      const res = await api('/api/recipe/group', { path: r.path, group: g });
      r.group = res.group;
      if (r.group && !knownGroups.includes(r.group)) knownGroups.push(r.group);
      onSaved(r.group);
      close();
    } catch (err) {
      alert(err.message);
    }
  };
  bg.addEventListener('click', e => {
    const p = e.target.closest('[data-gpick]');
    if (p) commit(p.dataset.gpick);
  });
  $('#gp-form', bg).onsubmit = e => { e.preventDefault(); commit($('#gp-in', bg).value); };
  const clr = $('#gp-clear', bg);
  if (clr) clr.onclick = () => commit('');
}

function translationBannerHtml(r) {
  if (getLang() !== 'ru' || !r.translation_status || r.translation_status === 'ok' || !r.path) return '';
  const msg = r.translation_status === 'stale' ? t('tr_stale') : t('tr_missing');
  return `<div class="tr-banner" id="tr-banner"><span>${esc(msg)}</span><button type="button" class="btn" id="tr-now">${t('tr_now')}</button></div>`;
}

function bindTranslationBanner(r) {
  const btn = $('#tr-now');
  if (!btn || !r.path) return;
  let label = '';
  let line = null;
  api('/api/ask').then(settings => {
    const banner = $('#tr-banner');
    if (!banner || !btn.isConnected || !settings.translation) return;
    label = settings.translation;
    line = document.createElement('span');
    line.className = 'muted small model-line';
    line.textContent = t('model_runs', label);
    banner.appendChild(line);
  }).catch(() => { /* the button still works without the label */ });
  btn.onclick = async () => {
    btn.disabled = true;
    if (label) {
      // Bind the shown route to the submission: settings may have changed in another tab.
      try {
        const fresh = (await api('/api/ask')).translation;
        if (fresh && fresh !== label) {
          label = fresh;
          if (line) line.textContent = t('model_runs', label);
          else {
            line = document.createElement('span');
            line.className = 'muted small model-line';
            line.textContent = t('model_runs', label);
            $('#tr-banner')?.appendChild(line);
          }
          btn.disabled = false;
          const note = document.createElement('span');
          note.className = 'err small';
          note.textContent = t('model_changed', label);
          $('#tr-banner')?.appendChild(note);
          return;
        }
      } catch { /* fall through; the server still resolves its own route */ }
    }
    btn.innerHTML = `<span class="spin"></span> ${esc(label ? t('model_working', label) : t('tr_working'))}`;
    try {
      await api('/api/recipe/translate', { path: r.path, lang: 'ru' });
      route();
    } catch (e) {
      btn.disabled = false;
      btn.textContent = t('tr_now');
      const banner = $('#tr-banner');
      if (banner) {
        const err = document.createElement('span');
        err.className = 'err small';
        err.textContent = e.message;
        banner.appendChild(err);
      }
    }
  };
}

function renderRecipe(r, { key = null, actions = '' } = {}) {
  teardownCookMode();
  setBar(r.title, true);
  Timers.setContext(true, r.title);
  const st = (key && store.get(key, null)) || {};
  st.servings ||= r.servings; st.ing ||= {}; st.steps ||= {};
  const save = () => { if (key) store.set(key, st); };
  let showPer = !!store.get('rh:perServing', false);

  const ingTotal = r.groups.reduce((n, g) => n + g.items.length, 0);
  const stepsTotal = r.steps.length;

  const ingHtml = r.groups.map((g, gi) => (g.title ? `<h4>${esc(g.title)}</h4>` : '') + '<ul class="checks">' +
    g.items.map((it, ii) => {
      const id = `${gi}.${ii}`, on = !!st.ing[id];
      const per = it.quantity != null && it.unit !== 'pinch'
        ? `${amount(it, 1 / r.servings).replace(' ×', '')} per serving` : '';
      const taste = it.unit === 'to taste' ? ' <span class="taste">to taste</span>' : '';
      return `<li><label class="check ${on ? 'done' : ''}"><input type="checkbox" data-ing="${id}" ${on ? 'checked' : ''}>
        <span class="txt"><span class="qty" data-gi="${gi}" data-ii="${ii}"></span> ${esc(it.name)}${taste}${per ? `<span class="per">${esc(per)}</span>` : ''}</span></label></li>`;
    }).join('') + '</ul>').join('');

  const stepsHtml = '<ul class="checks steps">' + r.steps.map((s, i) => {
    const on = !!st.steps[i];
    return `<li data-step-li="${i}"><label class="check ${on ? 'done' : ''}"><input type="checkbox" data-step="${i}" ${on ? 'checked' : ''}>
      <span class="txt"><span class="stepno">${i + 1}.</span>${stepHtml(s, `Step ${i + 1} · ${r.title}`)}${r.step_notes?.[i] ? `<span class="step-note">${esc(r.step_notes[i])}</span>` : ''}</span></label></li>`;
  }).join('') + '</ul>';

  const hasNut = NUTRI.some(([k]) => r.nutrition && r.nutrition[k] != null);
  const macroItems = [
    ['kcal', 'kcal'], ['protein_g', 'g protein'], ['carbs_g', 'g carbs'], ['fat_g', 'g fat'],
  ].filter(([k]) => r.nutrition && r.nutrition[k] != null);
  const macrosHtml = macroItems.length ? `<div class="macros">${macroItems.map(([k, u]) =>
    `<span class="macro-pill"><b>${fmtNum(Math.round(r.nutrition[k]))}</b> ${u}</span>`).join('')}<span class="muted small">/ serving</span></div>` : '';

  const nutHtml = hasNut ? `<details class="card nut-details"><summary><span>${t('nutrition')} <span class="muted small">${r.nutrition_source === 'ingredient_database' ? 'calculated' : 'estimated'}</span></span></summary>
    <div class="nut-wrap"><table class="nut"><thead><tr><th></th><th>Per serving</th><th id="nut-total-h"></th></tr></thead><tbody>
    ${NUTRI.filter(([k]) => r.nutrition[k] != null).map(([k, label, u]) => {
      const [l, unit] = nutriLabel(k, label, u);
      return `<tr><td>${l}</td><td>${fmtNum(r.nutrition[k])} ${unit}</td><td data-nut="${k}" data-u="${unit}"></td></tr>`;
    }).join('')}
    </tbody></table></div></details>` : '';

  const initIngDone = r.groups.reduce((n, g, gi) => n + g.items.filter((_, ii) => st.ing[`${gi}.${ii}`]).length, 0);
  const initStepsDone = r.steps.filter((_, i) => st.steps[i]).length;
  let activeTab = (ingTotal > 0 && initIngDone === ingTotal && initStepsDone < stepsTotal) ? 'steps' : 'ing';

  const total = (r.prep_min || 0) + (r.cook_min || 0);
  app.innerHTML = `
    ${actions}
    ${translationBannerHtml(r)}
    <div class="rtitle-row"><h1 class="rtitle">${esc(r.title)}</h1>${r.path ? '<button type="button" class="fav-btn" id="recipe-fav"></button>' : ''}</div>
    ${r.description ? `<p class="lede">${esc(r.description)}</p>` : ''}
    <div class="meta">
      ${r.path ? `<button type="button" class="chip sm group-pill ${r.group ? 'active' : ''}" id="edit-group">${r.group ? esc(groupLabel(r.group)) : '+ Add group'}</button>` : (r.group ? `<span class="chip sm group-pill active">${esc(groupLabel(r.group))}</span>` : '')}
      ${r.prep_min ? `<span>Prep ${r.prep_min} ${t('min')}</span>` : ''}${r.cook_min ? `<span>Cook ${r.cook_min} ${t('min')}</span>` : ''}
      ${total ? `<span><b>Total ${total} ${t('min')}</b></span>` : ''}
      ${r.tags.filter(t => t !== 'recipe').map(t => `<button type="button" class="tag-link" data-ftag="${esc(t)}">#${esc(t)}</button>`).join('')}
    </div>
    ${macrosHtml}
    <div class="mtabs" role="tablist">
      <button type="button" class="mtab ${activeTab === 'ing' ? 'active' : ''}" data-tab="ing" role="tab">${t('ingredients')} <span class="badge" id="mtab-ing-b"></span></button>
      <button type="button" class="mtab ${activeTab === 'steps' ? 'active' : ''}" data-tab="steps" role="tab">${t('steps')} <span class="badge" id="mtab-steps-b"></span></button>
    </div>
    <div class="grid" id="rgrid" data-tab="${activeTab}">
      <div class="sticky pane-ing">
        <section class="card ${showPer ? 'show-per' : ''}" id="ing-card">
          <h2>${t('ingredients')}
            <span class="stepper"><button type="button" data-sv="-1" aria-label="Fewer servings">−</button><input id="sv" type="number" inputmode="numeric" min="1" max="99" value="${st.servings}" aria-label="${t('servings')}"><button type="button" data-sv="1" aria-label="More servings">+</button></span>
          </h2>
          <div class="ing-toolbar">
            <p class="muted small" id="svnote"></p>
            <div class="ing-actions">
              <button type="button" class="chip sm ${showPer ? 'active' : ''}" id="toggle-per" aria-pressed="${showPer}">Per serving</button>
              <button type="button" class="chip sm" id="copy-ing">Copy list</button>
            </div>
          </div>
          ${r.bread?.mix_groups.length ? '<details class="note-bread-formula" open><summary>Baker’s percentages</summary><div id="note-bread-formula"></div></details>' : ''}
          ${ingHtml}
        </section>
        ${nutHtml ? `<div style="height:18px"></div>${nutHtml}` : ''}
      </div>
      <div class="pane-steps">
        <section class="card">
          <h2><span>${t('steps')} <span class="muted small" id="steps-prog"></span></span>
            <span class="steps-head-actions">
              ${stepsTotal ? `<button type="button" class="chip sm" id="cook-btn">${t('cook_mode')}</button>` : ''}
              ${key ? '<button type="button" class="chip sm reset" id="reset" hidden>Reset ticks</button>' : ''}
            </span>
          </h2>
          ${stepsTotal ? '<div class="prog"><div class="prog-fill" id="prog-fill"></div></div>' : ''}
          ${stepsHtml}
        </section>
        ${r.notes.length ? `<section class="card" style="margin-top:18px"><h2>${t('notes')}</h2><ul class="notes">${r.notes.map(n => `<li>${esc(n)}</li>`).join('')}</ul></section>` : ''}
        ${sourceHtml(r)}
      </div>
    </div>`;
  bindFavBtn('#recipe-fav', r.path);
  bindTranslationBanner(r);

  function updateAmounts() {
    const f = st.servings / r.servings;
    app.querySelectorAll('.qty').forEach(n => { n.textContent = amount(r.groups[n.dataset.gi].items[n.dataset.ii], f); });
    app.querySelectorAll('[data-nut]').forEach(n => { n.textContent = `${fmtNum(Math.round(r.nutrition[n.dataset.nut] * st.servings * 10) / 10)} ${n.dataset.u}`; });
    const th = $('#nut-total-h'); if (th) th.textContent = `${st.servings} serving${st.servings > 1 ? 's' : ''}`;
    $('#svnote').textContent = st.servings === r.servings ? `Original: ${r.servings} servings` : `Scaled ×${fmtNum(f)} from ${r.servings}`;
    $('#sv').value = st.servings;
    const formula = $('#note-bread-formula');
    if (formula) formula.innerHTML = breadRecipeFormulaHtml(r, f);
  }

  function updateProgress() {
    const ingDone = r.groups.reduce((n, g, gi) => n + g.items.filter((_, ii) => st.ing[`${gi}.${ii}`]).length, 0);
    const stepsDone = r.steps.filter((_, i) => st.steps[i]).length;
    const ingB = $('#mtab-ing-b'); if (ingB) ingB.textContent = ingDone ? `${ingDone}/${ingTotal}` : `${ingTotal}`;
    const stB = $('#mtab-steps-b'); if (stB) stB.textContent = stepsDone ? `${stepsDone}/${stepsTotal}` : `${stepsTotal}`;
    const sp = $('#steps-prog'); if (sp && stepsTotal) sp.textContent = `${stepsDone}/${stepsTotal}`;
    const pf = $('#prog-fill'); if (pf && stepsTotal) pf.style.width = `${Math.round((stepsDone / stepsTotal) * 100)}%`;
    const rst = $('#reset'); if (rst) rst.hidden = (ingDone === 0 && stepsDone === 0);

    let firstUnchecked = -1;
    for (let i = 0; i < stepsTotal; i++) {
      if (!st.steps[i]) { firstUnchecked = i; break; }
    }
    app.querySelectorAll('[data-step-li]').forEach(li => {
      li.classList.toggle('current', Number(li.dataset.stepLi) === firstUnchecked);
    });
  }

  function buildShoppingList() {
    const f = st.servings / r.servings;
    const unchecked = [];
    const all = [];
    r.groups.forEach((g, gi) => {
      g.items.forEach((it, ii) => {
        const q = amount(it, f);
        const line = `- [ ] ${q ? q + ' ' : ''}${it.name}${it.unit === 'to taste' ? ' (to taste)' : ''}`;
        all.push(line);
        if (!st.ing[`${gi}.${ii}`]) unchecked.push(line);
      });
    });
    const lines = unchecked.length ? unchecked : all;
    return `${r.title} (${st.servings} servings)\n` + lines.join('\n');
  }

  function openCookMode() {
    teardownCookMode();
    let idx = r.steps.findIndex((_, i) => !st.steps[i]);
    if (idx < 0) idx = 0;
    let showIng = false;

    const ov = document.createElement('div');
    ov.className = 'cook-overlay';
    ov.setAttribute('role', 'dialog');
    ov.setAttribute('aria-modal', 'true');
    document.documentElement.classList.add('cook-open');
    document.body.classList.add('cook-open');
    Wake.force(true);
    document.body.appendChild(ov);

    const draw = () => {
      const done = !!st.steps[idx];
      const pct = Math.round(((idx + 1) / stepsTotal) * 100);
      const isLast = idx === stepsTotal - 1;
      const f = st.servings / r.servings;
      const drawerHtml = showIng ? `<div class="cook-drawer">${r.groups.map((g, gi) =>
        (g.title ? `<h4>${esc(g.title)}</h4>` : '') + '<ul>' + g.items.map((it, ii) => {
          const q = amount(it, f);
          const ck = st.ing[`${gi}.${ii}`];
          return `<li style="${ck ? 'color:var(--done);text-decoration:line-through' : ''}"><b>${esc(q)}</b> ${esc(it.name)}${it.unit === 'to taste' ? ' <span class="taste">to taste</span>' : ''}</li>`;
        }).join('') + '</ul>').join('')}</div>` : '';

      ov.innerHTML = `
        <div class="cook-top">
          <div class="cook-title">${esc(r.title)}</div>
          <button type="button" class="chip sm" data-cact="timer" title="Start custom timer">⏱ +</button>
          <button type="button" class="chip sm ${showIng ? 'active' : ''}" data-cact="ing">Ingredients</button>
          <button type="button" class="chip sm" data-cact="close" aria-label="Close cook mode">✕</button>
        </div>
        <div class="cook-prog"><div class="cook-prog-fill" style="width:${pct}%"></div></div>
        <div class="cook-body">
          <div class="cook-inner">
            <div class="cook-kicker">Step ${idx + 1} of ${stepsTotal}${done ? ' · Done ✓' : ''}</div>
            <p class="cook-step ${done ? 'is-done' : ''}">${stepHtml(r.steps[idx], `Step ${idx + 1} · ${r.title}`)}</p>
            ${r.step_notes?.[idx] ? `<p class="step-note">${esc(r.step_notes[idx])}</p>` : ''}
            ${drawerHtml}
          </div>
        </div>
        <div class="cook-foot">
          <button type="button" class="btn ghost nav" data-cact="prev" ${idx === 0 ? 'disabled' : ''}>‹ Prev</button>
          <button type="button" class="btn" data-cact="primary">${done ? (isLast ? 'Finish ✓' : 'Next ›') : (isLast ? 'Done & Finish ✓' : 'Done & Next ›')}</button>
        </div>`;
    };

    const syncStep = (i, checked) => {
      st.steps[i] = checked;
      save();
      const cb = app.querySelector(`input[data-step="${i}"]`);
      if (cb) { cb.checked = checked; cb.closest('.check').classList.toggle('done', checked); }
      updateProgress();
    };

    const close = () => {
      document.removeEventListener('keydown', onKey);
      document.documentElement.classList.remove('cook-open');
      document.body.classList.remove('cook-open');
      Wake.force(false);
      ov.remove();
      closeCookOverlay = null;
    };
    closeCookOverlay = close;

    const advance = () => {
      if (!st.steps[idx]) syncStep(idx, true);
      if (idx < stepsTotal - 1) { idx++; draw(); }
      else close();
    };

    const onKey = e => {
      if (document.querySelector('.sheet-bg')) return;
      if (e.key === 'Escape') close();
      else if (e.key === 'ArrowLeft' && idx > 0) { idx--; draw(); }
      else if (e.key === 'ArrowRight') { if (idx < stepsTotal - 1) { idx++; draw(); } }
    };
    document.addEventListener('keydown', onKey);

    ov.onclick = e => {
      const tb = e.target.closest('.tbtn');
      if (tb) { e.preventDefault(); e.stopPropagation(); Timers.fromButton(tb); return; }
      const b = e.target.closest('[data-cact]');
      if (!b) return;
      const act = b.dataset.cact;
      if (act === 'close') close();
      else if (act === 'timer') Timers.openCustom(`Step ${idx + 1} · ${r.title}`);
      else if (act === 'ing') { showIng = !showIng; draw(); }
      else if (act === 'prev' && idx > 0) { idx--; draw(); }
      else if (act === 'primary') advance();
    };

    draw();
  }

  const setServings = n => { st.servings = Math.min(99, Math.max(1, n | 0)); save(); updateAmounts(); };
  updateAmounts();
  updateProgress();

  app.onclick = e => {
    const t = e.target.closest('.tbtn');
    if (t) { e.preventDefault(); e.stopPropagation(); Timers.fromButton(t); return; }
    const tab = e.target.closest('[data-tab]');
    if (tab && tab.classList.contains('mtab')) {
      activeTab = tab.dataset.tab;
      $('#rgrid').dataset.tab = activeTab;
      app.querySelectorAll('.mtab').forEach(b => b.classList.toggle('active', b.dataset.tab === activeTab));
      return;
    }
    if (e.target.id === 'edit-group' && r.path) {
      openGroupSheet(r, g => {
        const b = $('#edit-group');
        if (b) { b.textContent = g || '+ Add group'; b.classList.toggle('active', !!g); }
      });
      return;
    }
    const ft = e.target.closest('[data-ftag]');
    if (ft) {
      sessionStorage.setItem('rh:tag', ft.dataset.ftag);
      sessionStorage.removeItem('rh:q');
      location.hash = '#/';
      return;
    }
    const sv = e.target.closest('[data-sv]');
    if (sv) { setServings(st.servings + Number(sv.dataset.sv)); return; }
    if (e.target.id === 'toggle-per') {
      showPer = !showPer;
      store.set('rh:perServing', showPer);
      $('#ing-card').classList.toggle('show-per', showPer);
      e.target.classList.toggle('active', showPer);
      e.target.setAttribute('aria-pressed', String(showPer));
      return;
    }
    if (e.target.id === 'copy-ing') {
      const btn = e.target;
      copyText(buildShoppingList()).then(() => {
        btn.textContent = 'Copied ✓';
        setTimeout(() => { if (btn.isConnected) btn.textContent = 'Copy list'; }, 1800);
      }).catch(() => {
        btn.textContent = 'Copy failed';
        setTimeout(() => { if (btn.isConnected) btn.textContent = 'Copy list'; }, 1800);
      });
      return;
    }
    if (e.target.id === 'cook-btn') { openCookMode(); return; }
    if (e.target.id === 'reset') { st.ing = {}; st.steps = {}; save(); renderRecipe(r, { key, actions }); }
  };
  app.onchange = e => {
    const i = e.target;
    if (i.id === 'sv') { setServings(parseInt(i.value, 10) || r.servings); return; }
    if (i.dataset.ing) st.ing[i.dataset.ing] = i.checked;
    else if (i.dataset.step) st.steps[i.dataset.step] = i.checked;
    else return;
    i.closest('.check').classList.toggle('done', i.checked);
    save();
    updateProgress();
  };
}

const PIZZA_DOUGH_PATH = 'Pizza/Dough/Pizza Dough Recipe';
const currentRecipePath = path => path === '/pizza/dough' ? PIZZA_DOUGH_PATH : path;
const getFavs = () => favs.set;

function flash(msg) {
  const old = $('#flash');
  if (old) old.remove();
  const el = document.createElement('p');
  el.id = 'flash';
  el.className = 'err small';
  el.setAttribute('role', 'alert');
  el.textContent = msg;
  app.prepend(el);
  setTimeout(() => el.remove(), 5000);
}

const favPath = p => (p === '/pizza/dough' || p === 'pizza/dough') ? PIZZA_DOUGH_PATH : p;
let localClaimBlocked = false;

// Visible stars = server-confirmed set + every change still waiting in the queue.
function favView() {
  const s = new Set(favs.confirmed);
  for (const it of favs.queue) {
    if (it.kind !== 'toggle' || it.ep !== session.epoch) continue;
    if (it.on) s.add(it.path); else s.delete(it.path);
  }
  favs.set = s;
}

// Only a removal by the account that owns the pending local favorites may touch them.
function dropLocalFav(path) {
  const owner = store.get('rh:favs-owner', null);
  if (owner && owner !== session.user) return;
  const local = store.get('rh:favs', []);
  if (!Array.isArray(local)) return;
  const rest = local.filter(p => favPath(p) !== path);
  if (rest.length !== local.length) store.set('rh:favs', rest);
}

// Returns the server's list after a successful import, otherwise null.
async function importLocalFavs() {
  const local = store.get('rh:favs', []);
  const owner = store.get('rh:favs-owner', null);
  const user = session.user;
  if (!Array.isArray(local) || !local.length || !user || (owner && owner !== user) || localClaimBlocked) return null;
  store.set('rh:favs-owner', user);
  let claimed = null;
  try { claimed = JSON.parse(localStorage.getItem('rh:favs-owner')); } catch { /* unreadable */ }
  if (claimed !== user) {
    localClaimBlocked = true; // no other account may receive these until the page reloads
    flash(t('favorites_import_failed'));
    return null;
  }
  try {
    const data = await api('/api/favorites/import', { paths: local });
    localStorage.removeItem('rh:favs');
    localStorage.removeItem('rh:favs-owner');
    return data.paths;
  } catch (e) {
    flash(t('favorites_import_failed'));
    return null;
  }
}

async function loadFavs() {
  try {
    const data = await api('/api/favorites');
    favs.confirmed = new Set(data.paths);
  } catch (e) {
    favs.confirmed = new Set();
  }
  favView();
  favs.queue.push({ kind: 'import', ep: session.epoch });
  drainFavs();
}

// One write at a time: the import and every toggle go through the same queue.
async function drainFavs() {
  if (favs.busy) return;
  favs.busy = true;
  const ep = session.epoch;
  try {
    while (favs.queue.length && ep === session.epoch) {
      const item = favs.queue[0];
      let failed = false;
      try {
        if (item.kind === 'import') {
          const paths = await importLocalFavs();
          if (ep === session.epoch && paths) favs.confirmed = new Set(paths);
        } else {
          const data = await api('/api/favorites', { path: item.path, favorite: item.on });
          if (ep === session.epoch) {
            if (data.paths.includes(item.path)) favs.confirmed.add(item.path); else favs.confirmed.delete(item.path);
          }
        }
      } catch (e) {
        failed = true;
      }
      if (ep !== session.epoch) return;
      favs.queue.shift();
      favView();
      favs.redraw();
      if (failed && item.kind === 'toggle') flash(t('fav_failed'));
    }
  } finally {
    if (ep === session.epoch) favs.busy = false;
  }
}

function toggleFav(path) {
  const on = !favs.set.has(path);
  favs.queue.push({ kind: 'toggle', path, on, ep: session.epoch });
  favView();
  favs.redraw();
  if (!on) dropLocalFav(path);
  drainFavs();
  return on;
}

function paintPizzaFav(btn, on) {
  btn.textContent = on ? `★ ${t('saved')}` : `☆ ${t('save')}`;
  btn.setAttribute('aria-pressed', String(on));
}

function paintFavBtn(btn, on) {
  btn.textContent = on ? '★' : '☆';
  btn.classList.toggle('on', on);
  btn.setAttribute('aria-pressed', String(on));
  btn.setAttribute('aria-label', on ? t('fav_remove') : t('fav_add'));
}

function bindFavBtn(sel, path, paint = paintFavBtn) {
  const btn = $(sel);
  if (!btn || !path) return;
  paint(btn, favs.set.has(path));
  btn.onclick = () => { paint(btn, toggleFav(path)); };
  favs.redraw = () => { const b = $(sel); if (b) paint(b, favs.set.has(path)); };
}
const getRecent = () => [...new Set(store.get('rh:recent', []).map(currentRecipePath))];
function recordRecent(path) {
  const rec = [path, ...getRecent().filter(p => p !== path)].slice(0, 8);
  store.set('rh:recent', rec);
}

async function showRecipe(path) {
  const hash = location.hash;
  setBar('…', true);
  app.onclick = app.onchange = null;
  app.innerHTML = '<p class="muted"><span class="spin"></span> Loading…</p>';
  try {
    const r = await api('/api/recipe?path=' + encodeURIComponent(path) + '&lang=' + encodeURIComponent(getLang()));
    if (location.hash !== hash) return;
    recordRecent(path);
    if (r.path === PIZZA_DOUGH_PATH) renderPizzaDough(r);
    else if (r.pizza) renderPizzaRecipe(r, { key: 'rh:r:' + path });
    else renderRecipe(r, { key: 'rh:r:' + path });
    bindRecipeImprovement(r);
    Wake.on();
    window.scrollTo(0, 0);
  } catch (e) {
    if (location.hash === hash) app.innerHTML = `<p class="err">${esc(e.message)}</p>`;
  }
}

function bindRecipeImprovement(recipe) {
  app.insertAdjacentHTML('beforeend', `<details class="card recipe-improvement">
    <summary>${t('improve_recipe')}</summary>
    <form>
      <label class="field">${t('improve_prompt')}
        <textarea name="message" rows="3" maxlength="4000" required placeholder="${t('improve_example')}"></textarea>
      </label>
      <p class="muted small" data-review hidden></p>
      <p class="muted small model-line" data-model hidden></p>
      <button class="btn" type="submit">${t('improve_submit')}</button>
      <p class="err" role="status" hidden></p>
    </form>
  </details>`);
  const panel = app.lastElementChild;
  const form = $('form', panel);
  const button = $('button', form);
  const status = $('[role="status"]', form);
  panel.addEventListener('toggle', async () => {
    if (!panel.open) return;
    try {
      const { cloud_review, drafting, review, reviewers } = await api('/api/ask');
      const modelLine = $('[data-model]', form);
      modelLine.textContent = [t('model_runs', drafting), review && reviewers.length ? t('model_checks', reviewers.join(', ')) : '']
        .filter(Boolean).join(' · ');
      modelLine.hidden = !modelLine.textContent;
      const notice = $('[data-review]', form);
      notice.hidden = !cloud_review.length;
      notice.textContent = cloud_review.length ? t('improve_review', cloud_review.join(', ')) : '';
    } catch { /* The draft endpoint reports its own errors. */ }
  });
  form.onsubmit = async event => {
    event.preventDefault();
    const message = form.elements.message.value.trim();
    if (!message || button.disabled) return;
    status.hidden = true;
    button.disabled = true;
    try {
      const { id } = await api('/api/drafts/from-recipe', { path: recipe.path, message, language: getLang() });
      if (form.isConnected) location.hash = '#/draft/' + encodeURIComponent(id);
    } catch (error) {
      status.textContent = error.message;
      status.hidden = false;
    } finally {
      button.disabled = false;
    }
  };
}

/* ---------------------------------------------------------------- pizza dough */

const PIZZA_CRUSTS = {
  Thin: { grams: 230, bake: 'Bake at 500°F (260°C) for about 4–5 minutes. Watch it closely.' },
  Regular: { grams: 270, bake: 'Bake at 500°F (260°C) for about 6–8 minutes.' },
  Thick: { grams: 352, bake: 'Bake at 450°F (230°C) for about 10–12 minutes.' },
};

function isPizzaRecipe(r) {
  return r.group.toLowerCase() === 'pizza' || r.tags.some(tag => tag.toLowerCase() === 'pizza');
}

const SECTION_ROUTES = { Pizza: '#/pizza', Bread: '#/bread', Sourdough: '#/bread/sourdough' };

function recipeHref(r, section = '') {
  if (r.path === PIZZA_DOUGH_PATH) return '#/pizza/dough';
  return `${SECTION_ROUTES[section] || '#'}/r/${encodeURIComponent(r.path)}`;
}

function pizzaFormula(ingredients, diameter, count, crust, glutenFree) {
  const ball = PIZZA_CRUSTS[crust].grams * (diameter / 12) ** 2;
  const formula = ingredients.map(ingredient => {
    if (!glutenFree) return ingredient;
    if (ingredient.role === 'flour') return { ...ingredient, name: 'Gluten-free pizza flour', note: 'For yeasted dough' };
    if (ingredient.role === 'water') return { ...ingredient, percent: 93, note: 'Follow the flour package for temperature' };
    return ingredient;
  });
  const totalPercent = formula.reduce((sum, { percent }) => sum + percent, 0);
  const grams = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
  const yeastGrams = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1, minimumFractionDigits: 1 });
  const rows = formula.map(ingredient => ({
    ...ingredient,
    grams: (ingredient.role === 'yeast' ? yeastGrams : grams).format(ball * count * ingredient.percent / totalPercent),
  }));
  return { ball: grams.format(ball), rows };
}

const PIZZA_STYLE_LABELS = {
  classic: 'Classic',
  'sweet-salty': 'Sweet & Salty',
  white: 'White Pizza',
  veggie: 'Veggie',
  bold: 'Bold Pick',
};
const PIZZA_STYLE_LABELS_RU = {
  classic: 'Классика',
  'sweet-salty': 'Сладкое и солёное',
  white: 'Белая пицца',
  veggie: 'Овощная',
  bold: 'Яркий вкус',
};
function pizzaStyleLabel(style) {
  return getLang() === 'ru' ? (PIZZA_STYLE_LABELS_RU[style] || PIZZA_STYLE_LABELS[style] || '') : (PIZZA_STYLE_LABELS[style] || '');
}

function getPizzaPrefs(defaultCount = 1) {
  const savedSize = Number(sessionStorage.getItem('rh:pizza:size'));
  const savedCount = Number(sessionStorage.getItem('rh:pizza:count'));
  return {
    diameter: Number.isFinite(savedSize) && savedSize >= 10 && savedSize <= 20 ? savedSize : 12,
    count: Number.isFinite(savedCount) && savedCount >= 1 && savedCount <= 10 ? savedCount : defaultCount,
  };
}

function setPizzaPrefs(diameter, count) {
  try {
    sessionStorage.setItem('rh:pizza:size', String(diameter));
    sessionStorage.setItem('rh:pizza:count', String(count));
  } catch { /* ignore */ }
}

function renderPizzaRecipe(recipe, { key }) {
  const spec = recipe.pizza;
  const baseDiam = spec.base_diameter_in || 12;
  const doughHref = !spec.dough || spec.dough === PIZZA_DOUGH_PATH
    ? '#/pizza/dough'
    : `#/pizza/r/${encodeURIComponent(spec.dough)}`;
  const prefs = getPizzaPrefs(1);
  const styleLabel = pizzaStyleLabel(spec.style);
  const fav = getFavs().has(recipe.path);
  const saved = store.get(key, {});
  const checked = new Set(saved.c || []);
  const saveChecks = () => store.set(key, { c: [...checked] });

  setBar(recipe.title, true);
  Timers.setContext(true, recipe.title);

  const noteHtml = note => esc(note).replace(
    /\[\[([^\]]+)\]\]/g,
    (_, target) => {
      const clean = target.split('|')[0].trim();
      const label = target.split('|')[1]?.trim() || clean.split('/').pop();
      const href = clean === PIZZA_DOUGH_PATH ? '#/pizza/dough' : `#/r/${encodeURIComponent(clean)}`;
      return `<a href="${href}">${esc(label)}</a>`;
    },
  );

  app.innerHTML = `
    ${translationBannerHtml(recipe)}
    <article class="pizza-dough pizza-topping">
      <header class="pizza-title">
        <div class="pizza-title-top">
          <a href="#/pizza">‹ ${groupLabel('Pizza')}</a>
          <button type="button" class="btn ghost sm fav-btn" id="pizza-fav" aria-pressed="${fav}">${fav ? `★ ${t('saved')}` : `☆ ${t('save')}`}</button>
        </div>
        <h2>${esc(recipe.title)}</h2>
        ${recipe.description ? `<p>${esc(recipe.description)}</p>` : ''}
        <div class="tags" style="margin-top:10px">
          ${styleLabel ? `<span class="chip sm active">${esc(styleLabel)}</span>` : ''}
          ${recipe.tags.filter(t => t !== 'recipe' && t !== 'pizza').map(t => `<span class="tag">#${esc(t)}</span>`).join('')}
        </div>
      </header>
      <div class="pizza-layout">
        <form class="card pizza-settings" id="topping-settings" aria-labelledby="topping-settings-title">
          <h3 id="topping-settings-title">${t('pizza_settings')}</h3>
          <div class="pizza-slider">
            <label for="topping-size">${t('pizza_size')}</label><output id="topping-size-value" for="topping-size"></output>
            <input id="topping-size" name="diameter" type="range" min="10" max="20" value="${prefs.diameter}">
            <div class="pizza-scale" aria-hidden="true"><span>10″</span><span>15″</span><span>20″</span></div>
          </div>
          <div class="pizza-slider">
            <label for="topping-count">${t('pizza_count')}</label><output id="topping-count-value" for="topping-count"></output>
            <input id="topping-count" name="count" type="range" min="1" max="10" value="${prefs.count}">
            <div class="pizza-scale" aria-hidden="true"><span>1</span><span>5</span><span>10</span></div>
          </div>
          <div class="pizza-dough-link">
            <span class="muted small">${t('dough_separate')}</span>
            <a class="btn ghost" id="pizza-dough-btn" href="${doughHref}">${t('open_dough')} ›</a>
          </div>
        </form>
        <section class="card pizza-ingredients" aria-labelledby="topping-ingredients-title">
          <div class="pizza-ing-head">
            <h3 id="topping-ingredients-title">${t('toppings')}</h3>
            <span class="muted small" id="topping-scale-note"></span>
          </div>
          <div id="topping-groups"></div>
        </section>
      </div>
      ${recipe.steps.length ? `
      <section class="card pizza-method" aria-labelledby="topping-method-title">
        <h3 id="topping-method-title">${t('assembly_baking')}</h3>
        <div id="topping-steps">${recipe.steps.map((s, i) => `
          <label class="check ${checked.has('s' + i) ? 'done' : ''}">
            <input type="checkbox" data-k="s${i}" ${checked.has('s' + i) ? 'checked' : ''}>
            <span><span class="step-num">${i + 1}.</span> ${stepHtml(s, `${recipe.title} · Step ${i + 1}`)}</span>
          </label>`).join('')}</div>
      </section>` : ''}
      ${recipe.notes.length ? `
      <section class="card pizza-method" aria-labelledby="topping-notes-title">
        <h3 id="topping-notes-title">${t('notes')}</h3>
        <ul class="notes">${recipe.notes.map(n => `<li>${noteHtml(n)}</li>`).join('')}</ul>
      </section>` : ''}
      ${sourceHtml(recipe)}
    </article>`;
  bindFavBtn('#pizza-fav', recipe.path, paintPizzaFav);

  const form = $('#topping-settings');
  const { diameter, count } = form.elements;

  const drawIngredients = () => {
    const d = diameter.valueAsNumber;
    const c = count.valueAsNumber;
    setPizzaPrefs(d, c);
    const factor = ((d / baseDiam) ** 2) * c;
    const sizeText = `${d}″ (${fmtNum(d * 2.54)} cm)`;
    $('#topping-size-value').value = sizeText;
    diameter.setAttribute('aria-valuetext', `${d} inches, ${fmtNum(d * 2.54)} centimeters`);
    $('#topping-count-value').value = String(c);
    $('#topping-scale-note').textContent = `${c} × ${d}″ ${c === 1 ? 'pizza' : 'pizzas'}`;
    $('#pizza-dough-btn').textContent = `${t('open_dough')} (${d}″ × ${c}) ›`;

    $('#topping-groups').innerHTML = recipe.groups.map((g, gi) => `
      ${g.title ? `<h4 class="ghead">${esc(g.title)}</h4>` : ''}
      ${g.items.map((it, ii) => {
        const ck = `i${gi}-${ii}`;
        const amt = amount(it, factor);
        const tail = it.unit === 'to taste' ? ' <span class="muted">to taste</span>' : '';
        return `<label class="check ${checked.has(ck) ? 'done' : ''}">
          <input type="checkbox" data-k="${ck}" ${checked.has(ck) ? 'checked' : ''}>
          <span>${amt ? `<span class="amt">${esc(amt)}</span> ` : ''}${esc(it.name)}${tail}</span>
        </label>`;
      }).join('')}
    `).join('');
  };

  form.oninput = drawIngredients;
  app.onclick = e => {
    const timer = e.target.closest('.tbtn');
    if (timer) {
      e.preventDefault();
      Timers.fromButton(timer);
    }
  };
  app.onchange = e => {
    const cb = e.target.closest('input[type="checkbox"][data-k]');
    if (!cb) return;
    if (cb.checked) checked.add(cb.dataset.k);
    else checked.delete(cb.dataset.k);
    cb.closest('.check').classList.toggle('done', cb.checked);
    saveChecks();
  };

  drawIngredients();
}

function renderPizzaDough(recipe) {
  const items = recipe.groups.flatMap(group => group.items);
  const flour = items.find(item => /\bflour\b/i.test(item.name));
  const water = items.find(item => /^water\b/i.test(item.name));
  if (!flour || !water || items.some(item => item.unit !== 'g' || !(item.quantity > 0))) {
    throw new Error('The pizza dough note needs flour, water, and ingredient weights in grams.');
  }
  const ingredients = items.map(item => {
    const percent = Math.round(1000 * item.quantity / flour.quantity) / 10;
    if (item === flour) return { ...item, percent, role: 'flour', note: '12–14% protein' };
    if (item === water) return { ...item, percent, role: 'water', note: 'Cold, under 60°F (16°C)' };
    return { ...item, percent, role: /\byeast\b/i.test(item.name) ? 'yeast' : '', note: '' };
  });
  const prefs = getPizzaPrefs(Math.min(10, Math.max(1, recipe.servings)));
  setBar(recipe.title, true);
  Timers.setContext(true, recipe.title);
  app.innerHTML = `
    <article class="pizza-dough">
      <header class="pizza-title">
        <div class="pizza-title-top">
          <a href="#/pizza">‹ Pizza</a>
          <button type="button" class="fav-btn" id="recipe-fav"></button>
        </div>
        <h2>${esc(recipe.title)}</h2>
        <p id="dough-ferment"></p>
      </header>
      <div class="pizza-layout">
        <form class="card pizza-settings" id="dough-settings" aria-labelledby="dough-settings-title">
          <h3 id="dough-settings-title">Your pizza settings</h3>
          <div class="pizza-slider">
            <label for="dough-size">Pizza size</label><output id="dough-size-value" for="dough-size"></output>
            <input id="dough-size" name="diameter" type="range" min="10" max="20" value="${prefs.diameter}">
            <div class="pizza-scale" aria-hidden="true"><span>10″</span><span>15″</span><span>20″</span></div>
          </div>
          <div class="pizza-slider">
            <label for="dough-count">Number of pizzas</label><output id="dough-count-value" for="dough-count"></output>
            <input id="dough-count" name="count" type="range" min="1" max="10" value="${prefs.count}">
            <div class="pizza-scale" aria-hidden="true"><span>1</span><span>5</span><span>10</span></div>
          </div>
          <fieldset class="pizza-thickness">
            <legend>${t('thickness')}</legend>
            <div>${Object.keys(PIZZA_CRUSTS).map(crust => `<label><input type="radio" name="crust" value="${crust}" ${crust === 'Regular' ? 'checked' : ''}><span>${crust}</span></label>`).join('')}</div>
          </fieldset>
          <label class="pizza-gluten"><span>${t('gluten_free')}<small>Gluten-free flour + adjusted hydration</small></span><input type="checkbox" name="glutenFree" role="switch"></label>
        </form>
        <section class="card pizza-ingredients" aria-labelledby="dough-ingredients-title">
          <h3 id="dough-ingredients-title">Dough formula</h3>
          <dl class="pizza-metrics" id="dough-metrics" aria-live="polite" aria-atomic="true"></dl>
          <table class="pizza-table">
            <thead><tr><th scope="col">Ingredient</th><th scope="col">Amount</th><th scope="col">Baker’s %</th></tr></thead>
            <tbody id="dough-ingredients"></tbody>
          </table>
          <p class="muted small pizza-percentage">Every baker’s percentage is relative to the flour weight.</p>
        </section>
      </div>
      <section class="card pizza-method" aria-labelledby="dough-method-title">
        <h3 id="dough-method-title">Method</h3>
        <ol id="dough-method"></ol>
        <p id="dough-bake"></p>
        <p class="muted small" id="dough-gf-guide" hidden>Hydration varies by blend. The 93% setting follows <a href="https://shop.kingarthurbaking.com/items/gluten-free-pizza-flour">King Arthur’s guidance for its gluten-free pizza flour</a>.</p>
      </section>
      ${sourceHtml(recipe)}
    </article>`;
  bindFavBtn('#recipe-fav', recipe.path);

  const form = $('#dough-settings');
  const { diameter, count, crust, glutenFree } = form.elements;
  const update = () => {
    const gf = glutenFree.checked;
    setPizzaPrefs(diameter.valueAsNumber, count.valueAsNumber);
    const { ball, rows } = pizzaFormula(ingredients, diameter.valueAsNumber, count.valueAsNumber, crust.value, gf);
    const flourRow = rows.find(row => row.role === 'flour');
    const waterRow = rows.find(row => row.role === 'water');
    const size = `${diameter.value}″ (${fmtNum(diameter.valueAsNumber * 2.54)} cm)`;
    $('#dough-size-value').value = size;
    diameter.setAttribute('aria-valuetext', `${diameter.value} inches, ${fmtNum(diameter.valueAsNumber * 2.54)} centimeters`);
    $('#dough-count-value').value = count.value;
    $('#dough-ferment').textContent = gf ? 'Follow the flour package for proofing' : 'Cold ferment 2–4 days';
    $('#dough-metrics').innerHTML = [
      ['Dough ball', ball, 'grams each'], ['Total flour', flourRow.grams, 'grams'],
      ['Total water', waterRow.grams, 'grams'], ['Hydration', waterRow.percent, 'percent'],
    ].map(([label, value, unit]) => `<div><dt>${label}</dt><dd><strong>${value}</strong><span>${unit}</span></dd></div>`).join('');
    $('#dough-ingredients').innerHTML = rows.map(({ name, note, grams, percent }) => `<tr>
      <th scope="row">${esc(name)}${note ? `<small>${note}</small>` : ''}</th><td>${grams} g</td><td>${percent}%</td></tr>`).join('');

    const steps = gf ? [
      'Use gluten-free pizza flour intended for yeasted dough. Mix the ingredients and follow the flour package for proofing.',
      `Divide the dough into ${count.value} equal ${count.value === '1' ? 'portion' : 'portions'}. Shape each to ${size} on a surface dusted with gluten-free flour or in an oiled pan, as directed on the package.`,
      'Top and bake according to the flour package, until the crust is set and browned.',
    ] : recipe.steps;
    $('#dough-method').innerHTML = steps.map((step, i) => `<li>${stepHtml(step, `${recipe.title} · Step ${i + 1}`)}</li>`).join('');
    const bake = $('#dough-bake');
    bake.hidden = gf;
    bake.innerHTML = gf ? '' : stepHtml(`Stretch to ${size} and add toppings. ${PIZZA_CRUSTS[crust.value].bake}`, `${recipe.title} · Baking`);
    $('#dough-gf-guide').hidden = !gf;
  };
  form.oninput = update;
  $('.pizza-method').onclick = e => {
    const timer = e.target.closest('.tbtn');
    if (timer) Timers.fromButton(timer);
  };
  update();
}

/* ---------------------------------------------------------------- bread formulas */

function isSourdoughRecipe(recipe) {
  return /^Bread\/Sourdough\//i.test(recipe.path) || recipe.tags.some(tag => tag.toLowerCase() === 'sourdough');
}

function breadIngredient(item) {
  const name = item.name.split('(')[0];
  const water = /^(?:(?:warm|cold|hot|lukewarm|boiling|cool|filtered|ice)\s+)?water\b/i.test(name);
  const flour = /\b(flour|semolina)\b/i.test(name);
  const preferment = name.match(/\b(starter|levain|leaven|old dough|biga|poolish)\b/i)?.[0].toLowerCase();
  const grams = item.unit === 'g' || (water && item.unit === 'ml') ? item.quantity : null;
  return { ...item, water, flour, preferment, grams };
}

function starterComposition(grams, hydration) {
  const flour = grams / (1 + hydration / 100);
  return { flour, water: grams - flour };
}

function breadRecipeFormulaHtml(recipe, factor) {
  const { mix_groups: mixGroups, levain_group: levainGroup, levain_allocation: allocation, starter_hydration: starterHydration } = recipe.bread;
  const mix = recipe.groups.filter(group => mixGroups.includes(group.title)).flatMap(group => group.items.map(breadIngredient));
  const buildGroup = recipe.groups.find(group => group.title === levainGroup);
  const build = (buildGroup?.items ?? allocation?.ingredients ?? []).map(breadIngredient);
  const sum = (items, role) => items.filter(item => item[role]).reduce((total, item) => total + (item.grams ?? 0), 0);
  const weight = grams => `${fmtNum(grams * factor)} g`;
  const percentage = (grams, flour) => `${fmtNum(100 * grams / flour)}%`;
  const mixFlour = sum(mix, 'flour');
  const mixWater = sum(mix, 'water');
  const canMeasureFlour = mixFlour > 0 && !mix.some(item => item.flour && item.grams == null);
  const measuredBuild = build.length > 0 && build.every(item => item.grams != null);
  const buildWeight = build.reduce((total, item) => total + (item.grams ?? 0), 0);
  const buildFlour = sum(build, 'flour');
  const seedWeight = sum(build, 'preferment');
  const table = (items, flour, label) => `<table class="bread-table" aria-label="${label}">
    <thead><tr><th scope="col">Ingredient</th><th scope="col">Amount</th><th scope="col">Baker’s %</th></tr></thead>
    <tbody>${items.map(item => `<tr><th scope="row">${esc(item.name)}</th>
      <td>${item.grams != null ? weight(item.grams) : esc(amount(item, factor) || '—')}</td>
      <td>${flour > 0 && item.grams != null ? percentage(item.grams, flour) : '—'}</td></tr>`).join('')}</tbody></table>`;

  const preferments = mix.filter(item => item.preferment);
  const hasBuild = build.length > 0;
  const used = preferments.find(item => item.preferment === 'levain' || item.preferment === 'leaven');
  const buildLabel = measuredBuild ? `Build ${weight(buildWeight)}.` : '';
  const usedWeight = used?.grams ?? allocation?.used_g;
  const usedLabel = usedWeight != null ? ` Add ${weight(usedWeight)} to the dough.` : '';
  const levainHtml = hasBuild ? `<section class="note-bread-levain" aria-label="Levain build"><h3>Levain build</h3>
    ${buildLabel || usedLabel ? `<p>${buildLabel}${usedLabel}</p>` : ''}
    ${table(build, buildFlour, 'Levain build ingredients')}
    <p class="muted small">${allocation ? 'The levain uses flour, water, and starter from the total recipe amounts. ' : ''}Levain percentages are relative to the flour added during the build.</p></section>` : '';

  let totalFlour = mixFlour;
  let totalWater = mixWater;
  let knownComposition = !allocation && canMeasureFlour && !mix.some(item => item.water && item.grams == null);
  for (const item of preferments) {
    if (item.grams == null) { knownComposition = false; break; }
    if (hasBuild && item === used) {
      if (!measuredBuild || item.grams > buildWeight || buildWeight <= 0 || (seedWeight > 0 && starterHydration == null)
          || build.some(part => !part.flour && !part.water && !part.preferment)) {
        knownComposition = false;
        break;
      }
      const seed = starterComposition(seedWeight, starterHydration ?? 0);
      const fraction = item.grams / buildWeight;
      totalFlour += (buildFlour + seed.flour) * fraction;
      totalWater += (sum(build, 'water') + seed.water) * fraction;
    } else if (starterHydration != null && ['starter', 'levain', 'leaven'].includes(item.preferment)) {
      const ripe = starterComposition(item.grams, starterHydration);
      totalFlour += ripe.flour;
      totalWater += ripe.water;
    } else {
      knownComposition = false;
      break;
    }
  }
  const overall = knownComposition && totalWater > 0 ? `<p class="note-bread-totals"><strong>${percentage(totalWater, totalFlour)} plain-water hydration</strong> · ${weight(totalFlour)} flour · ${weight(totalWater)} water</p>`
    : preferments.length ? '<p class="muted small">Overall hydration requires measured flour and water and the composition of the starter or preferment.</p>' : '';
  const mixLabel = recipe.bread.kind === 'preferment' ? 'Preferment mix' : allocation ? 'Total formula' : 'Dough mix';
  return `${levainHtml}<h3>${mixLabel}</h3>
    ${table(mix, canMeasureFlour ? mixFlour : 0, 'Dough mix ingredients')}
    <p class="muted small">${allocation ? 'Total formula percentages use the listed flour as 100%.' : 'Mix percentages use the flour added to the mix as 100%.'} Ingredients measured by count or volume have no percentage, except plain water.</p>${overall}`;
}

function breadField(name, label, { min = 0, step = 'any', value = '', required = true } = {}) {
  return `<label class="field"><span>${label}</span><input name="${name}" type="number" min="${min}" step="${step}" value="${value}" ${required ? 'required' : ''}></label>`;
}

function breadSectionHtml(sourdough) {
  return `
    <h2 class="rtitle">${sourdough ? 'Sourdough' : 'Bread'}</h2>
    <nav class="bread-nav" aria-label="Bread sections">
      <a class="chip sm" href="#/bread" ${sourdough ? '' : 'aria-current="page"'}>Bread</a>
      <a class="chip sm" href="#/bread/sourdough" ${sourdough ? 'aria-current="page"' : ''}>Sourdough</a>
    </nav>
    <details class="card bread-formula" open>
      <summary>Baker’s percentage worksheet</summary>
      <form id="bread-form">
        <div class="bread-workspace">
          ${sourdough ? `<fieldset class="bread-levain">
            <legend>Levain build</legend>
            <div class="bread-fields">
              ${breadField('starter', 'Ripe starter (g)', { min: 0.01 })}
              ${breadField('starterHydration', 'Starter hydration (%)')}
              ${breadField('levainFlour', 'Flour to feed (g)', { min: 0.01 })}
              ${breadField('levainWater', 'Water to feed (g)')}
            </div>
            <p class="muted small" id="bread-levain-result" aria-live="polite">Enter the starter, flour, and water for the levain.</p>
          </fieldset>` : ''}
          <fieldset>
            <legend>Loaf formula</legend>
            <div class="bread-fields">
              ${breadField('loaves', 'Number of loaves', { min: 1, step: 1, value: 1 })}
              ${breadField('flour', 'Total batch flour (g)', { min: 0.01 })}
              ${breadField('hydration', 'Overall hydration (%)')}
              ${breadField('salt', 'Salt (%)')}
              ${sourdough ? '' : breadField('yeast', 'Yeast (%)', { required: false })}
            </div>
            <p class="muted small">${sourdough ? 'Total flour and hydration include the flour and water in the levain and its starter. This worksheet uses the full levain build.' : 'Enter percentages relative to total flour weight. Enter the flour for the whole batch to calculate the dough weight per loaf.'} <a href="https://www.kingarthurbaking.com/pro/reference/bakers-percentage">Baker’s percentage reference</a></p>
          </fieldset>
        </div>
        <div class="bread-results" id="bread-results" aria-live="polite"></div>
      </form>
    </details>
    <h3 class="bread-recipes-title">${sourdough ? 'Sourdough recipes' : 'Bread recipes'}</h3>`;
}

function bindBreadFormula(sourdough) {
  const form = $('#bread-form');
  const fields = form.elements;
  const ready = (...names) => names.every(name => fields[name].value !== '' && fields[name].validity.valid);
  const number = name => fields[name].valueAsNumber;
  const result = $('#bread-results');
  const weight = grams => `${fmtNum(grams)} g`;

  const update = () => {
    let levain = null;
    if (sourdough) {
      const readout = $('#bread-levain-result');
      if (ready('starter', 'starterHydration', 'levainFlour', 'levainWater')) {
        const starter = starterComposition(number('starter'), number('starterHydration'));
        const flour = starter.flour + number('levainFlour');
        const water = starter.water + number('levainWater');
        levain = { flour, water, total: flour + water };
        readout.textContent = `${weight(levain.total)} levain · ${fmtNum(100 * water / flour)}% hydration · ${weight(flour)} flour and ${weight(water)} water`;
      } else {
        readout.textContent = 'Enter valid weights and starter hydration to calculate the levain.';
      }
    }
    if (!ready('loaves', 'flour', 'hydration', 'salt') || (sourdough ? !levain : !fields.yeast.validity.valid)) {
      result.textContent = 'Enter the formula amounts to see the dough yield and ingredient weights.';
      return;
    }

    const flour = number('flour');
    const hydration = number('hydration');
    const salt = number('salt');
    const water = flour * (hydration / 100);
    const saltWeight = flour * (salt / 100);
    const yeast = sourdough || fields.yeast.value === '' ? 0 : number('yeast');
    const yeastWeight = flour * (yeast / 100);
    const flourToAdd = flour - (levain?.flour ?? 0);
    const waterToAdd = water - (levain?.water ?? 0);
    if (flourToAdd < -1e-8 || waterToAdd < -1e-8) {
      result.textContent = 'The levain exceeds the formula’s total flour or water. Adjust the levain or loaf formula.';
      return;
    }
    const batch = flour + water + saltWeight + yeastWeight;
    const rows = [
      ['Flour', flour, 100, Math.max(0, flourToAdd)],
      ['Water', water, hydration, Math.max(0, waterToAdd)],
      ['Salt', saltWeight, salt, saltWeight],
    ];
    if (yeast) rows.push(['Yeast', yeastWeight, yeast, yeastWeight]);
    result.innerHTML = `
      <p class="bread-yield"><strong>${weight(batch / number('loaves'))} per loaf</strong> · ${weight(batch)} total unbaked dough${levain ? ` · ${fmtNum(100 * levain.flour / flour)}% prefermented flour` : ''}</p>
      <table class="bread-table">
        <thead><tr><th scope="col">Ingredient</th><th scope="col">Total</th><th scope="col">Baker’s %</th>${levain ? '<th scope="col">Final mix</th>' : ''}</tr></thead>
        <tbody>${rows.map(([name, total, percent, add]) => `<tr><th scope="row">${name}</th><td>${weight(total)}</td><td>${fmtNum(percent)}%</td>${levain ? `<td>${weight(add)}</td>` : ''}</tr>`).join('')}
          ${levain ? `<tr><th scope="row">Levain</th><td colspan="2">Included above</td><td>${weight(levain.total)}</td></tr>` : ''}</tbody>
      </table>`;
  };
  form.onsubmit = e => e.preventDefault();
  form.oninput = update;
  update();
}

/* ---------------------------------------------------------------- list */

async function showList(section = '') {
  const hash = location.hash;
  const pizzaSection = section === 'Pizza';
  const sourdough = section === 'Sourdough';
  const breadSection = section === 'Bread' || sourdough;
  setBar(section || 'Recipes', !!section);
  Wake.off();
  app.onclick = app.onchange = null;
  app.innerHTML = '<p class="muted"><span class="spin"></span> Loading…</p>';
  const loadRecipes = () => api('/api/recipes?lang=' + encodeURIComponent(getLang()));
  let data;
  try { data = await loadRecipes(); } catch (e) {
    if (location.hash === hash) app.innerHTML = `<p class="err">${esc(e.message)}</p>`;
    return;
  }
  if (location.hash !== hash) return;

  let activeGroup = section || sessionStorage.getItem('rh:group') || '';
  if (!section && activeGroup === 'Bread') activeGroup = '';
  let activeTag = section ? '' : sessionStorage.getItem('rh:tag') || '';
  let quickOnly = !section && sessionStorage.getItem('rh:quick') === '1';
  let favOnly = !section && sessionStorage.getItem('rh:favOnly') === '1';
  let sortBy = store.get('rh:sort', 'alpha');
  knownGroups = [...new Set(data.recipes.map(r => r.group).filter(Boolean))].sort((a, b) => a.localeCompare(b));

  const sectionHeader = pizzaSection ? `<h2 class="rtitle">${groupLabel('Pizza')}</h2><ul class="list pizza-pinned" id="pizza-pinned"></ul>` : breadSection ? breadSectionHtml(sourdough) : '';
  const searchLabel = section ? `${t('search_ph')}` : t('search_ph');
  app.innerHTML = `
    ${sectionHeader}
    <div class="list-controls">
      <input class="search" id="q" type="search" placeholder="${esc(t('search_ph'))}" autocomplete="off" aria-label="${esc(searchLabel)}">
      <select class="sort-sel" id="sort" aria-label="Sort recipes">
        <option value="alpha">${t('sort_az')}</option>
        <option value="quick">${t('sort_quickest')}</option>
        <option value="recent">${t('sort_recent')}</option>
        <option value="fav">${t('sort_fav')}</option>
      </select>
      ${section ? '' : `<details class="menu" id="home-menu">
        <summary class="menu-btn" aria-label="${esc(t('menu'))}" title="${esc(t('menu'))}">☰</summary>
        <div class="menu-pop" role="menu">
          <a role="menuitem" href="#/add">＋ ${t('add_recipe')}</a>
          <a role="menuitem" href="#/ask">${t('ask_recipe')}</a>
          <a role="menuitem" href="#/new">＋ ${t('cook_from_list')}</a>
          <a role="menuitem" href="#/drafts">${t('drafts')} (${data.draft_count})</a>
          <a role="menuitem" href="#/settings">${t('settings')}</a>
          <button type="button" role="menuitem" id="scan">${t('convert_notes')}</button>
          <button type="button" role="menuitem" id="logout">${esc(t('logout', session.user))}</button>
        </div>
      </details>`}
    </div>
    <div class="chips-bar" id="chips"></div>
    <div id="recent-wrap"></div>
    <div id="group-bar-wrap"></div>
    <div id="groups-wrap"></div>
    <div class="list-info" id="list-info" hidden></div>
    <ul class="list" id="list"></ul>
    <div id="pending-wrap"></div>
    ${section ? '' : `<details style="margin-top:18px"><summary class="muted small">${t('background_job')}</summary><ul class="status" id="log"></ul></details>`}`;

  const q = $('#q');
  const sortSel = $('#sort');
  q.value = section ? '' : sessionStorage.getItem('rh:q') || '';
  sortSel.value = sortBy;
  if (breadSection) bindBreadFormula(sourdough);
  const pinnedDough = data.recipes.find(r => r.path === PIZZA_DOUGH_PATH);
  const sectionRecipes = section ? data.recipes.filter(r => pizzaSection
    ? r !== pinnedDough && isPizzaRecipe(r)
    : r.group.toLowerCase() === 'bread' && isSourdoughRecipe(r) === sourdough) : null;

  const drawChips = () => {
    const favs = getFavs();
    const candidates = sectionRecipes ?? data.recipes;
    const favCount = section ? candidates.filter(r => favs.has(r.path)).length : favs.size;
    if (favOnly && favCount === 0) favOnly = false;
    const counts = new Map();
    for (const r of candidates) {
      for (const t of r.tags) {
        if (t === 'recipe') continue;
        counts.set(t, (counts.get(t) || 0) + 1);
      }
    }
    const topTags = [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, 14).map(([t]) => t);
    if (activeTag && !counts.has(activeTag)) activeTag = '';

    const parts = [];
    if (favCount > 0) parts.push(`<button type="button" class="chip sm ${favOnly ? 'active' : ''}" data-flt="fav">${t('favorites')} (${favCount})</button>`);
    parts.push(`<button type="button" class="chip sm ${quickOnly ? 'active' : ''}" data-flt="quick">${t('under_30')}</button>`);
    for (const t of topTags) {
      parts.push(`<button type="button" class="chip sm ${activeTag === t ? 'active' : ''}" data-tag="${esc(t)}">#${esc(t)}</button>`);
    }
    $('#chips').innerHTML = parts.join('');
  };

  const drawPending = () => {
    const pw = $('#pending-wrap');
    if (!pw) return;
    pw.innerHTML = data.pending.length
      ? `<p class="muted small">${data.pending.length} note(s) not converted yet: ${esc(data.pending.slice(0, 6).join(', '))}${data.pending.length > 6 ? '…' : ''}</p>`
      : '';
  };

  const metaLine = r => {
    if (r.path === PIZZA_DOUGH_PATH) return 'Cold ferment 2–4 days';
    const bits = [`${r.servings} servings`];
    if (r.total_min) bits.push(`${r.total_min} min`);
    if (r.kcal != null) bits.push(`${r.kcal} kcal`);
    return bits.join(' · ');
  };

  const draw = () => {
    if (!section) {
      sessionStorage.setItem('rh:q', q.value);
      sessionStorage.setItem('rh:group', activeGroup);
      sessionStorage.setItem('rh:tag', activeTag);
      sessionStorage.setItem('rh:quick', quickOnly ? '1' : '0');
      sessionStorage.setItem('rh:favOnly', favOnly ? '1' : '0');
    }
    store.set('rh:sort', sortBy);

    const favs = getFavs();
    const recent = getRecent();
    const recentIdx = new Map(recent.map((p, i) => [p, i]));
    const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    const filtered = !!(words.length || activeTag || quickOnly || favOnly);

    const rw = $('#recent-wrap');
    if (!filtered && !activeGroup && recent.length) {
      const byPath = new Map(data.recipes.map(r => [r.path, r]));
      const recItems = recent.map(p => byPath.get(p)).filter(Boolean).slice(0, 4);
      rw.innerHTML = recItems.length ? `<section class="recent-sec"><h4>Recently cooked</h4><div class="recent-strip">${
        recItems.map(r => `<a class="recent-card" href="${recipeHref(r)}">
          <h3>${esc(r.title)}</h3><div class="muted small">${esc(metaLine(r))}</div></a>`).join('')
      }</div></section>` : '';
    } else {
      rw.innerHTML = '';
    }

    const gbw = $('#group-bar-wrap');
    const gw = $('#groups-wrap');
    const listEl = $('#list');
    const info = $('#list-info');

    // Group overview mode: no active search/filter and no group opened yet
    if (!filtered && !activeGroup) {
      gbw.innerHTML = '';
      info.hidden = true;
      info.innerHTML = '';
      listEl.innerHTML = '';

      const byGroup = new Map();
      for (const r of data.recipes) {
        const key = r.group || '__none__';
        if (r.path === PIZZA_DOUGH_PATH || key.toLowerCase() === 'pizza') continue;
        if (!byGroup.has(key)) byGroup.set(key, []);
        byGroup.get(key).push(r);
      }
      const dough = data.recipes.find(r => r.path === PIZZA_DOUGH_PATH);
      const pizza = data.recipes.filter(r => r !== dough && isPizzaRecipe(r));
      if (dough) pizza.unshift(dough);
      byGroup.set('Pizza', pizza);
      if (!byGroup.has('Bread')) byGroup.set('Bread', []);
      const keys = [...byGroup.keys()].sort((a, b) => {
        if (a === '__none__') return 1;
        if (b === '__none__') return -1;
        return a.localeCompare(b);
      });
      gw.innerHTML = `<div class="group-grid">${keys.map(k => {
        const items = byGroup.get(k);
        const label = k === '__none__' ? 'Ungrouped' : k;
        const preview = items.slice(0, 3).map(r => r.title).join(' · ');
        if (k === 'Pizza' || k === 'Bread') return `<a class="group-card" href="${SECTION_ROUTES[k]}"><h3>${k}</h3>
          <div class="gcount">${items.length} recipe${items.length === 1 ? '' : 's'}</div>
          <div class="gprev">${k === 'Bread' ? 'Bread formulas and sourdough' : esc(preview)}</div></a>`;
        return `<button type="button" class="group-card" data-open-group="${esc(k)}">
          <h3>${esc(label)}</h3>
          <div class="gcount">${items.length} recipe${items.length === 1 ? '' : 's'}</div>
          <div class="gprev">${esc(preview)}</div>
        </button>`;
      }).join('')}<button type="button" class="group-card all-card" data-open-group="__all__">
        <h3>All recipes</h3>
        <div class="gcount">${data.recipes.length} total</div>
        <div class="gprev">Browse every recipe in one list</div>
      </button></div>`;
      return;
    }

    gw.innerHTML = '';
    if (!section && !filtered && activeGroup) {
      const label = activeGroup === '__all__' ? 'All recipes' : (activeGroup === '__none__' ? 'Ungrouped' : activeGroup);
      gbw.innerHTML = `<div class="group-bar"><button type="button" class="chip sm" id="back-groups">‹ All groups</button><h2>${esc(label)}</h2></div>`;
    } else {
      gbw.innerHTML = '';
    }

    const candidates = sectionRecipes ?? data.recipes;
    let hits = candidates.filter(r => {
      if (filtered) {
        if (words.length && !words.every(w => r.search.includes(w))) return false;
        if (activeTag && !r.tags.includes(activeTag)) return false;
        if (quickOnly && (!r.total_min || r.total_min > 30)) return false;
        if (favOnly && !favs.has(r.path)) return false;
        return true;
      }
      if (section || activeGroup === '__all__') return true;
      if (activeGroup === '__none__') return !r.group;
      return r.group === activeGroup;
    });

    if (sortBy === 'quick') {
      hits = [...hits].sort((a, b) => (a.total_min ?? 9999) - (b.total_min ?? 9999) || a.title.localeCompare(b.title));
    } else if (sortBy === 'recent') {
      hits = [...hits].sort((a, b) => (recentIdx.get(a.path) ?? 9999) - (recentIdx.get(b.path) ?? 9999) || a.title.localeCompare(b.title));
    } else if (sortBy === 'fav') {
      hits = [...hits].sort((a, b) => (favs.has(b.path) - favs.has(a.path)) || a.title.localeCompare(b.title));
    }

    if (filtered) {
      info.hidden = false;
      info.innerHTML = `<span class="muted small">Showing ${hits.length} of ${candidates.length}</span><button type="button" class="chip sm" id="clear-flt">Clear filters</button>`;
    } else {
      info.hidden = true;
      info.innerHTML = '';
    }

    const card = r => {
      const isFav = favs.has(r.path);
      return `<li>
        <button type="button" class="fav-btn ${isFav ? 'on' : ''}" data-fav="${esc(r.path)}" aria-label="${isFav ? t('fav_remove') : t('fav_add')}">${isFav ? '★' : '☆'}</button>
        <a href="${recipeHref(r, section)}"><div class="card">
          <h3>${esc(r.title)}</h3>
          ${r.description ? `<p class="rcard-desc">${esc(r.description)}</p>` : ''}
          <div class="muted small">${esc(metaLine(r))}</div>
          <div>${r.group && (filtered || activeGroup === '__all__') ? `<span class="tag">${esc(r.group)}</span>` : ''}${r.tags.filter(t => t !== 'recipe').map(t => `<span class="tag">#${esc(t)}</span>`).join('')}</div>
        </div></a></li>`;
    };
    if (pizzaSection && pinnedDough) $('#pizza-pinned').innerHTML = card(pinnedDough);
    listEl.innerHTML = hits.map(card).join('') || (filtered ? '<li class="muted">No matches.</li>' : breadSection ? '<li class="muted">No recipes yet.</li>' : '');
  };

  drawChips();
  if (!section) drawPending();
  draw();
  favs.redraw = () => { drawChips(); draw(); };

  q.oninput = draw;
  sortSel.onchange = () => { sortBy = sortSel.value; draw(); };

  app.onclick = e => {
    const og = e.target.closest('[data-open-group]');
    if (og) {
      activeGroup = og.dataset.openGroup;
      draw();
      return;
    }
    if (e.target.id === 'back-groups') {
      activeGroup = '';
      draw();
      return;
    }
    const fb = e.target.closest('[data-fav]');
    if (fb) {
      e.preventDefault();
      e.stopPropagation();
      toggleFav(fb.dataset.fav);
      return;
    }
    const flt = e.target.closest('[data-flt]');
    if (flt) {
      if (flt.dataset.flt === 'quick') quickOnly = !quickOnly;
      else if (flt.dataset.flt === 'fav') favOnly = !favOnly;
      drawChips();
      draw();
      return;
    }
    const tg = e.target.closest('[data-tag]');
    if (tg) {
      activeTag = activeTag === tg.dataset.tag ? '' : tg.dataset.tag;
      drawChips();
      draw();
      return;
    }
    if (e.target.id === 'clear-flt') {
      q.value = '';
      activeTag = '';
      quickOnly = false;
      favOnly = false;
      drawChips();
      draw();
    }
  };

  if (section) {
    window.scrollTo(0, 0);
    return;
  }

  async function loadLog() {
    try {
      const s = await api('/api/status');
      const log = $('#log');
      if (log) log.innerHTML = `<li>Model: ${esc(s.model)}</li>` + s.events.map(e => `<li>${esc(e.time)} — ${esc(e.msg)}</li>`).join('');
    } catch { /* ignore */ }
  }
  loadLog();

  const menu = $('#home-menu');
  if (menu) {
    const closeMenu = e => {
      if (!menu.isConnected) return document.removeEventListener('click', closeMenu);
      if (menu.open && !menu.contains(e.target)) menu.open = false;
    };
    document.addEventListener('click', closeMenu);
  }
  const logoutBtn = $('#logout');
  if (logoutBtn) logoutBtn.onclick = () => doLogout();
  const scanBtn = $('#scan');
  scanBtn.onclick = async () => {
    scanBtn.disabled = true;
    scanBtn.innerHTML = '<span class="spin" aria-hidden="true"></span> Checking…';
    try {
      await api('/api/scan', {});
      let prevCount = data.recipes.length;
      let prevPending = data.pending.length;
      let idle = 0;
      for (let step = 0; step < 12; step++) {
        await new Promise(res => setTimeout(res, 2500));
        if (!scanBtn.isConnected) return;
        const fresh = await loadRecipes();
        await loadLog();
        if (!scanBtn.isConnected) return;
        const changed = fresh.recipes.length !== prevCount || fresh.pending.length !== prevPending;
        if (changed) {
          data = fresh;
          prevCount = data.recipes.length;
          prevPending = data.pending.length;
          q.placeholder = `Search ${data.recipes.length} recipes, tags, ingredients…`;
          drawChips();
          drawPending();
          draw();
          idle = 0;
        } else {
          idle++;
        }
        if (data.pending.length === 0 || idle >= 2) break;
      }
    } catch { /* ignore */ }
    if (scanBtn.isConnected) {
      scanBtn.disabled = false;
      scanBtn.textContent = 'Convert new notes now';
    }
  };
}

/* ---------------------------------------------------------------- generator */

const gen = { ideas: null, form: null };
const WISH_PRESETS = ['Quick', 'One pan', 'Vegetarian', 'High protein', 'Spicy', 'Light', 'Comfort food'];

async function showGenerator() {
  setBar('Cook from my list', true);
  Wake.off();
  app.onclick = app.onchange = null;
  let f = gen.form || store.get('rh:gen', null);
  if (!f) {
    let items = '';
    try { items = (await api('/api/pantry')).items.join('\n'); } catch { /* no pantry note */ }
    f = { items, servings: 2, max: '', wishes: '' };
  }
  app.innerHTML = `
    <div class="card">
      <div class="field">
        <div class="field-head">
          <label for="items">What do you have? One item per line.</label>
          <div class="ing-actions">
            <button type="button" class="chip sm" id="load-pantry">Load Pantry.md</button>
            <button type="button" class="chip sm" id="clear-items">Clear</button>
          </div>
        </div>
        <textarea id="items" placeholder="chickpeas&#10;spinach&#10;coconut milk&#10;rice">${esc(f.items)}</textarea>
        <span class="muted small">Salt, pepper, oil and water are assumed.</span>
      </div>
      <div class="row">
        <label class="field" style="flex:1"><span>Servings</span><input id="gsv" type="number" inputmode="numeric" min="1" max="20" value="${esc(f.servings)}"></label>
        <label class="field" style="flex:1"><span>Max time, min</span><input id="gmt" type="number" inputmode="numeric" min="5" placeholder="any" value="${esc(f.max)}"></label>
      </div>
      <div class="field">
        <label for="gwi">Wishes (optional)</label>
        <input id="gwi" placeholder="vegetarian, spicy, one pan…" value="${esc(f.wishes)}">
        <div class="wish-chips" id="wchips">${WISH_PRESETS.map(w => `<button type="button" class="chip sm" data-wish="${esc(w)}">${esc(w)}</button>`).join('')}</div>
      </div>
      <button class="btn" id="go">Suggest dishes</button>
      <span class="muted small model-line" id="ideas-model" hidden></span>
      <p class="muted small" id="pantry-review" hidden></p>
    </div>
    <div id="out"></div>`;

  const itemsEl = $('#items');
  const wishEl = $('#gwi');
  const out = $('#out');
  const reviewNotice = $('#pantry-review');
  let ideasLabel = '';
  api('/api/ask').then(settings => {
    if (!reviewNotice.isConnected) return;
    ideasLabel = settings.ideas;
    const line = $('#ideas-model');
    line.textContent = t('model_runs', ideasLabel);
    line.hidden = false;
    if (gen.ideas) drawIdeas();
    const parts = [];
    if (!settings.ideas_local) parts.push(`${settings.ideas} writes the dish drafts in the cloud and receives your pantry and wishes.`);
    if (settings.cloud_review.length) parts.push(`Recipe review may send your request and draft to ${settings.cloud_review.join(', ')}.`);
    if (!parts.length) return;
    reviewNotice.textContent = parts.join(' ');
    reviewNotice.hidden = false;
  }).catch(() => { /* suggestion list is still available */ });

  const parseWishes = () => wishEl.value.split(',').map(s => s.trim()).filter(Boolean);
  const syncWishChips = () => {
    const active = new Set(parseWishes().map(s => s.toLowerCase()));
    app.querySelectorAll('[data-wish]').forEach(b => {
      b.classList.toggle('active', active.has(b.dataset.wish.toLowerCase()));
    });
  };
  syncWishChips();
  wishEl.oninput = syncWishChips;

  const read = () => {
    gen.form = { items: itemsEl.value, servings: parseInt($('#gsv').value, 10) || 2, max: $('#gmt').value, wishes: wishEl.value.trim() };
    store.set('rh:gen', gen.form);
    return {
      items: gen.form.items.split('\n').map(s => s.trim()).filter(Boolean),
      servings: gen.form.servings, max_minutes: parseInt(gen.form.max, 10) || null, wishes: gen.form.wishes,
    };
  };

  function startWait(msg) {
    const t0 = Date.now();
    out.innerHTML = `<p class="muted"><span class="spin"></span> ${msg}<span class="elapsed" id="g-elap">0:00</span></p>`;
    const iv = setInterval(() => {
      const el = $('#g-elap');
      if (!el) { clearInterval(iv); return; }
      const s = Math.floor((Date.now() - t0) / 1000);
      el.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
    }, 1000);
    return () => clearInterval(iv);
  }

  // Re-read the ideas route at submit; if it changed, refresh the labels and ask for another click.
  const ideasRouteChanged = async () => {
    try {
      const fresh = (await api('/api/ask')).ideas;
      if (!fresh || fresh === ideasLabel) return false;
      ideasLabel = fresh;
      const line = $('#ideas-model');
      if (line) { line.textContent = t('model_runs', fresh); line.hidden = false; }
      if (gen.ideas) drawIdeas();
      out.insertAdjacentHTML('afterbegin', `<p class="err">${esc(t('model_changed', fresh))}</p>`);
      return true;
    } catch { return false; }
  };
  const drawIdeas = () => {
    out.innerHTML = '<div class="ideas">' + gen.ideas.map((d, i) => `<button class="card idea" data-i="${i}">
      <div><h3>${esc(d.title)}</h3><div>${esc(d.summary)}</div>
      <p class="muted small">${d.minutes} min · uses ${esc(d.uses.join(', '))}${d.extra_needed.length ? `<br>also needs: ${esc(d.extra_needed.join(', '))}` : ''}</p></div>
      <span class="chip sm" style="align-self:flex-start">Write this recipe</span>${ideasLabel ? `<span class="muted small model-line">${esc(t('model_runs', ideasLabel))}</span>` : ''}</button>`).join('') + '</div>';
  };
  if (gen.ideas) drawIdeas();

  $('#load-pantry').onclick = async () => {
    const btn = $('#load-pantry');
    btn.disabled = true;
    btn.textContent = 'Loading…';
    try {
      const list = (await api('/api/pantry')).items;
      if (list.length) {
        itemsEl.value = list.join('\n');
        read();
        btn.textContent = `Loaded ${list.length} ✓`;
      } else {
        btn.textContent = 'Pantry.md empty';
      }
    } catch {
      btn.textContent = 'No Pantry.md';
    }
    setTimeout(() => { if (btn.isConnected) { btn.disabled = false; btn.textContent = 'Load Pantry.md'; } }, 1800);
  };

  $('#clear-items').onclick = () => { itemsEl.value = ''; read(); itemsEl.focus(); };

  $('#wchips').onclick = e => {
    const b = e.target.closest('[data-wish]');
    if (!b) return;
    const w = b.dataset.wish;
    const cur = parseWishes();
    const idx = cur.findIndex(x => x.toLowerCase() === w.toLowerCase());
    if (idx >= 0) cur.splice(idx, 1); else cur.push(w);
    wishEl.value = cur.join(', ');
    syncWishChips();
    read();
  };

  $('#go').onclick = async () => {
    const body = read();
    if (!body.items.length) { out.innerHTML = '<p class="err">Add a few ingredients first.</p>'; return; }
    $('#go').disabled = true;
    if (await ideasRouteChanged()) { $('#go').disabled = false; return; }
    const stopWait = startWait(ideasLabel ? esc(t('model_working', ideasLabel)) + ' (bigger models can take a minute)' : 'Thinking of dishes… (bigger models can take a minute)');
    try { gen.ideas = (await api('/api/ideas', { ...body, language: getLang() })).ideas; stopWait(); drawIdeas(); }
    catch (e) { stopWait(); out.innerHTML = `<p class="err">${esc(e.message)}</p>`; }
    if ($('#go')) $('#go').disabled = false;
  };
  out.onclick = async e => {
    const card = e.target.closest('.idea');
    if (!card) return;
    const idea = gen.ideas[+card.dataset.i];
    const body = { ...read(), idea };
    if (await ideasRouteChanged()) return;
    const stopWait = startWait(`Starting “${esc(idea.title)}”…${ideasLabel ? ' ' + esc(t('model_working', ideasLabel)) : ''}`);
    try {
      const { id } = await api('/api/drafts/from-idea', { ...body, language: getLang() });
      stopWait();
      if (out.isConnected) location.hash = '#/draft/' + encodeURIComponent(id);
    } catch (err) {
      stopWait();
      out.innerHTML = `<p class="err">${esc(err.message)}</p>`;
      setTimeout(() => { if (out.isConnected) drawIdeas(); }, 4000);
    }
  };
}

async function showAsk() {
  setBar('Ask for a recipe', true);
  Wake.off();
  app.onclick = app.onchange = null;
  app.innerHTML = `
    <form class="card" id="ask-form">
      <label class="field"><span>What would you like to cook?</span>
        <textarea id="ask-message" maxlength="4000" required placeholder="A dairy-free dinner for 4 with chickpeas and spinach, ready in 30 minutes"></textarea>
      </label>
      <p class="muted small" id="ask-review"></p>
      <button class="btn" type="submit" disabled>Generate recipe</button>
    </form>
    <p id="ask-status" role="status"></p>`;
  const form = $('#ask-form');
  const message = $('#ask-message');
  const button = $('button', form);
  const status = $('#ask-status');
  const review = $('#ask-review');
  const jobKey = 'rh:ask-job';
  message.value = sessionStorage.getItem('rh:ask-message') || '';
  message.oninput = () => sessionStorage.setItem('rh:ask-message', message.value);

  const fail = error => {
    status.className = 'err';
    status.textContent = error;
    message.disabled = button.disabled = false;
  };
  let lastProgress;
  const progress = text => {
    if (status.className === 'muted' && lastProgress === text) return;
    lastProgress = text;
    status.className = 'muted';
    status.innerHTML = '<span class="spin" aria-hidden="true"></span> ' + esc(text);
  };
  // Drafting text comes from the job (the backend it started with), not from the page-load settings.
  const draftingText = job => !job?.drafting
    ? 'Drafting. This can take a few minutes.'
    : job.drafting_local ? t('draft_local', job.drafting) : t('draft_cloud', job.drafting);
  async function poll(id) {
    const stages = {
      nutrition: 'Looking up ingredient nutrition…',
    };
    message.disabled = button.disabled = true;
    progress('Checking recipe progress…');
    while (form.isConnected) {
      let job;
      try {
        job = await api('/api/ask/' + encodeURIComponent(id));
      } catch (error) {
        if (!form.isConnected) return;
        if (error.status === 404) {
          sessionStorage.removeItem(jobKey);
          fail(error.message);
          return;
        }
        progress('Connection interrupted. Checking again…');
      }
      if (!form.isConnected) return;
      if (job?.stage === 'done') {
        sessionStorage.removeItem(jobKey);
        location.hash = '#/draft/' + encodeURIComponent(job.draft_id);
        return;
      }
      if (job?.stage === 'failed') {
        sessionStorage.removeItem(jobKey);
        fail(job.error);
        return;
      }
      if (job) progress(job.stage === 'reviewing' ? `Reviewing the draft with ${job.reviewer}…` : job.stage === 'drafting' ? draftingText(job) : stages[job.stage]);
      await new Promise(resolve => setTimeout(resolve, 2000));
    }
  }
  form.onsubmit = async event => {
    event.preventDefault();
    const request = message.value.trim();
    if (!request) { fail('Enter a recipe request first.'); return; }
    message.disabled = button.disabled = true;
    progress('Starting recipe generation…');
    try {
      const { id } = await api('/api/ask', { message: request, language: getLang() });
      sessionStorage.setItem(jobKey, id);
      if (form.isConnected) await poll(id);
    } catch (error) {
      if (form.isConnected) fail(error.message);
    }
  };
  const existing = sessionStorage.getItem(jobKey);
  try {
    const settings = await api('/api/ask');
    if (!form.isConnected) return;
    const where = settings.drafting_local
      ? `${settings.drafting} generates the recipe on this Mac.`
      : `${settings.drafting} generates the recipe in the cloud and receives your request.`;
    const order = settings.reviewers.length ? ` Reviewed by ${settings.reviewers.join(', ')}, in that order.` : '';
    const cloud = settings.cloud_review.length
      ? `${order} Review may send your request and draft to ${settings.cloud_review.join(', ')}.`
      : settings.review
        ? (settings.reviewers.length ? order : ' No reviewer is configured.')
        : ' Review is off.';
    review.textContent = where + cloud;
    if (existing) await poll(existing);
    else button.disabled = false;
  } catch (error) {
    if (form.isConnected) status.textContent = error.message;
  }
}

async function showAdd() {
  setBar(t('add_recipe'), true);
  Wake.off();
  app.onclick = app.onchange = null;
  app.innerHTML = `<p class="muted" role="status">${esc(t('add_loading'))}</p>`;
  let meta;
  try { meta = await api('/api/courses'); } catch (e) { app.innerHTML = `<p class="err">${esc(e.message)}</p>`; return; }
  if (location.hash !== '#/add') return;
  const key = 'rh:add-draft';
  const saved = JSON.parse(sessionStorage.getItem(key) || '{}');
  const state = { lines: saved.lines || [], parsed: [] };   // lines: canonical text of every ingredient
  const units = meta.units.map(u => `<option>${esc(u)}</option>`).join('');
  app.innerHTML = `
    <form class="card" id="add-form">
      <label class="field"><span>${t('add_title')}</span><input id="add-title" maxlength="120" required></label>
      <div class="add-row">
        <label class="field"><span>${t('add_course')}</span>
          <select id="add-course" class="sel"><option value="">${esc(t('add_none'))}</option>${meta.courses.map(c => { const [top, sub] = c.split('/'); return `<option value="${esc(c)}">${sub ? '\u00a0\u00a0\u00a0\u203a ' + esc(sub) : esc(top)}</option>`; }).join('')}</select></label>
        <label class="field"><span>${t('add_servings')}</span><input id="add-servings" type="number" min="1" max="100" inputmode="numeric"></label>
      </div>
      <h3>${t('add_ingredients')}</h3>
      <p class="muted small">${t('add_format')}</p>
      <label class="field"><span>${t('add_paste')}</span><textarea id="add-bulk" rows="5" placeholder="250 g flour&#10;2 pcs eggs&#10;300 ml milk"></textarea></label>
      <button class="btn ghost" type="button" id="add-bulk-go">${t('add_bulk_go')}</button>
      <div class="add-one">
        <input id="one-q" inputmode="decimal" placeholder="${esc(t('add_amount'))}" aria-label="${esc(t('add_amount'))}" autocomplete="off">
        <select id="one-u" class="sel" aria-label="${esc(t('add_unit'))}">${units}</select>
        <input id="one-n" class="wide" placeholder="${esc(t('add_name'))}" maxlength="80" aria-label="${esc(t('add_name'))}" autocomplete="off">
        <input id="one-note" class="wide" placeholder="${esc(t('add_note'))}" maxlength="120" aria-label="${esc(t('add_note'))}" autocomplete="off">
        <button class="btn wide" type="button" id="one-go">${t('add_one_go')}</button>
      </div>
      <p id="add-ing-err" class="err" role="alert"></p>
      <ul id="add-list" class="add-list"></ul>
      <label class="field"><span>${t('add_method')}</span><textarea id="add-method" rows="8" placeholder="Mix the flour and milk. Rest 10 minutes. Fry 2-3 min per side."></textarea></label>
      <label class="field"><span>${t('add_notes')}</span><textarea id="add-notes" rows="3"></textarea></label>
      <p class="muted small">${t('add_hint')}</p>
      <button class="btn" type="submit" id="add-go">${t('add_go')}</button>
      <span class="muted small model-line" id="add-model" hidden></span>
    </form>
    <p id="add-status" role="status"></p>`;
  const form = $('#add-form'), list = $('#add-list'), ingErr = $('#add-ing-err'), status = $('#add-status');
  const fields = ['add-title', 'add-course', 'add-servings', 'add-method', 'add-notes'];
  const persist = () => sessionStorage.setItem(key, JSON.stringify({
    lines: state.lines, ...Object.fromEntries(fields.map(f => [f, $('#' + f).value])) }));
  fields.forEach(f => { if (saved[f] != null) $('#' + f).value = saved[f]; $('#' + f).addEventListener('input', persist); });

  async function parse(lines) {
    return (await api('/api/ingredients/parse', { lines })).items;
  }
  async function draw() {
    state.parsed = state.lines.length ? await parse(state.lines) : [];
    list.innerHTML = state.parsed.map((p, i) => `
      <li class="${p.ok ? '' : 'bad'}"><span>${esc(p.ok ? p.display : p.line)}</span>
        <button type="button" class="chip sm" data-up="${i}" aria-label="${esc(t('add_up'))}" ${i ? '' : 'disabled'}>↑</button>
        <button type="button" class="chip sm" data-del="${i}" aria-label="${esc(t('add_remove'))}">✕</button></li>`).join('');
    persist();
  }
  // lines from the form or the textarea are checked first; only valid ones join the list
  async function addLines(lines) {
    ingErr.textContent = '';
    const items = await parse(lines);
    const bad = items.filter(p => !p.ok);
    if (bad.length) {
      ingErr.innerHTML = bad.map(p => `${esc(p.line)} — ${esc(p.error)}`).join('<br>');
      return false;
    }
    state.lines.push(...items.map(p => p.line));
    await draw();
    return true;
  }
  list.onclick = async e => {
    const del = e.target.closest('[data-del]'), up = e.target.closest('[data-up]');
    if (del) state.lines.splice(+del.dataset.del, 1);
    else if (up) { const i = +up.dataset.up; [state.lines[i - 1], state.lines[i]] = [state.lines[i], state.lines[i - 1]]; }
    else return;
    await draw();
  };
  $('#add-bulk-go').onclick = async () => {
    const lines = $('#add-bulk').value.split('\n').map(l => l.replace(/^[\s*•-]+/, '').trim()).filter(Boolean);
    if (lines.length && await addLines(lines)) $('#add-bulk').value = '';
  };
  $('#one-go').onclick = async () => {
    const q = $('#one-q').value.trim(), u = $('#one-u').value, n = $('#one-n').value.trim(), note = $('#one-note').value.trim();
    if (!n) { ingErr.textContent = t('add_enter_name'); return; }
    if (u !== 'to taste' && !q) { ingErr.textContent = t('add_enter_amount'); return; }
    const line = `${u === 'to taste' ? 'to taste' : `${q} ${u}`} ${n}${note ? ` (${note})` : ''}`;
    if (await addLines([line])) { $('#one-q').value = $('#one-n').value = $('#one-note').value = ''; $('#one-n').focus(); }
  };
  api('/api/ask').then(settings => {
    const line = $('#add-model');
    if (!line || !settings.conversion) return;
    line.textContent = t('model_runs', settings.conversion);
    line.hidden = false;
  }).catch(() => { /* saving still works without the label */ });
  const busy = on => { [...form.elements].forEach(el => { el.disabled = on; }); };
  const fail = text => { status.className = 'err'; status.textContent = text; busy(false); };
  async function poll(id) {
    const stages = { converting: t('add_st_converting'), saving: t('add_st_saving'), translating: t('add_st_translating') };
    while (form.isConnected) {
      let job;
      try { job = await api('/api/recipes/manual/' + encodeURIComponent(id)); }
      catch (e) { if (e.status === 404) { fail(e.message); return; } }
      if (!form.isConnected) return;
      if (job?.stage === 'done') {
        sessionStorage.removeItem(key);
        location.hash = '#/r/' + encodeURIComponent(job.path);
        return;
      }
      if (job?.stage === 'failed') { fail(job.error); return; }
      status.className = 'muted';
      status.innerHTML = '<span class="spin" aria-hidden="true"></span> ' + esc((stages[job?.stage] || t('add_st_working')) + (job?.model && ['converting', 'saving'].includes(job.stage) ? ' ' + t('model_working', job.model) : ''));
      await new Promise(r => setTimeout(r, 1500));
    }
  }
  form.onsubmit = async event => {
    event.preventDefault();
    if (!state.lines.length || state.parsed.some(p => !p.ok)) { fail(t('add_need_ing')); return; }
    busy(true);
    status.className = 'muted';
    status.textContent = t('add_starting');
    try {
      const servings = parseInt($('#add-servings').value, 10);
      const { id } = await api('/api/recipes/manual', {
        title: $('#add-title').value, course: $('#add-course').value, servings: servings > 0 ? servings : null,
        ingredients: state.lines, method: $('#add-method').value, notes: $('#add-notes').value });
      if (form.isConnected) await poll(id);
    } catch (e) { if (form.isConnected) fail(e.message); }
  };
  await draw();
}

async function showDrafts() {
  setBar('Drafts', true);
  Wake.off();
  app.onclick = app.onchange = null;
  app.innerHTML = '<p class="muted" role="status">Loading drafts…</p>';
  const loading = app.firstElementChild;
  try {
    const drafts = await api('/api/drafts');
    if (!loading.isConnected) return;
    setBar(`Drafts (${drafts.length})`, true);
    app.innerHTML = drafts.length ? '<ul class="list">' + drafts.map(d => `
      <li><a href="#/draft/${encodeURIComponent(d.id)}"><div class="card">
        <h3>${esc(d.title)}</h3>
        <div class="muted small">${d.improvement ? 'Improvement · ' : ''}${d.pending ? `${d.pending} section(s) to review` : 'Ready for your decision'}</div>
      </div></a></li>`).join('') + '</ul>' : '<p class="muted">No drafts awaiting approval.</p>';
  } catch (error) {
    if (loading.isConnected) loading.textContent = error.message;
  }
}

async function showSettings() {
  setBar(t('set_title'), true);
  Wake.off();
  app.onclick = app.onchange = app.onsubmit = null;
  app.innerHTML = `<p class="muted" role="status">…</p>`;
  const loading = app.firstElementChild;
  let data;
  try {
    data = await api('/api/settings');
  } catch (error) {
    if (loading.isConnected) loading.textContent = error.message;
    return;
  }
  if (!loading.isConnected) return;
  const names = { claude: 'Claude', codex: 'Codex', agy: 'Gemini (agy)' };
  const modes = ['local', 'local_verify', 'remote'];
  const backends = ['ollama', 'claude', 'codex', 'agy'];
  let choices = {};
  const CUSTOM = '!custom';  // '!' is outside the valid model alphabet
  let base = { ...(data.models || {}) };  // models as last seen on the server
  const effective = e => `${t('set_now')}: ${esc(e.drafts)} · ${esc(e.conversion.join(', '))} · ${esc(e.translation)}`
    + (e.check.length ? ` · ✓ ${esc(e.check.join(', '))}` : '');
  app.innerHTML = `
    <form class="card" id="settings-form">
      <p class="muted" id="set-env" ${data.source === 'env' ? '' : 'hidden'}>${esc(t('set_env'))}</p>
      <fieldset class="set-group"><legend>${esc(t('set_mode'))}</legend>
        ${modes.map(m => `<label class="set-opt"><input type="radio" name="mode" value="${m}" ${data.mode === m ? 'checked' : ''}> <span>${esc(t('set_' + m))}</span></label>`).join('')}
      </fieldset>
      <label class="field"><span>${esc(t('set_provider'))}</span>
        <select id="set-provider">
          <option value="" ${data.provider ? '' : 'selected'} disabled>—</option>
          ${data.providers.map(p => `<option value="${esc(p.id)}" ${data.provider === p.id ? 'selected' : ''}>${esc(names[p.id] || p.id)}${p.available ? '' : ` (${esc(t('set_unavailable'))})`}</option>`).join('')}
        </select>
      </label>
      <fieldset class="set-group" id="set-models"><legend>${esc(t('set_models'))}</legend>
        ${backends.map(b => `<div class="set-model-row"><span>${esc(b === 'ollama' ? t('set_model_ollama') : names[b])}</span>
          <select data-backend="${esc(b)}"></select>
          <input data-custom="${esc(b)}" maxlength="100" autocomplete="off" autocapitalize="none" spellcheck="false" hidden></div>`).join('')}
      </fieldset>
      <p class="muted small" id="set-cloud" hidden>${esc(t('set_cloud'))}</p>
      <button class="btn" type="submit">${esc(t('set_save'))}</button>
      <p role="status" id="set-status" class="small"></p>
      <p class="muted small" id="set-effective">${effective(data.effective)}</p>
    </form>`;
  const form = $('#settings-form');
  const status = $('#set-status');
  const picked = () => (form.querySelector('input[name="mode"]:checked') || {}).value;
  const cloud = mode => { $('#set-cloud').hidden = mode !== 'local_verify' && mode !== 'remote'; };
  cloud(picked());
  const fillModels = (saved, keep) => {
    for (const b of backends) {
      const select = form.querySelector(`select[data-backend="${b}"]`);
      const custom = form.querySelector(`input[data-custom="${b}"]`);
      const list = Array.isArray(choices[b]) ? choices[b] : [];
      const current = keep ? select.value : (saved[b] || '');
      const text = keep ? custom.value : '';
      const options = [['', `${t('set_model_default')} (${(data.defaults || {})[b] || ''})`]];
      const extras = [saved[b] || '', keep && current !== CUSTOM ? current : ''];
      for (const extra of extras) {
        if (extra && !list.includes(extra) && !options.some(o => o[0] === extra)) options.push([extra, extra]);
      }
      list.forEach(m => options.push([m, m]));
      options.push([CUSTOM, t('set_model_custom')]);
      select.innerHTML = options.map(([v, l]) => `<option value="${esc(v)}">${esc(l)}</option>`).join('');
      select.value = options.some(o => o[0] === current) ? current : '';
      custom.value = text;
      custom.hidden = select.value !== CUSTOM;
    }
  };
  fillModels(base, false);
  api('/api/settings/models').then(found => {
    if (!form.isConnected || !found || typeof found !== 'object') return;
    choices = found;
    fillModels(base, true);
  }).catch(() => {});
  const modelsBody = () => {
    const out = {};
    for (const b of backends) {
      const select = form.querySelector(`select[data-backend="${b}"]`);
      const value = select.value === CUSTOM
        ? form.querySelector(`input[data-custom="${b}"]`).value.trim() : select.value;
      if (value !== (base[b] || '')) out[b] = value;  // only changes, resets included
    }
    return out;
  };
  let saving = false;
  form.onchange = e => {
    if (e && e.target && e.target.matches && e.target.matches('select[data-backend]')) {
      const custom = form.querySelector(`input[data-custom="${e.target.dataset.backend}"]`);
      custom.hidden = e.target.value !== CUSTOM;
    }
    cloud(picked());
    if (!saving) status.textContent = '';  // an old "Saved" no longer describes the form
  };
  form.onsubmit = async e => {
    e.preventDefault();
    if (saving) return;
    const mode = picked();
    const provider = $('#set-provider').value;
    if (!mode || !provider) { status.textContent = t('set_pick'); return; }
    saving = true;
    status.textContent = '';
    const controls = [...form.elements];
    controls.forEach(c => { c.disabled = true; });  // one save at a time, no edits while it is pending
    try {
      const saved = await api('/api/settings', { mode, provider, models: modelsBody() });
      if (!form.isConnected) return;
      const radio = form.querySelector(`input[name="mode"][value="${saved.mode}"]`);
      if (radio) radio.checked = true;
      $('#set-provider').value = saved.provider;
      if (saved.defaults) data.defaults = saved.defaults;
      base = { ...(saved.models || {}) };
      fillModels(base, false);
      cloud(saved.mode);
      $('#set-env').hidden = saved.source === 'env';
      status.textContent = t('set_saved');
      $('#set-effective').innerHTML = effective(saved.effective);
    } catch (error) {
      if (form.isConnected) status.textContent = error.message;
    } finally {
      saving = false;
      controls.forEach(c => { c.disabled = false; });
    }
  };
}

const draftSections = { details: 'Recipe details', ingredients: 'Ingredients', steps: 'Steps', notes: 'Notes' };

function draftSectionText(section, recipe) {
  if (section === 'details') {
    return [recipe.title, recipe.description, `${recipe.servings} servings`,
      recipe.prep_min == null ? '' : `Prep ${recipe.prep_min} min`,
      recipe.cook_min == null ? '' : `Cook ${recipe.cook_min} min`, recipe.tags.join(', ')].filter(Boolean).join('\n');
  }
  if (section === 'ingredients') {
    return recipe.groups.flatMap(group => [
      ...(group.title ? [`## ${group.title}`] : []),
      ...group.items.map(item => item.unit === 'to taste' ? `to taste ${item.name}`
        : item.quantity == null ? item.name : `${item.quantity} ${item.unit} ${item.name}`),
    ]).join('\n');
  }
  if (section === 'steps') {
    return recipe.steps.map((step, i) => recipe.step_notes?.[i] ? `${step} || ${recipe.step_notes[i]}` : step).join('\n');
  }
  return recipe[section].join('\n');
}

function draftLearningReport(draft) {
  const resolved = [];
  const unapproved = [];
  const checks = [];
  const checkFor = {
    details: 'Check the title, serving count, and declared timing against the original request.',
    ingredients: 'Check required and excluded ingredients, then compare amounts and units with the selected version.',
    steps: 'Check that steps use the listed ingredients and match their quantities, units, equipment, and timing.',
    notes: 'Check that the preparation, substitutions, or serving advice in the selected notes is captured.',
  };
  const block = value => (value || '(empty)').split('\n').map(line => '    ' + line).join('\n');
  for (const [section, title] of Object.entries(draftSections)) {
    const original = draftSectionText(section, draft.original);
    const current = draftSectionText(section, draft.recipe);
    const proposed = draft.suggested ? draftSectionText(section, draft.suggested) : original;
    const note = draft.review_notes?.[section]?.trim();
    const decision = draft.decisions[section];
    if (current !== original && (decision === 'approve' || decision === 'edit')) {
      const manual = decision === 'edit';
      resolved.push([
        `### ${title} · ${manual ? 'Your correction' : 'Accepted reviewer change'}`,
        `Original draft\n\n${block(original)}`,
        `Selected version\n\n${block(current)}`,
        ...(!manual && note ? [`Reviewer rationale\n\n${block(note)}`] : []),
      ].join('\n\n'));
      checks.push(`- ${checkFor[section]}`);
    }
    const superseded = decision === 'edit' && proposed !== current;
    if (proposed !== original && (draft.pending.includes(section) || decision === 'decline' || superseded)) {
      const state = decision === 'decline' ? 'Declined' : superseded ? 'Superseded by your correction' : 'Awaiting your decision';
      unapproved.push([
        `### ${title} · ${state}`,
        `Original draft\n\n${block(original)}`,
        `Reviewer suggestion\n\n${block(proposed)}`,
        ...(note ? [`Reviewer rationale\n\n${block(note)}`] : []),
      ].join('\n\n'));
    }
  }
  return [
    '# Local recipe improvement report',
    `## Original request\n\n${block(draft.request)}`,
    '## Selected changes',
    ...(resolved.length ? resolved : ['No changes have been accepted or written for this draft.']),
    ...(checks.length ? ['## Checks for a local model evaluation',
      'Run the original request on the local model before review and compare its output with the selected changes.',
      checks.join('\n')] : []),
    ...(unapproved.length ? ['## Reviewer suggestions outside the selected version', ...unapproved] : []),
  ].join('\n\n');
}

function editDraftSection(section, recipe) {
  if (section === 'details') {
    const fields = [['title', 'Title', 'text'], ['description', 'Description', 'text'],
      ['servings', 'Servings', 'number'], ['prep_min', 'Prep minutes', 'number'],
      ['cook_min', 'Cook minutes', 'number'], ['tags', 'Tags, separated by commas', 'text']];
    return fields.map(([key, label, type]) => `<label class="field">${label}
      <input name="${key}" type="${type}" value="${esc(recipe[key])}"
      ${type === 'number' ? `min="${key === 'servings' ? 1 : 0}"` : ''}
      ${key === 'title' || key === 'servings' ? 'required' : ''}></label>`).join('');
  }
  const label = section === 'ingredients'
    ? 'One ingredient per line, such as 200 g flour, 0.5 tbsp cumin, 2 cups milk or to taste pepper. Use ## for a group heading.'
    : section === 'steps' ? 'One step per line. Add an optional note to a step after “ || ”, such as Simmer 10 min || Stir so it does not stick.'
    : 'One note per line.';
  return `<label class="field">${label}<textarea name="lines" rows="8">${esc(draftSectionText(section, recipe))}</textarea></label>`;
}

const FRACTIONS = { '½': 0.5, '¼': 0.25, '¾': 0.75, '⅓': 1 / 3, '⅔': 2 / 3, '⅛': 0.125 };

// "200 g flour", "1/4 tsp salt", "1 1/2 cups milk", "½ tbsp oil" -> { name, quantity, unit }
function parseAmountLine(line) {
  const m = line.match(/^(\d+(?:[.,]\d+)?(?:\s+\d+\/\d+)?|\d+\/\d+|\d*\s*[½¼¾⅓⅔⅛])\s*(g|ml|pcs|pinch|tsp|tbsp|cups?|oz|lb|kg|l|dl|cl)\.?\s+(.+)$/i);
  if (!m) return null;
  let quantity = 0;
  for (const part of m[1].replace(/([½¼¾⅓⅔⅛])/, ' $1').trim().split(/\s+/)) {
    const [a, b] = part.split('/');
    quantity += FRACTIONS[part] ?? (b ? Number(a) / Number(b) : Number(a.replace(',', '.')));
  }
  if (!Number.isFinite(quantity)) return null;
  const unit = m[2].toLowerCase().replace(/^cups$/, 'cup');
  return { name: m[3], quantity, unit };
}

function readDraftSection(form, section, recipe) {
  const data = new FormData(form);
  if (section === 'details') {
    const number = key => data.get(key) === '' ? null : Number(data.get(key));
    return { ...recipe, title: data.get('title').trim(), description: data.get('description').trim(),
      servings: number('servings'), prep_min: number('prep_min'), cook_min: number('cook_min'),
      tags: data.get('tags').split(',').map(tag => tag.trim()).filter(Boolean) };
  }
  const lines = data.get('lines').split('\n').map(line => line.trim()).filter(Boolean);
  if (section === 'steps') {
    const parts = lines.map(line => line.split(/\s+\|\|\s*/));
    return { ...recipe, steps: parts.map(p => p[0].trim()), step_notes: parts.map(p => p.slice(1).join(' ').trim()) };
  }
  if (section !== 'ingredients') return { ...recipe, [section]: lines };
  const groups = [{ title: '', items: [] }];
  for (const line of lines) {
    if (line.startsWith('## ')) {
      groups.push({ title: line.slice(3).trim(), items: [] });
    } else {
      const toTaste = line.match(/^to taste\s+(.+)$/i);
      const measured = toTaste ? null : parseAmountLine(line);
      if (!measured && !toTaste) throw new Error(`Enter an amount and unit for “${line}”, such as 200 g, 1/4 tsp or 2 cups.`);
      groups.at(-1).items.push(measured || { name: toTaste[1], quantity: null, unit: 'to taste' });
    }
  }
  return { ...recipe, groups: groups.filter(group => group.items.length) };
}

async function showDraft(id) {
  setBar('Draft recipe', true);
  Wake.off();
  app.onclick = app.onchange = null;
  app.innerHTML = '<p class="muted" role="status">Loading draft…</p>';
  const loading = app.firstElementChild;
  const url = '/api/drafts/' + encodeURIComponent(id);
  let draft;
  try {
    while (loading.isConnected) {
      try {
        draft = await api(url);
        break;
      } catch (error) {
        if (error.status !== 404) throw error;
        const job = await api('/api/ask/' + encodeURIComponent(id));
        if (job.stage === 'failed') throw new Error(job.error);
        if (job.stage === 'done') { draft = await api(url); break; }
        loading.textContent = job.stage === 'validating' ? 'Validating recipe…'
          : job.reviewer ? `Reviewing with ${job.reviewer}…`
          : job.drafting ? t('model_working', job.drafting) : 'Drafting recipe…';
        await new Promise(resolve => setTimeout(resolve, 2000));
      }
    }
  } catch (error) {
    if (loading.isConnected) loading.textContent = error.message;
    return;
  }
  if (!loading.isConnected) return;
  if (draft.approved_path) {
    location.replace('#/r/' + encodeURIComponent(draft.approved_path));
    return;
  }
  let busy = false;
  let editing = null;
  let learn = false;
  let showLearningReport = false;
  let error = '';
  const improvement = Boolean(draft.original.path);
  if (improvement) setBar('Recipe improvement draft', true);

  function draw() {
    app.innerHTML = `<div class="draft-review">
      <a href="#/drafts">‹ All drafts</a>
      <h2>${esc(draft.recipe.title)}</h2>
      ${improvement ? `<p><a href="#/r/${encodeURIComponent(draft.original.path)}">Open original recipe</a></p>` : ''}
      <details ${improvement ? 'open' : ''}><summary>${improvement ? 'Requested improvements' : 'Original request'}</summary><p class="draft-text">${esc(draft.request)}</p></details>
      ${draft.reviewer ? `<p class="muted">Reviewed by ${esc(draft.reviewer)}</p>` : ''}
      ${draft.review_error ? `<p class="err">${esc(draft.review_error)}</p>` : ''}
      ${improvement && !Object.keys(draft.decisions).length && !draft.pending.length ? '<p class="muted">The proposal matches the original recipe.</p>' : ''}
      <button class="btn ghost" data-action="learning-report" aria-expanded="${showLearningReport}"
        aria-controls="draft-learning-panel" ${editing ? 'disabled' : ''}>${showLearningReport ? 'Hide local improvement report' : 'Generate local improvement report'}</button>
      <section class="card draft-section" id="draft-learning-panel" ${showLearningReport ? '' : 'hidden'}>
        ${showLearningReport ? `<label class="field">Local improvement report
          <textarea id="draft-learning-report" rows="14" readonly>${esc(draftLearningReport(draft))}</textarea></label>
          <button type="button" class="btn ghost" data-action="copy-learning-report">Copy report</button>
          <p class="muted small" id="draft-report-status" role="status"></p>` : ''}
      </section>
      ${Object.entries(draftSections).map(([section, title]) => {
        const current = draftSectionText(section, draft.recipe);
        const suggested = draft.suggested && draftSectionText(section, draft.suggested);
        const before = improvement ? draftSectionText(section, draft.original) : '';
        const decision = draft.decisions[section];
        const note = draft.review_notes?.[section] || (draft.reviewer ? 'No note was provided for this section.' : '');
        const disabled = editing ? 'disabled' : '';
        const changed = improvement && (before !== current || before !== suggested);
        const after = improvement && !decision ? suggested : current;
        return `<section class="card draft-section">
          <h3>${title}</h3>
          ${changed ? `<div class="draft-comparison">
            <div><strong>Before</strong><div class="draft-text">${esc(before || 'None')}</div></div>
            <div><strong>${decision ? 'Selected version' : 'Proposed version'}</strong><div class="draft-text">${esc(after || 'None')}</div></div>
          </div>` : `<div class="draft-text">${esc(current || 'None')}</div>`}
          ${note ? `<p class="draft-note"><strong>Reviewer note</strong> ${esc(note)}</p>` : ''}
          ${suggested !== null && suggested !== current && (!improvement || decision) ? `<div class="draft-suggested"><strong>${improvement ? 'Proposed version' : 'Reviewer’s version'}</strong>
            <div class="draft-text">${esc(suggested || 'None')}</div></div>` : ''}
          ${decision ? `<p class="muted small">${{ approve: 'Approved', decline: 'Declined · original kept', edit: 'Corrected by you' }[decision]}</p>` : ''}
          ${editing === section ? `<form data-edit-section="${section}">${editDraftSection(section, draft.recipe)}
            <p class="err draft-edit-error" role="status"></p>
            <div class="row"><button class="btn" type="submit">Save correction</button>
            <button type="button" class="btn ghost" data-action="cancel">Cancel</button></div></form>`
          : `<div class="row">
            ${!improvement || changed ? `<button class="btn ghost" data-action="approve" data-section="${section}" ${disabled}>Approve section</button>
            <button class="btn ghost" data-action="decline" data-section="${section}" ${disabled}>Decline change</button>` : ''}
            <button class="btn ghost" data-action="edit" data-section="${section}" ${disabled}>Write correction</button>
          </div>`}
        </section>`;
      }).join('')}
      <div class="card draft-section">
        ${draft.pending.length ? '<p class="muted">Resolve the suggested changes before approving the recipe.</p>' : ''}
        <label><input type="checkbox" id="draft-learn" ${learn ? 'checked' : ''}> Use my final version in future local drafts</label>
        <p id="draft-error" class="err" role="status">${esc(error)}</p>
        <div class="row">
          <button class="btn" data-action="publish" ${draft.pending.length || editing ? 'disabled' : ''}>${improvement ? 'Save as new recipe' : 'Approve recipe'}</button>
          <button class="btn ghost" data-action="discard" ${editing ? 'disabled' : ''}>Discard draft</button>
        </div>
      </div></div>`;
  }

  draw();
  const active = location.hash;
  async function send(action, body, onSuccess) {
    busy = true;
    const view = app.firstElementChild;
    const buttons = [...view.querySelectorAll('button:not(:disabled)')];
    buttons.forEach(button => { button.disabled = true; });
    try {
      const result = await api(url + action, { revision: draft.revision, ...body });
      if (location.hash === active && view.isConnected) { error = ''; onSuccess(result); }
    } catch (e) {
      if (view.isConnected) ($('.draft-edit-error') || $('#draft-error')).textContent = e.message;
    } finally {
      busy = false;
      buttons.forEach(button => { button.disabled = false; });
    }
  }
  const updated = result => { draft = result; editing = null; draw(); };
  app.onchange = e => { if (e.target.id === 'draft-learn') learn = e.target.checked; };
  app.onclick = async e => {
    const button = e.target.closest('[data-action]');
    if (!button || busy) return;
    const { action, section } = button.dataset;
    if (action === 'learning-report') {
      showLearningReport = !showLearningReport;
      draw();
      if (showLearningReport) $('#draft-learning-report').focus();
      else $('[data-action="learning-report"]').focus();
      return;
    }
    if (action === 'copy-learning-report') {
      const report = $('#draft-learning-report');
      try {
        await copyText(report.value);
        if (report.isConnected) $('#draft-report-status').textContent = 'Report copied.';
      } catch {
        if (report.isConnected) {
          report.select();
          $('#draft-report-status').textContent = 'Copy the selected report with your keyboard or browser.';
        }
      }
      return;
    }
    if (editing && !['cancel', 'edit'].includes(action)) return;
    if (action === 'edit' || action === 'cancel') {
      editing = section || null;
      draw();
      if (editing) $('form input, form textarea')?.focus();
    } else if (action === 'approve' || action === 'decline') {
      await send('/section', { decision: action, section }, updated);
    } else if (action === 'discard' && confirm('Discard this draft recipe?')) {
      await send('/discard', {}, () => { location.hash = '#/drafts'; });
    } else if (action === 'publish') {
      await send('/approve', { learn }, result => {
        if (result.feedback_saved === false) {
          $('#draft-error').textContent = 'Recipe approved. The local example could not be saved. You can retry.';
          return;
        }
        location.hash = '#/r/' + encodeURIComponent(result.path);
      });
    }
  };
  app.onsubmit = async e => {
    const form = e.target;
    const section = form.dataset.editSection;
    if (!section) return;
    e.preventDefault();
    if (busy) return;
    let recipe;
    try { recipe = readDraftSection(form, section, draft.recipe); }
    catch (e) { $('.draft-edit-error', form).textContent = e.message; return; }
    await send('/section', { decision: 'edit', section, recipe }, updated);
  };
}

/* ---------------------------------------------------------------- router */

function route() {
  favs.redraw = () => {};
  app.onsubmit = null;
  teardownCookMode();
  Timers.closeSheet();
  Timers.setContext(false);
  if (!session.user) return showLogin();
  const h = location.hash || '#/';
  const section = Object.keys(SECTION_ROUTES).find(name => h === SECTION_ROUTES[name]);
  const recipeSection = Object.keys(SECTION_ROUTES).find(name => h.startsWith(`${SECTION_ROUTES[name]}/r/`));
  const parent = recipeSection || (h === '#/pizza/dough' ? 'Pizza' : section === 'Sourdough' ? 'Bread' : '');
  $('#back').href = SECTION_ROUTES[parent] || '#/';
  $('#back').setAttribute('aria-label', parent || 'All recipes');
  if (h.startsWith('#/r/')) showRecipe(decodeURIComponent(h.slice(4)));
  else if (section) showList(section);
  else if (h === '#/pizza/dough') showRecipe(PIZZA_DOUGH_PATH);
  else if (recipeSection) showRecipe(decodeURIComponent(h.slice(SECTION_ROUTES[recipeSection].length + 3)));
  else if (h === '#/new') showGenerator();
  else if (h === '#/ask') showAsk();
  else if (h === '#/add') showAdd();
  else if (h === '#/drafts') showDrafts();
  else if (h === '#/settings') showSettings();
  else if (h.startsWith('#/draft/')) showDraft(decodeURIComponent(h.slice(8)));
  else showList();
}
let logoutState = null; // null | 'pending' | 'failed'
let authBusy = false;

function resetForLogin() {
  app.onclick = null;
  app.onchange = null;
  app.onsubmit = null;
  teardownCookMode();
  Timers.closeSheet();
  if (groupSheetClose) groupSheetClose();
  Timers.setContext(false);
}

function doLogout() {
  if (logoutState === 'pending') return;
  endSession();
  logoutState = 'pending';
  renderLogout();
  api('/api/auth/logout', {}).then(() => {
    logoutState = null;
    showLogin();
  }).catch(() => {
    logoutState = 'failed';
    renderLogout();
  });
}

function renderLogout() {
  const existing = $('#logout-state');
  if (existing && existing.dataset.lang === getLang() && existing.dataset.state === logoutState) return;
  resetForLogin();
  setBar(t('login_title'), false);
  const failed = logoutState === 'failed';
  app.innerHTML = `<div class="card login" id="logout-state" data-lang="${getLang()}" data-state="${logoutState}">
    <p ${failed ? 'class="err" role="alert"' : ''}>${esc(t(failed ? 'logout_failed' : 'logging_out'))}</p>
    ${failed ? `<div class="row"><button type="button" class="btn primary" id="logout-retry">${esc(t('retry'))}</button></div>` : ''}
  </div>`;
  const retry = $('#logout-retry');
  if (retry) retry.onclick = () => { logoutState = null; doLogout(); };
}

function showLogin() {
  if (logoutState) return renderLogout();
  const existing = $('#login-form');
  if (existing && existing.dataset.lang === getLang()) return;
  const keep = existing ? $('#lg-user', existing).value : '';
  resetForLogin();
  setBar(t('login_title'), false);
  app.innerHTML = `<form class="card login" id="login-form" data-lang="${getLang()}" novalidate>
    <label>${t('username')}<input id="lg-user" name="username" autocomplete="username" autocapitalize="none" spellcheck="false"></label>
    <label>${t('password')}<input id="lg-pass" name="password" type="password" autocomplete="current-password"></label>
    <p class="err" id="lg-err" role="alert" hidden></p>
    <div class="row">
      <button type="submit" class="btn primary" data-act="login">${t('login')}</button>
      <button type="submit" class="btn" data-act="signup">${t('signup')}</button>
    </div>
  </form>`;
  const form = $('#login-form');
  $('#lg-user', form).value = keep;
  let act = 'login';
  form.onclick = e => {
    const b = e.target.closest('button[data-act]');
    if (b) act = b.dataset.act;
  };
  const setBusy = busy => form.querySelectorAll('button').forEach(b => { b.disabled = busy; });
  setBusy(authBusy);
  form.onsubmit = async e => {
    e.preventDefault();
    const action = act;
    act = 'login';
    if (authBusy) return;
    authBusy = true;
    setBusy(true);
    $('#lg-err', form).hidden = true;
    try {
      const data = await api(action === 'signup' ? '/api/auth/signup' : '/api/auth/login', { username: $('#lg-user', form).value, password: $('#lg-pass', form).value });
      authBusy = false;
      session.user = data.username;
      session.epoch++;
      await loadFavs();
      route();
    } catch (ex) {
      authBusy = false;
      const cur = $('#login-form');
      if (!cur) return;
      cur.querySelectorAll('button').forEach(b => { b.disabled = false; });
      const err = $('#lg-err', cur);
      err.textContent = t({ 401: 'err_401', 409: 'err_409', 422: 'err_422' }[ex.status] || 'err_generic');
      err.hidden = false;
    }
  };
}

const langToggle = $('#lang-toggle');
if (langToggle) {
  langToggle.addEventListener('click', e => {
    const btn = e.target.closest('button[data-lang]');
    if (!btn) return;
    setLang(btn.dataset.lang);
    route();
  });
}
setLang(getLang());
window.addEventListener('hashchange', route);
api('/api/auth/me').then(async me => {
  session.user = me.username;
  await loadFavs();
  route();
}).catch(e => {
  if (e.status === 401) showLogin();
  else app.innerHTML = `<p class="err">${esc(t('err_generic'))}</p>`;
});
