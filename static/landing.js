'use strict';
/* 166 Tech ana səhifəsi: AZ/EN/RU mətnlər + xidmətlər/üstünlüklər /api/site-dan (data/knowledge.yaml, mənbə 166tech.az). */
const TXT = {
  az: { nav_services:'Xidmətlər', nav_how:'Necə işləyir', nav_about:'Haqqımızda', nav_faq:'FAQ', cta_nav:'Layihəyə başla',
    eyebrow:'AI İLƏ LAYİHƏ PLANLAŞDIRMASI', h1a:'İdeyanız', h1b:'', h1c:'premium rəqəmsal həllə', h1d:'layiqdir.',
    lead:'İdeyanızı bizə danışın. AI köməkçimiz tələblərinizi anlayacaq, düzgün suallar verəcək və layihəniz üçün peşəkar texniki tapşırıq hazırlayacaq.',
    cta_main:'Layihənizə başlayın', cta_second:'Xidmətlərimizi kəşf edin',
    services_eyebrow:'XİDMƏTLƏR', services_h:'Nəyi hazırlamaq istəyirsiniz?', more:'Ətraflı saytda',
    how_eyebrow:'NECƏ İŞLƏYİR', how_h:'Formsuz, söhbət şəklində',
    s1_t:'İdeyanızı yazın', s1_p:'Nə istədiyinizi öz sözlərinizlə danışın. Xidmətin növünü köməkçi özü müəyyən edir.',
    s2_t:'Suallara cavab verin', s2_p:'Köməkçi bir-bir, cavablarınıza uyğun sual verir və texniki terminləri sadə dildə izah edir.',
    s3_t:'Xülasəni yoxlayın', s3_p:'Strukturu, tələbləri və açıq sualları görün, istədiyiniz məlumatı düzəldin.',
    s4_t:'TZ-ni yükləyin', s4_p:'Təsdiqdən sonra DOCX və PDF formatında peşəkar texniki tapşırıq alın.',
    why_eyebrow:'NİYƏ 166 TECH', why_h:'Aydın proses, dürüst kommunikasiya', stat_projects:'layihə', stat_clients:'müştəri',
    prev_eyebrow:'AI LAYİHƏ PLANLAŞDIRMASI', prev_h:'Təcrübəli layihə meneceri ilə danışmaq kimi',
    prev_p:'Köməkçi bir cavabdan bir neçə məlumatı çıxarır, eyni sualı təkrar vermir və heç nəyi uydurmur: bilmədiyiniz hər şey «açıq sual» kimi qeyd olunur.',
    mock_title:'166 Tech AI köməkçi', mock1:'Hansı biznes sahəsində fəaliyyət göstərirsiniz?', mock2:'Tikinti materialları satırıq.',
    mock3:'Əla. Hazırda məhsulları onlayn satırsınız, yoxsa bu ilk onlayn mağazanız olacaq?', mock4:'İlk onlayn mağazamız olacaq.',
    mock5:'Başa düşdüm. Əvvəlcə təxminən neçə məhsul əlavə edəcəksiniz?', mock_note:'Nümunə söhbət',
    faq_eyebrow:'FAQ', faq_h:'Tez-tez verilən suallar',
    final_h:'Layihənizi bu gün planlaşdırmağa başlayın', final_p:'Cəmi bir neçə dəqiqəlik söhbət: nəticədə proqramçılar üçün hazır texniki tapşırıq.',
    foot_tag:'Veb sayt, ERP/CRM, mobil tətbiq və rəqəmsal xidmətlər.',
    faq_extra:[['Qiymət və müddət TZ-də göstərilirmi?','Xeyr. Platforma qiymət və tarix uydurmur: onlar 166 Tech komandası tələblərinizi təhlil etdikdən sonra təqdim olunur.'],
      ['Verdiyim məlumatlar harada saxlanılır?','Məlumatlar yalnız TZ hazırlamaq üçün saxlanılır və siz istədiyiniz vaxt layihəni və bütün məlumatları sil düyməsi ilə silə bilərsiniz.']] },
  en: { nav_services:'Services', nav_how:'How it works', nav_about:'About us', nav_faq:'FAQ', cta_nav:'Start a project',
    eyebrow:'AI-POWERED PROJECT PLANNING', h1a:'Your idea', h1b:'deserves', h1c:'a premium digital solution.', h1d:'',
    lead:'Tell us about your idea. Our AI assistant will understand your requirements, ask the right questions and prepare a professional technical specification for your project.',
    cta_main:'Start your project', cta_second:'Explore our services',
    services_eyebrow:'SERVICES', services_h:'What would you like to build?', more:'Learn more on the website',
    how_eyebrow:'HOW IT WORKS', how_h:'No forms, just a conversation',
    s1_t:'Describe your idea', s1_p:'Tell us what you want in your own words. The assistant works out the type of service itself.',
    s2_t:'Answer the questions', s2_p:'The assistant asks one question at a time, adapts to your answers and explains technical terms in plain language.',
    s3_t:'Review the summary', s3_p:'See the structure, the requirements and the open questions, and correct anything you like.',
    s4_t:'Download the specification', s4_p:'After you confirm, get a professional technical specification in DOCX and PDF.',
    why_eyebrow:'WHY 166 TECH', why_h:'A clear process and honest communication', stat_projects:'projects', stat_clients:'clients',
    prev_eyebrow:'AI PROJECT PLANNING', prev_h:'Like talking to an experienced project manager',
    prev_p:'The assistant picks up several facts from one answer, never repeats a question and never invents anything: whatever you do not know is recorded as an "open question".',
    mock_title:'166 Tech AI assistant', mock1:'What kind of business do you operate?', mock2:'We sell construction materials.',
    mock3:'Great. Do you currently sell products online, or will this be your first online store?', mock4:'This will be our first online store.',
    mock5:'Understood. Approximately how many products will you add at the start?', mock_note:'Example conversation',
    faq_eyebrow:'FAQ', faq_h:'Frequently asked questions',
    final_h:'Start planning your project today', final_p:'A conversation of just a few minutes: the result is a technical specification ready for developers.',
    foot_tag:'Websites, ERP/CRM, mobile apps and digital services.',
    faq_extra:[['Are price and timeline included in the specification?','No. The platform does not invent prices or dates: the 166 Tech team provides them after analysing your requirements.'],
      ['Where is my information stored?','The data is stored only to prepare the specification, and you can delete the project and all its data at any time with the delete button.']] },
  ru: { nav_services:'Услуги', nav_how:'Как это работает', nav_about:'О нас', nav_faq:'FAQ', cta_nav:'Начать проект',
    eyebrow:'ПЛАНИРОВАНИЕ ПРОЕКТА С AI', h1a:'Ваша идея', h1b:'заслуживает', h1c:'премиального цифрового решения.', h1d:'',
    lead:'Расскажите нам о своей идее. Наш AI-помощник поймёт ваши требования, задаст правильные вопросы и подготовит профессиональное техническое задание для вашего проекта.',
    cta_main:'Начать проект', cta_second:'Узнать об услугах',
    services_eyebrow:'УСЛУГИ', services_h:'Что вы хотите создать?', more:'Подробнее на сайте',
    how_eyebrow:'КАК ЭТО РАБОТАЕТ', how_h:'Без форм, в формате диалога',
    s1_t:'Опишите идею', s1_p:'Расскажите, что вы хотите, своими словами. Тип услуги помощник определит сам.',
    s2_t:'Ответьте на вопросы', s2_p:'Помощник задаёт по одному вопросу, подстраивается под ваши ответы и простым языком объясняет термины.',
    s3_t:'Проверьте итог', s3_p:'Посмотрите структуру, требования и открытые вопросы и исправьте всё, что нужно.',
    s4_t:'Скачайте ТЗ', s4_p:'После подтверждения получите профессиональное техническое задание в DOCX и PDF.',
    why_eyebrow:'ПОЧЕМУ 166 TECH', why_h:'Понятный процесс и честная коммуникация', stat_projects:'проектов', stat_clients:'клиентов',
    prev_eyebrow:'ПЛАНИРОВАНИЕ ПРОЕКТА С AI', prev_h:'Как разговор с опытным проект-менеджером',
    prev_p:'Помощник вычленяет несколько фактов из одного ответа, не повторяет вопросы и ничего не выдумывает: всё, чего вы не знаете, отмечается как «открытый вопрос».',
    mock_title:'AI-помощник 166 Tech', mock1:'В какой сфере работает ваш бизнес?', mock2:'Мы продаём стройматериалы.',
    mock3:'Отлично. Вы уже продаёте товары онлайн или это будет ваш первый интернет-магазин?', mock4:'Это будет наш первый интернет-магазин.',
    mock5:'Понял. Примерно сколько товаров вы добавите на старте?', mock_note:'Пример диалога',
    faq_eyebrow:'FAQ', faq_h:'Часто задаваемые вопросы',
    final_h:'Начните планировать проект уже сегодня', final_p:'Диалог всего на несколько минут: на выходе техническое задание, готовое для разработчиков.',
    foot_tag:'Сайты, ERP/CRM, мобильные приложения и цифровые услуги.',
    faq_extra:[['Указываются ли в ТЗ цена и сроки?','Нет. Платформа не выдумывает цены и даты: их предоставляет команда 166 Tech после анализа ваших требований.'],
      ['Где хранятся мои данные?','Данные хранятся только для подготовки ТЗ, и вы в любой момент можете удалить проект и все данные кнопкой удаления.']] },
};
const $ = (s, r = document) => r.querySelector(s);
const el = (tag, attrs = {}, ...kids) => {   // XSS: matn həmişə textContent
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) { if (v !== null && v !== undefined) n.setAttribute(k, v); }
  kids.flat().forEach((c) => n.append(c instanceof Node ? c : document.createTextNode(String(c))));
  return n;
};
let lang = 'az';
try { const v = localStorage.getItem('tz166_lang'); if (['az', 'en', 'ru'].includes(v)) lang = v; } catch (e) { /* private rejim */ }
const SERVICE_ICONS = { website: 'W', erp_crm: 'E', mobile: 'M', email: '@', support: 'S', payment: 'P', uiux: 'U', seo: 'SEO', branding: 'L' };

