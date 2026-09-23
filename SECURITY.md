# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| 1.1.x | ✅ |
| < 1.1 | ❌ |

## Reporting a vulnerability

**Please do not report security vulnerabilities through public GitHub issues.**

Instead, report them privately using GitHub's
[**Report a vulnerability**](https://docs.github.com/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)
feature (the *Security* tab → *Report a vulnerability*), or email the maintainer at
**1437644501@qq.com**.

Please include:

- A description of the issue and its impact
- Steps to reproduce (or a proof of concept)
- Affected version / commit hash
- Any suggested mitigation

You can expect an initial response within **7 days**. We will keep you updated on the fix and,
with your permission, credit you in the release notes.

## Scope & hardening notes

This is a **local-first desktop companion**. When self-hosting, keep the following in mind:

### Secrets

- `conf.yaml` may contain **API keys**. It is git-ignored by default — never commit it.
- Also git-ignored: `.env`, `api_keys.py`, `user_credentials.json`, `*.pem`, `*.key`.
- Prefer environment variables or your OS keychain for production deployments.

### Network exposure

- The backend binds to `127.0.0.1` by default. If you expose it on a network:
  - Put it behind an **HTTPS reverse proxy** (required anyway for microphone access).
  - Add authentication in front of the API — the built-in endpoints are **not** authenticated.

### Local capabilities you should be aware of

- **Tool calling** can read/list/open files on your Desktop (`agent/tools/desktop.py`). Review the
  enabled tools in `conf.yaml` before pointing the agent at an untrusted model.
- **Desktop awareness** reads the foreground window title and mouse region. Use
  `blocked_substrings` to filter sensitive window titles, or disable the feature entirely.
- **`/asr`** accepts file uploads. Do not expose it publicly without size/type limits.

### Reporting dependency issues

For vulnerabilities in third-party dependencies, please also notify the upstream maintainers of
that dependency.

Thank you for helping keep AI Companion Agent and its users safe. 🙏
