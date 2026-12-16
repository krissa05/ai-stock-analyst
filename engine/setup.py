from pybind11.setup_helpers import Pybind11Extension, build_ext
from setuptools import setup

# optional: without a C++ compiler the install still works and the app uses its Python version.
setup(
    ext_modules=[Pybind11Extension("quant_engine", ["bindings.cpp"], depends=["quant.hpp"], cxx_std=17,
                                   optional=True)],
    cmdclass={"build_ext": build_ext},
    py_modules=[],
)
