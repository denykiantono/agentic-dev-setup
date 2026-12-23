// Claude in the top bar. claude-sidebar knows what every Claude does; this only shows it, and asks claude-sidebar to go to one.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {PARTY, drawDancer} from './dancer.js';
import {WORD, age, cutWords, groups, lookOf, nameOf, placeOf, sorted} from './words.js';

const FRAMES = 12;                                  // a second, and only while something moves
const TEMPO = {calm: 1.05, lively: 1.9};            // beats a second
const CROWD = 5;                                    // characters in one group of the bar; the words give the real number
const GHOSTTY = /ghostty/i;
const AWAY = 5 * 60 * 1000;                         // after five minutes without mouse or keyboard they stand still, until you are back
const NEWS = 30;                                    // seconds; what finished longer ago, for example before a restart, is not celebrated
const SAY = {needs: 140, done: 92, turn: 92};       // letters of the question or answer in a card: three lines or two
const seconds = () => GLib.get_monotonic_time() / 1e6;

const Dancer = GObject.registerClass(
class ClaudeDancer extends St.DrawingArea {
    _init(stage, claude, place, big = false) {
        super._init({style_class: big ? 'claude-topbar-big' : 'claude-topbar-small', y_align: Clutter.ActorAlign.CENTER});
        this._stage = stage;
        this._claude = claude;
        this._place = place;                        // in a group they follow each other, just behind the beat
        stage.dancers.add(this);
        this.connect('destroy', () => stage.dancers.delete(this));
    }

    get moves() {
        const {state} = this._claude;
        return state === 'work' || state === 'needs' || (state === 'done' && this._stage.since(this._claude) < PARTY + .2);
    }

    vfunc_repaint() {
        const cr = this.get_context(), [width, height] = this.get_surface_size();
        const {state} = this._claude, look = lookOf(this._claude), stage = this._stage;
        drawDancer(cr, Math.min(width, height), stage.still ? {state, look}
            : {state, look, beat: Math.max(0, stage.beat - this._place * .14), t: stage.time, age: stage.since(this._claude)});
        cr.$dispose();
    }
});

/** Keeps the beat for every character, and stops when nobody moves. */
class Stage {
    constructor(dance) {
        this.dancers = new Set();
        this.dance = dance;
        this.beat = 0;
        this.time = seconds();
        this._finished = new Map();
        this._timer = 0;
        this._settings = St.Settings.get();
        this._watching = this._settings.connect('notify::enable-animations', () => this.wake());
        this._idle = global.backend.get_core_idle_monitor();
        this._back = 0;
        this._leaving = this._idle.add_idle_watch(AWAY, () => {
            if (this._back)                         // an app that kept the screen awake just stopped
                return;
            this._back = this._idle.add_user_active_watch(() => {       // it fires once and GNOME removes it; the other one stays
                this._back = 0;
                this.wake();
            });
            this.wake();
        });
    }

    get still() {
        return this._back > 0 || !this._settings.enable_animations;
    }

    finished(id) {
        this._finished.set(id, seconds());
    }

    forget(open) {
        for (const id of this._finished.keys()) {
            if (!open.has(id))
                this._finished.delete(id);
        }
    }

    since({id}) {
        return this.time - (this._finished.get(id) ?? -Infinity);
    }

    wake() {
        this.dancers.forEach(dancer => dancer.queue_repaint());
        if (!this._timer && !this.still) {
            this.time = seconds();
            this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 1000 / FRAMES, () => this._step());
        }
    }

    _step() {
        const now = seconds();
        this.beat += Math.min(.5, now - this.time) * TEMPO[this.dance];
        this.time = now;
        let busy = false;
        for (const dancer of this.dancers) {
            if (dancer.moves) {
                busy = true;
                if (dancer.mapped)                  // not behind a fullscreen window
                    dancer.queue_repaint();
            }
        }
        if (busy && !this.still)
            return GLib.SOURCE_CONTINUE;
        this._timer = 0;
        return GLib.SOURCE_REMOVE;
    }

    destroy() {
        this._settings.disconnect(this._watching);
        this._idle.remove_watch(this._leaving);
        if (this._back)
            this._idle.remove_watch(this._back);
        this._back = 0;
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
        this.dancers.clear();
    }
}