async function render() {
  document.documentElement.lang = lang;
  const t = TXT[lang];
  document.querySelectorAll('[data-i]').forEach((n) => { if (t[n.dataset.i] !== undefined) n.textContent = t[n.dataset.i]; });
  document.querySelectorAll('.lang button').forEach((b) => b.classList.toggle('active', b.dataset.lang === lang));
  $('#year').textContent = new Date().getFullYear();
  let site = null;
  try { site = await (await fetch(`/api/site?lang=${lang}`)).json(); } catch (e) { /* xidmətlər yüklənmədi */ }
  if (!site) return;
  $('#services-grid').replaceChildren(...site.services.map((s) => el('a', { class: 'card', href: s.url, target: '_blank', rel: 'noopener noreferrer' },
    el('span', { class: 'ico' }, SERVICE_ICONS[s.id] || '•'), el('h3', {}, s.title), el('p', {}, s.text),
    el('div', { class: 'tags' }, (s.tags || []).map((g) => el('span', {}, g))), el('span', { class: 'more' }, t.more + ' →'))));
  $('#adv-list').replaceChildren(...site.advantages.map((a) => el('li', {}, el('h3', {}, a.title), el('p', {}, a.text))));
  $('#st-projects').textContent = site.company.stats.projects; $('#st-clients').textContent = site.company.stats.clients;
  $('#practice').textContent = site.company.practice;
  const faq = [...site.glossary.map((g) => [g.q || g.text.split(/[.:]/)[0], g.text]), ...t.faq_extra];
  $('#faq-list').replaceChildren(...faq.map(([q, a]) => el('details', {}, el('summary', {}, q), el('p', {}, a))));
}
document.querySelectorAll('.lang button').forEach((b) => b.addEventListener('click', () => {
  lang = b.dataset.lang; try { localStorage.setItem('tz166_lang', lang); } catch (e) { /* ignore */ }
  render();
}));
const burger = $('#burger'), links = $('#links');
burger.addEventListener('click', () => { const o = links.classList.toggle('open'); burger.setAttribute('aria-expanded', String(o)); });
links.addEventListener('click', (e) => { if (e.target.tagName === 'A') { links.classList.remove('open'); burger.setAttribute('aria-expanded', 'false'); } });
window.addEventListener('scroll', () => $('#nav').classList.toggle('scrolled', window.scrollY > 8), { passive: true });
render();
