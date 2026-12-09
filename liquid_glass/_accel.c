/* Optional zero-dependency C99 accelerator for liquid-glass-pyqt6 (Phase 2 M6).
 *
 * Mirrors physics.step_spring exactly (critically damped and underdamped
 * branches, settled snap) for batches of independent springs, plus a dirty
 * rect union helper. Pure Python fallback in _accel.py is used when this
 * library is not compiled -- behaviour is identical either way.
 *
 * Build (see tools/build_accel.py):
 *   cc -O3 -shared -fPIC -o _accel.so _accel.c -lm        (Linux/macOS)
 *   cl /O2 /LD _accel.c -Fe_accel.dll                     (Windows MSVC)
 */
#include <math.h>
#include <stddef.h>
#include <stdint.h>

void step_springs_batch(double *pos, double *vel, const double *target,
                        const double *stiffness, const double *damping,
                        double dt, int count) {
    int i;
    for (i = 0; i < count; i++) {
        double x = pos[i];
        double v = vel[i];
        double tg = target[i];
        double omega = stiffness[i];
        double zeta = damping[i];
        double d, e;
        if (v == 0.0 && x == tg) {
            continue;
        }
        d = x - tg;
        if (zeta > 0.9995) {
            double b = v + omega * d;
            e = exp(-omega * dt);
            x = tg + (d + b * dt) * e;
            v = (v - omega * b * dt) * e;
        } else {
            double wd = omega * sqrt(1.0 - zeta * zeta);
            double b = (v + zeta * omega * d) / wd;
            double c = cos(wd * dt);
            double sn = sin(wd * dt);
            double xo;
            e = exp(-zeta * omega * dt);
            xo = (d * c + b * sn) * e;
            x = tg + xo;
            v = e * wd * (b * c - d * sn) - zeta * omega * xo;
        }
        if (fabs(x - tg) < 5e-4 * fmax(1.0, fabs(tg)) && fabs(v) < 0.005) {
            x = tg;
            v = 0.0;
        }
        pos[i] = x;
        vel[i] = v;
    }
}

void union_dirty_rects(const int32_t *rects4, int count, int32_t *out4) {
    int32_t x0, y0, x1, y1;
    int i;
    if (count <= 0) {
        out4[0] = 0;
        out4[1] = 0;
        out4[2] = 0;
        out4[3] = 0;
        return;
    }
    x0 = rects4[0];
    y0 = rects4[1];
    x1 = rects4[2];
    y1 = rects4[3];
    for (i = 1; i < count; i++) {
        const int32_t *r = rects4 + i * 4;
        if (r[0] < x0) x0 = r[0];
        if (r[1] < y0) y0 = r[1];
        if (r[2] > x1) x1 = r[2];
        if (r[3] > y1) y1 = r[3];
    }
    out4[0] = x0;
    out4[1] = y0;
    out4[2] = x1;
    out4[3] = y1;
}
