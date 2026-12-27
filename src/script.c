/* Measure script records. No instructions or expressions are evaluated.
   Scene-only extensions leave the narrower shot grammar unchanged. */
#include "walk.h"

static int expression(walker *w, unsigned depth) {
    uint32_t kind;
    if (depth >= 32 || !word(w, &kind)) return 0;
    switch (kind) {
    case 1: return skip(w, 4);
    case 2: case 5: return skip(w, 33);
    case 3:
        if (!word(w, &kind)) return 0;
        if (w->scene && kind == 8) return skip(w, 33);
        if (w->scene && kind == 9) return skip(w, 33) && expression(w, depth + 1);
        if (kind != 12) return 0;
        break;
    case 4: case 10: return w->scene && skip(w, 34);
    case 6: return w->scene;
    case 12: case 16: case 17: case 18: case 19: case 20: case 21:
    case 22: case 23: case 25: case 27: case 28: case 29: case 32:
        break;
    default: return 0;
    }
    return expression(w, depth + 1) && expression(w, depth + 1);
}

static int triple(walker *w) {
    return expression(w, 0) && expression(w, 0) && expression(w, 0);
}

static int scene_command(walker *w, uint32_t op) {
    uint32_t mode;
    uint8_t flags;
    switch (op) {
    case 1: return expression(w, 0) && skip(w, 33);
    case 11: case 31: case 34: return skip(w, 32);
    case 14: case 26: return expression(w, 0) && skip(w, 4);
    case 15: return triple(w) && skip(w, 16);
    case 17: return skip(w, 4) && expression(w, 0) && expression(w, 0) && skip(w, 8);
    case 18: case 23: return 1;
    case 20:
        if (!om_read_bytes(&w->s, &flags, 1)) return 0;
        if (flags == 8 || flags == 9 || flags == 12) return triple(w) && skip(w, 24);
        return flags <= 1 && skip(w, 33) && expression(w, 0) && skip(w, 28);
    case 21:
        if (!word(w, &mode) || !tag(w, 0)) return 0;
        if (mode == 2 || mode == 3) return expression(w, 0);
        return (mode <= 1 || mode == 8) && skip(w, 33);
    case 24: return expression(w, 0) && expression(w, 0);
    case 25: return triple(w) && skip(w, 12);
    case 27: return expression(w, 0);
    case 33: return skip(w, 44);
    case 35: return skip(w, 64);
    default: return 0;
    }
}

static int command(walker *w) {
    uint32_t op;
    if (!word(w, &op)) return 0;
    switch (op) {
    case 2: case 7: case 8: case 37: return expression(w, 0);
    case 3: case 4: case 5: case 6: case 9: case 10: return 1;
    case 12: return skip(w, 81);
    case 13: return skip(w, 34);
    case 29: return skip(w, 272);
    case 30: return skip(w, 16) && expression(w, 0);
    case 36: return skip(w, 256);
    default: return w->scene && scene_command(w, op);
    }
}

int om_abort_condition(walker *w) {
    uint32_t op;
    if (!word(w, &op) || op != 1 || !scene_command(w, op)) return 0;
    ++w->commands;
    return 1;
}

int om_script(walker *w) {
    size_t start = w->s.position;
    uint32_t marker, n;
    if (!skip(w, 32) || !word(w, &marker) || marker != 1 || !count(w, &n, 4)) return 0;
    for (uint32_t i = 0; i < n; ++i) {
        size_t a = w->s.position;
        if (!command(w)) return 0;
        if (!w->scene) finish(w, "Command", a);
    }
    w->commands += n;
    finish(w, "Script", start);
    return 1;
}