const label = (text, style, more = {}) => new St.Label({text, style_class: style, y_align: Clutter.ActorAlign.CENTER, ...more});

const Indicator = GObject.registerClass(
class ClaudeTopbar extends PanelMenu.Button {
    _init(stage, open, setDance) {
        super._init(.5, 'Claude');
        this._stage = stage;
        this._open = open;
        this._setDance = setDance;
        this._claudes = [];
        this._shown = '';
        this._bar = new St.BoxLayout({style_class: 'claude-topbar-bar'});
        this.add_child(this._bar);

        this.menu.box.add_style_class_name('claude-topbar-menu');
        this._cards = new St.BoxLayout({vertical: true, style_class: 'claude-topbar-cards', x_expand: true});
        this._scroll = new St.ScrollView({child: this._cards, hscrollbar_policy: St.PolicyType.NEVER, x_expand: true});
        const holder = new PopupMenu.PopupMenuSection();
        holder.actor.add_child(this._scroll);
        this.menu.addMenuItem(holder);
        this.menu.addMenuItem(this._danceRow());
        this.menu.connect('open-state-changed', (_menu, isOpen) => isOpen ? this._fill() : this._empty());
        this.show([]);
    }

    /** Show this list, in the bar and in the open menu. */
    show(claudes, problem = '') {
        this._claudes = claudes;
        this._problem = problem;
        const parts = problem ? [{state: 'idle', who: [{id: '0', state: 'idle'}], text: problem}] : groups(claudes);
        const now = JSON.stringify(parts.map(({text, who}) => [text, who.map(({id, state}) => [id, state])]));
        if (now !== this._shown) {
            this._shown = now;
            this._bar.destroy_all_children();
            for (const {state, who, text, quiet} of parts) {
                const group = new St.BoxLayout({style_class: 'claude-topbar-group'});
                const crew = new St.BoxLayout();
                who.slice(0, quiet ? 0 : CROWD).forEach((claude, i) => crew.add_child(new Dancer(this._stage, claude, i)));
                group.add_child(crew);
                group.add_child(label(text, `claude-topbar-word claude-topbar-${state}`));
                this._bar.add_child(group);
            }
            this.accessible_name = `Claude: ${parts.map(({text}) => text).join(', ')}`;
        }
        if (this.menu.isOpen)
            this._fill();
        this._stage.wake();
    }

    _empty() {
        this._cards.destroy_all_children();
    }

    _fill() {
        const chosen = this._cards.get_children().find(card => card.active)?.claude;
        this._empty();
        const area = Main.layoutManager.getWorkAreaForMonitor(Main.layoutManager.primaryIndex);
        this._scroll.style = `max-height: ${Math.floor(area.height * .8 / St.ThemeContext.get_for_stage(global.stage).scale_factor)}px;`;
        for (const [i, claude] of sorted(this._claudes).entries()) {
            const card = claude.state === 'idle' ? this._line(claude) : this._card(claude, i);
            card.claude = claude.id;
            card.connect('activate', () => {
                this.menu.close();
                this._open(claude.id);
            });
            this._cards.add_child(card);
            if (claude.id === chosen)
                card.grab_key_focus();
        }
        if (!this._claudes.length)
            this._cards.add_child(label(this._problem ? `${this._problem}. It is tried again by itself.` : 'No Claude is open', 'claude-topbar-none'));
        this._stage.wake();
    }

    _item(style) {
        const item = new PopupMenu.PopupBaseMenuItem({style_class: style});
        item.setOrnament(PopupMenu.Ornament.HIDDEN);
        return item;
    }

    /** A Claude that is busy or waits for you. */
    _card(claude, place) {
        const {state} = claude, item = this._item(`claude-topbar-card claude-topbar-card-${state}`);
        const body = new St.BoxLayout({vertical: true, x_expand: true, y_align: Clutter.ActorAlign.CENTER});
        // GNOME centres an upright box as if none of its text were wrapped, which pushes the last line out of the card.
        // This makes it ask for the height at its real width.
        body.request_mode = Clutter.RequestMode.HEIGHT_FOR_WIDTH;
        const wrapped = (text, style) => {
            const words = label(text, style);
            words.clutter_text.set({line_wrap: true, line_wrap_mode: Pango.WrapMode.WORD_CHAR, ellipsize: Pango.EllipsizeMode.NONE});
            return words;
        };
        body.add_child(wrapped(cutWords(claude.title, 90), 'claude-topbar-title'));
        if (claude.say)
            body.add_child(wrapped(cutWords(claude.say, SAY[state] ?? 92), `claude-topbar-say claude-topbar-say-${state}`));
        const foot = new St.BoxLayout({style_class: 'claude-topbar-foot'});
        foot.add_child(label(placeOf(claude), 'claude-topbar-dim', {x_expand: true}));
        foot.add_child(label(WORD[state], `claude-topbar-status-${state}`));
        foot.add_child(claude.here ? label('here', 'claude-topbar-here') : label(age(claude.since, Date.now() / 1000), 'claude-topbar-dim'));
        body.add_child(foot);
        item.add_child(new Dancer(this._stage, claude, place, true));
        item.add_child(body);
        item.accessible_name = `${WORD[state]}: ${claude.title}`;
        return item;
    }

    /** An idle one takes a single quiet line. */
    _line(claude) {
        const item = this._item('claude-topbar-line');
        item.add_child(label(nameOf(claude), 'claude-topbar-dim', {x_expand: true}));
        item.add_child(label(`${WORD.idle} ${age(claude.since, Date.now() / 1000)}`.trim(), 'claude-topbar-dim'));
        if (claude.here)
            item.add_child(label('here', 'claude-topbar-here'));
        item.accessible_name = `${WORD.idle}: ${claude.title}`;
        return item;
    }

    _danceRow() {
        const item = new PopupMenu.PopupBaseMenuItem({reactive: false, can_focus: false, style_class: 'claude-topbar-dance'});
        item.setOrnament(PopupMenu.Ornament.HIDDEN);
        item.add_child(label('Dance', 'claude-topbar-dim', {x_expand: true}));
        this.tempo = {};
        for (const [name, text] of [['calm', 'Calm'], ['lively', 'Lively']]) {
            const button = new St.Button({label: text, style_class: 'claude-topbar-tempo', can_focus: true, toggle_mode: true, checked: this._stage.dance === name});
            button.connect('clicked', () => {
                this._setDance(name);
                for (const [other, it] of Object.entries(this.tempo))
                    it.checked = other === name;
            });
            this.tempo[name] = button;
            item.add_child(button);
        }
        return item;
    }
});

