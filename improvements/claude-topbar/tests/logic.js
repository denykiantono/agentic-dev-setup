// Runs the real extension.js against stand_ins.js, without a desktop. Prints one line of JSON for each check.
// Run by without_desktop.py, which first puts the files together in a temporary folder.
import {Clutter, clock, idle, pass, seen, settings, world} from './stand_ins.js';
import ClaudeTopbar from './extension.js';

const say = globalThis.print ?? console.log;
const record = (name, ok, more = '') => say(JSON.stringify([name, !!ok, `${more}`]));
const same = (name, got, wanted) => record(name, JSON.stringify(got) === JSON.stringify(wanted), `${JSON.stringify(got)} is not ${JSON.stringify(wanted)}`);
const {warnings} = seen;

const ago = s => Math.floor(clock.now) - s;
const one = (id, state, window, more = {}) => ({id: `%${id}`, state, window, title: `About ${window}`, session: 'webshop', since: ago(600), say: '', here: false, ...more});
const top = new ClaudeTopbar();
const start = async (...lines) => {
    Object.assign(world, {lines: () => lines, stays: true, program: true, goes: true});
    top.enable();
    await pass(.5);
};
const bar = () => top._indicator.accessible_name.replace('Claude: ', '');
const crews = () => top._indicator._bar.children.map(group => group.children[0].children.length);
const cards = () => top._indicator._cards.children;
const words = actor => actor.children.length ? actor.children.map(words).flat() : actor.text === undefined ? [] : [actor.text];
const left = () => [clock.timers.size, idle.watches.size, seen.handlers.size, seen.running.size];
const update = async claudes => { top._list.say(claudes); await pass(.05); };

// ---- the bar

await start([one(1, 'work', 'export'), one(2, 'turn', 'login'), one(3, 'turn', 'search')]);
same('it sits next to the clock', seen.placed, [1, 'center']);
same('while one works, the bar still says who waits for you', bar(), '1 working, Your turn: 2');
same('and those are only words, without characters', crews(), [1, 0]);
await update([one(2, 'turn', 'login'), one(3, 'turn', 'search')]);
same('with nothing newer they get their characters', [bar(), crews()], ['Your turn: 2', [2]]);
same('and then nothing runs', clock.timers.size, 0);
await update([one(1, 'needs', 'a'), one(2, 'work', 'b'), one(3, 'work', 'c'), one(4, 'done', 'd'), one(5, 'turn', 'e'), one(6, 'idle', 'f')]);
same('one of everything', [bar(), crews()], ['Needs you: a, 2 working, Finished: d, Your turn: 1', [1, 2, 1, 0]]);
await update(Array.from({length: 20}, (_, i) => one(i, ['work', 'needs'][i % 2], `tab${i}`)));
same('five characters in a group at most', [bar(), crews()], ['10 need you, 10 working', [5, 5]]);

// ---- celebrating

const parties = () => [...top._stage._finished.keys()];
await update([one(1, 'work', 'export'), one(2, 'work', 'login')]);
await update([one(1, 'done', 'export', {since: ago(1)}), one(2, 'work', 'login')]);
same('one that finishes now celebrates', parties(), ['%1']);
await update([one(1, 'done', 'export', {since: ago(1)}), one(2, 'done', 'login', {since: ago(3600)})]);
same('an answer of an hour ago does not, for example after a restart', parties(), ['%1']);
await pass(4);
same('after the party nothing runs', clock.timers.size, 0);

// ---- the cards

const long = 'The export works now. I added a button to the orders page and three checks, and all of them pass on the test server and here. ';
await update([one(1, 'needs', 'alerts', {say: long.repeat(3)}), one(2, 'done', 'export', {say: long.repeat(3), title: 'A title that is so long that it needs two lines in the list'}),
    one(3, 'turn', 'login', {say: 'Short.', here: true}), one(4, 'work', 'claude'), one(5, 'idle', 'notes', {since: ago(7200)})]);
top._indicator.menu.open();
same('the list has everybody, most urgent first', cards().map(card => card.accessible_name),
    ['Needs you: About alerts', 'Finished: A title that is so long that it needs two lines in the list', 'Your turn: About login', 'Working: About claude', 'Idle: About notes']);
