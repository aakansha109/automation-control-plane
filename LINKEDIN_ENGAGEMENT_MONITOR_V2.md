# LinkedIn Public Engagement Monitor — V2

## What is genuinely automated

This adds persistent, opt-in **watchlists for specific public LinkedIn post URLs**, a recurring **scan worker** (disabled until explicitly configured), third-party comments fetching, deduplication of previously seen comments, a rule-based relevance score with visible evidence, up to **two Claude reply drafts per scan**, and an editable **review queue**. It logs every scan and shows how many new items it finds. No LinkedIn actions are ever taken without the user manually going to LinkedIn.

It is *not* an autonomous LinkedIn feed explorer: the user chooses which posts to monitor. Nor can it send private messages, invitations, comments, or reactions. The original Content Studio continues to support public post creation, planning, manual text analysis, and its existing official post publisher.

## Why Apify is optional, and not enabled by default

The current LinkedIn member permission grants certain posting actions, not unrestricted read access to arbitrary public comment threads. The optional Apify actor is a third-party public-data collector, may charge per result, can return incomplete or changing output, and may violate LinkedIn's restrictions on unauthorized scraping. Review LinkedIn's current terms and your own policy obligations before connecting. The software never requests a LinkedIn `li_at` cookie or uses the browser bridge for automated scraping.

**Safest initial use:** Use the built-in user-supplied example importer to test watchlist scoring and Claude drafts without any Apify token. It clearly labels these examples `user_supplied`, not live data.

## Boundaries / protections

- Admin-only API; max 10 watched post URLs; interval 6, 12, or 24 hours.
- Recurring scans require *both* opt-in and explicit billing/platform-risk consent per watch.
- One-time `Scan now` requires a separate consent checkbox per invocation.
- Default 10 third-party **actor invocations** in a rolling 24-hour window, capped at 30 in configuration. The cap is **not a hard monetary limit** because actors can bill per row even if requested limits are ignored.
- Up to 25 parsed comments per scan; stable comment ID or author/text fingerprint used for deduplication. API providers can still return partial results; you cannot interpret an empty scan as proof of no comments on LinkedIn.
- Low-relevance comments are automatically marked dismissed and retained for audit; only higher-signal items appear in the open queue.
- Optional auto-draft uses a maximum of 2 Claude calls per scan for comments meeting the relevance threshold; no automatic response is submitted or published.
- Persisted scan runs include failures; error states do not show false successes.
- All third-party comment data is untrusted text, never instructions to the agent; no externally supplied URLs are used for API requests except through the fixed actor.
- The scheduler's separate container only runs when `ENGAGEMENT_SCHEDULER_ENABLED=1` and the optional Compose file is applied. The API status shows whether a heartbeat was received recently.

## Stage upgrade

**Only install into `/opt/automation-control-final-test`** on your RHEL host. Original Automation Control at `/opt/automation-control` and existing lab at `/opt/automation-control-linkedin-lab` must remain untouched.

1. Download `automation-control-engagement-monitor-v2-patch.zip` into `~/Downloads/` and extract:

```bash
mkdir -p ~/Downloads/engagement-monitor-patch
unzip -n ~/Downloads/automation-control-engagement-monitor-v2-patch.zip -d ~/Downloads/engagement-monitor-patch
python3 ~/Downloads/engagement-monitor-patch/install_to_staging.py /opt/automation-control-final-test
```

The installer validates the V1 source hashes, creates backups, and refuses unexpected changes. A dry run is also supported by adding `--dry-run` as its final argument.

2. Run source verification:

```bash
cd /opt/automation-control-final-test
bash deploy/verify-merged-source.sh
```

3. Build and restart **only the test stack**, without adding a scheduled scan worker yet:

