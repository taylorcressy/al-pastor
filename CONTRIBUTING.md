# Contributing

Thank you for contributing to `el-pastor`!

## Local setup

`el-pastor` uses Python 3.11+ with zero third-party runtime dependencies.

```bash
python3 -m el_pastor --help
```

Or install in editable mode:

```bash
pip install -e .
el-pastor --help
```

## Running tests

```bash
python3 -m unittest discover -s tests -v
```

## Pull requests

1. Fork the repository and create a focused branch.
2. Keep changes small, deterministic, and free of AI integrations.
3. Add or update unit tests for new behavior.
4. Run the local test suite before opening a pull request.