const texts = cards().map(words);
same('a card says what, the answer, where, the status and since when', texts[1].filter((_, i) => i !== 1), ['A title that is so long that it needs two lines in the list', 'webshop › export', 'Finished', '10m']);
same('where you are, "here" takes the place of the time', texts[2], ['About login', 'Short.', 'webshop › login', 'Your turn', 'here']);
record('a question gets three lines, an answer two', texts[0][1].length > 100 && texts[0][1].length <= 140 && texts[1][1].length > 60 && texts[1][1].length <= 92, `${texts[0][1].length}, ${texts[1][1].length}`);
record('and both stop after a whole word', [texts[0][1], texts[1][1]].every(it => it.endsWith('…') && long.repeat(3).startsWith(it.slice(0, -1)) && /[\s.,]/.test(long.repeat(3)[it.length - 1])), texts[0][1]);

/** How far the last line of a card sticks out, with the arithmetic of GNOME 46 (clutter-actor.c, clutter_actor_adjust_allocation):
 *  a centred box gets the height it asks for, and in the wrong mode it asks as if nothing were wrapped. */
const LINE = 18, WIDTH = 392, LETTER = 7.4, DANCER = 52;
const lines = (text, width) => Math.ceil(text.length * LETTER / width);
const height = (body, wraps) => body.children.reduce((sum, child) => sum + LINE * (wraps && child.line_wrap ? lines(child.text, WIDTH) : 1), 4);
const sticksOut = body => {
    const real = height(body, true), room = Math.max(real, DANCER);
    const box = body.y_align !== Clutter.ActorAlign.CENTER ? room : height(body, body.request_mode === Clutter.RequestMode.HEIGHT_FOR_WIDTH);
    return Math.max(0, (room - box) / 2 + real - room);
};
const bodies = cards().filter(card => card.style_class.includes('card')).map(card => card.children[1]);
same('the last line of every card is inside its card', bodies.map(sticksOut), [0, 0, 0, 0]);
bodies[0].request_mode = Clutter.RequestMode.WIDTH_FOR_HEIGHT;
record('and this check would notice if it were not', sticksOut(bodies[0]) > 10, sticksOut(bodies[0]));

// ---- going to one

cards()[1].emit('activate');
await pass(1);
same('a click closes the list, shows Ghostty and says nothing', [top._indicator.menu.isOpen, seen.raised, seen.notes.length], [false, 1, 0]);
world.goes = false;
top._indicator.menu.open();
cards()[1].emit('activate');
await pass(1);
same('a click that fails says so', [seen.raised, seen.notes.map(([title]) => title)], [2, ['That Claude could not be opened']]);
top._indicator.menu.open();
cards()[1].emit('activate');
top.disable();
await pass(10);
same('switched off or locked before it is there: no window jumps up and nothing is said', [seen.raised, seen.notes.length], [2, 1]);
same('and nothing is left running', left(), [0, 0, 0, 0]);

// ---- nobody there

await start([one(1, 'work', 'export')]);
const beat = () => top._stage.beat;
let before = beat();
await pass(2);
record('they dance while you are there', beat() > before + 2 && clock.timers.size === 1, beat() - before);
idle.away();
await pass(1);
same('after a while without mouse or keyboard they stand still and the timer stops', [top._stage.still, clock.timers.size], [true, 0]);
before = beat();
idle.away();
await update([one(1, 'work', 'export'), one(2, 'work', 'login')]);
await pass(600);
same('also when the list changes, and the words stay right', [beat() === before, clock.timers.size, bar(), idle.watches.size], [true, 0, '2 working', 2]);
idle.back();
await pass(1);
record('they start again when you are back', !top._stage.still && clock.timers.size === 1 && beat() > before, beat() - before);
idle.away();
await pass(1);
same('and it works a second time', [top._stage.still, clock.timers.size], [true, 0]);
idle.back();
settings.animations(false);
await pass(1);
same('with animations switched off in GNOME they stand still when you are back', [top._stage.still, clock.timers.size], [true, 0]);
idle.away();
settings.animations(true);
await pass(1);
same('and switching them on while nobody is there starts nothing', clock.timers.size, 0);
top.disable();
same('switched off while nobody is there, nothing is left', left(), [0, 0, 0, 0]);

