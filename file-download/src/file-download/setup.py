from setuptools import setup, find_packages

setup(
    name="fdd",
    version="0.2.0",
    packages=find_packages(exclude=["tests"]),
    entry_points={"console_scripts": ["fdd=fdd.cli:main"]},
    python_requires=">=3.9",
)