export default class ClaudeTopbarExtension extends Extension {
    enable() {
        this._program = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'claude-sidebar']);
        this._choice = Gio.File.new_for_path(GLib.build_filenamev([GLib.get_user_config_dir(), 'claude-topbar', 'dance']));
        this._known = null;
        this._failed = 0;
        this._stage = new Stage(this._readDance());
        this._indicator = new Indicator(this._stage, id => this._go(id), dance => this._saveDance(dance));
        Main.panel.addToStatusArea(this.uuid, this._indicator, 1, 'center');
        this._stop = new Gio.Cancellable();
        this._watch();
    }

    disable() {
        this._stop?.cancel();
        this._stop = null;
        this._list?.force_exit();
        this._list = null;
        if (this._again)
            GLib.source_remove(this._again);
        this._again = 0;
        this._indicator?.destroy();
        this._indicator = null;
        this._stage?.destroy();
        this._stage = null;
        this._known = null;
    }

    // ---- calm or lively

    _readDance() {
        try {
            const name = new TextDecoder().decode(this._choice.load_contents(null)[1]).trim();
            return name in TEMPO ? name : 'lively';
        } catch {
            return 'lively';
        }
    }

    _saveDance(name) {
        this._stage.dance = name;
        try {
            GLib.mkdir_with_parents(this._choice.get_parent().get_path(), 0o755);
            this._choice.replace_contents(`${name}\n`, null, false, Gio.FileCreateFlags.NONE, null);
        } catch (error) {
            console.warn(`claude-topbar: could not save the dance: ${error.message}`);
        }
    }

    // ---- the list

    /** Read the list for as long as claude-sidebar gives it. When that stops, for example after an update, start again. */
    async _watch() {
        const stop = this._stop, started = seconds();
        let problem = '';
        try {
            const list = Gio.Subprocess.new([this._program, 'watch'],
                Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
            this._list = list;
            const lines = new Gio.DataInputStream({base_stream: list.get_stdout_pipe(), close_base_stream: true});
            for (;;) {
                const line = await new Promise((resolve, reject) =>
                    lines.read_line_async(GLib.PRIORITY_DEFAULT, stop, (_lines, result) => {
                        try {
                            resolve(lines.read_line_finish_utf8(result)[0]);
                        } catch (error) {
                            reject(error);
                        }
                    }));
                if (stop.is_cancelled())
                    return;
                if (line === null)
                    break;
                this._update(JSON.parse(line).claudes);
            }
        } catch (error) {
            if (stop.is_cancelled())
                return;
            console.warn(`claude-topbar: ${error.message}`);
            this._list?.force_exit();
            if (!GLib.file_test(this._program, GLib.FileTest.IS_EXECUTABLE))
                problem = 'claude-sidebar is not installed';
            else if (error instanceof SyntaxError)  // it printed its help, because it does not know "watch"
                problem = 'claude-sidebar is too old';
        }
        this._list = null;
        // Stopping once is normal, after an update. Again and again is not: then do not keep showing an old list, and try less often.
        this._failed = !problem && seconds() - started > 10 ? 0 : this._failed + 1;
        if (problem || this._failed >= 3)
            this._indicator.show([], problem || 'Cannot read the list');
        this._again = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, this._failed < 3 ? 2 : 30, () => {
            this._again = 0;
            this._watch();
            return GLib.SOURCE_REMOVE;
        });
    }

    _update(claudes) {
        for (const {id, state, since} of claudes) {
            const before = this._known?.get(id);
            if (state === 'done' && Date.now() / 1000 - since < NEWS && before && (before.state !== 'done' || before.since !== since))
                this._stage.finished(id);
        }
        this._known = new Map(claudes.map(claude => [claude.id, claude]));
        this._stage.forget(this._known);
        this._indicator.show(claudes);
    }

    // ---- going to one

    /** Let tmux switch to this Claude, and bring Ghostty to the front. */
    _go(id) {
        const stop = this._stop;
        const window = () => global.display.get_tab_list(Meta.TabList.NORMAL_ALL, null).find(w => GHOSTTY.test(w.get_wm_class() ?? ''));
        const raise = () => {
            const found = window();
            if (found)
                Main.activateWindow(found, global.display.get_current_time_roundtrip());
        };
        const failed = () => Main.notify('That Claude could not be opened', 'Its tab may just have been closed, or no Ghostty window shows your tabs.');
        if (!window()) {                            // claude-sidebar waits until it has opened
            const info = Gio.AppInfo.get_all().find(app => GHOSTTY.test(app.get_id() ?? ''));
            Shell.AppSystem.get_default().lookup_app(info?.get_id() ?? '')?.activate();
        }
        try {
            const going = Gio.Subprocess.new([this._program, 'go', id], Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE);
            going.wait_check_async(stop, (_going, result) => {
                if (stop.is_cancelled())            // switched off or locked in the meantime
                    return;
                try {
                    going.wait_check_finish(result);
                } catch {
                    failed();
                }
                raise();
            });
        } catch (error) {
            console.warn(`claude-topbar: ${error.message}`);
            failed();
            raise();
        }
    }
}
