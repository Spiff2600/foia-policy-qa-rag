# Contributing

Thanks for your interest in improving this project.

1. Fork the repo and create a branch.
2. Install the tools: `pip install -r requirements-dev.txt`
3. Before you open a pull request, run `pytest`, `black --check .` and `flake8`.
4. Run `python ingest.py && python evaluate.py`. It must exit with status 0.
5. Write the test first for any change to access rules, the audit log or the prompt.

Keep pull requests small, and say how you tested the change. Never put sensitive
or proprietary data in issues, pull requests, or examples.

If a change moves a number in the README, run the command shown there and paste the new
output. Do not edit a result by hand.
