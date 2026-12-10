const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const template = fs.readFileSync(path.join(__dirname, 'templates', 'khatma.html'), 'utf8');
const start = template.indexOf('async function executeShareReadingReminder()');
const end = template.indexOf('// Option 2: Just the URL', start);
assert.ok(start !== -1 && end > start, 'reminder function must exist');
const reminder = template.slice(start, end);

async function shareReminder(deadline, lang = 'ar', now = new Date(2030, 0, 1, 12).getTime()) {
    let shared;
    const errors = [];
    class FixedDate extends Date {
        static now() { return now; }
    }
    const context = {
        window: {
            hizbData: { completed_count: 35, active_count: 10, khatma_name: 'Family', deadline },
            location: { href: 'https://example.test/abc?uid=1#top' }
        },
        currentLang: lang,
        document: { title: 'Khatma' },
        navigator: { share: async payload => { shared = payload.text; } },
        closeShareOptions() {},
        console: { error: (...args) => errors.push(args) },
        alert() {},
        Date: FixedDate
    };
    await vm.runInNewContext(`${reminder}\nexecuteShareReadingReminder()`, context);
    return { shared, errors };
}

test('shares the approved Arabic reminder with unread hizbs and days left', async () => {
    const { shared } = await shareReminder('2030-01-06 12:00');
    assert.match(shared, /تمت قراءة 35 من 60 حزبًا/);
    assert.match(shared, /المتبقي: 25 حزبًا/);
    assert.match(shared, /بقي 5 أيام على موعد الختمة/);
    assert.match(shared, /لنحرص على قراءة أحزابنا ونشجّع بعضنا/);
    assert.doesNotMatch(shared, /لا يزال أمامنا وقت/);
    assert.match(shared, /https:\/\/example\.test\/abc$/);
});

test('shows imminent and overdue deadlines without misleading days', async () => {
    assert.match((await shareReminder('2030-01-01 15:00')).shared, /بقي 3 ساعات/);
    assert.match((await shareReminder('2030-01-01 12:30')).shared, /بقي أقل من ساعة/);
    assert.match((await shareReminder('2030-01-01 12:00')).shared, /انقضى موعد الختمة/);
});

test('handles missing and invalid deadlines and translates deadline text', async () => {
    assert.match((await shareReminder(null)).shared, /لم يُحدد موعد للختمة/);
    const invalid = await shareReminder('bad date');
    assert.match(invalid.shared, /تعذر تحديد الوقت المتبقي/);
    assert.equal(invalid.errors.length, 1);
    assert.match((await shareReminder('2030-01-06 12:00', 'en')).shared, /5 days until the deadline/);
    assert.match((await shareReminder('2030-01-06 12:00', 'fr')).shared, /5 jours avant la date limite/);
});
