// Stand-ins for GNOME, for logic.js: only what extension.js uses, with a clock that the checks move themselves.
// Nothing here opens a window, a display or a program. A name that is missing here is an error, so a typing mistake shows.
const strict = (what, has) => new Proxy(has, {get(target, name) {
    if (typeof name === 'string' && !(name in target))
        throw new Error(`${what}.${name} does not exist`);
    return target[name];
}});

export const clock = {now: 1e6, timers: new Map(), last: 0};
export const seen = {notes: [], raised: 0, started: [], running: new Set(), handlers: new Set(), wrong: [], warnings: [], paper: 0};
export const world = {program: true, lines: () => [], goes: true};       // what claude-sidebar does

/** Let this many seconds pass. */
export async function pass(duration) {
    const settle = async () => { for (let i = 0; i < 40; i++) await null; };
    const end = clock.now + duration;
    await settle();
    for (;;) {
        const [id, timer] = [...clock.timers].sort(([, a], [, b]) => a.at - b.at)[0] ?? [];
        if (!timer || timer.at > end)
            break;
        clock.now = timer.at;
        timer.at += timer.every;
        if (!timer.run())
            clock.timers.delete(id);
        await settle();
    }
    clock.now = end;
}

// ---- what is on the screen

class Actor {
    constructor(...args) {
        this.children = [];
        this.signals = [];
        this.mapped = true;
        this._init(...args);
    }

    _init(properties = {}) {
        Object.assign(this, properties);
    }

    connect(name, run) { return this.signals.push([name, run]); }
    emit(name, ...args) { this.signals.filter(([it]) => it === name).forEach(([, run]) => run(this, ...args)); }
    add_child(child) { this.children.push(child); child.parent = this; }
    get_children() { return [...this.children]; }
    destroy_all_children() { this.get_children().forEach(child => child.destroy()); }
    add_style_class_name() {}
    grab_key_focus() { this.active = true; }

    destroy() {
        this.destroy_all_children();
        this.emit('destroy');
        if (this.parent)
            this.parent.children = this.parent.children.filter(child => child !== this);
    }
}

class Label extends Actor {
    _init(properties) {
        super._init(properties);
        this.clutter_text = {set: more => Object.assign(this, more)};
    }
}

/** Like the real one it is made lying down, and "vertical" does not change what it asks its children first. */
class BoxLayout extends Actor {
    _init(properties) {
        this.request_mode = 'width-for-height';
        super._init(properties);
    }
}

class DrawingArea extends Actor {
    get_context() { return strict('Cairo.Context', paper); }
    get_surface_size() { return [28, 28]; }
    queue_repaint() { this.vfunc_repaint(); }
}
const paper = {$dispose: () => seen.paper++};
for (const name of ['setSourceRGBA', 'setLineWidth', 'newPath', 'lineTo', 'moveTo', 'stroke', 'arc', 'fill', 'closePath', 'save', 'restore', 'scale', 'translate', 'rotate', 'rectangle', 'setLineCap', 'setLineJoin'])
    paper[name] = () => {};
export const Cairo = strict('Cairo', {LineCap: {ROUND: 1}, LineJoin: {ROUND: 1}});

export const settings = {
    enable_animations: true,
    handlers: new Map(),
    connect(name, run) { this.handlers.set(++clock.last, run); seen.handlers.add(clock.last); return clock.last; },
    disconnect(id) { this.handlers.delete(id) || seen.wrong.push('a handler was removed twice'); seen.handlers.delete(id); },
    animations(on) { this.enable_animations = on; this.handlers.forEach(run => run()); },
};
export const St = strict('St', {Label, BoxLayout, DrawingArea, Button: Actor, ScrollView: Actor, PolicyType: strict('St.PolicyType', {NEVER: 1}),
    Settings: {get: () => settings}, ThemeContext: {get_for_stage: () => ({scale_factor: 1})}});
export const Clutter = strict('Clutter', {ActorAlign: strict('Clutter.ActorAlign', {CENTER: 'center', FILL: 'fill'}),
    RequestMode: strict('Clutter.RequestMode', {HEIGHT_FOR_WIDTH: 'height-for-width', WIDTH_FOR_HEIGHT: 'width-for-height'})});
export const Pango = strict('Pango', {WrapMode: strict('Pango.WrapMode', {WORD_CHAR: 2}), EllipsizeMode: strict('Pango.EllipsizeMode', {NONE: 0})});
export const GObject = strict('GObject', {registerClass: it => it});
export const Meta = strict('Meta', {TabList: strict('Meta.TabList', {NORMAL_ALL: 1})});
export const Shell = strict('Shell', {AppSystem: {get_default: () => ({lookup_app: () => null})}});

// ---- time, files and programs

export const GLib = strict('GLib', {
    PRIORITY_DEFAULT: 0, SOURCE_REMOVE: false, SOURCE_CONTINUE: true, FileTest: strict('GLib.FileTest', {IS_EXECUTABLE: 8}),
    get_monotonic_time: () => clock.now * 1e6, get_home_dir: () => '/home/you', get_user_config_dir: () => '/home/you/.config',
    build_filenamev: parts => parts.join('/'), file_test: () => world.program, mkdir_with_parents: () => 0,
    timeout_add(_priority, ms, run) { clock.timers.set(++clock.last, {at: clock.now + ms / 1000, every: ms / 1000, run}); return clock.last; },
    timeout_add_seconds: (priority, s, run) => GLib.timeout_add(priority, s * 1000, run),
    source_remove: id => clock.timers.delete(id) || seen.wrong.push('a timer was removed twice'),
});

