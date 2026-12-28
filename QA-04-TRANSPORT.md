# QA-04 — provider transport review (source only)

**Disposition: experimental only.** No staged executable, live account, provider response or TLS behavior was verified in this review. The offline results in AUDIT-ROADMAP.md are not live evidence.

## Trust boundaries

- `oauth.blood` (`redirect` configuration, `checked_code`, `wait_for_code`, `authorize_url`, `post_form`): Codex uses HTTPS at `auth.openai.com` for authorization and token exchange, S256 PKCE and a local HTTP callback on port 1455. The listener binds to loopback. The checked path requires the expected redirect prefix and matching nonempty state; the generic listener also supports an empty-state mode. Require the checked flow for sign-in. Treat the login link and redirect as sensitive; do not record the browser or terminal.
- `providers.blood` (`request_keys`, `renew_codex`) reads stored credentials for requests without an explicit key override. A positive expiry within 60 seconds or in the past triggers Codex renewal when a refresh token exists. `oauth.refresh_tokens` retains the previous refresh token when the server omits a replacement. `renew_codex` saves before returning access. An ordinary successful completion before expiry does not exercise this path.
- `providers.blood` (`build_request`, `http_complete`, `http_stream`) sends requests through Blood's HTTP client. Defaults include `https://chatgpt.com/backend-api` and `https://api.anthropic.com`; model base URLs can override defaults. Loopback HTTP fixtures do not establish TLS behavior. Do not use custom endpoints, proxy overrides or gateway aliases for direct-provider evidence.
- `GUIDE.md` documents plaintext storage and environment fallback. Local logout is not server-side revocation. A successful logout message alone does not establish that a running client has stopped using credentials.

The application-level HTTPS URLs do not establish certificate chain or hostname validation, redirect handling or protection of authorization headers across origins. Before production approval, identify the exact staged HTTP/TLS implementation and obtain supported stack review evidence per RELEASE-AUDIT.md. Verify rejection of untrusted, expired and wrong-host certificates and absence of credential forwarding on cross-origin redirects or HTTPS downgrade with controlled fixtures and synthetic credentials only. No production sign-off from this source review.

## Authorized operator handoff (not run)

Use a dedicated test account with approved spend and explicit acceptance of the experimental transport risk. Use a private disposable home, empty workspace and clean environment without inherited credentials or provider configuration. Use the staged binary with `BLOODPIE_HTTP=1` to exclude faux fallback, `--no-session --no-tools --no-mcp --no-extensions`, and a direct model available to the account. Disable terminal capture. Never put credentials in arguments or evidence.

1. Use `/login openai-codex` and complete browser consent. Confirm private auth file permissions and presence of access, refresh and positive expiry metadata without printing values. Select the Codex model and request a short unique reply. Confirm actual provider usage and successful completion.
2. Wait for the stored expiry window without editing the store or clock. Request another unique reply. Require a later persisted expiry and successful completion without interactive login. Restart and confirm another authenticated completion. Do not require refresh-token rotation.
3. Use `/logout` for Codex. Confirm removal of that entry and no authenticated completion in either the current or a fresh client with the same model. Require a missing-credential result, not a network error or faux response.
4. Use `/login anthropic` with a dedicated key in the masked editor. Verify direct Anthropic completion and repeat the logout checks. Repeat individually for other supported providers, recording the applicable renewal mechanism or why it does not apply. Revoke test grants and keys through provider controls and remove the disposable home even on failure.

Record only staged binary digest, platform, UTC time, provider/model, per-step outcome, renewal evidence as booleans, and review reference. Keep unavailable accounts and missing transport evidence explicitly unverified.
