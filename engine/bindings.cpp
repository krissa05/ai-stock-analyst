// Exposes quant.hpp to Python as the module `quant_engine`.
#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>

#include "quant.hpp"

namespace py = pybind11;
using Array = py::array_t<double, py::array::c_style | py::array::forcecast>;

static quant::Vec to_vec(const Array& a) {
    if (a.ndim() != 1) throw std::invalid_argument("expected a one-dimensional array");
    return quant::Vec(a.data(), a.data() + a.size());
}

static Array to_array(const quant::Vec& v) { return Array(static_cast<py::ssize_t>(v.size()), v.data()); }

PYBIND11_MODULE(quant_engine, m) {
    m.doc() = "C++ indicators and backtests for AI Stock Analyst";

    m.def("features", [](const Array& h, const Array& l, const Array& c, const Array& v, const Array& idx) {
        const quant::Vec out = quant::features(to_vec(h), to_vec(l), to_vec(c), to_vec(v), to_vec(idx));
        Array res({static_cast<py::ssize_t>(c.size()), static_cast<py::ssize_t>(quant::kFeatures)});
        std::copy(out.begin(), out.end(), res.mutable_data());
        return res;
    });

    m.def("rule_score", [](const Array& h, const Array& l, const Array& c, const Array& v) {
        return to_array(quant::rule_score(to_vec(h), to_vec(l), to_vec(c), to_vec(v)));
    });

    m.def("backtest", [](const Array& o, const Array& c, const Array& signal, double cost) {
        const auto r = quant::backtest(to_vec(o), to_vec(c), to_vec(signal), cost);
        py::dict d;
        d["equity"] = to_array(r.equity);
        d["cagr"] = r.cagr;
        d["vol"] = r.vol;
        d["sharpe"] = r.sharpe;
        d["max_drawdown"] = r.max_drawdown;
        d["trades"] = r.trades;
        d["exposure"] = r.exposure;
        return d;
    });
}
