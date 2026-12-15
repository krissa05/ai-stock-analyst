// Indicator, backtest and model code for the AI Stock Analyst.
// No Python in this file: it can be used from any C++17 program.
//
// Every rolling calculation is O(n) whatever the window, and row t only ever
// reads days 0..t, so nothing can leak in from the future.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <deque>
#include <initializer_list>
#include <limits>
#include <stdexcept>
#include <utility>
#include <vector>

namespace quant {

using Vec = std::vector<double>;
inline constexpr double kNaN = std::numeric_limits<double>::quiet_NaN();
inline constexpr std::size_t kFeatures = 18;
inline constexpr std::size_t kWarmup = 252;     // days before the first full feature row
inline constexpr std::size_t kRuleWarmup = 125;

// Compensated running sum: adding and removing millions of values stays accurate.
class RunningSum {
public:
    void add(double x) {
        const double y = x - carry_, t = sum_ + y;
        carry_ = (t - sum_) - y;
        sum_ = t;
    }
    double value() const { return sum_; }

private:
    double sum_ = 0.0, carry_ = 0.0;
};

// Mean of the last w values. Leading NaNs are skipped, like pandas rolling().
inline Vec rolling_mean(const Vec& x, std::size_t w) {
    Vec out(x.size(), kNaN);
    RunningSum s;
    std::size_t seen = 0;
    for (std::size_t i = 0; i < x.size(); ++i) {
        if (std::isnan(x[i])) continue;  // only ever a leading run in this engine
        s.add(x[i]);
        if (++seen > w) s.add(-x[i - w]);
        if (seen >= w) out[i] = s.value() / static_cast<double>(w);
    }
    return out;
}

// Sample standard deviation over w values (Welford update and removal).
inline Vec rolling_std(const Vec& x, std::size_t w) {
    Vec out(x.size(), kNaN);
    double mean = 0.0, m2 = 0.0;
    std::size_t n = 0;
    for (std::size_t i = 0; i < x.size(); ++i) {
        if (std::isnan(x[i])) continue;
        if (n == w) {
            const double old = x[i - w], d = x[i] - old, prev = mean;
            mean += d / static_cast<double>(w);
            m2 += d * ((x[i] - mean) + (old - prev));
        } else {
            ++n;
            const double d = x[i] - mean;
            mean += d / static_cast<double>(n);
            m2 += d * (x[i] - mean);
        }
        if (n == w) out[i] = std::sqrt(std::max(0.0, m2) / static_cast<double>(w - 1));
    }
    return out;
}

// Rolling max (or min) using a monotonic queue: each value enters and leaves once.
template <bool Max>
Vec rolling_extreme(const Vec& x, std::size_t w) {
    Vec out(x.size(), kNaN);
    std::deque<std::size_t> q;
    for (std::size_t i = 0; i < x.size(); ++i) {
        while (!q.empty() && (Max ? x[q.back()] <= x[i] : x[q.back()] >= x[i])) q.pop_back();
        q.push_back(i);
        if (q.front() + w <= i) q.pop_front();
        if (i + 1 >= w) out[i] = x[q.front()];
    }
    return out;
}

// Exponential average weighted over the history so far (pandas adjust=True).
inline Vec ewm(const Vec& x, double span) {
    Vec out(x.size());
    const double keep = 1.0 - 2.0 / (span + 1.0);
    double num = 0.0, den = 0.0;
    for (std::size_t i = 0; i < x.size(); ++i) {
        num = num * keep + x[i];
        den = den * keep + 1.0;
        out[i] = num / den;
    }
    return out;
}

inline Vec pct_change(const Vec& x) {
    Vec out(x.size(), kNaN);
    for (std::size_t i = 1; i < x.size(); ++i) out[i] = x[i] / x[i - 1] - 1.0;
    return out;
}

inline double ratio(const Vec& x, std::size_t i, std::size_t lag) {
    return i >= lag ? x[i] / x[i - lag] : kNaN;
}

inline Vec rsi(const Vec& c, std::size_t n = 14) {
    Vec up(c.size(), kNaN), down(c.size(), kNaN);
    for (std::size_t i = 1; i < c.size(); ++i) {
        const double d = c[i] - c[i - 1];
        up[i] = std::max(d, 0.0);
        down[i] = std::max(-d, 0.0);
    }
    const Vec gain = rolling_mean(up, n), loss = rolling_mean(down, n);
    Vec out(c.size(), kNaN);
    for (std::size_t i = n; i < c.size(); ++i) {
        const double total = gain[i] + loss[i];
        out[i] = total > 0 ? 100.0 * gain[i] / total : 50.0;
    }
    return out;
}

struct Macd { Vec line, signal; };

inline Macd macd(const Vec& c) {
    Vec line = ewm(c, 12);
    const Vec slow = ewm(c, 26);
    for (std::size_t i = 0; i < c.size(); ++i) line[i] -= slow[i];
    Vec signal = ewm(line, 9);
    return {std::move(line), std::move(signal)};
}

struct Adx { Vec adx, plus, minus; };

inline Adx adx(const Vec& h, const Vec& l, const Vec& c, std::size_t n = 14) {
    const std::size_t size = c.size();
    Vec tr(size), up(size, kNaN), down(size, kNaN);
    if (size) tr[0] = h[0] - l[0];
    for (std::size_t i = 1; i < size; ++i) {
        tr[i] = std::max({h[i] - l[i], std::abs(h[i] - c[i - 1]), std::abs(l[i] - c[i - 1])});
        const double u = h[i] - h[i - 1], d = l[i - 1] - l[i];
        up[i] = (u > 0 && u >= d) ? u : 0.0;
        down[i] = (d > 0 && d >= u) ? d : 0.0;
    }
    const Vec atr = rolling_mean(tr, n);
    Vec plus = rolling_mean(up, n), minus = rolling_mean(down, n), dx(size, kNaN);
    for (std::size_t i = n; i < size; ++i) {
        plus[i] = 100.0 * plus[i] / atr[i];
        minus[i] = 100.0 * minus[i] / atr[i];
        const double total = plus[i] + minus[i];
        dx[i] = total > 0 ? 100.0 * std::abs(plus[i] - minus[i]) / total : 0.0;
    }
    return {rolling_mean(dx, n), std::move(plus), std::move(minus)};
}

inline Vec stochastic(const Vec& h, const Vec& l, const Vec& c, std::size_t n = 14) {
    const Vec hi = rolling_extreme<true>(h, n), lo = rolling_extreme<false>(l, n);
    Vec out(c.size(), kNaN);
    for (std::size_t i = n - 1; i < c.size(); ++i) {
        const double range = hi[i] - lo[i];
        out[i] = range > 0 ? 100.0 * (c[i] - lo[i]) / range : 50.0;
    }
    return out;
}

inline void same_length(std::size_t n, std::initializer_list<std::size_t> others) {
    for (std::size_t m : others)
        if (m != n) throw std::invalid_argument("all price series must have the same length");
}

// Row-major matrix, one row of kFeatures per day. Order matches FEATURES in pyengine.py.
inline Vec features(const Vec& h, const Vec& l, const Vec& c, const Vec& v, const Vec& idx) {
    const std::size_t n = c.size();
    same_length(n, {h.size(), l.size(), v.size(), idx.size()});
    Vec out(n * kFeatures, kNaN);
    if (n <= kWarmup) return out;

    const Vec r = pct_change(c);
    const Vec vol21 = rolling_std(r, 21), vol126 = rolling_std(r, 126);
    const Vec mvol = rolling_std(pct_change(idx), 21);
    const Vec ma20 = rolling_mean(c, 20), sd20 = rolling_std(c, 20);
    const Vec v5 = rolling_mean(v, 5), v63 = rolling_mean(v, 63);
    const Vec rs = rsi(c), k = stochastic(h, l, c), high = rolling_extreme<true>(h, 252);
    const Macd m = macd(c);
    const Vec dx = adx(h, l, c).adx;

    for (std::size_t i = kWarmup; i < n; ++i) {
        double* f = &out[i * kFeatures];
        f[0] = ratio(c, i, 5) - 1;
        f[1] = ratio(c, i, 21) - 1;
        f[2] = ratio(c, i, 63) - 1;
        f[3] = ratio(c, i, 126) - 1;
        f[4] = c[i - 21] / c[i - 252] - 1;
        f[5] = vol21[i];
        f[6] = vol126[i] > 0 ? vol21[i] / vol126[i] : 1.0;
        f[7] = rs[i];
        f[8] = (m.line[i] - m.signal[i]) / c[i];
        f[9] = sd20[i] > 0 ? (c[i] - ma20[i]) / sd20[i] : 0.0;
        f[10] = dx[i];
        f[11] = k[i];
        f[12] = c[i] / high[i] - 1;
        f[13] = v63[i] > 0 ? v5[i] / v63[i] : 1.0;
        f[14] = ratio(idx, i, 21) - 1;
        f[15] = ratio(idx, i, 126) - 1;
        f[16] = mvol[i];
        f[17] = ratio(c, i, 63) - ratio(idx, i, 63);
    }
    return out;
}

// The app's original verdict as one number per day: bull points minus bear points.
inline Vec rule_score(const Vec& h, const Vec& l, const Vec& c, const Vec& v) {
    const std::size_t n = c.size();
    same_length(n, {h.size(), l.size(), v.size()});
    Vec out(n, kNaN), money(n);
    for (std::size_t i = 0; i < n; ++i) money[i] = (h[i] + l[i] + c[i]) / 3.0 * v[i];
    const Vec rs = rsi(c), k = stochastic(h, l, c);
    const Vec ma20 = rolling_mean(c, 20), ma50 = rolling_mean(c, 50), sd = rolling_std(c, 20);
    const Vec money125 = rolling_mean(money, 125), vol125 = rolling_mean(v, 125), v20 = rolling_mean(v, 20);
    const Macd m = macd(c);
    const Adx a = adx(h, l, c);

    for (std::size_t i = kRuleWarmup; i < n; ++i) {
        const bool up = m.line[i] > m.signal[i], spike = v[i] > 1.5 * v20[i];
        int s = up ? 2 : -2;
        if (rs[i] < 30) s += 2;
        if (rs[i] > 70) s -= 2;
        if (c[i] > ma20[i] && ma20[i] > ma50[i]) s += 2;
        if (c[i] < ma20[i] && ma20[i] < ma50[i]) s -= 2;
        if (c[i] < ma20[i] - 2 * sd[i]) ++s;
        if (c[i] > ma20[i] + 2 * sd[i]) --s;
        if (k[i] < 20) ++s;
        if (k[i] > 80) --s;
        if (a.adx[i] > 25) s += (a.plus[i] > a.minus[i]) - (a.minus[i] > a.plus[i]);
        s += c[i] > money125[i] / vol125[i] ? 1 : -1;
        if (spike) s += up ? 1 : -1;
        out[i] = s;
    }
    return out;
}

struct BacktestResult {
    Vec equity;
    double cagr = 0, vol = 0, sharpe = 0, max_drawdown = 0, exposure = 0;
    int trades = 0;
};

// Long or cash. signal[t] is known after the close of day t, so the trade
// happens at the next day's open. cost is charged on each buy and each sell.
inline BacktestResult backtest(const Vec& o, const Vec& c, const Vec& signal, double cost) {
    const std::size_t n = c.size();
    same_length(n, {o.size(), signal.size()});
    BacktestResult res;
    res.equity.assign(n, 1.0);
    if (n < 3) return res;
    double eq = 1, held = 0, peak = 1, total = 0, total_sq = 0;
    std::size_t days_in = 0;
    for (std::size_t d = 1; d < n; ++d) {
        const double start = eq;
        eq *= 1 + held * (o[d] / c[d - 1] - 1);
        const double want = signal[d - 1] > 0 ? 1.0 : 0.0;
        if (want != held) {
            eq *= 1 - cost;
            ++res.trades;
            held = want;
        }
        eq *= 1 + held * (c[d] / o[d] - 1);
        days_in += held > 0;
        res.equity[d] = eq;
        peak = std::max(peak, eq);
        res.max_drawdown = std::min(res.max_drawdown, eq / peak - 1);
        const double r = eq / start - 1;
        total += r;
        total_sq += r * r;
    }
    const double m = static_cast<double>(n - 1), mean = total / m;
    const double sd = std::sqrt(std::max(0.0, (total_sq - m * mean * mean) / (m - 1)));
    res.cagr = std::pow(eq, 252.0 / m) - 1;
    res.vol = sd * std::sqrt(252.0);
    res.sharpe = sd > 0 ? mean / sd * std::sqrt(252.0) : 0.0;
    res.exposure = static_cast<double>(days_in) / m;
    return res;
}

}  // namespace quant
