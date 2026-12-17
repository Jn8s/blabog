#!/bin/sh
# Makes the .env file for a new server, with a fresh random BLABOG_SECRET, and makes it readable for its owner only.
# Run once, in the app folder:   sh deploy/make-env.sh
# Then open .env and fill in the operator details (name, address, e-mail, school) and DOMAIN.
#
# The secret is 32 random bytes (256 bits) from the operating system's cryptographic random generator
# (openssl rand, or /dev/urandom if openssl is missing), written as 64 hex characters.
# Put a copy of it in your password manager: without it, a restored backup can't log anybody in.
set -eu
cd "$(dirname "$0")/.."
umask 077
if [ -f .env ] && grep -Eq '^BLABOG_SECRET=.{32,}' .env; then
  echo ".env already has a BLABOG_SECRET; nothing changed. (Changing it makes every login code invalid.)" >&2
  exit 1
fi
if command -v openssl >/dev/null 2>&1; then
  SECRET=$(openssl rand -hex 32)
else
  SECRET=$(od -An -tx1 -N32 /dev/urandom | tr -d ' \n')
fi
[ ${#SECRET} -eq 64 ] || { echo "could not generate a secret" >&2; exit 1; }
[ -f .env ] || cp .env.example .env
if grep -q '^BLABOG_SECRET=' .env; then
  sed -i.bak "s/^BLABOG_SECRET=.*/BLABOG_SECRET=$SECRET/" .env && rm -f .env.bak
else
  printf '\nBLABOG_SECRET=%s\n' "$SECRET" >> .env
fi
if grep -q '^PREVIEW_KEY=$' .env; then
  PK=$(openssl rand -hex 16 2>/dev/null || od -An -tx1 -N16 /dev/urandom | tr -d ' \n')
  sed -i.bak "s/^PREVIEW_KEY=$/PREVIEW_KEY=$PK/" .env && rm -f .env.bak
fi
chmod 600 .env
echo "Wrote a new BLABOG_SECRET to .env (mode 600). Copy this line into your password manager now:"
echo "BLABOG_SECRET=$SECRET"
