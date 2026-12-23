// What the bar and the list say. Plain JavaScript, so the checks can run it without a desktop.
import {LOOKS} from './dancer.js';

export const WORD = {needs: 'Needs you', done: 'Finished', turn: 'Your turn', work: 'Working', idle: 'Idle'};
const ORDER = ['needs', 'done', 'turn', 'work', 'idle'];
const WAITING = ['needs', 'done', 'turn'];

export const cut = (text, most) => [...text].length > most ? `${[...text].slice(0, most - 1).join('').trimEnd()}…` : text;

/** Whether the tab is just called after the program, which says nothing. */
const plain = ({window}) => !window || /^(claude|node|zsh|bash|fish|sh|\d+(\.\d+)*)$/i.test(window);

/** The name of its tab, or what it is about if that says nothing. */
export const nameOf = claude => cut((plain(claude) ? claude.title : claude.window) || claude.window || 'Claude', 32);

/** Where it is, for a card that already shows what it is about. */
export const placeOf = claude => cut(plain(claude) ? claude.session : claude.window, 32);

/** The same tab keeps the same look for as long as it is open. */
export const lookOf = claude => (parseInt(claude.id.replace(/\D/g, ''), 10) || 0) % LOOKS;

export function age(since, now) {
    const s = Math.max(0, now - since);
    return !since ? '' : s < 60 ? 'now' : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h` : `${Math.floor(s / 86400)}d`;
}

/** Most urgent first; whoever waits longest first, and the newest first among the others. */
export function sorted(claudes) {
    return [...claudes].sort((a, b) => ORDER.indexOf(a.state) - ORDER.indexOf(b.state) ||
        (a.since - b.since) * (WAITING.includes(a.state) ? 1 : -1));
}

/** The groups in the bar: whose characters to show, and the words next to them. */
export function groups(claudes) {
    const all = sorted(claudes), found = [];
    const add = (state, words) => {
        const who = all.filter(claude => claude.state === state);
        if (who.length)
            found.push({state, who, text: words(who.length, nameOf(who[0]))});
    };
    add('needs', (n, name) => n === 1 ? `Needs you: ${name}` : `${n} need you`);
    add('work', n => `${n} working`);
    add('done', (n, name) => n === 1 ? `Finished: ${name}` : `${n} finished`);
    if (!found.length)                  // nothing new, but they still wait for an answer
        add('turn', (n, name) => n === 1 ? `Your turn: ${name}` : `${n} your turn`);
    if (!found.length)
        found.push({state: 'idle', who: [all[0] ?? {id: '0', state: 'idle'}], text: all.length ? 'All quiet' : 'No Claude open'});
    return found;
}
