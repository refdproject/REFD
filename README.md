# REFD

Streamlit demo for financial behavior analysis using XGBoost and K-Means. NVIDIA Nemotron provides Arabic recommendations.

Run with Python 3.12.

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

For live recommendations, set `OPENROUTER_API_KEY` in the hosting secrets. Saved recommendations are available offline.

## Expense tracker

With Streamlit running, add '?view=app' to the address to open the tracker.
For example, http://localhost:8501/?view=app opens the access screen. Choose حساب جديد.
To use the standalone tracker, run 'python mobile.py' and open http://127.0.0.1:8767/.

New users enter 15 to 128 Unicode characters and confirm their password in the browser. The browser checks the name and email separately, looks for repeated or sequential patterns and checks a local list. The server enforces all five rules on registration. The confirmation stays in the form. Existing accounts keep their sign-in rules.

The local list in web/password-checks.json contains 30,000 comparison keys derived from the passwords frequency list in zxcvbn 4.4.2 (https://github.com/dropbox/zxcvbn). These are the first 16 bytes of SHA-256 in hexadecimal after NFKC normalization and lowercasing. The list covers common passwords from past breaches. It cannot identify every exposed password. No password or derived key goes to an outside screening service.

The four strength levels are estimates. They do not decide whether a password is accepted. The estimate uses the first 72 characters to bound work in the browser. The full password is submitted without trimming. The bundled zxcvbn 4.4.2 runs locally. Its MIT license is in web/zxcvbn.LICENSE.txt.
