# Filivra 1.0.0 release verification

The public source is the [Filivra repository](https://github.com/soleilbrulant/Filivra)
at the annotated tag `v1.0.0`. This release promotes reviewed RC3 commit
`dfee351023300f57b1667129e69bbb2481d309f5` with version and documentation changes only.

```sh
git clone --branch v1.0.0 https://github.com/soleilbrulant/Filivra.git
cd Filivra
git rev-parse HEAD
git merge-base --is-ancestor dfee351023300f57b1667129e69bbb2481d309f5 HEAD
```

Compare HEAD against the published stable commit. The ancestry check must exit zero. Tag names and checksums on their own do not
authenticate a publisher. Follow the [quickstart](../README.md#quickstart)
for installation and the [review guide](../REVIEW.md) for the financial checks.

## Distribution boundary

The [MIT license](../LICENSE) carries the credit
`Copyright (c) 2026 Shashwat Verma`. Preserve the original
[third-party notices](../THIRD_PARTY_NOTICES.md) with the software and
examples. The notices use the earlier project name. The Python distribution
`financial-evidence-engine`, import namespace `financial_evidence_engine`,
`fee` command, protocol keys and versioned execution identifiers remain
compatible. The rebrand leaves financial records and source evidence intact.

The Git tree contains the reviewed source, tests, documents and ten financial
examples. The separately built source ZIP adds a transfer inventory.
The review ZIP adds the corresponding application wheel. GitHub-generated
archives have their own layout and digests. Keep earlier private reviewer
archives, provider logs, training exports, model weights, local databases,
configuration and delivery receipts out of every public handoff. See the
[dependency inventory](third-party.md) and [security guidance](../SECURITY.md).

## Check a transfer

Use an untouched copy of the full distribution outside a Git checkout.
Check the first digest against a separately trusted value before proceeding.

```sh
shasum -a 256 SHA256SUMS
```

```sh
set -eu
release_dir="$PWD"
shasum -a 256 -c SHA256SUMS
grep -Fx 'Copyright (c) 2026 Shashwat Verma' LICENSE
mkdir ../filivra-source
python3.12 -m zipfile -e Filivra-1.0.0-source.zip ../filivra-source
cd ../filivra-source/Filivra
python3.12 -ISB experiments/package_release.py --verify .
python3.12 -ISB experiments/package_release.py --verify "$release_dir"
```

Run these checks before creating any caches or installing into the
extraction. The verifier expects an exact transfer inventory. A Git checkout
has no `PAYLOAD-MANIFEST.json`. Use [the review instructions](../REVIEW.md)
for the reviewer ZIP.

## Rebuild the kits

Use a fresh checkout and fresh output paths. The recorded `1.0.0` build used:

- CPython `3.13.2`
- `setuptools 84.0.0`
- `pip 24.3.1`
- `SOURCE_DATE_EPOCH=1797552000`

Use `setuptools>=77.0.3` for
[SPDX project metadata](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/).

**Pinned-toolchain vs cross-toolchain reproducibility.** Rebuilding under the
pinned toolchain and epoch above produced byte-identical `1.0.0` wheels
(`181,868` bytes,
SHA-256 `4ad26d4bd51d99e75671dec604086f726c8e8ca28c9a98a7a94b0ed908a3a593`).
Building with a different toolchain or without `SOURCE_DATE_EPOCH` is **not**
guaranteed to be byte-identical: during post-release audit, an unpinned build
on CPython `3.12.5` with a newer `setuptools` produced a `181,869`-byte wheel
with identical runtime source files under `src/`. Compare unpacked wheel
contents and `dist-info/licenses/` when verifying across toolchains.

```sh
export SOURCE_DATE_EPOCH=1797552000
python -m pip wheel --no-index --no-build-isolation --no-deps --wheel-dir dist .
python -IB experiments/package_release.py \
  --wheel dist/financial_evidence_engine-1.0.0-py3-none-any.whl \
  --output evidence/release-local
python -ISB experiments/package_release.py --verify evidence/release-local
(cd evidence/release-local && shasum -a 256 -c SHA256SUMS)
```

No private archive is an input. Review any changed research material
and its redistribution terms before changing a pinned digest. Recheck
installed examples using [REVIEW.md](../REVIEW.md).