// ---- when the list cannot be read

const tries = () => seen.started.filter(([what]) => what === 'watch').length;
await start([one(1, 'work', 'export')]);
await pass(60);
world.lines = () => [[one(1, 'work', 'export'), one(2, 'work', 'login')]];
top._list.end();
await pass(.5);
same('when it stops once, after an update, the bar stays as it was', bar(), '1 working');
await pass(2);
same('and two seconds later it is read again', bar(), '2 working');
await pass(60);
Object.assign(world, {lines: () => [], stays: false});
let count = tries();
top._list.end();
await pass(3);
same('one failure is not worth a message', bar(), '2 working');
await pass(597);
same('after three it says so instead of showing an old list', bar(), 'Cannot read the list');
record('and it tries less often', tries() - count > 15 && tries() - count < 25, tries() - count);
top._indicator.menu.open();
same('the open list says it too', cards().map(words), [['Cannot read the list. It is tried again by itself.']]);
Object.assign(world, {lines: () => [[one(1, 'needs', 'alerts')]], stays: true});
await pass(31);
same('and it is back by itself', [bar(), cards().length], ['Needs you: alerts', 1]);
await update([]);
same('without a Claude the list says that', cards().map(words), [['No Claude is open']]);
Object.assign(world, {lines: () => [], stays: false});
top._list.end();
await pass(20);
same('a new failure shows it again', bar(), 'Cannot read the list');
top.disable();
count = tries();
top.enable();
await pass(2.5);
same('after locking and unlocking the screen it tries again soon', tries() - count, 2);
top.disable();
Object.assign(world, {program: false});
warnings.length = 0;
top.enable();
await pass(1);
same('without claude-sidebar it says that at once', bar(), 'claude-sidebar is not installed');
await pass(599);
record('and does not fill the log', warnings.length < 25, warnings.length);
top.disable();
Object.assign(world, {program: true, stays: false, lines: () => ['claude-sidebar: how to use it']});
top.enable();
await pass(1);
same('with one that is too old too', bar(), 'claude-sidebar is too old');
top.disable();

// ---- lines that are not as they should be

for (const line of ['null', '{}', '{"claudes": [null]}', '{"claudes": 5}', '{"claudes": [{"id": "%1", "state": "work", "window": "a", "title": 5}', '']) {
    warnings.length = 0;
    await start(line);
    await pass(599);
    record(`600 seconds of ${line || 'an empty line'}: few messages in the log, and no timer that keeps running`, warnings.length < 25 && clock.timers.size <= 1, `${warnings.length}, ${clock.timers.size}`);
    top.disable();
}
warnings.length = 0;
const {id: _id, ...nameless} = one(1, 'work', 'export');
await start([nameless]);
await pass(2);
same('one without an id is drawn too, instead of an error in every picture', [bar(), crews(), warnings], ['1 working', [1], []]);
await update(Array.from({length: 40}, (_, i) => one(i, ['needs', 'done', 'turn', 'work', 'idle'][i % 5], '', {title: '', session: ''})));
top._indicator.menu.open();
await pass(2);
same('forty without a name are all in the list', [cards().length, warnings], [40, []]);
top.disable();
same('and nothing is left of them', left(), [0, 0, 0, 0]);

// ---- on and off, as when you lock and unlock the screen

for (let i = 0; i < 20; i++) {
    await start([one(1, 'work', 'export'), one(2, 'needs', 'alerts')]);
    if (i % 2)
        idle.away();
    top.disable();
    await pass(i % 3);
}
same('twenty times on and off leaves nothing behind', left(), [0, 0, 0, 0]);
top.disable();
same('switching off twice is no problem', left(), [0, 0, 0, 0]);
same('nothing was cleaned up twice', seen.wrong, []);
record('every drawing was closed', seen.paper > 100, seen.paper);
