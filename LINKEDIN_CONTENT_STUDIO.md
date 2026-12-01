# LinkedIn Content & Engagement Studio — V1

Built on the user's merged Automation Control source. The design borrows the *skill separation* idea from [sergebulaev/linkedin-skills](https://github.com/sergebulaev/linkedin-skills), but implements its own workflows using the existing Claude and official LinkedIn publisher. No third-party repository code or credentials are bundled.

## Implemented

- **AI Post Creator** — topic, audience, goal, voice, CTA and verified facts; editable draft (<=3,000 chars).
- **Content Planner** — one draft seven-day content plan (not scheduled publication).
- **Public Engagement Analysis** — analyze pasted public post/comment excerpts. AI instructed not to invent metrics, reach, intent, or private messages.
- **Public Comment Reply Assistant** — two editable, context-grounded reply candidates. Drafts only. Manual posting required.
- **Optional public data fetch** — Apify public post actor, plus optional second public-comment actor (up to 20 top-level rows, excerpted nested replies). Each potentially billable lookup requires an explicit checkbox. No LinkedIn cookies.
- **Approval handoff** — submitting a post inserts a pending `linkedin` workflow in the existing `runs`/`approvals`/`audit` tables. Existing reviewer can edit and approve it. Existing worker finalizes it. Existing `LinkedIn Publisher` lists it as eligible, and requires a *separate explicit publish confirmation* using the official LinkedIn Posts API.

## Not implemented / limitations

- No automatic private messages, inbox synchronization, or connection requests.
- No posting comments or reactions from Content Studio; comment drafts must be pasted manually.
- No scheduled publishing. The calendar creates ideas, not jobs.
- No authenticated LinkedIn public-reading permission is assumed; `r_member_social` may require additional review. Apify is an **optional third-party** public-data source and may be subject to LinkedIn platform policies and separate charges. Check policy and privacy before enabling.
- Apify actor output schemas may change; unavailable, restricted or incomplete public data should be pasted manually.
- Generated text may have inaccuracies. Verify before approval.

## Files added/modified

- `backend/app/linkedin_content_studio.py` — API router and fixed Apify actors.
- `backend/app/main.py` — includes router.
- `frontend/src/LinkedInContentStudio.tsx` — new navigation view.
- `frontend/src/App.tsx` — navigation and panel registration.
- `backend/tests/test_linkedin_content_studio.py` — 10 isolated regression tests.

## Install into existing **staging** only

The patch archive includes a guarded installer which checks original `main.py` and `App.tsx` SHA256 before writing, and backs up changed files. **Do not deploy directly to `/opt/automation-control` or `/opt/automation-control-linkedin-lab`.**

1. Download `automation-control-content-studio-v1-patch.zip` into `~/Downloads`.
2. In a **root Bash** terminal:

```bash
mkdir -p ~/Downloads/content-studio-patch
unzip -n ~/Downloads/automation-control-content-studio-v1-patch.zip -d ~/Downloads/content-studio-patch
python3 ~/Downloads/content-studio-patch/install_to_staging.py /opt/automation-control-final-test
```

3. Run the local source verification:

```bash
cd /opt/automation-control-final-test
bash deploy/verify-merged-source.sh
```

4. Rebuild staging images, using `/home` for temporary build files:

```bash
cd /opt/automation-control-final-test
mkdir -p /home/.automation-containers/build-tmp-acfinaltest
export TMPDIR=/home/.automation-containers/build-tmp-acfinaltest

# Preserve every existing staging override used for Gmail, LinkedIn and Digest.
FILES=(-f compose.final-test.yaml)
for f in \
  deploy/compose.gmail-final-test.yaml \
  deploy/compose.linkedin-publisher-final-test.yaml \
  deploy/compose.linkedin-digest-final-test.yaml; do
  [ ! -f "$f" ] || FILES+=(-f "$f")
done

podman-compose -p acfinaltest "${FILES[@]}" config -q
podman-compose -p acfinaltest "${FILES[@]}" build
# Only after the build passes; down without -v PRESERVES database volumes.
podman-compose -p acfinaltest "${FILES[@]}" down
podman-compose -p acfinaltest "${FILES[@]}" up -d --no-build
curl -fsS http://127.0.0.1:18081/api/health
```

5. In Firefox on the RHEL VNC desktop: `http://127.0.0.1:18081` → **LinkedIn Content Studio**. Make sure Anthropic is connected under **Integrations** in the **staging** dashboard. Produce one synthetic demo post, edit it, submit to approvals, approve the run in Overview, then verify it appears in LinkedIn Publisher. **Do not click Publish** unless you intentionally want a real public post.

## Optional Apify setup (not required for first validation)

Apify requires its own account/token, may incur usage charges, and uses third-party collection actors. If permitted by your policies, make the key available as `APIFY_TOKEN` to **staging API only** via a protected staging-only Compose env file (permissions 0600) or secrets manager. Never put the token in the ZIP or source control. Recreate only staging containers after configuration; do not share the key in chat.

The fixed actors in V1 are:

- `apimaestro/linkedin-post-detail` — public post text, one actor call.
- `apimaestro/linkedin-post-comments-replies-engagements-scraper-no-cookies` — public post comments, second actor call only with separate approval.

No private LinkedIn cookies are sent to either actor. It does **not** grant access to private messages.

## Tested in this release

- Python syntax and merged router registrations — pass.
- TypeScript/TSX parse diagnostics — pass (full frontend dependency build still needs RHEL).
- New Studio test group — 10/10 pass using synthetic Claude/Apify, including the approval-to-publisher handoff.
- Existing workflow tests — 12/12 pass in separate group.
- Existing LinkedIn feature tests — 17/17 pass across four separate groups.
- No live Anthropic, LinkedIn, Apify, Gmail, or Podman calls performed from this environment.
- Offline test execution used local stubs for missing Google OAuth import modules. Live staging tests require real installed dependencies and credentials.
