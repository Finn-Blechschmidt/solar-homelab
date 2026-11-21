# Working rules for AI assistants

This is a **public** infrastructure repository. Follow these rules for every change.

## Language and style

- Everything in the repository is English: docs, comments, commit messages.
- Small commits using [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `docs:`, `chore:`, `ci:`, `refactor:`, `test:`), scoped where useful,
  e.g. `feat(ansible): add ssh_hardening role`.
- Record significant decisions as an ADR in `docs/adr/` (MADR format, next free number).

## Never commit identifying or secret data

- No real IP or MAC addresses, hostnames, tailnet names, postal addresses,
  chat IDs, e-mail addresses or personal names.
- Use placeholders only: hosts `minipc` and `gpu-server`, tailnet `example.ts.net`,
  IPs from `192.0.2.0/24` / `198.51.100.0/24`, MACs from `00:00:5E:00:53:xx`,
  secrets as `CHANGE_ME`.
- Real values belong in gitignored files: `ansible/inventory/hosts.yml`,
  `ansible/**/*.local.yml`, `.env`. Commit only the `*.example*` counterparts.
- Secrets are never stored in the repository, not even encrypted.
- `pre-commit` (gitleaks + `scripts/check_private_data.py`) must pass. Never bypass it
  with `--no-verify`.

## Workflow

- Ask before creating GitHub repositories, issues or milestones, and before every push.
- Before a push, review the full diff (`git log -p origin/main..HEAD`) for private data.
- Verify current versions of tools, images and actions instead of guessing; pin them.
- Pin GitHub Actions to a commit SHA with the version as a comment.
- Container images must run on amd64 **without AVX** on the mini PC; document
  the result in `docs/hardware.md`.
- No paid services or tiers.

## Ansible conventions

- Run commands from the repository root (`ansible.cfg` lives there).
- Own, small roles in `ansible/roles/`; fully qualified module names (`ansible.builtin.*`).
- Roles must be architecture-agnostic (tested on an arm64 VM, deployed on amd64).
- Every play must be idempotent: a second run reports `changed=0`.