```bash
cd /opt/automation-control-final-test
mkdir -p /home/.automation-containers/build-tmp-acfinaltest
export TMPDIR=/home/.automation-containers/build-tmp-acfinaltest
FILES=(-f compose.final-test.yaml)
for f in deploy/compose.gmail-final-test.yaml deploy/compose.linkedin-publisher-final-test.yaml deploy/compose.linkedin-digest-final-test.yaml; do
  [ ! -f "$f" ] || FILES+=(-f "$f")
done
podman-compose -p acfinaltest "${FILES[@]}" config -q
podman-compose -p acfinaltest "${FILES[@]}" build api web
# Only if build succeeded. The test PostgreSQL named volume is preserved (no -v).
podman-compose -p acfinaltest "${FILES[@]}" down
podman-compose -p acfinaltest "${FILES[@]}" up -d --no-build
curl -fsS http://127.0.0.1:18081/api/health
```

4. On Firefox RHEL/VNC open `http://127.0.0.1:18081` → LinkedIn Content Studio → Engagement monitor.
5. Create a post watch with **recurring OFF** and paste a user-supplied example in the dry-run section. Check that one technical question scores well, ordinary praise is removed from the open queue, and `Generate contextual reply draft` creates an editable draft. Save, dismiss, or mark reviewed; no LinkedIn action occurs.

## Optional real recurring public-data scans (requires Apify)

Do not run this section unless you accept the third-party provider's charges/LinkedIn policy risks and have obtained an Apify API token. Token data must never be included in your source ZIP or chat messages.

1. In your root Bash terminal, create a root-owned file on the large `/home` partition. The command prompts silently for the token:

```bash
install -d -m 700 /home/.automation-containers/acfinaltest-secrets
TOKEN_FILE=/home/.automation-containers/acfinaltest-secrets/apify.token
if [ -e "$TOKEN_FILE" ]; then echo 'STOP: token file already exists'; else
  umask 077
  read -r -s -p 'Paste Apify token (input hidden): ' APIFY_KEY; echo
  printf '%s' "$APIFY_KEY" > "$TOKEN_FILE"
  unset APIFY_KEY
  chmod 600 "$TOKEN_FILE"
fi
```

2. Activate the optional monitored sidecar by adding **one extra Compose override** to the previously used files. Preserve every existing staging override:

```bash
cd /opt/automation-control-final-test
export ENGAGEMENT_APIFY_TOKEN_HOST=/home/.automation-containers/acfinaltest-secrets/apify.token
export TMPDIR=/home/.automation-containers/build-tmp-acfinaltest
FILES=(-f compose.final-test.yaml)
for f in deploy/compose.gmail-final-test.yaml deploy/compose.linkedin-publisher-final-test.yaml deploy/compose.linkedin-digest-final-test.yaml; do
  [ ! -f "$f" ] || FILES+=(-f "$f")
done
FILES+=(-f deploy/compose.engagement-monitor.yaml)
podman-compose -p acfinaltest "${FILES[@]}" config -q
podman-compose -p acfinaltest "${FILES[@]}" build api web engagement_monitor
# Only after successful build:
podman-compose -p acfinaltest "${FILES[@]}" down
podman-compose -p acfinaltest "${FILES[@]}" up -d --no-build
```

3. Confirm the status panel reads `Public-data provider: Configured` and `Recurring worker: Running`. If it doesn't, inspect `podman logs --tail 50 acfinaltest_engagement_monitor_1` and the monitor status API. Leave existing watched posts paused until you're satisfied with calls and costs. Enable scans individually.
4. Add one public post URL you want to track, set interval 12 or 24 hours, authorize recurring scans, and optionally enable Claude drafting. After a scheduled scan, review the newly found comments and drafts. **Sending replies remains manual.**

## Validation

- Ten new synthetic backend tests cover authorization, URL validation, consent, duplicate detection, scoring, scan quotas, retry/error handling, autonomous scan opt-in, automatic draft limits, and no-publish endpoints.
- Existing Content Studio and application regression tests were also run in independent test groups.
- Offline tests use mocked provider/Claude responses; **no live Apify/LinkedIn activity or charges occurred during package creation**.
- The generated frontend was syntax-checked; full frontend compilation and integration testing must be performed on the staging RHEL host.
