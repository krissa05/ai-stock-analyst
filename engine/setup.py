from pybind11.setup_helpers import Pybind11Extension, build_ext
from setuptools import setup

setup(
    ext_modules=[Pybind11Extension("quant_engine", ["bindings.cpp"], depends=["quant.hpp"], cxx_std=17)],
    cmdclass={"build_ext": build_ext},
    py_modules=[],
)
