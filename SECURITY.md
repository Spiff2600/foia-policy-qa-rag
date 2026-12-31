# Security Policy

## Supported Versions
This repository is a reference implementation and may change. Pin a commit if you build
on it.

## Reporting a Vulnerability
If you find a security issue, please report it privately. Open the **Security** tab of this
repository and choose **Report a vulnerability**. Please do not open a public issue for a
security problem.

## Known limits
The caller identity in this repo is a stand-in that trusts a request header. That is documented
in `identity.py` and in [docs/threat-model.md](docs/threat-model.md), and it is not a
vulnerability to report. A way to read a passage outside the caller's groups, given honest
group input, is one.
