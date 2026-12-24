# Security

Please report vulnerabilities [privately on GitHub](https://github.com/tetsugo02/lazylerobot/security/advisories/new),
not in a public issue.

Only the latest release gets fixes.

Some things to know when you judge a problem:

- lazylerobot opens datasets that may come from others. A dataset that makes it run code, or write
  outside the places it was told to, is a vulnerability.
- It only talks to the network when you upload a dataset. It uses the login of the Hugging Face
  tools for that, and does not store it.