class Cancellable {
    stopped = false;
    waiting = new Set();
    is_cancelled() { return this.stopped; }
    cancel() { this.stopped = true; this.waiting.forEach(run => run()); }
}

/** claude-sidebar: "watch" gives its lines and then stays or stops, "go" takes a tenth of a second. */
class Subprocess {
    static new(command) {
        if (!world.program)
            throw new Error('No such file or directory');
        return new Subprocess(command[1]);
    }

    constructor(what) {
        seen.started.push([what, clock.now]);
        seen.running.add(this);
        this.lines = what === 'watch' ? world.lines().map(line => typeof line === 'string' ? line : JSON.stringify({claudes: line})) : [];
        this.stays = what === 'watch' && world.stays;
    }

    get_stdout_pipe() { return this; }
    say(claudes) { this.lines.push(JSON.stringify({claudes})); this.answer?.(); }
    end() { this.stays = false; this.answer?.(); }
    force_exit() { seen.running.delete(this); }

    wait_check_async(stop, done) {
        const finish = () => {
            stop?.waiting.delete(finish);
            seen.running.delete(this);
            done(this, 'result');
        };
        stop?.waiting.add(finish);
        this.ok = world.goes;
        GLib.timeout_add(0, 100, () => { if (stop?.waiting.has(finish)) finish(); return false; });
    }

    wait_check_finish() {
        if (!this.ok)
            throw new Error('Child process exited with code 1');
        return true;
    }
}

class DataInputStream {
    constructor({base_stream}) { this.program = base_stream; }

    read_line_async(_priority, stop, done) {
        const {program} = this, finish = result => {
            program.answer = null;
            stop.waiting.delete(cancelled);
            done(this, result);
        }, cancelled = () => finish(null);
        stop.waiting.add(cancelled);
        program.answer = () => {
            if (program.lines.length)
                finish([program.lines.shift()]);
            else if (!program.stays) {
                seen.running.delete(program);
                finish([null]);
            }
        };
        program.answer();
    }

    read_line_finish_utf8(result) {
        if (!result)
            throw new Error('Operation was cancelled');
        return result;
    }
}

const file = {load_contents() { throw new Error('No such file'); }, get_parent: () => ({get_path: () => '/home/you'}), replace_contents() {}};
export const Gio = strict('Gio', {Cancellable, Subprocess, DataInputStream, File: {new_for_path: () => file}, AppInfo: {get_all: () => []}, FileCreateFlags: strict('Gio.FileCreateFlags', {NONE: 0}),
    SubprocessFlags: strict('Gio.SubprocessFlags', {STDIN_PIPE: 1, STDOUT_PIPE: 2, STDOUT_SILENCE: 4, STDERR_SILENCE: 8})});

// ---- GNOME Shell itself

/** Whether you are there. As in mutter: an idle watch stays and fires each time, the other kind fires once and is gone. */
export const idle = {
    watches: new Map(),
    add_idle_watch(ms, run) { this.watches.set(++clock.last, {ms, run}); return clock.last; },
    add_user_active_watch(run) { this.watches.set(++clock.last, {run}); return clock.last; },
    remove_watch(id) { this.watches.delete(id) || seen.wrong.push('a watch was removed twice'); },
    away() { [...this.watches.values()].filter(({ms}) => ms).forEach(({run}) => run()); },
    back() {
        for (const [id, {ms, run}] of [...this.watches]) {
            if (!ms) {
                run();
                this.watches.delete(id);
            }
        }
    },
};

class PanelButton extends Actor {
    _init() {
        super._init();
        this.menu = {isOpen: false, box: new Actor(), addMenuItem() {}, connect: (_name, run) => { this.menu.told = run; },
            open() { this.isOpen = true; this.told(this, true); }, close() { this.isOpen = false; this.told(this, false); }};
    }
}
class MenuItem extends Actor { setOrnament() {} }
export const PanelMenu = strict('PanelMenu', {Button: PanelButton});
export const PopupMenu = strict('PopupMenu', {PopupBaseMenuItem: MenuItem, PopupMenuSection: class { actor = new Actor(); }, Ornament: strict('PopupMenu.Ornament', {HIDDEN: 1})});
export const Main = strict('Main', {panel: {addToStatusArea: (_name, _button, place, box) => { seen.placed = [place, box]; }},
    layoutManager: {getWorkAreaForMonitor: () => ({height: 1048}), primaryIndex: 0}, activateWindow: () => seen.raised++, notify: (...words) => seen.notes.push(words)});
export class Extension { uuid = 'claude-topbar'; }
globalThis.global = {stage: {}, backend: strict('global.backend', {get_core_idle_monitor: () => idle}),
    display: strict('global.display', {get_tab_list: () => [{get_wm_class: () => 'com.mitchellh.ghostty'}], get_current_time_roundtrip: () => 1})};
Date.now = () => clock.now * 1000;
export const console = {warn: words => seen.warnings.push(words)};
