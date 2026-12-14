#!/usr/bin/env bash
# Publish After Sunset: create the public GitHub repository, push, and turn on GitHub Pages.
# Run it yourself, once, in a terminal. It asks before each step that changes anything.
#
#   conda activate after-sunset
#   gh auth login --scopes workflow     # once: GitHub.com, HTTPS, "Authenticate Git": yes, web browser
#   scripts/publish.sh [repo-name]      # default repo name: after-sunset
#
# Afterwards, publishing a change is a normal `git push` (MAINTAINING.md).
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="${1:-after-sunset}"
PLACEHOLDER="after-sunset@localhost.invalid"
ask() {
  local a
  read -rp "$1 [y/N] " a
  [ "${a,,}" = "y" ]
}

# 0. Logged in, allowed to push workflow files, nothing uncommitted.
gh auth status >/dev/null 2>&1 || { echo "Not logged in to GitHub. Run: gh auth login --scopes workflow"; exit 1; }
SCOPES="$(gh api -i user 2>/dev/null | grep -i '^x-oauth-scopes:' || true)"
if [[ "$SCOPES" != *workflow* ]]; then
  echo "Your GitHub login cannot push workflow files yet. Run: gh auth refresh --scopes workflow"
  exit 1
fi
[ -z "$(git status --porcelain)" ] || { echo "Commit or discard these changes first:"; git status --short; exit 1; }
OWNER="$(gh api user --jq .login)"
USER_ID="$(gh api user --jq .id)"
REPO_URL="https://github.com/$OWNER/$REPO"
SITE_URL="https://${OWNER,,}.github.io/$REPO/"
RESUME=0 # 1 when an earlier run already created the repository
if ORIGIN="$(git remote get-url origin 2>/dev/null)"; then
  [ "${ORIGIN%.git}" = "$REPO_URL" ] || { echo "'origin' already points elsewhere: $ORIGIN"; exit 1; }
  RESUME=1
elif gh repo view "$OWNER/$REPO" >/dev/null 2>&1; then
  echo "$REPO_URL already exists. Choose another name: scripts/publish.sh other-name"
  exit 1
fi

# 1. Author identity. The build used a placeholder email. GitHub's noreply address links the commits
#    to your account without showing your real email.
NAME="$(git config user.name || true)"
EMAIL="$USER_ID+$OWNER@users.noreply.github.com"
echo "Commits will be published as: $NAME <$EMAIL>"
echo "(Your private GitHub address. GitHub > Settings > Emails shows it.)"
if ! ask "Use this name and email?"; then
  read -rp "  Name:  " NAME
  read -rp "  Email: " EMAIL
fi
git config user.name "$NAME"
git config user.email "$EMAIL"
if git log --format='%ae%n%ce' | grep -x "$PLACEHOLDER" >/dev/null; then
  echo "The local commits carry the placeholder email. Rewriting them changes only the name and email:"
  echo "dates, messages and files stay as they are. The old history is kept under refs/original/."
  if ask "Rewrite them with $NAME <$EMAIL>?"; then
    NEW_NAME="$NAME" NEW_EMAIL="$EMAIL" FILTER_BRANCH_SQUELCH_WARNING=1 git filter-branch -f --env-filter '
      if [ "$GIT_AUTHOR_EMAIL" = "after-sunset@localhost.invalid" ]; then
        GIT_AUTHOR_NAME="$NEW_NAME"; GIT_AUTHOR_EMAIL="$NEW_EMAIL"
      fi
      if [ "$GIT_COMMITTER_EMAIL" = "after-sunset@localhost.invalid" ]; then
        GIT_COMMITTER_NAME="$NEW_NAME"; GIT_COMMITTER_EMAIL="$NEW_EMAIL"
      fi' -- --branches --tags
  fi
fi

# 2. Checks before anything leaves this machine.
ruff check .
ruff format --check .
pytest -q
python site/stamp.py

# 3. The public repository and the site.
echo
echo "Next: create the PUBLIC repository $REPO_URL, push, and publish the site at $SITE_URL"
ask "Go ahead?" || { echo "Stopped. Nothing was published."; exit 0; }

if grep -q -e 'github.com/OWNER/' -e 'OWNER.github.io' README.md site/_variables.yml; then
  sed -i "s#https://github.com/OWNER/after-sunset#$REPO_URL#g; s#https://OWNER.github.io/after-sunset/#$SITE_URL#g" \
    README.md site/_variables.yml
  git add README.md site/_variables.yml
  git commit -q -m "Link the live site and the repository"
fi

if [ "$RESUME" = 0 ]; then
  gh repo create "$REPO" --public --source . --remote origin \
    --description "How four power grids get through the evening after solar fades: open hourly data, checks and policy context" \
    --homepage "$SITE_URL"
fi
# Pages built by .github/workflows/site.yml. GitHub may refuse while the repository is still empty;
# then it is switched on right after the push, before the run reaches its deploy job.
pages_on() {
  gh api -X POST "repos/$OWNER/$REPO/pages" -f build_type=workflow >/dev/null 2>&1 \
    || gh api "repos/$OWNER/$REPO/pages" >/dev/null 2>&1
}
PAGES=0
pages_on && PAGES=1
gh auth setup-git # git uses your gh login for github.com
git push -u origin main
if [ "$PAGES" = 0 ]; then
  pages_on || echo "Pages is not on yet. Open $REPO_URL/settings/pages and set Source: GitHub Actions."
fi
gh repo edit "$OWNER/$REPO" --add-topic energy,electricity,solar,power-grid,open-data,quarto,brazil >/dev/null || true

# 4. Watch the first run: checks, render, deploy.
RUN_ID=""
for _ in 1 2 3 4 5 6 7 8 9 10 11 12; do
  sleep 5
  RUN_ID="$(gh run list --repo "$OWNER/$REPO" --workflow site.yml --branch main --limit 1 \
    --json databaseId --jq '.[0].databaseId // empty')"
  [ -n "$RUN_ID" ] && break
done
echo
if [ -n "$RUN_ID" ] && gh run watch "$RUN_ID" --repo "$OWNER/$REPO" --exit-status; then
  echo
  echo "Published."
  echo "  Site:       $SITE_URL"
  echo "  Repository: $REPO_URL"
else
  echo "The first run did not finish cleanly: $REPO_URL/actions"
  echo "If only 'deploy' failed (Pages was switched on during the run), run it again:"
  echo "  gh run rerun ${RUN_ID:-<run id>} --repo $OWNER/$REPO --failed"
fi
echo "From now on: render if needed, commit, git push. See MAINTAINING.md."
