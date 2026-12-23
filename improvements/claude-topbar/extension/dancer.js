// The little characters: plain shapes in a box of 24 by 24, with the floor at 22. Nothing here knows about GNOME Shell,
// so the checks can draw them too.
import Cairo from 'cairo';

const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);
const TEXT = rgb('#cdd6f4'), DARK = rgb('#181825'), YELLOW = rgb('#f9e2af');
const PAPER = [YELLOW, rgb('#f5c2e7'), rgb('#94e2d5'), rgb('#fab387')];
const BODY = {needs: rgb('#fab387'), work: rgb('#cba6f7'), done: rgb('#a6e3a1'), turn: rgb('#94e2d5'), idle: rgb('#7f849c')};

export const LOOKS = 4;                 // hair, headphones, cap, antenna
export const PARTY = 1.9;               // seconds that one celebrates when it finishes
const PI = Math.PI;

/** Where everything is at this moment. beat counts dance beats, t seconds, age the seconds since it finished. */
function pose({state, beat, t, age, move}) {
    const s = Math.sin(PI * beat), p = Math.abs(s);
    const at = {x: 0, y: 0, tilt: 0, wide: 1, tall: 1, left: .7, right: .7, footL: [9.4, 22], footR: [14.6, 22],
        eyes: 'open', mouth: 'smile', back: false, turn: 0, reach: 1, wave: false};
    const lift = by => { at.footL[1] -= by; at.footR[1] -= by; };
    if (state === 'work') {
        at.mouth = 'open';
        switch (move ?? Math.floor(beat / 4) % 4) {
        case 0:                         // bounce
            Object.assign(at, {y: -2.2 * p, tall: 1 - .1 * (1 - p), wide: 1 + .08 * (1 - p), left: 1.7 + 1.1 * s, right: 1.7 - 1.1 * s});
            lift(Math.max(0, p - .4) * 2.4);
            break;
        case 1:                         // sway
            Object.assign(at, {x: 2.1 * s, tilt: .2 * s, left: 2.55 - .45 * s, right: 2.55 + .45 * s});
            (s > 0 ? at.footL : at.footR)[1] -= 1.4 * p;
            break;
        case 2: {                       // kick
            Object.assign(at, {x: -.9 * s, y: -.9 * p, left: 1.25, right: 1.25});
            const foot = s > 0 ? at.footR : at.footL;
            foot[0] += 3.2 * s;
            foot[1] -= 3 * p;
            break;
        }
        case 3: {                       // spin: the body stays round and the face travels around it
            const c = Math.cos(PI * beat), apart = 1.2 + 1.4 * Math.abs(c);
            Object.assign(at, {y: -1.2 * p, turn: s, back: c < .05, reach: .45 + .55 * Math.abs(c), left: 1.9, right: 1.9});
            at.footL[0] = 12 - apart;
            at.footR[0] = 12 + apart;
        }
        }
    } else if (state === 'needs') {     // two hops, a short rest, and always waving
        const n = t * 1.8, hop = Math.floor(n) % 4 < 2 ? Math.abs(Math.sin(PI * n)) : 0;
        Object.assign(at, {y: -3.2 * hop, left: .8, right: 2.15 + .5 * Math.sin(t * 13), wave: true, mouth: 'o'});
        lift(3 * hop);
    } else if (state === 'done' && age < PARTY) {
        const hop = Math.abs(Math.sin(PI * age * 1.7)) * (1 - age / 2.2);
        Object.assign(at, {y: -3.4 * hop, left: 2.6, right: 2.6, mouth: 'open'});
        lift(3 * hop);
    } else if (state === 'idle') {      // sits down and sleeps
        Object.assign(at, {y: 2.6, left: .5, right: .5, footL: [7.6, 22], footR: [16.4, 22], eyes: 'shut', mouth: ''});
    }
    return at;
}

