// Checks for the wording and the drawing. Prints one line of JSON for each check.
// Needs no desktop. Run by without_desktop.py and run.py: gjs -m words.js FOLDER
import Cairo from 'cairo';
import GLib from 'gi://GLib';
import {LOOKS, PARTY, drawDancer} from '../extension/dancer.js';
import {age, cut, cutWords, groups, lookOf, nameOf, placeOf, sorted} from '../extension/words.js';

const record = (name, ok, more = '') => print(JSON.stringify([name, !!ok, `${more}`]));
const same = (name, got, wanted) => record(name, JSON.stringify(got) === JSON.stringify(wanted), `${JSON.stringify(got)} is not ${JSON.stringify(wanted)}`);
let id = 0;
const one = (state, window, since = 100, title = `About ${window}`) => ({id: `%${++id}`, state, window, title, session: 'alpha', since, say: '', here: false});
const texts = claudes => groups(claudes).map(({text}) => text);

same('one of each is named, and the working ones are counted', texts([one('work', 'a'), one('done', 'b'), one('needs', 'c'), one('work', 'd'), one('idle', 'e')]), ['Needs you: c', '2 working', 'Finished: b']);
same('several are counted', texts([one('needs', 'a'), one('needs', 'b'), one('done', 'c'), one('done', 'd')]), ['2 need you', '2 finished']);
same('"your turn" shows when there is nothing newer', texts([one('turn', 'a'), one('idle', 'b')]), ['Your turn: a']);
same('and as a number when there is', texts([one('turn', 'a'), one('work', 'b')]), ['1 working', 'Your turn: 1']);
same('without characters then', groups([one('turn', 'a'), one('work', 'b')]).map(g => !!g.quiet), [false, true]);
same('several are counted too', texts([one('turn', 'a'), one('turn', 'b')]), ['Your turn: 2']);
same('only idle ones', texts([one('idle', 'a')]), ['All quiet']);
same('none at all', texts([]), ['No Claude open']);
same('urgent first, then the longest wait, then the newest work', sorted([one('idle', 'i'), one('work', 'old', 10), one('work', 'new', 90), one('done', 'late', 90), one('done', 'early', 10), one('needs', 'n')]).map(c => c.window), ['n', 'early', 'late', 'new', 'old', 'i']);
same('a tab called claude goes by its title', [nameOf(one('work', 'claude', 1, 'Export')), placeOf(one('work', 'claude'))], ['Export', 'alpha']);
same('a card says session and tab, and shortens the session first', [placeOf(one('work', 'main')), placeOf({...one('work', 'a-tab-with-a-long-name-here'), session: 'a-long-session'})], ['alpha › main', 'a-lon… › a-tab-with-a-long-name-here']);
same('a short session leaves the tab more room', placeOf({...one('work', 'a-tab-with-a-very-long-name-here'), session: 'api'}), 'api › a-tab-with-a-very-long-name-h…');
record('and it never gets longer than there is room for', [1, 5, 9, 30, 60].every(s => [1, 9, 20, 30, 60].every(t => [...placeOf({...one('work', 'x'.repeat(t)), session: 'y'.repeat(s)})].length <= 36)));
same('long names are cut', cut('x'.repeat(40), 10), `${'x'.repeat(9)}…`);
same('an answer is not cut in the middle of a word', [cutWords('The export works now, so', 20), cutWords('short', 20), cutWords('x'.repeat(30), 10)], ['The export works…', 'short', `${'x'.repeat(9)}…`]);
same('nor in the middle of a sign, and not with a loose comma', [cutWords('✨'.repeat(30), 10), cutWords('One, two, three', 10)], [`${'✨'.repeat(9)}…`, 'One, two…']);
same('ages', [0, 990, 700, 1000 - 7200].map(s => age(s, 1000)), ['', 'now', '5m', '2h']);
same('a look stays with its tab', [lookOf({id: '%5'}), lookOf({id: '%5'}), lookOf({id: '%6'})], [1, 1, 2]);
same('without an id it still has a look: an error here would come back in every picture', lookOf({}), 0);

const SIZE = 48;
function pixels(options) {
    const paper = new Cairo.ImageSurface(Cairo.Format.ARGB32, SIZE, SIZE), cr = new Cairo.Context(paper);
    drawDancer(cr, SIZE, options);
    cr.$dispose();
    paper.flush();
    const file = GLib.build_filenamev([ARGV[0], 'frame.png']);
    paper.writeToPNG(file);
    return GLib.compute_checksum_for_data(GLib.ChecksumType.MD5, GLib.file_get_contents(file)[1]);
}
const empty = (() => {
    const file = GLib.build_filenamev([ARGV[0], 'empty.png']);
    new Cairo.ImageSurface(Cairo.Format.ARGB32, SIZE, SIZE).writeToPNG(file);
    return GLib.compute_checksum_for_data(GLib.ChecksumType.MD5, GLib.file_get_contents(file)[1]);
})();
const frames = options => new Set(Array.from({length: 8}, (_, i) => pixels({beat: i / 8 + .06, t: i / 7, age: i / 8, ...options})));
let drawn = true, moving = true;
for (let look = 0; look < LOOKS; look++) {
    for (const options of [0, 1, 2, 3].map(move => ({state: 'work', move})).concat([{state: 'needs'}, {state: 'done'}])) {
        const found = frames({look, ...options});
        drawn &&= !found.has(empty);
        moving &&= found.size >= 6;
    }
}
record('every move draws something with every look', drawn);
record('every move really moves', moving);
same('an idle one, a finished one and one whose turn it is stand still', ['idle', 'turn', 'done'].map(state => frames({state, age: PARTY + 1}).size), [1, 1, 1]);
same('every look and state is different', new Set(['needs', 'work', 'done', 'turn', 'idle'].flatMap(state => [0, 1, 2, 3].map(look => pixels({state, look})))).size, 20);
