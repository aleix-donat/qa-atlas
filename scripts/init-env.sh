#!/usr/bin/env sh
# Creates .env with freshly generated random tokens and prints the token to sign in with.
# Usage (from the repository root):  sh scripts/init-env.sh
set -eu
[ -e .env ] && { echo ".env already exists - not touching it. Delete it first to generate a new one."; exit 1; }
tok() { head -c 24 /dev/urandom | base64 | tr -d '=+/\n' | cut -c1-32; }
admin=$(tok); admin2=$(tok); eng=$(tok); view=$(tok); db=$(tok)
sed -e "s|^QA_ATLAS_TOKENS=.*|QA_ATLAS_TOKENS=admin:$admin,admin:$admin2,engineer:$eng,viewer:$view|" \
    -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$db|" .env.example > .env
echo ""
echo ".env created."
echo "Sign-in token (role admin):  $admin"
echo "Other roles are in .env:      engineer = $eng   viewer = $view"