/** Draw one character of this size. look chooses what makes it recognisable. */
export function drawDancer(cr, size, {state, look = 0, beat = .25, t = .25, age = Infinity, move}) {
    const at = pose({state, beat, t, age, move}), body = BODY[state] ?? BODY.idle;
    const line = (width, colour, points) => {
        cr.setSourceRGBA(...colour, 1);
        cr.setLineWidth(width);
        cr.newPath();
        points.forEach((q, i) => i ? cr.lineTo(...q) : cr.moveTo(...q));
        cr.stroke();
    };
    const dot = (x, y, r, colour, from = 0, to = 2 * PI) => {
        cr.setSourceRGBA(...colour, 1);
        cr.newPath();
        cr.arc(x, y, r, from, to);
        cr.fill();
    };
    const block = (x, y, w, h, r, colour) => {
        cr.setSourceRGBA(...colour, 1);
        cr.newPath();
        cr.arc(x + w - r, y + r, r, -PI / 2, 0);
        cr.arc(x + w - r, y + h - r, r, 0, PI / 2);
        cr.arc(x + r, y + h - r, r, PI / 2, PI);
        cr.arc(x + r, y + r, r, PI, 1.5 * PI);
        cr.closePath();
        cr.fill();
    };

    cr.save();
    cr.scale(size / 24, size / 24);
    cr.setLineCap(Cairo.LineCap.ROUND);
    cr.setLineJoin(Cairo.LineJoin.ROUND);
    const cx = 12 + at.x, cy = 13.2 + at.y;
    line(2.3, body, [[cx - 2.4, cy + 4], [at.footL[0], at.footL[1] - 1]]);
    line(2.3, body, [[cx + 2.4, cy + 4], [at.footR[0], at.footR[1] - 1]]);

    cr.save();
    cr.translate(cx, cy);
    cr.rotate(at.tilt);
    cr.scale(at.wide, at.tall);
    const arm = (side, angle, long = 4.6) => line(2.1, body, [[side * 5, 0], [side * (5 + Math.sin(angle) * long * at.reach), Math.cos(angle) * long]]);
    arm(-1, at.left);
    if (!at.wave)
        arm(1, at.right);
    block(-5.8, -5.6, 11.6, 11.2, 5.2, body);

    if (look === 0) {
        line(1.3, body, [[0, -5], [-1.8, -8]]);
        line(1.3, body, [[.4, -5], [1.6, -8.2]]);
    } else if (look === 1) {
        cr.setSourceRGBA(...TEXT, 1);
        cr.setLineWidth(1.3);
        cr.newPath();
        cr.arc(0, -1, 6.3, PI, 2 * PI);
        cr.stroke();
        block(-7.3, -2, 2.4, 4.2, 1, TEXT);
        block(4.9, -2, 2.4, 4.2, 1, TEXT);
    } else if (look === 2) {
        dot(0, -3.4, 4.9, TEXT, PI, 2 * PI);
        line(1.5, TEXT, at.back ? [[-5, -3.4], [4, -3.4]] : [[-4, -3.4], [7.4, -3.4]]);
    } else {
        line(1.1, body, [[0, -5], [0, -7.6]]);
        dot(0, -8, 1.25, YELLOW);
    }
    if (at.wave)                        // in front of the headphones
        arm(1, at.right, 6.2);

    if (!at.back) {
        cr.translate(at.turn * 3.4, 0);
        cr.scale(1 - .35 * Math.abs(at.turn), 1);
        for (const side of [-1, 1]) {
            if (at.eyes === 'open')
                dot(side * 2.1, -.9, 1.05, DARK);
            else
                line(.9, DARK, [[side * 3.1, -.6], [side * 1.3, -.6]]);
        }
        if (at.mouth === 'smile') {
            cr.setLineWidth(.9);
            cr.newPath();
            cr.arc(0, .9, 1.5, .35, PI - .35);
            cr.stroke();
        } else if (at.mouth === 'open') {
            dot(0, 1.1, 1.6, DARK, 0, PI);
        } else if (at.mouth === 'o') {
            dot(0, 2, 1, DARK);
        }
    }
    cr.restore();

    if (state === 'done' && age < PARTY) {
        for (let i = 0; i < 14; i++) {  // confetti
            const angle = i * 2.4, far = 6.5 + Math.min(1, age * 2) * (2 + i % 4 * 1.1);
            cr.setSourceRGBA(...PAPER[i % 4], Math.max(0, Math.min(1, (PARTY - age) * 2)));
            cr.rectangle(11.2 + Math.cos(angle) * far, 10.2 + Math.sin(angle) * far * .95 + age * age * 2.2, 1.6, 1.6);
            cr.fill();
        }
    }
    cr.restore();
}
